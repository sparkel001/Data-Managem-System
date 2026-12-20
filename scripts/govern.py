"""Local governance. Dry run by default. Keep output outside submission."""
import sys, json, hashlib, re, collections, psycopg
from pathlib import Path
from psycopg import sql
from app.web import RELATED
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import psycopg as dialect
base=Path('data/external_datasets')
out=base/'governance16'
out.mkdir(exist_ok=True)
def save(name,obj):
 (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=1),encoding='utf8')
src=json.loads((base/'merged/provenance.json').read_bytes())
if not __debug__:raise RuntimeError("Assertions required")
target=sys.argv[1]
assert target in ('filmnote_govern16','new_douban_test')
apply='--apply' in sys.argv
db=psycopg.connect(host='127.0.0.1',user='postgres',dbname=target)
q=db.execute
q('set transaction isolation level repeatable read'+('' if apply else ' read only'))
if apply:q('lock table movies,people,movie_credits in share row exclusive mode')
def inspect():
 tables={}
 for (name,) in q("select tablename from pg_tables where schemaname='public' order by 1").fetchall():
  rows=q(sql.SQL("select to_jsonb(t)::text from {} t order by 1").format(sql.Identifier(name))).fetchall()
  tables[name]=[len(rows),hashlib.sha256(json.dumps(rows).encode()).hexdigest()]
 counts=q("""select count(*),count(distinct name),count(source_person_id),count(*) filter(where name~'[一-龥]'),
 (select count(*) from (select name from people group by name having count(*)>1) t),
 (select count(*) from (select person_id from movie_credits group by person_id having count(distinct credit_role)>1) t),
 (select count(*) from (select name from people group by name having count(distinct source_person_id)>1)t)
 from people""").fetchone()
 cov=q("""select count(title),count(original_title),count(release_year),count(synopsis),count(source_id),count(s.source_score),count(s.vote_count),
 count(*) filter(where exists(select from movie_tags where movie_id=m.id)),
 count(*) filter(where exists(select from movie_credits where movie_id=m.id and credit_role='director')),
 count(*) filter(where exists(select from movie_credits where movie_id=m.id and credit_role='actor')) from movies m left join source_movie_stats s on m.id=s.movie_id""").fetchone()
 print(target,counts,cov)
 return dict(tables=tables,people=counts,movies=cov)
before=inspect()
films={k:(i,t,o) for i,k,t,o in q("select id,source_id,title,original_title from movies")}
assert films.keys()==src.keys()
rows=q("select m.source_id,p.id,p.name,p.source_person_id,c.credit_role,c.billing_order from movie_credits c join movies m on m.id=c.movie_id join people p on p.id=c.person_id order by p.id").fetchall()
def signals():
 rec={};linked={}
 for role in ['director','actor']:
  linked[role]=q('select count(distinct a.movie_id) from movie_credits a join movie_credits b using(person_id,credit_role) where a.movie_id<>b.movie_id and a.credit_role=%s',(role,)).fetchone()[0]
 for sid,(mid,title,_) in films.items():
  result=q(RELATED.replace(':mid','%s'),(mid,mid,mid)).fetchall()
  assert len({x[0] for x in result})==len(result) and all(x[0]!=mid for x in result)
  rec[sid]=[(x[1],x[2],x[-1]) for x in result]
 allrows=sum(rec.values(),[])
 print(linked,len(allrows),sum(bool(v) for v in rec.values()),[sum(k in x[-1] for x in allrows) for k in ['同导演','共同演员']])
 return rec
groups=collections.defaultdict(list)
names=collections.defaultdict(list)
aliases={}
extra={}
for sid,(mid,title,original) in films.items():
 x=src[sid];b=x.get('B') or {};c=x['C'];a=x.get('A') or {}
 assert '/subject/'+sid+'/' in c['detail_url']
 full=(b.get('movie_title') or [''])[0].strip()
 suffix=full[len(title):].strip() if full.startswith(title+' ') else ''
 extra[sid]=dict(title=title,original=suffix,region=a.get('countries') or b.get('country'),runtime=a.get('runtime') or b.get('runtime'),date=a.get('release_date') or b.get('release_date'),aliases=c['title'])
for sid,pid,name,ext,role,pos in rows:
 names[name].append([pid,ext,sid,role,pos])
 x=src[sid]
 info=x['C']['info'].split('\n')[0]
 parts=info.split('主演:')
 s=parts[0].replace('导演:','') if role=='director' else (parts[1] if len(parts)==2 else '')
 labels=[t.strip()[len(name):].strip() for t in s.split('/') if t.strip().startswith(name+' ')]
 for a in (x.get('B') or {}).get('intro',[]) or []:
  labels+=re.findall(r'[（(]'+re.escape(name)+r'\s+([A-Za-zÀ-ž .’\'-]+?)\s*饰',a)
 for label in set(labels):
  if re.fullmatch(r"[A-Za-zÀ-ž][A-Za-zÀ-ž .’'-]+ [A-Za-zÀ-ž'-]{2,}",label) and '..' not in label:
   groups[name+'|'+label].append((pid,ext,sid,role,pos))
   aliases[str(pid)]=label
