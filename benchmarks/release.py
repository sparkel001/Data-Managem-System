"""Run only on a dedicated PostgreSQL database. All relations are temporary."""
import json,statistics as st,psycopg
from pathlib import Path
out=Path('tests/release_evidence')
db=psycopg.connect(host='127.0.0.1',dbname='new_douban_benchmark',user='postgres',prepare_threshold=None)
run=db.execute
assert run("select current_database()").fetchone()[0]=='new_douban_benchmark'
run("set local search_path=pg_temp,public")
norm="regexp_replace(lower(normalize(title,NFKC)),'[[:space:][:punct:]·]+','','g')"
queries={
'exact':"select id from film where title='星·海125' order by id",
'contains':f"select id from film where {norm} like '%星海%' order by id",
'typo':f"""select id from film where exists (select from generate_series(1,length({norm})-3) i,generate_series(0,3) k
where substr({norm},i,k)=left('星河之旅',k) and substr({norm},i+k+1,3-k)=substr('星河之旅',k+2)) order by id""",
'crew':"select distinct movie from credit join person using(pid) where name like '%光明%' order by movie",
'filter':"select id from film where yr between 2018 and 2022 and score>=9 and id in(select movie from genre where tag=8) order by score desc,id",
'similar':"select b.movie,count(*) n from genre a join genre b using(tag) where a.movie=125 and b.movie<>125 group by b.movie order by n desc,b.movie limit 6"}
results={}
for size in (250,10000,100000):
 run('savepoint sample')
 run(f"""create temp table film as select i id, (case when i%125=0 then '星·海' when i%211=0 then '星海之旅' else (array['山川','夜行','长街','浮云','海岛','春天'])[1+i%6] end)||i title,1950+(i*17)%74 yr,((i*37)%101)/10.0 score from generate_series(1,{size}) i;
 create temp table person as select i pid,(case when i%80=0 then '光明' else '演员' end)||i as name from generate_series(1,{size//2}) i;
 create temp table credit as select id movie,1+(id*13+v)%{size//2} pid from film,generate_series(1,4) v;
 create temp table genre as select id movie,1+(id*11+v)%27 tag from film,generate_series(1,3) v;
 create unique index on film(id);create index on film using gin(title gin_trgm_ops);
 create unique index on person(pid);create index on credit(pid,movie);
 create unique index on genre(movie,tag);create index on genre(tag,movie);
 analyze film;analyze genre;analyze person;analyze credit""")
 before={}
 for mode in ('base','candidate'):
  if mode=='candidate':
   run(f"""create index title_key on film(title);create index folded_key on film using gin(({norm}) gin_trgm_ops);
   create index person_key on person using gin(name gin_trgm_ops);create index score_key on film(yr,score);""")
  for label,sql in queries.items():
   if mode=='candidate' and label=='typo':
    sql=sql.replace('where exists',f"where ({norm} like '%星河%' or {norm} like '%之旅%') and exists")
   if label=='typo':sql="with norm as materialized (select id,"+norm+" val from film) "+sql.replace('from film','from norm').replace(norm,'val')
   if label=='similar' and mode=='candidate':sql="select movie,count(*) n from genre where movie<>125 and tag in (select tag from genre where movie=125) group by movie order by n desc,movie limit 6"
   rows=run(sql).fetchall()
   assert rows==before.setdefault(label,rows)
   samples=[]
   for i in range(11):
    plan=run("explain (analyze,buffers,format json) "+sql).fetchone()[0][0]
    p=plan['Plan']
    if i:samples.append([plan['Planning Time'],plan['Execution Time'],p['Shared Hit Blocks'],p['Shared Read Blocks'],p.get('Local Hit Blocks',0),p.get('Local Read Blocks',0)])
   times=[s[1] for s in samples]
   key=f'{size}-{label}-{mode}'
   results[key]=dict(sql=sql,count=len(rows),median=st.median(times),sd=st.pstdev(times),samples=samples,plan=plan)
   print(key,len(rows),st.median(times),flush=True)
   (out/'plans.json').write_text(json.dumps(results,ensure_ascii=False),encoding='utf8')
 run('rollback to sample')
db.rollback()
db.close()
