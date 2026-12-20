"""Import verified movie records using psycopg 3. Never substitute list quotes for synopses."""
import argparse
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from manual_validation import validate_batch


def write_movie(cur, row, *, insert_only=False):
    sid=row['source_id']
    if insert_only:
        cur.execute("SELECT 1 FROM movies WHERE source_id=%s",(sid,))
        if cur.fetchone():
            return
        cur.execute("""INSERT INTO movies(source_id,title,release_year,synopsis,original_title,poster_url)
            VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(source_id) DO NOTHING RETURNING id""",
            (sid,row['title'],row['release_year'],row['synopsis'],row.get('original_title'),row.get('poster_url')))
        result=cur.fetchone()
        if result is None:
            return
        mid=result[0]
    else:
        cur.execute("""INSERT INTO movies(source_id,title,release_year,synopsis,original_title,poster_url)
        VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(source_id) DO UPDATE
        SET title=excluded.title, release_year=excluded.release_year, synopsis=excluded.synopsis,
            original_title=COALESCE(excluded.original_title,movies.original_title),
            poster_url=COALESCE(excluded.poster_url,movies.poster_url)
        RETURNING id""",(sid,row['title'],row['release_year'],row['synopsis'],row.get('original_title'),row.get('poster_url')))
        mid=cur.fetchone()[0]
    for item in row['people']:
        pid=item['source_person_id']
        # A slot identifies a replay of this credit only, never another movie.
        cur.execute("""SELECT p.id,p.source_person_id FROM people p JOIN movie_credits c
          ON c.person_id=p.id WHERE c.movie_id=%s AND p.name=%s AND c.credit_role=%s
          AND c.billing_order IS NOT DISTINCT FROM %s""",
          (mid,item['name'],item['credit_role'],item.get('billing_order')))
        slot=cur.fetchall()
        if len(slot)>1 or (slot and pid and slot[0][1]!=pid):
            raise ValueError('Ambiguous credit identity, review before relinking')
        if slot:
            person=slot[0][0]
        else:
            cur.execute("""INSERT INTO people(source_person_id,name) VALUES (%s,%s)
                ON CONFLICT(source_person_id) DO UPDATE SET name=excluded.name
                WHERE people.name=excluded.name RETURNING id""",(pid,item['name']))
            result=cur.fetchone()
            if not result:raise ValueError('Conflicting name for source person ID')
            person=result[0]
        cur.execute("""INSERT INTO movie_credits(movie_id,person_id,credit_role,billing_order)
            VALUES (%s,%s,%s,%s) ON CONFLICT(movie_id,person_id,credit_role) DO UPDATE
            SET billing_order=excluded.billing_order""",(mid,person,item['credit_role'],item.get('billing_order')))
    for tag in dict.fromkeys(row['tags']):
        cur.execute("""INSERT INTO tags(name) VALUES (%s) ON CONFLICT(name)
            DO UPDATE SET name=excluded.name RETURNING id""",(tag,))
        cur.execute("""INSERT INTO movie_tags(movie_id,tag_id) VALUES (%s,%s)
            ON CONFLICT(movie_id,tag_id) DO NOTHING""",(mid,cur.fetchone()[0]))
    if row.get('vote_count') is not None:
        stamp=datetime.fromisoformat(row['captured_at']) if row.get('captured_at') else None
        if stamp and stamp.tzinfo is None: raise ValueError('missing collection timezone')
        score=None if row.get('source_score') is None else Decimal(str(row['source_score']))
        cur.execute("""INSERT INTO source_movie_stats(movie_id,source_score,vote_count,captured_at,
            capture_precision,capture_date,capture_end,capture_year)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(movie_id) DO UPDATE SET
            source_score=excluded.source_score,vote_count=excluded.vote_count,captured_at=excluded.captured_at
            WHERE excluded.captured_at>source_movie_stats.captured_at""",(mid,score,row['vote_count'],stamp,
                row.get('capture_precision','instant'),row.get('capture_date'),row.get('capture_end'),row.get('capture_year')))
    for review in row['external_reviews']:
        rid=review['source_review_id']
        cur.execute("""INSERT INTO external_reviews(movie_id,source_review_id,source_url,author_name,content,published_at,published_raw)
            VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(source_review_id) DO NOTHING""",
            (mid,rid,review.get('source_url'),review.get('author_name'),review['content'],review.get('published_at'),
             review.get('published_raw') or review.get('published_at_raw')))
        if cur.rowcount == 0:
            cur.execute("SELECT movie_id FROM external_reviews WHERE source_review_id=%s FOR SHARE",(rid,))
            existing = cur.fetchone()
            if existing is None or existing[0] != mid:
                raise ValueError(f'external review {rid} belongs to a different movie')


def import_batch(connection, rows, *, temporary=False):
    if isinstance(rows,list) and any(isinstance(r,dict) and 'historical' in r for r in rows):
        raise ValueError('historical drafts are not approved')
    validate_batch(rows)
    with connection.transaction(), connection.cursor() as cur:
        # Both paths are constants. Test writes can only resolve in pg_temp.
        cur.execute("SET LOCAL search_path TO pg_temp, pg_catalog" if temporary else
                    "SET LOCAL search_path TO pg_catalog, public, pg_temp")
        cur.execute("SELECT current_database()")
        target = cur.fetchone()[0]
        if temporary:
            import re
            if not re.fullmatch(r"fn_write_[0-9a-f]{16}|new_douban_api_test|filmnote_catalog_api_1214", target):
                raise ValueError('unexpected test database')
            cur.execute("SHOW transaction_read_only")
            if cur.fetchone()[0] != 'on':
                raise ValueError('temporary imports require read-only transactions')
        elif target != 'new_douban_test':
            raise ValueError('unexpected target database')
        for row in rows:
            write_movie(cur, row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('processed',type=Path)
    parser.add_argument('--check-only',action='store_true')
    args=parser.parse_args()
    rows=json.loads(args.processed.read_text(encoding='utf-8'))
    historical = isinstance(rows,list) and any(isinstance(r,dict) and 'historical' in r for r in rows)
    if historical:
        if not args.check_only:
            parser.error('historical drafts are for offline checks only')
        from merge_historical_datasets import check_drafts
        check_drafts(rows)
        print('historical structure only, not cleared for import:',len(rows))
        return
    validate_batch(rows)
    if args.check_only:
        print('validated records:',len(rows))
        return
    parser.error('For installation use setup.ps1 -Database NAME -Seed FILE in a fresh directory.')


if __name__=='__main__':
    main()
