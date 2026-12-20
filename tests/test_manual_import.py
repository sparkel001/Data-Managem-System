import pytest
import pg_fixture as pg
"""Transaction tests use opaque protocol fixtures, never a factual sample film."""
import copy
import json
import sys
import unittest
from pathlib import Path

import psycopg
from psycopg import sql

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from import_data import import_batch, write_movie
from manual_validation import validate_batch

EXTERNAL=('movies','people','tags','movie_credits','movie_tags','source_movie_stats','external_reviews')
LOCAL=('users','ratings','reviews','user_movie_status','lists','list_items','review_likes','follows')


def fixture(number='90000000001'):
    # Deliberately unverified tokens for program branches, never exported as movie data.
    url=f'https://movie.douban.com/subject/{number}/'
    return dict(source_id=number,title='__TITLE_TOKEN__',source_url=url,release_year=1,
                release_date=None,synopsis='__TEXT_TOKEN__',verified_on='2000-01-01',
                people=[dict(source_person_id='90000000002',name='__PERSON_TOKEN__',credit_role=role)
                        for role in ('director','actor')],tags=['__TAG_TOKEN__'],
                source_score='5.00',vote_count=1,captured_at='2000-01-01T00:00:00Z',
                external_reviews=[dict(source_review_id='90000000003',content='__COMMENT_TOKEN__')],
                field_sources=dict.fromkeys(('source_id','title','release_year','synopsis','people',
                                             'tags','source_score','vote_count','external_reviews'),url))


class Validation(unittest.TestCase):
    def test_invalid_inputs(self):
        for key, value in [('synopsis',None),('title',' '),('release_year',0),('source_score','NaN'),
                           ('source_score',11),('source_score','0.001'),('vote_count',0),
                           ('vote_count',-1),('people',[]),('tags',['x','x']),('field_sources',{}),
                           ('ratings',[]),('reviews',[])]:
            with self.subTest(key=key,value=value):
                row=fixture()
                row[key]=value
                with self.assertRaises(ValueError):
                    validate_batch([row])

    def test_template_and_unverified_candidates(self):
        for path in (ROOT/'tests/fixtures/invalid_movie.json',ROOT/'tests/fixtures/top250/expected.json'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_batch(json.loads(path.read_text(encoding='utf-8')))

    def test_duplicate_ids_and_credits(self):
        row=fixture()
        with self.assertRaisesRegex(ValueError,'duplicate movie'):
            validate_batch([row,row])
        with self.assertRaisesRegex(ValueError,'duplicate external review'):
            validate_batch([row,fixture('90000000004')])
        row['people'].append(row['people'][0])
        with self.assertRaisesRegex(ValueError,'duplicate credit'):
            validate_batch([row])


@pytest.mark.database
@pytest.mark.usefixtures("postgres_pair")
class TempImport(unittest.TestCase):
    def test_person_identity(self):
        with self.db.transaction(),self.db.cursor() as cur:
            for i in range(4):
                row=fixture(str(970000+i))
                row['external_reviews']=[]
                for p in row['people']:
                    if i>=2:p['source_person_id']=None
                write_movie(cur,row)
                write_movie(cur,row)
            self.assertEqual(cur.execute('SELECT count(*) FROM people').fetchone()[0],5)
            self.assertEqual(cur.execute('SELECT count(*) FROM movie_credits').fetchone()[0],8)
            row=fixture('970009')
            row['people'][0]['name']='other'
            with self.assertRaises(ValueError):write_movie(cur,row)

    def setUp(self):
        self.db=pg.admin()
        self.assertEqual(self.db.info.dbname, pg.WRITE)
        self.addCleanup(self.db.close)
        self.db.execute('SET search_path TO pg_temp, pg_catalog')
        for table in EXTERNAL+LOCAL:
            self.db.execute(sql.SQL('CREATE TEMP TABLE {} (LIKE public.{} INCLUDING ALL)').format(
                sql.Identifier(table),sql.Identifier(table)))
        # LIKE includes identity, CHECK and indexes. Recreate external FKs inside pg_temp.
        constraints=self.db.execute("""
            SELECT cl.relname, pg_get_constraintdef(c.oid)
            FROM pg_constraint c JOIN pg_class cl ON c.conrelid=cl.oid
            WHERE c.contype='f' AND cl.relnamespace='public'::regnamespace
              AND cl.relname=ANY(%s)""",(list(EXTERNAL),)).fetchall()
        for table,definition in constraints:
            local_definition=definition.replace('REFERENCES public.','REFERENCES pg_temp.')
            self.db.execute(sql.SQL('ALTER TABLE {} ADD {}').format(
                sql.Identifier(table),sql.SQL(local_definition)))
        # PostgreSQL now permits DML only on temporary tables in this session.
        self.db.execute('SET default_transaction_read_only TO on')

    def snapshot(self,tables):
        return [self.db.execute(sql.SQL('SELECT * FROM pg_temp.{} ORDER BY 1,2').format(
            sql.Identifier(t))).fetchall() for t in tables]

    def test_first_import_and_isolation(self):
        before=self.snapshot(LOCAL)
        import_batch(self.db,[fixture()],temporary=True)
        self.assertEqual([len(r) for r in self.snapshot(EXTERNAL)],[1,1,1,2,1,1,1])
        roles=self.db.execute("""SELECT c.credit_role,p.source_person_id,t.name,s.source_score,e.content
            FROM movies m JOIN movie_credits c ON c.movie_id=m.id JOIN people p ON p.id=c.person_id
            JOIN movie_tags mt ON mt.movie_id=m.id JOIN tags t ON t.id=mt.tag_id
            JOIN source_movie_stats s ON s.movie_id=m.id JOIN external_reviews e ON e.movie_id=m.id
            WHERE m.source_id=%s ORDER BY c.credit_role""",('90000000001',)).fetchall()
        self.assertEqual(roles,[(r,'90000000002','__TAG_TOKEN__',5,'__COMMENT_TOKEN__')
                                for r in ('actor','director')])
        self.assertEqual(self.snapshot(LOCAL),before)

    def test_repeat_import(self):
        row=fixture()
        import_batch(self.db,[row],temporary=True)
        first=self.snapshot(EXTERNAL)
        import_batch(self.db,[row],temporary=True)
        self.assertEqual(self.snapshot(EXTERNAL),first)

    def test_invalid_batch_before_write(self):
        invalid=fixture('90000000004')
        invalid['synopsis']=''
        with self.assertRaises(ValueError):
            import_batch(self.db,[fixture(),invalid],temporary=True)
        self.assertFalse(any(self.snapshot(EXTERNAL)))

    def test_cross_movie_conflict_rolls_back_prior_writes(self):
        original=fixture()
        import_batch(self.db,[original],temporary=True)
        before=self.snapshot(EXTERNAL)
        first=copy.deepcopy(original)
        first.update(title='__CHANGED_TOKEN__',external_reviews=[])
        with self.assertRaisesRegex(ValueError,'belongs to a different movie'):
            import_batch(self.db,[first,fixture('90000000004')],temporary=True)
        self.assertEqual(self.snapshot(EXTERNAL),before)


if __name__=='__main__':
    unittest.main(verbosity=2)
