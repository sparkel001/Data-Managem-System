"""Offline parser for Chrome-saved Douban movie detail HTML. Never fetch URLs."""
import argparse
from collections import Counter
from datetime import date, datetime, timezone
import hashlib
from lxml import etree
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urljoin, urlsplit
from lxml import html
from manual_validation import validate_batch

ROOT = Path(__file__).resolve().parents[1]
MOVIE = re.compile(r'https?://movie\.douban\.com/subject/([1-9]\d*)/?(?:[?#].*)?$')
FIELDS = 'source_id title original_title source_url release_date release_year synopsis directors actors tags source_score vote_count poster_url external_reviews'.split()


def clean(value):
    return ' '.join(str(value).split()) if value is not None and str(value).strip() else None


def first(node, path):
    values = node.xpath(path)
    if not values:
        return None
    val = values[0]
    return clean(val.text_content() if hasattr(val, 'text_content') else val)


def objects(value):
    if isinstance(value, list):
        for obj in value:
            yield from objects(obj)
    elif isinstance(value, dict):
        yield value
        yield from objects(value.get('@graph'))


def parse(path):
    raw = path.read_bytes()
    page = html.fromstring(raw, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    ld = {}
    for script in page.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            ld = next((o for o in objects(json.loads(script)) if o.get('@type') == 'Movie'), ld)
        except ValueError:
            continue
    urls = page.xpath('//link[@rel="canonical"]/@href | //meta[@property="og:url"]/@content')
    urls += [ld.get('url') or '']
    saved = re.search(rb'saved from url=\(\d+\)(https?://[^\s<>]+)',raw[:4096])
    if saved:
        urls.append(saved[1].decode('ascii','ignore'))
    ids = {m[1] for u in urls if (m := MOVIE.fullmatch(urljoin('https://movie.douban.com',u)))}
    if len(ids) != 1 or not (ld or page.xpath('//*[@id="info"]')):
        raise ValueError('缺少唯一详情页来源或电影详情结构')
    sid = ids.pop()
    url = f'https://movie.douban.com/subject/{sid}/'
    title = first(page,'//meta[@property="og:title"]/@content') or first(page,'//*[@property="v:itemreviewed"]') or clean(ld.get('name'))
    original = first(page,'//*[@itemprop="alternativeHeadline"]') or clean(ld.get('alternateName'))
    # Douban frequently puts the Chinese title and original title in one heading.
    heading = first(page,'//*[@property="v:itemreviewed"]')
    tab = first(page,'//title') or ''
    local_title = re.sub(r'\s*[（(]豆瓣[）)]$', '', tab).strip()
    if local_title and local_title != tab and heading and (heading == local_title or heading.startswith(local_title+' ')):
        title = local_title
    if heading and title and heading.startswith(title+' '):
        original = original or clean(heading[len(title):])
    summary = first(page,'//*[contains(concat(" ",normalize-space(@class)," ")," all ") and ancestor::*[@id="link-report-intra" or @id="link-report"]]') or first(page,'//*[@property="v:summary"]')
    if not summary and not page.xpath('//*[@property="v:summary"]'):
        summary=clean(ld.get('description'))
    if summary and (summary.endswith(('…','...')) or '展开全部' in summary):
        summary = None
    dates = page.xpath('//*[@property="v:initialReleaseDate"]/@content') or page.xpath('//*[@property="v:initialReleaseDate"]/text()')
    if not dates and ld.get('datePublished'):
        dates = [ld['datePublished']]
    year = first(page,'//*[@class="year"]')
    ym = re.search(r'\b(\d{4})\b',year or '')
    year = int(ym[1]) if ym else None
    day = None
    for value in dates:
        m = re.match(r'(\d{4}-\d{2}-\d{2})',value)
        if m and (year is None or int(m[1][:4])==year):
            day=date.fromisoformat(m[1]).isoformat()
            year=int(day[:4])
            break
    people, reviews, notes = [], [], []
    for role,key in [('director','director'),('actor','actor')]:
        nodes = page.xpath(f'//*[@id="info"]//a[@rel="v:{role=="actor" and "starring" or "directedBy"}"]')
        items = [(clean(a.text_content()),a.get('href','')) for a in nodes]
        if not items:
            items=[(clean(o.get('name')),o.get('url','')) for o in objects(ld.get(key))]
        for i,(name,href) in enumerate(items,1):
            parts=urlsplit(urljoin(url,href))
            m=re.fullmatch(r'/(?:celebrity|personage)/([1-9]\d*)/?',parts.path)
            pid=m[1] if m and parts.hostname in {'movie.douban.com','www.douban.com'} else None
            people.append(dict(name=name,source_person_id=pid,credit_role=role,billing_order=i))
            if not pid: notes.append(f'{role} 人物缺少可核实 ID: {name}')
    for el in page.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," comment-item ")]'):
        rid=el.get('data-cid') or (el.get('id') or '').removeprefix('comment-') or None
        body=first(el,'.//*[contains(concat(" ",normalize-space(@class)," ")," short ")]')
        if not rid and not body and not el.xpath('.//*[contains(@class,"comment-info")]'):
            continue  # Empty comment-list placeholder, not a published review.
        author=first(el,'.//*[contains(@class,"comment-info")]/a[1]')
        stamp=first(el,'.//*[contains(@class,"comment-time")]/@title') or first(el,'.//*[contains(@class,"comment-time")]')
        aware=None
        if stamp:
            try:
                dt=datetime.fromisoformat(stamp)
                if dt.utcoffset() is not None: aware=dt.isoformat()
            except ValueError: pass
        if stamp and not aware: notes.append(f'短评 {rid} 的时间无明确时区或格式不完整，保留原文')
        link=first(el,'.//a[contains(@href,"/comment/")]/@href')
        reviews.append(dict(source_review_id=rid,source_url=urljoin(url,link) if link else None,
                            content=body,author_name=author,published_at=aware,published_at_raw=stamp))
    rating=ld.get('aggregateRating') or {}
    score=first(page,'//*[@property="v:average"]') or clean(rating.get('ratingValue'))
    count=first(page,'//*[@property="v:votes"]') or clean(rating.get('ratingCount'))
    genres=ld.get('genre') or []
    tags=page.xpath('//*[@property="v:genre"]/text()') or (genres if isinstance(genres,list) else [genres])
    poster=first(page,'//meta[@property="og:image"]/@content') or first(page,'//*[@id="mainpic"]//img/@src') or ld.get('image')
    if not isinstance(poster,str) or urlsplit(poster).scheme not in ('https','http'): poster=None
    captured=datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat()
    row=dict(source_id=sid,title=title,original_title=original,source_url=url,release_date=day,
             release_year=year,synopsis=summary,people=people,tags=list(dict.fromkeys(filter(None,map(clean,tags)))),
             source_score=score,vote_count=int(count.replace(',','')) if count and re.fullmatch(r'\d[\d,]*',count) else None,
             captured_at=captured if score or count else None,poster_url=poster,external_reviews=reviews,
             verified_on=date.today().isoformat(),release_labels=dates)
    row['field_sources']={k:url for k,v in row.items() if v is not None and v!=[]}
    return row,notes


