"""Acceptance on a disposable deployment only. Requires a fresh installation with no ordinary accounts."""
import json,os,secrets,subprocess,sys,time,socket
from pathlib import Path
import httpx,psycopg
from contextlib import contextmanager
cfg=json.loads(Path('.filmnote/config.json').read_text())
db=cfg['database']
assert db.startswith('filmnote_final_') and cfg['role']=='fn_'+db
count=int(sys.argv[1])
with psycopg.connect(host=cfg['host'],port=cfg['port'],user=cfg['role'],dbname=db,passfile='.filmnote/app.conf') as c:
    c.execute('SET TRANSACTION READ ONLY')
    def scalar(q):return c.execute(q).fetchone()[0]
    assert scalar('select current_database()')==db
    bundled = count==250 and '--archive' not in sys.argv
    assert scalar('select count(*) from users') == (24 if bundled else 0)
    assert not scalar("select count(*) from users where not starts_with(username,'demo_')")
    keys=dict(c.execute("select contype::text,count(*) from pg_constraint where connamespace='public'::regnamespace and conrelid<>0 group by 1").fetchall())
    print('constraints',keys)
    assert keys==dict(p=16,f=20,u=4,c=23)
    sizes=[scalar(q) for q in [
        "select count(*) from pg_tables where schemaname='public'",
        "select count(*) from information_schema.columns where table_schema='public' and table_name in (select tablename from pg_tables where schemaname='public')",
        "select count(*) from pg_indexes where schemaname='public' and indexname not in(select conname from pg_constraint where contype in ('p','u'))",
        "select count(*) from pg_trigger where not tgisinternal and tgrelid in (select oid from pg_class where relnamespace='public'::regnamespace)",
        "select count(*) from pg_views where schemaname='public'"]]
    print('tables columns indexes triggers views',sizes)
    assert sizes==[16,74,17,5,3]
    print('movies unique people credits tags links snapshots external dates',c.execute("""select count(*),count(distinct source_id),(select count(*) from people),(select count(*) from movie_credits),(select count(*) from tags),(select count(*) from movie_tags),(select count(*) from source_movie_stats),(select count(*) from external_reviews),(select count(*) from source_movie_stats where capture_precision='date') from movies""").fetchone())
    assert scalar("select count(*) from movies")==count
    assert scalar('select count(distinct source_id) from movies')==count
    assert not scalar("select count(*) from pg_constraint where contype='f' and not convalidated")
    if bundled:
        assert scalar("""SELECT count(*) FROM (
            SELECT m.id FROM movies m JOIN external_reviews r ON r.movie_id=m.id
            WHERE btrim(r.content)<>'' AND btrim(r.published_raw)<>'' AND btrim(r.author_name)<>''
              AND (r.source_url=concat('https://movie.douban.com/subject/',m.source_id,'/comments/')
                OR (m.source_id='1292052' AND r.source_url=concat('https://movie.douban.com/comment/',r.source_review_id,'/')))
            GROUP BY m.id HAVING count(DISTINCT r.content)=2) covered""")==250
        print("PASS 250 films with two attributed, dated external reviews each")
        assert scalar('select count(*) from movie_tags')==740
        assert scalar('select count(*) from tags')==27
        assert scalar('select count(*) from source_movie_stats')==250
        assert scalar('select count(distinct movie_id) from ratings')==229
@contextmanager
def server():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port=s.getsockname()[1]
    base='http://127.0.0.1:'+str(port)
    with open('local-server.log','a') as log:
        p=subprocess.Popen([sys.executable,'-m','scripts.launch','--port',str(port),'--no-browser'],stdout=log,stderr=log)
        try:
            with httpx.Client(base_url=base,trust_env=False,timeout=12) as client:
                for _ in range(100):
                    try:
                        if client.get('/').status_code==200:break
                    except httpx.ConnectError:pass
                    time.sleep(.15)
                else:raise RuntimeError('startup')
                yield client,base
        finally:
            p.terminate();p.wait(timeout=10)
