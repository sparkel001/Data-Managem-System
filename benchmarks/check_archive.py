import csv,json,statistics,math
from collections import defaultdict
from pathlib import Path
base=Path(__file__).resolve().parent/'results/r1'
def read(name):
    with (base/name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))
raw=read('raw_measurements.csv')
assert len(raw)==3900
groups=defaultdict(list)
hashes=defaultdict(set)
for r in raw:
    k=r['scale'],r['query']
    hashes[k].add(r['result_hash'])
    if int(r['iteration'])>0:
        groups[k+(r['mode'],)].append(float(r['ms']))
assert len(hashes)==75 and all(len(v)==1 for v in hashes.values())
assert len(groups)==150 and all(len(v)==20 for v in groups.values())
for row in read('summary.csv'):
    times=groups.pop((row['scale'],row['query'],row['mode']))
    assert math.isclose(statistics.median(times),float(row['median_ms']),abs_tol=1e-7)
assert not groups
plans=list((base/'execution_plans').rglob('*.json'))
assert len(plans)==300
for p in plans:
    assert 'Plan' in p.read_text(encoding='utf-8-sig')
    json.loads(p.read_text(encoding='utf-8-sig'))
print('PASS: 3900 observations, 3000 timed, 150 medians, 75 equivalent groups, 300 JSON plans')