def dump(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path,nargs='?',default=ROOT/'data/raw/browser_capture')
    p.add_argument('--output',type=Path,default=ROOT/'data/processed/browser_capture')
    args=p.parse_args()
    paths=([args.input] if args.input.is_file() else sorted(x for x in args.input.iterdir()
           if x.is_file() and x.suffix.lower() in {'.html','.htm'}))
    out=args.output/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out.mkdir(parents=True,exist_ok=False)
    records=[]; reports=[]
    for path in paths:
        report=dict(file=path.name,missing=list(FIELDS),errors=[])
        reports.append(report)
        try:
            report['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
            row,notes=parse(path)
            report.update(source_id=row['source_id'],notes=notes)
            report['missing']=[k for k in FIELDS if not (any(p['credit_role']==('director' if k=='directors' else 'actor') for p in row['people'])
                       if k in ('directors','actors') else row.get(k) not in (None,[],''))]
            records.append((row,report))
            validate_batch([row])
        except (ValueError,TypeError,KeyError,OSError,etree.LxmlError) as exc:
            report['errors'].append(str(exc))
    counts=Counter(r['source_id'] for r,_ in records)
    duplicates={k:n for k,n in counts.items() if n>1}
    eligible=[]
    for row,report in records:
        if row['source_id'] in duplicates: report['errors'].append('重复电影来源 ID')
        if not report['errors']: eligible.append(row)
    batch_errors=[]
    if eligible:
        try: validate_batch(eligible)
        except ValueError as exc:
            batch_errors.append(str(exc)); eligible=[]
    dump(out/'candidates.json',[r for r,_ in records])
    dump(out/'movies.json',eligible)
    check=subprocess.run([sys.executable,'-X','utf8',str(ROOT/'scripts/import_data.py'),str(out/'movies.json'),'--check-only'],
                         capture_output=True,text=True,encoding='utf-8')
    dump(out/'quality.json',dict(files=reports,duplicate_source_ids=duplicates,batch_errors=batch_errors,
         eligible=len(eligible),total=len(paths),field_completeness={k:dict(present=sum(k not in r['missing'] for r in reports),
         total=len(paths),fraction=(sum(k not in r['missing'] for r in reports)/len(paths) if paths else None)) for k in FIELDS},check_only=dict(exit_code=check.returncode,message=(check.stdout or check.stderr).strip())))
    print(out,'files=',len(paths),'eligible=',len(eligible),'check-only=',check.returncode)
    return check.returncode


if __name__=='__main__':
    raise SystemExit(main())