def api(method,path,expected=200,token=None,**body):
    r=client.request(method,path,headers={'Authorization':'Bearer '+token} if token else {},json=body or None)
    assert r.status_code==expected,(path,r.status_code)
    if expected!=204:return r.json()
pw='A7'+secrets.token_hex(14)
def login(name):
    return api('POST','/auth/login',username=name,password=pw)['access_token']
with server() as (client,base):
    paths=api('GET','/openapi.json')['paths']
    assert len(paths)==31 and sum(len(p) for p in paths.values())==45
    if count in (1,250):
        movie=api("GET","/movies?q=肖申克")[0]
        detail=api("GET","/movies/"+str(movie["id"]))
        assert detail["source_id"]=="1292052" and detail["tags"] and detail["synopsis"].strip()
        assert detail["release_year"]==1994 and any(x["credit_role"]=="director" for x in detail["credits"])
        reviews=detail["external_reviews"]
        assert all(r["content"] and r["author_name"] and r["published_raw"] for r in reviews)
        if len(reviews)==2:
            seed=json.loads(Path("data/samples/movie.json").read_bytes())[0]
            assert detail["source_stats"]["vote_count"]==seed["vote_count"]
            assert float(detail["source_stats"]["source_score"])==float(seed["source_score"])
            assert {(r["source_review_id"],r["content"],r["author_name"],r["published_raw"]) for r in reviews}=={
                 (r["source_review_id"],r["content"],r["author_name"],r["published_at_raw"]) for r in seed["external_reviews"]}
        else:
            assert count==250 and len(reviews)==5
        if bundled:
            assert detail["local_stats"]["rating_count"] and detail["reviews"]
            assert api("GET","/movies/"+str(movie["id"])+"/similar")
        else:
            assert not detail["reviews"] and not detail["local_stats"]["rating_count"]
        print("PASS complete film, credits, tags, score, original reviews and times",len(reviews))
    if count==250:
        with psycopg.connect(host=cfg['host'],port=cfg['port'],user=cfg['role'],dbname=db,passfile='.filmnote/app.conf') as check:
            assert check.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema='enrichment'").fetchone()==(7,)
            assert check.execute("SELECT count(*) FROM pg_constraint WHERE connamespace='enrichment'::regnamespace AND contype='f'").fetchone()==(2,)
            print("PASS 18 tables, 81 columns, 22 foreign keys")
            n=check.execute("select count(*) from external_reviews where movie_id=(select id from movies where source_id='1292052')").fetchone()[0]
            assert n in (2,5)
            assert check.execute("select (select count(*) from people),(select count(*) from movie_credits),(select count(*) from enrichment.credit_name),(select count(*) from enrichment.film where region is not null and runtime is not null),(select count(*) from external_reviews)").fetchone()==(2750,2892,380,250,500 if bundled else n)
            print("PASS archive identities, coverage, sample comments",n)
        if bundled:
            subprocess.run([os.getenv('ND_NODE','node'),'tests/catalog_ready.cjs',base],check=True,timeout=150)
        else:
            Path('data/external_datasets/phase9').mkdir(exist_ok=True)
            subprocess.run([os.getenv('ND_NODE','node'),'tests/phase9_live.cjs',base,str(n)],check=True,timeout=200)
    else:
        subprocess.run([os.getenv('ND_NODE','node'),'-e',"""(async()=>{const b=await require('playwright').chromium.launch({executablePath:process.env.ND_EDGE});try{let p=await b.newPage();await p.goto(process.argv[1]);await p.locator('main[aria-busy=false]').waitFor();const cover=p.locator('.card .cover').first();await cover.waitFor({state:'visible'});await cover.evaluate(async el=>{const bg=getComputedStyle(el).backgroundImage;if(!bg.includes('/static/images/cover.svg')||!el.innerText.includes('肖申克'))throw Error('fallback');const i=new Image();i.src='/static/images/cover.svg';await i.decode()});console.log('PASS Edge fallback')}finally{await b.close()}})()""",base],check=True)
    keyword='肖申克'
    mid=api('GET','/movies?q='+keyword)[0]['id']
    for name in ['checkone','checktwo']:
        u=api('POST','/auth/register',201,username=name,nickname=name,password=pw)
    a,b=login('checkone'),login('checktwo')
    uid=api('GET','/me',200,a)['id']
    path='/movies/'+str(mid)
    api('POST',f'/users/{uid}/follow',201,b)
    api('POST',path+'/rating',201,a,stars=4)
    api('PUT',path+'/status',200,a,status='watched')
    rid=api('POST',path+'/reviews',201,a,content='独立验收用例')['id']
    api('POST',f'/reviews/{rid}/likes',201,b)
    lid=api('POST','/lists',201,a,title='验收片单')['id']
    api('POST',f'/lists/{lid}/items',201,a,movie_id=mid,recommendation='验收')
    assert api('GET','/me/statistics',200,a)['rated']==1
    assert api('GET','/movies?page_size=6&q='+keyword+'&sort=high')['total']>=1
    assert isinstance(api('GET',path+'/similar'),list)
    with psycopg.connect(host=cfg['host'],port=cfg['port'],user=cfg['role'],dbname=db,passfile='.filmnote/app.conf') as authdb:
        assert authdb.execute("SELECT count(*) FROM login_sessions WHERE expires_at-issued_at=7200").fetchone()[0]>=2
        assert authdb.execute("SELECT has_table_privilege('login_sessions','UPDATE')").fetchone()==(False,)
        print("PASS PostgreSQL sessions and role restrictions")
    print('PASS stats, suggestions, sort, recommendations')
    api('POST','/auth/logout',204,a)
    api('GET','/me',401,a)
    print('PASS 45 OpenAPI operations enumerated, search, accounts, rating, status, review, like, list, follow, logout')
