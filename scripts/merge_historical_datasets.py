"""Offline only. Run from P2 with Python + Pillow. No network or database writes."""
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from manual_validation import validate_batch, require

D = Path(__file__).resolve().parents[1] / 'data/external_datasets'
ROOT = D.parents[1]
OUT = D / 'merged'
A, B, C = D/'douban-movies-spider/data', D/'TOP250movie_douban/case_data', D/'douban'
AUDIT = ROOT/'data/audit'


def load(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))


def save(name, rows):
    p = OUT / (name+'.json')
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf8')
    tmp.replace(p)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def key(url):
    return re.fullmatch(r'https://movie\.douban\.com/subject/(\d+)/(?:comments.*)?', url)[1]


def compact(s):
    return ''.join(unicodedata.normalize('NFC', s).split())


def check_drafts(rows):
    validate_batch(rows, historical=True)
    for row in rows:
        h = row['historical']
        require(h['status']=='hold' and h['snapshot_date']=='2026-05-14', 'missing historical context')
        require(0 < float(h['score']) <= 10 and type(h['votes']) is int and h['votes']>0, 'snapshot')
        require(not any(row.get(f) is not None for f in ('source_score','captured_at','vote_count')), 'unverified timestamp')
        require(0 < len(row['external_reviews']) <= 10, 'review count')
        require(row['poster_url']=='/local-posters/'+row['source_id']+'.webp', 'poster mismatch')


def synopsis(a, b):
    # Keep a single version, including its paragraph order. Compare after whitespace normalization.
    s, t = compact(a), compact(b)
    if t and t.startswith(s.rstrip('.…')) and len(t.rstrip('.…')) > len(s.rstrip('.…')):
        value, src, reason = b, 'B', 'A prefix of B'
    else:
        value, src = a, 'A'
        reason = 'same text' if t == s else ('A only' if not t else 'different versions')
    if re.search(r'展开全部|显示全部|更多\s*$|<[^>]+>|\ufffd',value):
        return value, src, 'review: markup or truncation'
    if value.endswith(('…','...')):
        reason += '; ellipsis corroborated' if s == t else '; review: ellipsis'
    elif not re.search(r'[。！？!?）”」】\.]$',value):
        reason += '; review: abrupt ending'
    return value, src, reason


def credits(sid, a, b, c, issues):
    people = []
    for role, ka, kb, kc in [('director','directors','directedBy','director'),
                              ('actor','actors','starring','actors')]:
        seen = {}
        for origin, names in [('A',a[ka].split(', ')),('B',b.get(kb,[])),('C',[c[kc]])]:
            for name in names:
                name = name.strip()
                if not name or name.startswith('未知') or len(name)==1 or re.search(r'\.\.\.|…|[/,，、;；:\n]|主演|导演',name):
                    issues.append([sid,role,origin,name,'ambiguous'])
                    continue
                if origin=='C' and name not in seen:
                    # C parses a shortened list card. Do not add fragments as separate people.
                    issues.append([sid,role,origin,name,'uncorroborated list fragment'])
                    continue
                if name not in seen:
                    seen[name] = dict(name=name, source_person_id=None, credit_role=role,
                                      billing_order=len(seen)+1, origins=[], local_key=f'{sid}/{role}/{len(seen)+1}')
                if origin not in seen[name]['origins']:
                    seen[name]['origins'].append(origin)
        people.extend(seen.values())
    return people


def select_reviews(target, verify):
    chosen = defaultdict(list)
    seen, ids, texts = set(), set(), set()
    stats = defaultdict(Counter)
    events = []
    def add(k, origin, line, rid, author, content, when):
        if k not in target:
            return
        stats[k]['examined'] += 1
        if not content.strip() or not author or not when or '\0' in content:
            stats[k]['invalid'] += 1
            return
        try:
            datetime.fromisoformat(when)
        except ValueError:
            stats[k]['invalid'] += 1
            return
        token = (k,compact(content),author.strip(),when)
        if (rid and rid in ids) or token in seen:
            stats[k]['duplicate'] += 1
            events.append([k,origin,line,'id' if rid and rid in ids else 'author+text+time'])
            return
        if rid:
            ids.add(rid)
        seen.add(token)
        if len(chosen[k])>=10:
            stats[k]['over_limit'] += 1
            return
        if (k,token[1]) in texts:
            stats[k]['similar_not_selected'] += 1
            return
        texts.add((k,token[1]))
        chosen[k].append(dict(source_review_id=rid,content=content,author_name=author,
                              published_at=None,published_raw=when,origin=origin,line=line))
        stats[k]['B' if rid else 'C'] += 1

    for p in sorted(B.glob('movie_comment*.json')):
        verify(p)
        with p.open(encoding='utf8') as f:
            for line, raw in enumerate(f,1):
                x=json.loads(raw)
                sid=key(x['URL'])
                require(x['movie_id']==['cbtn-'+sid], 'comment ID mismatch')
                add(sid,p.name,line,str(x['comment_id']),x.get('people'),''.join(x['content']),
                    next(iter(x['time']),None))
    p=C/'scrapy_douban/scrapy_douban/douban_scrapy.json'
    verify(p)
    for film in load(p):
        for line,x in enumerate(film['hot_comments'],1):
            add(key(film['detail_link']),p.name,line,None,x['author'],x['content'],x['time'])
    return chosen, dict(counts=stats,duplicates=events)


