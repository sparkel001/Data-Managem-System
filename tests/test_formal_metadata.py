"""Read-only checks for the isolated 250-film metadata fixture."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from app.main import app
import pg_fixture as pg

pytestmark = [pytest.mark.database, pytest.mark.usefixtures("postgres_pair")]
from app import db as database


def test_postgres_metadata():
    with database.engine.connect() as db:
        db.exec_driver_sql("SET TRANSACTION READ ONLY")
        assert db.scalar(text("SELECT current_database()")) == pg.CATALOG
        assert db.execute(text("""
        SELECT (SELECT count(*) FROM enrichment.film),
               (SELECT count(*) FROM enrichment.credit_name),
               (SELECT count(published_raw) FROM external_reviews),
               has_table_privilege('enrichment.film','INSERT,UPDATE,DELETE'),
               has_table_privilege('enrichment.credit_name','INSERT,UPDATE,DELETE')
        """)).one() == (250,380,1250,False,False)
        rows = db.execute(text("""
            SELECT m.id,f.region,f.runtime
            FROM movies m JOIN enrichment.film f ON f.movie_id=m.id
        """)).all()
        reviews = dict(db.execute(text("SELECT id,published_raw FROM external_reviews")).all())
    with TestClient(app) as client:
        seen = set()
        for mid,region,runtime in rows:
            result = client.get(f"/movies/{mid}")
            assert result.status_code == 200
            film = result.json()
            assert film['region'] == region and film['runtime'] == runtime
            assert len(film['external_reviews']) == 5
            for review in film['external_reviews']:
                assert review['published_raw'] == reviews[review['id']]
                seen.add(review['id'])
        assert seen == set(reviews)
        for term, name in [('Tom Hanks','阿甘正传'),('刺激1995','肖申克的救赎')]:
            assert any(m['title'] == name for m in client.get('/movies',params={'q':term}).json())
        assert len(client.get('/openapi.json').json()['paths']) == 31
