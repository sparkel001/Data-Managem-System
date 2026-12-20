"""Offline source checks for the course sample."""
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'scripts'))
from manual_validation import validate_batch


def test_course_sample():
    records = json.loads((root/'data/samples/movie.json').read_bytes())
    validate_batch(records)
    assert len(records) == 1
    movie, = records
    assert movie['source_id'] == '1292052'
    assert movie['release_year'] == 1994 and movie['tags'] and movie['synopsis'].strip()
    assert any(p['credit_role'] == 'director' for p in movie['people'])
    assert (movie['source_score'], movie['vote_count']) == ('9.7', 3372489)
    reviews = movie['external_reviews']
    assert {r['source_review_id'] for r in reviews} == {'233959689', '3728484'}
    for r in reviews:
        assert r['author_name'] and r['content'].strip() and r['published_at_raw']
        assert not urlsplit(r['source_url']).query
        assert r['source_url'].endswith('/comment/'+r['source_review_id']+'/')