def main(source=ROOT/"data/external_datasets"):
    global D,A,B,C
    D=Path(source).resolve()
    A,B,C=D/'douban-movies-spider/data',D/'TOP250movie_douban/case_data',D/'douban'

    from PIL import Image
    OUT.mkdir(exist_ok=True,parents=True)
    folder=OUT/'posters'
    folder.mkdir(exist_ok=True)
    inv={name:(n,h) for name,n,h in load(AUDIT/'inventory.json')}
    def verify(p):
        data=p.read_bytes()
        require(inv[p.relative_to(D).as_posix()]==(len(data),digest(data)), 'snapshot changed: '+p.name)

    manifest=load(AUDIT/'posters.json')
    previous=load(AUDIT/'statistics.json')
    pa=A/'douban_all_movies.json'
    pb=B/'movie_item.json'
    pc=C/'data/processed/cleaned_movies.json'
    raw=C/'data/raw/douban_top250_raw.json'
    for p in (pa,pb,pc,raw):
        verify(p)
    a={str(x['movie_id']):x for x in load(pa)}
    b={re.fullmatch(r'电影-(\d+)',x['movie_id'][0])[1]:x for x in map(json.loads,pb.read_text(encoding='utf8').splitlines())}
    c={key(x['detail_url']):x for x in load(pc)}
    require(len(c)==len(load(pc))==250 and len(a)==2065 and len(b)==246,'unexpected movie count')
    original={key(x['detail_url']):x['year'] for x in load(raw)}
    for x in load(raw):
        require(all(c[key(x['detail_url'])][f]==x[f] for f in ('title','rating','comment_num','poster_path')), 'C snapshot mismatch')
    reviews, review_log=select_reviews(c,verify)
    own=load(ROOT/'data/samples/movie.json')[0]
    require(own['source_id']=='1292052','project sample mismatch')
    rows, sources, years, conflicts, people, issues, posters = [], {}, {}, [], {}, [], {}
    for sid in sorted(c,key=lambda k:k in previous['A_year_anomalies']):
        x,y,z=a[sid],b.get(sid,{}),c[sid]
        require(key(x['link'])==sid and z['title'].startswith(x['title']), 'identity mismatch')
        year=int(z['year'])
        by=int(y['release_date'][0].strip('()')) if y else None
        listed=bool(re.search(r'(?<!\d)'+str(year)+r'(?:\([^)]*\))?\s*/',z['info']))
        disagree=int(x['release_date'][:4])!=year or by not in (None,year)
        extra = not disagree and str(year)!=original[sid]
        years[sid]=dict(A=x['release_date'],B=by,C=year,C_detail=original[sid],listing_confirms=listed,
                        decision='hold: no region or premiere marker' if disagree else ('hold: C detail differs' if extra else 'consistent film year'))
        if disagree or extra:
            conflicts.append(dict(id=sid,title=x['title'],**years[sid]))
        intro='\n'.join(v.strip() for v in y.get('intro',[]) if v.strip())
        story,story_src,reason=synopsis(x['summary'].strip(),intro)
        people[sid]=credits(sid,x,y,z,issues)
        tag_sources={'A':x['genres'].split(', '),'B':y.get('genre',[]),'C':z['genre'].split()}
        tags=list(dict.fromkeys(t.strip() for names in tag_sources.values() for t in names if t.strip() and not t.startswith('未知')))
        path=z['poster_path'].replace('\\','/')
        require(path.startswith('data/images/') and '..' not in path and path in manifest,'poster path')
        p=C/path
        if not p.is_file():
            posters[sid]=dict(path=path,sha256=manifest[path][-1],bytes=inv[p.relative_to(D).as_posix()][0],local=sid+'.webp')
            dest=folder/(sid+'.webp')
        else:
            verify(p)
            data=p.read_bytes()
            sha=digest(data)
            with Image.open(p) as pic:
                pic.load()
                require([pic.format,*pic.size,sha]==manifest[path] and pic.format=='WEBP','poster verification failed')
            dest=folder/(sid+'.webp')
            if not dest.exists():
                with dest.open('xb') as f:
                    f.write(data)
            require(digest(dest.read_bytes())==sha,'local poster changed')
            posters[sid]=dict(path=path,sha256=sha,bytes=len(data),local=dest.name)
        url=z['detail_url']
        fields=dict.fromkeys('source_id title release_year synopsis people tags external_reviews'.split(),url)
        h=dict(status='hold',year_conflict=disagree or extra,synopsis_check=reason,score=z['rating'],
               votes=z['comment_num'],snapshot_date='2026-05-14',timezone=None,origin='C cleaned_movies + crawler_20260514_17.log')
        rows.append(dict(source_id=sid,source_url=url,title=x['title'],original_title=own['original_title'] if sid==own['source_id'] else None,
                         release_year=year,synopsis=story,people=people[sid],tags=tags,
                         poster_url='/local-posters/'+dest.name,external_reviews=reviews[sid],
                         field_sources=fields,verified_on='2026-12-13',historical=h))
        sources[sid]={'A':x,'B':y,'C':z,'tags':tag_sources,'synopsis':story_src,'check':reason,
                     'title':'A verified against C','original_title':'project browser capture' if sid==own['source_id'] else 'aliases not verified','snapshot':'C'}
    check_drafts(rows)
    require({v['id'] for v in conflicts if v['A'][:4]!=str(v['C'])}==set(previous['A_year_anomalies']),'year audit changed')
    require(len({p['sha256'] for p in posters.values()})==250,'duplicate posters')
    summary=dict(movies=len(rows),primary_conflicts=len(previous['A_year_anomalies']),year_hold=len(conflicts),year_agree=len(rows)-len(conflicts),
                 posters=len(posters),poster_bytes=sum(p['bytes'] for p in posters.values()),
                 original_titles=sum(bool(r['original_title']) for r in rows),
                 reviews=sum(len(r['external_reviews']) for r in rows),
                 reviews_with_id=sum(bool(x['source_review_id']) for r in rows for x in r['external_reviews']),
                 review_counts=Counter(len(r['external_reviews']) for r in rows),
                 review_stats=sum((Counter(v) for v in review_log['counts'].values()),Counter()),
                 credit_rows=sum(map(len,people.values())),distinct_name_strings=len({x['name'] for v in people.values() for x in v}),
                 roles=Counter(x['credit_role'] for v in people.values() for x in v),
                 tags=sorted({t for r in rows for t in r['tags']}),tag_links=sum(len(r['tags']) for r in rows),
                 actor_movies=sum(any(x['credit_role']=='actor' for x in r['people']) for r in rows),
                 synopsis_checks=Counter(v['check'] for v in sources.values()),
                 cross_checked=sum(not r['historical']['year_conflict'] and 'review:' not in r['historical']['synopsis_check'] for r in rows),
                 cleared_for_full_import=0)
    # A declares educational research use. Build a separate, A-only projection;
    # no C/B comments, images, score, credits or synopsis can reach the research DB.
    research=[]
    for r in rows:
        sid=r['source_id']
        if sid=='1292052' or r['historical']['year_conflict'] or 'review:' in sources[sid]['check']:
            continue
        if sources[sid]['synopsis']!='A':
            continue
        x=a[sid]
        item={k:r[k] for k in ('source_id','source_url','title','verified_on','field_sources')}
        item.update(release_year=int(x['release_date'][:4]),synopsis=x['summary'].strip(),
                    people=[dict(p,origins=['A']) for p in r['people'] if 'A' in p['origins']],
                    tags=list(dict.fromkeys(x['genres'].split(', '))),external_reviews=[],
                    historical={'status':'research-only'})
        research.append(item)
    validate_batch(research,historical=True)
    summary['A_only_research']=len(research)
    for name,value in dict(research=research,movies=rows,provenance=sources,years=years,conflicts=conflicts,
                           credits=dict(records=people,excluded=issues),reviews=review_log,
                           posters=posters,quality=summary).items():
        save(name,value)
    print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':
    import sys
    main(*sys.argv[1:])
