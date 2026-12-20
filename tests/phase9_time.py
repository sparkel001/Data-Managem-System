from pathlib import Path
import psycopg,sys
from psycopg import sql
sys.path.insert(0,'scripts')
from provision_api import inventory
import os, re
target = os.environ["FILMNOTE_CATALOG_DB"]
if not re.fullmatch(r"fn_catalog_[0-9a-f]{16}",target):
 raise ValueError("Invalid disposable database")
with psycopg.connect(host="127.0.0.1",port=os.getenv("PGPORT","5432"),user=os.getenv("PGUSER","postgres"),dbname=target,autocommit=True) as db:
 q=db.execute
 with db.transaction(force_rollback=True):
  q("SET LOCAL search_path=public,pg_temp")
  for precision,at,start,end,year,valid in [
     ('instant','2021-05-02 08:45:46+08',None,None,None,1),
     ('date',None,'2026-05-14',None,None,1),
     ('year',None,None,None,2020,1),
     ('range',None,'2021-03-01','2022-05-01',None,1),
     ('unknown',None,None,None,None,1),
     ('instant',None,None,None,None,0),('date',None,None,None,None,0),('year',None,None,None,0,0),
     ('range',None,'2020-01-01','2019-12-31',None,0),('range',None,'2021-01-01',None,None,0),
     ('wrong',None,None,None,None,0),('unknown',None,'2020-01-01',None,None,0),
     ('date','2025-01-01','2020-01-01',None,None,0)]:
   try:
    with db.transaction():
     assert q("UPDATE source_movie_stats SET capture_precision=%s,captured_at=%s,capture_date=%s,capture_end=%s,capture_year=%s WHERE movie_id=1",(precision,at,start,end,year)).rowcount==1
    assert valid
    print(precision,'OK')
   except psycopg.errors.CheckViolation as e:
    assert not valid and e.diag.constraint_name=='ck_snapshot_precision'
    print(precision,'expected',e.sqlstate)
  print(q("select count(*) from source_movie_stats").fetchone())
 print('rollback verified',q("select capture_precision,captured_at from source_movie_stats where movie_id=1").fetchone())
 print([l[:90] for l in Path('sql/analysis_queries.sql').read_text(encoding='utf8').splitlines() if 'PREPARE' in l])

 q(Path('sql/analysis_queries.sql').read_text(encoding='utf8'))
 assert q("SELECT count(*) FROM pg_prepared_statements WHERE name like 'nd_%'").fetchone()[0]==15
 x=q("execute nd_detail(1)").fetchone()
 mid=q("SELECT min(movie_id) FROM source_movie_stats WHERE capture_precision='date'").fetchone()[0]
 y=q(sql.SQL("execute nd_detail({})").format(sql.Literal(mid))).fetchone()
 assert 'instant' in x and 'date' in y
 print('15 prepared; detail instant and date OK')
 print('catalog', {k:len(v) for k,v in inventory(db).items()})
