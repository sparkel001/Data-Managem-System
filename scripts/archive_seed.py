"""Build optional historical rows from verified inputs. No crawling and no comment replication."""
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
import argparse
import hashlib
import json
import re

import psycopg
from psycopg import sql
from merge_historical_datasets import D, OUT, load, check_drafts, key, digest
from import_data import write_movie
from manual_validation import require, validate_batch
from provision_api import inventory

ROOT = Path(__file__).resolve().parents[1]
def seeds(source):
    import merge_historical_datasets as merge
    merge.main(source)
    D=Path(source).resolve()
    # Refuse substitutions since the offline source checks, including altered poster maps.
    audit = load(ROOT/'data/audit/checks.json')
    for filename,h in audit['sha256'].items():
        p = OUT/filename if filename.endswith('.json') else D/'douban/logs'/filename
        require(digest(p.read_bytes())==h, 'recheck changed source '+filename)
    films = load(OUT/'movies.json')
    check_drafts(films)
    first = {x['source_id'] for x in load(OUT/'research.json')}
    src = load(OUT/'provenance.json')
    years = load(OUT/'years.json')
    posters = load(OUT/'posters.json')
    manifest,notes,rows = {},{},[]
    for item in sorted(films,key=lambda x:x['source_id'] not in first):
        sid=item['source_id']
        a,b,c=src[sid]['A'],src[sid]['B'],src[sid]['C']
        h=item['historical']
        require(key(c['detail_url'])==key(a['link'])==str(a['movie_id'])==sid,'source mismatch')
        require(a['title']==item['title'] and c['title'].startswith(a['title']),'title mismatch')
        require((h['score'],h['votes'])==(c['rating'],c['comment_num']),'mixed snapshot')
        require(item['synopsis']==a['summary'].strip(),'unverified synopsis')
        # B stores the detail heading, C the year on the list card, not the first year in the info panel.
        year=int(c['year'])
        require(1888<=year<=2026 and re.search(r'(?<!\d)'+str(year)+r'(?!\d)',c['info'].splitlines()[-1]),'listing year')
        if b:
            require(b['movie_id']==['电影-'+sid] and b['release_date']==[f'({year})'],'heading conflict')
        ref=posters[sid]
        if (D/'douban'/ref['path']).is_file():
            data=(OUT/'posters'/(sid+'.webp')).read_bytes()
            require(ref['local']==sid+'.webp' and ref['sha256']==digest(data) and data[8:12]==b'WEBP','poster mismatch')
            manifest[sid]=ref['sha256']
        notes[sid]=dict(year=year,year_source='B heading + C list' if b else 'C list',
                        observed=years[sid],synopsis=h['synopsis_check'],batch='A164' if sid in first else 'additional',
                        external='C 2026-05-14',action='protect' if sid=='1292052' else 'insert if absent')
        if sid=='1292052':
            continue
        require(all(p['source_person_id'] is None for p in item['people']),'unexpected person identity')
        row=dict(item,release_year=year,source_score=str(h['score']),vote_count=h['votes'],
                 capture_precision='date',capture_date=h['snapshot_date'],external_reviews=[],
                 field_sources=dict(item['field_sources'],source_score=item['source_url'],vote_count=item['source_url']))
        row.pop('historical')
        rows.append(row)
    validate_batch(rows,historical=True)
    require(len(first)==164 and len(rows)==249,'batch mismatch')
    return rows,notes,manifest


