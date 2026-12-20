"""Offline only. Read fixed GitHub metadata and a read-only FilmNote inventory."""
from pathlib import Path
import csv,json,hashlib,re,subprocess,os
root=Path(__file__).resolve().parents[1]
base=root/'data/external_datasets'
src=base/'hd_posters/weidafeng'
tree=json.loads((src/'tree.json').read_bytes())
commit='df6aeda213d5919d7742790738ebf07f80b9e71e'
if tree['sha']!=commit:raise ValueError('Check Git version')
objects={i['path']:i for i in tree['tree'] if i['type']=='blob'}
folder='豆瓣电影TOP250/'
name=next(k for k in objects if k.startswith(folder) and k.endswith('.csv'))
def check(path):
    b=(src/path).read_bytes()
    if hashlib.sha1(('blob %d'%len(b)).encode()+bytes([0])+b).hexdigest()!=objects[path]['sha']:
        raise ValueError(path)
check(name)
db={line.split('|')[0]:line.split('|')[1] for line in (src/'db.txt').read_text(encoding='utf-8-sig').splitlines()}
if len(db)!=250:raise ValueError('Require 250 movie IDs')
data=list(csv.reader((src/name).read_text(encoding='gb18030').splitlines(),skipinitialspace=True))[1:]
pairs={}
for title,url,poster in data:
    sid=re.fullmatch(r'https://movie\.douban\.com/subject/([1-9][0-9]*)/',url)[1]
    path=folder+title+'.jpg'
    if sid in pairs or path not in objects or '/' in title or '\\' in title:raise ValueError(title)
    if sid in db and db[sid]!=title and (sid,title,db[sid])!=('3072124','玛丽和马克思','玛丽和麦克斯'):
        raise ValueError('Title mismatch '+sid)
    pairs[sid]=dict(title=title,url=url,source=path,git=objects[path]['sha'],matched=sid in db)
if len(pairs)!=250 or len({p['source'] for p in pairs.values()})!=250:raise ValueError('Incomplete CSV')
(src/'pairs.json').write_text(json.dumps(dict(commit=commit,pairs=pairs,missing={s:t for s,t in db.items() if s not in pairs}),ensure_ascii=False),encoding='utf8')
subprocess.run([os.getenv('ND_NODE','node'),str(root/'scripts/render_posters.cjs')],cwd=root,check=True)