with server() as (client,base):
    assert api('GET','/me',200,b)['username']=='checktwo'
    api('GET','/me',401,a)
    api('POST','/auth/logout',204,b)
    api('GET','/me',401,b)
    print('PASS restart preserves valid session, revoked tokens denied')
    a,b=login('checkone'),login('checktwo')
    assert len(api('GET','/me/activity',200,b))==2
    assert api('GET',f'/reviews/{rid}/likes')['like_count']==1
    assert len(api('GET',f'/lists/{lid}')['items'])==1
    records=api('GET','/me/records',200,a)
    assert all(len(records[k])==1 for k in ['statuses','ratings','reviews','lists'])
    print('PASS restart persistence and feed')

# Use the existing two ordinary accounts to check that optional seeding preserves user data.
def community(action):
    result = subprocess.run([sys.executable, "-X", "utf8", "scripts/demo_community.py", action],
                            capture_output=True, encoding="utf8")
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


first = community("seed")
second = community("seed")
assert first["created"] == (not bundled) and not second["created"]
assert first["demo_sha256"] == second["demo_sha256"] == community("verify")["demo_sha256"]
assert first["demo_rated_movies"] == {1:1, 250:229}[count]
assert first["demo"]["users"] == {1:4, 250:24}[count]
print("PASS demo seed, repeat, verify",first["demo"],"rated films",first["demo_rated_movies"])
with server() as (client, base):
    sys.path.insert(0, str(Path.cwd()))
    from scripts.demo_community import PASSWORD
    for token in [a,b]:
        api('GET','/me',200,token)
        api('POST','/auth/logout',204,token)
    subprocess.run([os.getenv("ND_NODE","node"), "tests/roles.cjs"], check=True, timeout=160,
                   input=json.dumps(dict(base=base, password=pw, demoPassword=PASSWORD,
                                         demoId=first["account"], ordinaryId=uid, listId=lid,
                                         reviewId=rid, movieId=mid)), encoding="utf8")
assert community("check-clean")["rollback_preview"] == first["demo"]["users"]
assert community("verify")["demo_sha256"] == first["demo_sha256"]
cleared = community("clean")
assert cleared["removed"] == first["demo"]["users"]
assert cleared["original_sha256"] == first["original_sha256"]
print("PASS demo cleanup rollback and commit, movie and ordinary data unchanged")
