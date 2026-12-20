"""No historical data or DB required for offline safeguards."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import web
from test_manual_import import fixture

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from import_data import import_batch
from manual_validation import validate_batch
from merge_historical_datasets import synopsis, check_drafts


def draft():
    row=fixture()
    row['historical']=dict(status='hold',snapshot_date='2026-05-14',score=9.1,votes=42)
    row['poster_url']='/local-posters/'+row['source_id']+'.webp'
    for field in ['source_score','captured_at','vote_count']:
        del row[field]
    for person in row['people']:
        person['source_person_id']=None
    row['external_reviews'][0].update(source_review_id=None,author_name='a',published_raw='2001-01-01 10:00:00')
    return row


def test_closed_import():
    row=draft()
    check_drafts([row])
    with pytest.raises(ValueError,match='not approved'):
        import_batch(None,[row])
    with pytest.raises(ValueError,match='person identity'):
        validate_batch([row])


def test_review_key():
    row=draft()
    reviews=row['external_reviews']
    reviews.append(dict(reviews[0],author_name='b'))
    check_drafts([row])
    reviews.append(deepcopy(reviews[0]))
    with pytest.raises(ValueError,match='duplicate external review'):
        check_drafts([row])


def test_snapshot():
    row=draft()
    row['historical']['score']=11
    with pytest.raises(ValueError,match='snapshot'):
        check_drafts([row])


def test_synopsis():
    assert synopsis('段落…','段落结束。')[1]=='B'
    assert 'review:' in synopsis('原文……','')[2]
    assert 'corroborated' in synopsis('原文……','原文……')[2]
    assert synopsis('原文。','另一版本内容较长。')[0]=='原文。'


def test_image_gate(tmp_path,monkeypatch):
    import hashlib,json
    monkeypatch.setattr(web,'ROOT',tmp_path)
    path=tmp_path/'data/external_datasets/merged/posters/123.webp'
    path.parent.mkdir(parents=True)
    # Marker bytes exercise authorization, never presented as an image sample.
    data=b'RIFF0000WEBPtest'
    path.write_bytes(data)
    manifest=tmp_path/'.filmnote/poster-approvals.json'
    manifest.parent.mkdir()
    with TestClient(app,base_url='http://127.0.0.1',client=('127.0.0.1',50000)) as client:
        url='/local-posters/123.webp'
        assert client.get(url).status_code==404
        manifest.write_text(json.dumps({'123':hashlib.sha256(data).hexdigest()}))
        assert client.get(url).content==data
        path.write_bytes(data+b'changed')
        assert client.get(url).status_code==404