candidates={k:v for k,v in groups.items() if len(set(x[0] for x in v))>1}
for sid,a in src.items():
 if extra[sid]['original']:assert a['B']['movie_id']==['电影-'+sid],sid
def signature(value):
 return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
def state():
 return q("""select movie_id,name,credit_role,billing_order from movie_credits join people on people.id=person_id order by 1,2,3,4""").fetchall()
plan={}
for k,v in candidates.items():
 if len(set((x[2],x[3]) for x in v))!=len(v) or len({x[1] for x in v if x[1]})>1:continue
 keep=min(v,key=lambda x:(not x[1],x[0]))[0]
 for pid,ext,sid,role,pos in v:
  if pid!=keep:
   assert pid not in plan and sum(row[1]==pid for row in rows)==1
   plan[pid]=[keep,k,ext,sid,role,pos,len(set(x[2] for x in v))]
key=signature([plan,extra])
print('plan',len(candidates),len(plan),key)
stamp=sys.argv[2]
assert stamp.isalnum()
if (out/(stamp+'.json')).exists():raise ValueError('Use fresh audit name')
save(stamp+'-plan.json',plan)
if apply:
 if plan or any(e['original'] and not films[s][2] for s,e in extra.items()):
  assert key=='83ea5694e8e5b4707073881040e26755c34257a0b97fb6d70c4356685d9b6728'
  if target=='new_douban_test':
   assert before==json.loads((out/'trial.json').read_text(encoding='utf8'))['before'] or signature(before)==signature(json.loads((out/'trial.json').read_bytes())['before'])
   assert json.loads((out/'repeat.json').read_bytes())['changes']==0
orig=state()
changes=0
if apply:
 for old,(keep,*_) in plan.items():
  assert q("update movie_credits set person_id=%s where person_id=%s",(keep,old)).rowcount==1
  assert q("delete from people where id=%s and source_person_id is null",(old,)).rowcount==1
  changes+=1
 for sid,e in extra.items():
  if e['original']:
   changes+=q("update movies set original_title=%s where source_id=%s and original_title is null",(e['original'],sid)).rowcount
 assert orig==state()
 assert films.keys()=={x[0] for x in q('select source_id from movies')}
 assert [(k,v[0]) for k,v in sorted(films.items())]==q("select source_id,id from movies order by source_id collate \"C\"").fetchall()
 q("set constraints all immediate")
after=inspect()
for t,v in before['tables'].items():
 if t not in ('movies','people','movie_credits'):assert v==after['tables'][t]
for table,col,ref in q("""select conrelid::regclass::text, a.attname,confrelid::regclass::text from pg_constraint c join pg_attribute a on a.attrelid=c.conrelid and a.attnum=c.conkey[1] where c.contype='f' and c.connamespace='public'::regnamespace""").fetchall():
 assert not q(sql.SQL("select from {} a left join {} b on a.{}=b.id where b.id is null limit 1").format(*map(sql.Identifier,[table,ref,col]))).fetchone()
recs=signals()
save(stamp+'-recs.json',recs)
save(stamp+'-pending.json',{k:v for k,v in names.items() if len({x[0] for x in v})>1})
save(stamp+'.json',dict(before=before,after=after,changes=changes))
if not apply:
 save(stamp+'-names.json',aliases)
 save(stamp+'-extra.json',extra)
def verify():
 from collections import defaultdict
 data=defaultdict(lambda:defaultdict(set))
 for sid,p,n,e,role,pos in rows:data[sid][role].add(p)
 for sid,tag in q("select source_id,tag_id from movies join movie_tags on movie_id=id"):data[sid]['tag'].add(tag)
 stars=dict(q('select source_id,source_score from movies join source_movie_stats on movie_id=id'))
 for sid,actual in recs.items():
  pairs=[]
  for t in films:
   if sid==t:continue
   a,b,c=[len(data[sid][k]&data[t][k]) for k in ('tag','director','actor')]
   val=3*a+5*b+min(4,2*c)
   if val:pairs.append((-val,-stars[t],films[t][0],t,{lab for n,lab in [(a,'同类型'),(b,'同导演'),(c,'共同演员')] if n}))
  assert [(t,reasons) for _,_,_,t,reasons in sorted(pairs)[:6]]==[(t,set(reason.split(' · '))) for t,_,reason in actual]
 print('250 rankings and reasons verified')
if not changes:verify()
db.commit()
print('changes',changes,'aliases',len(aliases),'raw',[(k,sum(bool(v[k]) for v in extra.values())) for k in extra['1292052']])
