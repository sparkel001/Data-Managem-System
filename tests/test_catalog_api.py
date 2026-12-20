"""Read-only integration tests using the existing verified course seed."""
import pytest
from fastapi.testclient import TestClient
from app.main import app
import pg_fixture as pg

pytestmark = pytest.mark.usefixtures("postgres_pair")

client = TestClient(app)


def test_search_and_detail():
    response = client.get("/movies",params={"q":"肖申克"})
    assert response.status_code == 200
    movie = next(r for r in response.json() if r["title"]=="肖申克的救赎")
    response = client.get(f"/movies/{movie['id']}")
    assert response.status_code == 200
    detail = response.json()
    assert detail["source_id"]=="1292052"
    assert any(c["credit_role"]=="director" for c in detail["credits"])
    assert len(detail["tags"]) == len({t["id"] for t in detail["tags"]}) > 0
    assert detail["source_stats"]["vote_count"]>0
    assert "rating_count" in detail["local_stats"]
    tagged = client.get("/movies",params={"q":"肖申克","tag_id":detail["tags"][0]["id"]})
    assert movie in tagged.json()


def test_inputs_and_pagination():
    assert client.get("/movies/-1").status_code==404
    assert client.get("/movies",params={"limit":101}).status_code==422
    assert client.get("/movies",params={"offset":-1}).status_code==422
    first = client.get("/movies",params={"limit":1}).json()
    second = client.get("/movies",params={"limit":1,"offset":1}).json()
    assert first and not ({m["id"] for m in first} & {m["id"] for m in second})
    assert all("%_" in m["title"] for m in client.get("/movies",params={"q":"%_"}).json())


def test_catalog_pages_and_filters():
    first = client.get('/movies?page=1').json()
    assert first['page_size'] == 15
    assert first['pages'] == (first['total']+14)//15
    assert len(first['items']) == min(15, first['total'])
    assert client.get('/movies?page=0').status_code == 422
    assert client.get('/movies?page=1&limit=12').status_code == 422
    assert client.get('/movies?page_size=101').status_code == 422
    tags = client.get('/tags').json()
    assert all(t['movie_count'] >= 0 for t in tags)
    m = first['items'][0]
    ids = [t['id'] for t in tags if t['name'] in m['genres']]
    r = client.get('/movies',params=dict(q=m['title'],tag_id=ids,match='all',page=1)).json()
    assert m in r['items']
    assert len({t['id'] for t in r['items']}) == len(r['items'])
    assert r['total'] == len(client.get('/movies',params=dict(q=m['title'],tag_id=ids,match='all',limit=100)).json())
