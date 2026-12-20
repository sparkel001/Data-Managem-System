"""Enrich the existing candidate list with CC0 Wikidata metadata. Offline import is separate."""
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib import error, parse, request

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / 'data/processed/20261211T093725Z.json'
CACHE = ROOT / 'data/raw/wikidata'
ENDPOINT = 'https://query.wikidata.org/sparql'


def save(path, data):
    staging = path.with_suffix('.tmp')
    staging.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    staging.replace(path)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def run():
    seeds = json.loads(SEEDS.read_text(encoding='utf-8'))
    ids = [r['source_id'] for r in seeds]
    if len(set(ids)) != len(ids) or any(not re.fullmatch(r'[1-9]\d*', i) or
            r['source_url'].rstrip('/') != 'https://movie.douban.com/subject/'+i for r,i in zip(seeds,ids)):
        raise ValueError('duplicate or invalid source identity')
    CACHE.mkdir(parents=True, exist_ok=True)
    status = CACHE / 'status.json'
    if status.exists() and json.loads(status.read_text(encoding='utf-8')).get('restricted'):
        raise SystemExit('Source paused after access restriction; see status.json')
    report = dict(start=datetime.now(timezone.utc).isoformat(), seeds=len(ids), cached=0,
                  fetched=0, matched=[], missing=[], restricted=False, errors=[])
    opener = request.build_opener(NoRedirect)
    for offset in range(0,len(ids),5):
        batch = ids[offset:offset+5]
        values = ' '.join(json.dumps(i) for i in batch)
        query = ('SELECT DISTINCT ?id ?film ?director ?genre WHERE { VALUES ?id { '+values+
                 ' } ?film wdt:P4529 ?id . OPTIONAL { ?film wdt:P57 ?director } '
                 'OPTIONAL { ?film wdt:P136 ?genre } }')
        key = hashlib.sha256(query.encode()).hexdigest()[:20]
        path = CACHE / (key+'.json')
        try:
            if path.exists():
                result = json.loads(path.read_text(encoding='utf-8'))
                report['cached'] += 1
            else:
                if report['fetched']: time.sleep(8)
                url = ENDPOINT+'?'+parse.urlencode({'query':query,'format':'json'})
                req = request.Request(url,headers={'User-Agent':'NewDoubanCourseProject/1.0 (educational film metadata research)',
                                                   'Accept':'application/sparql-results+json'})
                with opener.open(req,timeout=45) as response:
                    if 'json' not in response.headers.get_content_type():
                        report['restricted']=True
                        raise ValueError('unexpected response type; stopped')
                    payload=json.load(response)
                result=dict(query=query,endpoint=ENDPOINT,at=datetime.now(timezone.utc).isoformat(),
                            license='CC0',response=payload)
                report['fetched'] += 1
            rows=result['response']['results']['bindings']
            found={r['id']['value'] for r in rows}
            if not found.issubset(batch): raise ValueError('response contains unrequested IDs')
            if not path.exists(): save(path,result)
            report['matched'].extend(sorted(found))
            report['missing'].extend(sorted(set(batch)-found))
        except (OSError,ValueError,KeyError) as exc:
            report['errors'].append(dict(batch=batch,error=str(exc)))
            if isinstance(exc,error.HTTPError) and (300<=exc.code<400 or exc.code in (401,403,418,429)):
                report['restricted']=True
            break
    save(status,report)
    print(json.dumps(report,ensure_ascii=False))
    return int(bool(report['errors']))


if __name__=='__main__':
    raise SystemExit(run())
