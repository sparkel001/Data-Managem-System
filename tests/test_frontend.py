"""Run with pytest. Browser mode needs the Node Playwright installation."""
from contextlib import contextmanager
from pathlib import Path
import json
import os
import socket
import subprocess
import threading
import time

import httpx
import pytest
import uvicorn

from app.main import app
import pg_fixture as pg

pytestmark = pytest.mark.usefixtures("postgres_pair")
from app.web import PAGES
from test_backend import api, pair, seed
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker
from app import db  # share the database-checked fixtures


@pytest.fixture
def isolated():
    # Scope the dependency override to each write test, including its cleanup.
    engine = pg.engine(pg.WRITE)
    factory = sessionmaker(engine)
    with factory.begin() as session:
        assert session.execute(text("SELECT current_database(), current_user")).one() == (
            pg.WRITE, pg.WRITE
        )

    def transaction():
        with factory.begin() as session:
            yield session

    app.dependency_overrides[db.transaction] = transaction
    try:
        yield factory
    finally:
        del app.dependency_overrides[db.transaction]
        engine.dispose()


def test_counts_and_likes(api, seed, pair):
    (uid, a), (_, b) = pair
    m, other = seed[1][:2]
    counts = f"/users/{uid}/counts"
    api("GET", "/users/-1/counts", 404)
    assert api("GET", counts) == {"followers": 0, "following": 0}
    api("POST", f"/users/{uid}/follow", 201, b)
    assert api("GET", counts) == {"followers": 1, "following": 0}
    rid = api("POST", f"/movies/{m}/reviews", 201, a, content="web fixture")["id"]
    mine = f"/me/liked-reviews?movie_id={m}"
    api("GET", mine, 401)
    api("POST", f"/reviews/{rid}/likes", 201, b)
    assert api("GET", mine, 200, b) == [rid]
    assert api("GET", mine, 200, a) == []
    assert api("GET", f"/me/liked-reviews?movie_id={other}", 200, b) == []
    api("DELETE", f"/reviews/{rid}/likes", 204, b)
    assert api("GET", mine, 200, b) == []


@contextmanager
def serve():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                                               timeout_keep_alive=1, timeout_graceful_shutdown=5))
        t = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        t.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.1)
            assert server.started
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            t.join(20)
            assert not t.is_alive()


@pytest.mark.parametrize("route", list(PAGES))
def test_page(route):
    from fastapi.testclient import TestClient
    with TestClient(app) as client:
        r = client.get(route.replace("{id:int}", "1"))
        assert r.status_code == 200 and 'text/html' in r.headers["content-type"]
        assert 'data-page="' + PAGES[route][0] + '"' in r.text
        assert 'site.js' in r.text and 'site.css' in r.text


@pytest.mark.browser
def test_http():
    with serve() as origin, httpx.Client(base_url=origin, trust_env=False) as client:
        movie = client.get("/movies?q=肖申克&limit=1").json()[0]
        paths = [k.replace("{id:int}", str(movie["id"])) for k in PAGES]
        paths += ["/static/css/site.css", "/static/images/dusk.svg", "/static/images/mark.svg", "/static/images/cover.svg"]
        paths += ["/static/js/"+f.name for f in Path("static/js").glob("*.js")]
        paths += ["/movies", "/movies/"+str(movie["id"]), "/tags", "/openapi.json"]
        for path in paths:
            r = client.get(path)
            print("HTTP", path, r.status_code, r.headers["content-type"])
            assert r.status_code == 200 and len(r.content) > 0
        assert client.get(paths[-3]).json()["source_id"] == "1292052"
        browser(origin, "read")


def browser(origin, *args):
    run = subprocess.run([os.getenv("ND_NODE","node"), "tests/web_flow.cjs", origin, *args],
                         timeout=175, check=False)
    assert run.returncode == 0


@pytest.mark.browser
def test_browser(seed):
    prefix, movies, tags, admin = seed
    assert admin.execute("SELECT current_database()").fetchone()[0] == pg.WRITE
    with serve() as origin:
        extra = []
        try:
            with admin.transaction():
                for _ in range(12):
                    extra.append(admin.execute(
                        "INSERT INTO movies(title, release_year, synopsis) VALUES (%s,2000,'WEB TEST') RETURNING id",
                        (prefix,)
                    ).fetchone()[0])
            browser(origin, "write", prefix, str(movies[0]), str(tags[0]))
        finally:
            admin.execute("DELETE FROM movies WHERE id=ANY(%s)", (extra,))
