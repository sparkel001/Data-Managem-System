"""Integration suite. Write tests use only the disposable database."""

from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from threading import Barrier

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app import auth, db
from app.main import app
import pg_fixture as pg

pytestmark = pytest.mark.usefixtures("postgres_pair")


@pytest.fixture(scope="module")
def isolated():
    test_engine = pg.engine(pg.WRITE)
    factory = sessionmaker(test_engine)
    with factory.begin() as session:
        assert session.execute(text("SELECT current_database(),current_user")).one() == (
            pg.WRITE,
            pg.WRITE,
        )

    def separate_transaction():
        with factory.begin() as session:
            yield session

    app.dependency_overrides[db.transaction] = separate_transaction
    try:
        yield factory
    finally:
        app.dependency_overrides.pop(db.transaction)
        test_engine.dispose()


@pytest.fixture
def seed(isolated):
    prefix = "api_fixture_" + token_hex(6)
    with pg.admin() as admin:
        assert admin.execute("SELECT current_database()").fetchone()[0] == pg.WRITE

        def add(q, *args):
            return admin.execute(q + " RETURNING id", args).fetchone()[0]

        with admin.transaction():
            movies = [
                add(
                    "INSERT INTO movies(title,release_year,synopsis) VALUES(%s,2000,'API TEST')",
                    prefix,
                )
                for _ in range(4)
            ]
            person = add("INSERT INTO people(name) VALUES(%s)", prefix)
            tags = [
                add("INSERT INTO tags(name) VALUES(%s)", prefix + suffix) for suffix in ("A", "B")
            ]
            for i, m in enumerate(movies):
                admin.execute("INSERT INTO movie_credits VALUES(%s,%s,'director',1)", (m, person))
                if i < 2:
                    admin.execute("INSERT INTO movie_tags VALUES(%s,%s)", (m, tags[0]))
                if i in (1, 2):
                    admin.execute("INSERT INTO movie_tags VALUES(%s,%s)", (m, tags[1]))
            admin.execute("INSERT INTO source_movie_stats VALUES(%s,8.7,123,now())", (movies[0],))
            admin.execute(
                "INSERT INTO external_reviews(movie_id,content) VALUES(%s,'EXTERNAL TEST')",
                (movies[0],),
            )
        try:
            yield prefix, movies, tags, admin
        finally:
            with admin.transaction():
                admin.execute("DELETE FROM users WHERE starts_with(lower(username),%s)", (prefix,))
                admin.execute("DELETE FROM movies WHERE id=ANY(%s)", (movies,))
                admin.execute("DELETE FROM tags WHERE id=ANY(%s)", (tags,))
                admin.execute("DELETE FROM people WHERE id=%s", (person,))


@pytest.fixture
def api(seed):
    with TestClient(app) as client:

        def send(method, url, expected=200, token=None, **body):
            response = client.request(
                method,
                url,
                headers={"Authorization": "Bearer " + token} if token else {},
                json=body or None,
            )
            assert response.status_code == expected, (
                url,
                response.status_code,
                response.text[:180],
            )
            assert "password_hash" not in response.text and "test-secret7" not in response.text
            return response.json() if response.content else None

        yield send



def account(api, prefix, suffix):
    name = prefix + suffix
    obj = api("POST", "/auth/register", 201, username=name, nickname=suffix, password="test-secret7")
    data = api("POST", "/auth/login", username=name.upper(), password="test-secret7")
    return obj["id"], data["access_token"]


@pytest.fixture
def pair(api, seed):
    return account(api, seed[0], "a"), account(api, seed[0], "b")


def test_auth(api, seed, monkeypatch):
    prefix, _, _, admin = seed
    uid, token = account(api, prefix, "a")
    assert (
        admin.execute("SELECT password_hash FROM users WHERE id=%s", (uid,))
        .fetchone()[0]
        .startswith("$argon2id$")
    )
    api(
        "POST",
        "/auth/register",
        409,
        username=prefix.upper() + "A",
        nickname="b",
        password="test-secret7",
    )
    api("POST", "/auth/register", 422, username="bad name", nickname="x", password="short")
    api("POST", "/auth/login", 401, username=prefix + "a", password="bad-secret")
    assert api("GET", "/me", 200, token)["id"] == uid
    assert set(api("GET", f"/users/{uid}")) == {"id", "nickname", "created_at"}
    api("POST", "/auth/logout", 204, token)
    api("GET", "/me", 401, token)
    monkeypatch.setattr(auth, "TTL", 0)
    expired = api("POST", "/auth/login", username=prefix + "a", password="test-secret7")
    api("GET", "/me", 401, expired["access_token"])


def test_unauthorized_and_spoofing(api, seed):
    prefix, ms, _, _ = seed
    for method, path in [
        ("GET", "/me"),
        ("GET", "/me/activity"),
        ("POST", "/lists"),
        ("POST", f"/movies/{ms[0]}/reviews"),
        ("DELETE", "/reviews/1"),
        ("PUT", f"/movies/{ms[0]}/rating"),
        ("POST", "/users/1/follow"),
    ]:
        api(method, path, 401)
    _, token = account(api, prefix, "a")
    api("POST", f"/movies/{ms[0]}/reviews", 422, token, user_id=99, content="invalid")
    api("GET", "/me", 401, "unknown")


def test_catalog(api, seed):
    prefix, ms, tags, _ = seed
    a, b = tags

    def ids(params):
        return [r["id"] for r in api("GET", f"/movies?q={prefix}&" + params)]

    assert ids("limit=2") + ids("limit=2&offset=2") == ms
    assert ids(f"tag_id={a}&tag_id={b}") == ms[:3]
    assert ids(f"tag_id={a}&tag_id={b}&tag_id={a}&match=all") == [ms[1]]
    assert set(tags) <= {r["id"] for r in api("GET", "/tags")}
    details = [api("GET", f"/movies/{m}") for m in ms]
    assert len({d["credits"][0]["id"] for d in details}) == 1
    assert details[0]["external_reviews"][0]["content"] == "EXTERNAL TEST"
    assert details[0]["reviews"] == [] and details[0]["source_stats"]["vote_count"] == 123
    assert details[0]["local_stats"]["rating_count"] == 0
    api("GET", "/movies?match=wrong", 422)
    api("GET", "/rankings?sort=wrong", 422)


def test_status(api, pair, seed):
    (_, a), (_, b) = pair
    url = f"/movies/{seed[1][0]}/status"
    for status in ("want_to_watch", "watching", "watched"):
        assert api("PUT", url, 200, a, status=status)["status"] == status
        assert api("GET", url, 200, a)["status"] == status
    assert len(api("GET", "/me/records", 200, a)["statuses"]) == 1
    api("GET", url, 404, b)
    api("PUT", url, 422, a, status="unknown")
    api("DELETE", url, 204, a)
    api("DELETE", url, 204, a)
    api("GET", url, 404, a)


def test_ratings(api, pair, seed):
    (_, a), (_, b) = pair
    x, y, z, _ = seed[1]
    url = f"/movies/{x}/rating"

    def stats():
        r = api("GET", f"/movies/{x}/stats")
        return [r["avg_rating"], r["rating_count"]] + [r[f"star_{i}_count"] for i in range(1, 6)]

    empty = [None, 0, 0, 0, 0, 0, 0]
    assert stats() == empty
    for bad in [0, 6, True, "4", 1.5]:
        api("POST", url, 422, a, stars=bad)
    api("POST", url, 201, a, stars=1)
    api("POST", url, 409, a, stars=2)
    api("POST", url, 201, b, stars=5)
    assert stats() == [3, 2, 1, 0, 0, 0, 1]
    api("PUT", url, 200, a, stars=3)
    assert stats() == [4, 2, 0, 0, 1, 0, 1]
    assert api("GET", url, 200, a)["stars"] == 3
    api("PUT", f"/movies/{y}/rating", 200, a, stars=5)
    api("PUT", f"/movies/{z}/rating", 200, b, stars=5)
    for sort, order in [("average", [y, z, x]), ("count", [x, y, z])]:
        assert [r["movie_id"] for r in api("GET", "/rankings?sort=" + sort)] == order
    assert len(api("GET", "/me/records", 200, a)["ratings"]) == 2
    api("DELETE", url, 204, b)
    assert stats() == [3, 1, 0, 0, 1, 0, 0]
    api("DELETE", url, 204, a)
    assert stats() == empty


def test_reviews(api, pair, seed):
    (_, a), (_, b) = pair
    url = f"/movies/{seed[1][0]}/reviews"
    api("POST", url, 422, a, content="  ")
    rid = api("POST", url, 201, a, content="short")["id"]
    base = f"/reviews/{rid}"
    api("PATCH", base, 403, b, content="bad")
    api("DELETE", base, 403, b)
    api("PATCH", base, 200, a, content="edited")
    assert api("GET", url)[0]["content"] == "edited"
    likes = base + "/likes"
    api("POST", likes, 422, a)
    api("POST", likes, 201, b)
    api("POST", likes, 409, b)
    assert api("GET", likes)["like_count"] == 1
    api("DELETE", likes, 204, b)
    api("DELETE", likes, 204, b)
    assert api("GET", likes)["like_count"] == 0
    api("POST", likes, 201, b)
    api("DELETE", base, 204, a)
    api("GET", likes, 404)
    assert (
        seed[3]
        .execute("SELECT count(*) FROM review_likes WHERE review_id=%s", (rid,))
        .fetchone()[0]
        == 0
    )


def test_lists(api, pair, seed):
    (uid, a), (_, b) = pair
    m = seed[1][0]
    lid = api("POST", "/lists", 201, a, title="A")["id"]
    url = f"/lists/{lid}"
    item = url + f"/items/{m}"
    api("PUT", url, 403, b, title="bad")
    api("DELETE", url, 403, b)
    assert api("PUT", url, 200, a, title="B", description="test")["description"] == "test"
    api("POST", url + "/items", 403, b, movie_id=m)
    api("POST", url + "/items", 201, a, movie_id=m)
    api("POST", url + "/items", 409, a, movie_id=m)
    api("PATCH", item, 403, b, recommendation="bad")
    api("DELETE", item, 403, b)
    api("PATCH", item, 200, a, recommendation="ok")
    assert api("GET", url)["items"][0]["recommendation"] == "ok"
    assert api("GET", f"/users/{uid}/lists") == api("GET", "/me/lists", 200, a)
    api("DELETE", item, 204, a)
    assert not api("GET", url)["items"]
    api("POST", url + "/items", 201, a, movie_id=m)
    api("DELETE", url, 204, a)
    api("GET", url, 404)
    assert api("GET", f"/movies/{m}")["id"] == m
    assert (
        seed[3].execute("SELECT count(*) FROM list_items WHERE list_id=%s", (lid,)).fetchone()[0]
        == 0
    )


def test_public_community(api, pair, seed):
    (uid, a), (other, b) = pair
    m, private = seed[1][:2]
    api("PUT", f"/movies/{private}/status", 200, a, status="watching")
    api("POST", f"/movies/{m}/rating", 201, a, stars=4)
    rid = api("POST", f"/movies/{m}/reviews", 201, a, content="public")["id"]
    lid = api("POST", "/lists", 201, a, title="public list")["id"]
    assert api("GET", "/lists")[0]["preview"] is None
    api("POST", f"/lists/{lid}/items", 201, a, movie_id=m)
    entry, = api("GET", f"/lists?movie_id={m}")
    assert set(entry) == {"id", "user_id", "nickname", "item_count", "title", "description", "created_at", "preview"}
    assert (entry["nickname"], entry["item_count"], entry["preview"]["id"]) == ("a", 1, m)
    assert api("GET", f"/lists?movie_id={private}") == []
    assert api("GET", f"/lists/{lid}")["items"][0]["avg_rating"] == 4
    assert set(api("GET", f"/users/{uid}")) == {"id", "nickname", "created_at"}
    url = "/public/activity"
    feed = api("GET", url)
    assert [r["activity_type"] for r in feed] == ["review", "rating"]
    for r in feed:
        assert set(r) == {"actor_id", "nickname", "movie_id", "activity_type", "activity_at",
                          "stars", "review_id", "content"}
        assert (r["actor_id"], r["nickname"], r["movie_id"]) == (uid, "a", m)
    assert api("GET", url + "?kind=rating") == feed[1:]
    assert api("GET", url + "?limit=1&offset=1") == feed[1:]
    assert api("GET", url + f"?user_id={other}") == []
    assert api("GET", url + f"?user_id={uid}&kind=review") == feed[:1]
    api("GET", url + "?kind=status", 422)
    api("GET", "/lists?limit=101", 422)
    api("POST", f"/users/{uid}/follow", 201, b)
    api("POST", f"/reviews/{rid}/likes", 201, b)
    assert api("GET", url, token=b) == feed == api("GET", url + f"?viewer_id={other}")
    assert not api("GET", f"/me/records?user_id={uid}", token=b)["statuses"]
    assert api("GET", f"/me/statistics?user_id={uid}", token=b)["watching"] == 0
    assert api("GET", "/me/statistics", token=a)["watching"] == 1
    api("DELETE", f"/reviews/{rid}", 204, a)
    assert api("GET", url) == feed[1:]


def test_private_routes_require_session(api, seed):
    paths = api("GET", "/openapi.json")["paths"]
    for path, methods in paths.items():
        for method, spec in methods.items():
            private = (path.startswith("/me") or path.endswith(("/status", "/rating"))
                       or (method != "get" and path not in ("/auth/login", "/auth/register")))
            assert bool(spec.get("security")) == private, (method, path)
            if private:
                target = path.format(user_id=1, movie_id=1, list_id=1, review_id=1)
                api(method.upper(), target, 401)
                api(method.upper(), target, 401, "expired")


def test_activity(api, pair, seed):
    (uid, a), (vid, b) = pair
    url = f"/users/{uid}/follow"
    api("POST", url, 422, a)
    api("POST", url, 201, b)
    api("POST", url, 409, b)
    assert api("GET", "/me/followers", 200, a)[0]["id"] == vid
    assert api("GET", "/me/following", 200, b)[0]["id"] == uid
    m, n = seed[1][:2]
    rating = f"/movies/{m}/rating"
    api("POST", rating, 201, a, stars=2)
    rid = api("POST", f"/movies/{m}/reviews", 201, a, content="before")["id"]
    api("POST", f"/movies/{n}/rating", 201, a, stars=3)
    feed = "/me/activity"
    before = api("GET", feed, 200, b)
    assert [r["activity_type"] for r in before] == ["rating", "review", "rating"]
    assert api("GET", feed + "?viewer_id=" + str(vid), 200, a) == []
    api("PUT", rating, 200, a, stars=5)
    api("PATCH", f"/reviews/{rid}", 200, a, content="after")
    after = api("GET", feed, 200, b)
    assert after[1]["content"] == "after" and after[2]["stars"] == 5
    assert [r["activity_at"] for r in before] == [r["activity_at"] for r in after]
    assert api("GET", feed + "?limit=1&offset=1", 200, b) == after[1:2]
    api("DELETE", url, 204, b)
    api("DELETE", url, 204, b)
    assert api("GET", feed, 200, b) == []


def test_database_rollback(api, pair, seed, isolated):
    (uid, a), _ = pair
    movie = seed[1][0]
    api("POST", "/movies/-1/rating", 404, a, stars=3)
    api("POST", "/reviews/-1/likes", 404, a)
    api("POST", "/users/-1/follow", 404, a)
    api("GET", "/lists/-1", 404)
    with pytest.raises(IntegrityError) as error:
        with isolated.begin() as session:
            session.execute(
                text("INSERT INTO lists(user_id,title) VALUES(:u,'rollback')"), {"u": uid}
            )
            session.execute(
                text("INSERT INTO ratings(user_id,movie_id,stars) VALUES(:u,:m,0)"),
                {"u": uid, "m": movie},
            )
    assert error.value.orig.sqlstate == "23514"
    assert api("GET", "/me/lists", 200, a) == []


def test_concurrent(api, pair, seed):
    (uid, a), (_, b) = pair
    m = seed[1][0]
    rid = api("POST", f"/movies/{m}/reviews", 201, a, content="race")["id"]

    def race(method, path, **payload):
        gate = Barrier(2, timeout=10)

        def submit():
            with TestClient(app) as client:
                gate.wait()
                return client.request(
                    method, path, headers={"Authorization": "Bearer " + b}, json=payload or None
                ).status_code

        with ThreadPoolExecutor(2) as pool:
            return sorted(pool.map(lambda _: submit(), range(2)))

    assert race("POST", f"/movies/{m}/rating", stars=4) == [201, 409]
    assert race("PUT", f"/movies/{m}/rating", stars=5) == [200, 200]
    assert race("POST", f"/reviews/{rid}/likes") == [201, 409]
    assert race("POST", f"/users/{uid}/follow") == [201, 409]
    assert api("GET", f"/movies/{m}/stats")["rating_count"] == 1
    assert api("GET", f"/reviews/{rid}/likes")["like_count"] == 1
    assert len(api("GET", "/me/following", 200, b)) == 1


def test_roles_and_public_data(isolated):
    for factory, role in [(db.sessions, pg.CATALOG), (isolated, pg.WRITE)]:
        with factory.begin() as session:
            rights = session.execute(text("""
                SELECT current_user,rolsuper,rolcreatedb,rolcreaterole,
                    has_database_privilege(current_database(),'CREATE'),
                    has_schema_privilege('public','CREATE'),
                    has_table_privilege('movies','DELETE'),
                    has_table_privilege('source_movie_stats','UPDATE'),
                    has_table_privilege('external_reviews','INSERT'),
                    has_table_privilege('users','DELETE'),
                    has_column_privilege('users','username','INSERT'),
                    has_table_privilege('reviews','INSERT'),
                    has_column_privilege('reviews','user_id','UPDATE'),
                    EXISTS(SELECT FROM pg_tables WHERE schemaname='public' AND tableowner=current_user)
                FROM pg_roles WHERE rolname=current_user
            """)).one()
            assert tuple(rights) == (
                role,
                False,
                False,
                False,
                False,
                False,
                False,
                False,
                False,
                False,
                True,
                True,
                False,
                False,
            )


def test_distribution_and_deletion(api, seed):
    prefix, ms, _, _ = seed
    tokens = [account(api, prefix, str(i))[1] for i in range(5)]
    for i, token in enumerate(tokens, 1):
        api("POST", f"/movies/{ms[0]}/rating", 201, token, stars=i)
    s = api("GET", f"/movies/{ms[0]}/stats")
    assert s["rating_count"] == 5 and s["avg_rating"] == 3
    assert [s[f"star_{i}_count"] for i in range(1, 6)] == [1, 1, 1, 1, 1]
    api("DELETE", f"/movies/{ms[0]}/rating", 204, tokens[2])
    assert api("GET", f"/movies/{ms[0]}/stats")["star_3_count"] == 0


def test_spoof_inputs_and_validation(api, seed, pair):
    (uid, a), (vid, b) = pair
    m = seed[1][0]
    api("POST", "/lists", 422, b, title="invalid", user_id=uid)
    api("POST", f"/movies/{m}/rating", 422, b, stars=5, user_id=uid)
    api("POST", f"/movies/{m}/reviews", 422, a, content="x" * 2001)
    api("GET", "/movies?tag_id=0", 422)
    api("GET", "/movies?tag_id=-2", 422)
    api("GET", "/movies?tag_id=abc", 422)
    api("POST", "/auth/register", 422, username=seed[0] + "c", password="short", nickname="c")
    api(
        "POST",
        "/auth/register",
        422,
        username=seed[0] + " bad",
        password="test-secret7",
        nickname="c",
    )
    api("GET", "/users/-1", 404)
    api("POST", "/movies/-1/reviews", 404, a, content="invalid target")
    assert not api("GET", "/me/records", 200, a)["reviews"]

@pytest.mark.parametrize("value,allowed", [
    ("abc12345", True), ("A1234567", True), ("password2024", True),
    ("12345678", False), ("abcdefgh", False), ("abc12", False), ("", False),
    ("a1" + "中"*126, True), ("a1" + "中"*127, False),
])
def test_registration_rule(api, seed, value, allowed):
    from app.models import Registration, PASSWORD_RULE
    from pydantic import ValidationError
    body = dict(username=seed[0]+"rule", nickname="测试账号", password=value)
    if allowed:
        Registration(**body)
        api("POST", "/auth/register", 201, **body)
        assert api("POST", "/auth/login", username=body["username"], password=value)["access_token"]
    else:
        with pytest.raises(ValidationError):
            Registration(**body)
        assert api("POST", "/auth/register", 422, **body) == {"detail": PASSWORD_RULE}


def test_existing_password_login(api, seed):
    name = seed[0]+"legacy"
    seed[3].execute("INSERT INTO users(username,nickname,password_hash) VALUES(%s,%s,%s)",
                    (name,"旧账号",auth.hasher.hash("onlyletters")))
    assert api("POST", "/auth/login", username=name, password="onlyletters")["access_token"]


def test_search_quality_order(api, seed):
    movies, admin = seed[1], seed[3]
    for mid,title in zip(movies, ["银色星河","银色·星河","银色星河续集"]):
        admin.execute("UPDATE movies SET title=%s WHERE id=%s",(title,mid))
    admin.execute("UPDATE movies SET original_title='Silver Galaxy' WHERE id=%s",(movies[0],))
    assert [m["id"] for m in api("GET","/movies?q=银色星河")] == movies[:3]
    for query in ["银色 星河","银色，星河","银色行河","银星河","银色的星河","SILVER-galaxy"]:
        assert movies[0] in [m["id"] for m in api("GET","/movies?q="+query)]


def test_release_queries(api, pair, seed):
    (_,a),(_,b)=pair
    m=seed[1][0]
    api('GET','/me/statistics',401)
    assert api('GET','/me/statistics',token=a)['mean'] is None
    api('PUT',f'/movies/{m}/status',token=a,status='watched')
    api('PUT',f'/movies/{m}/status',token=a,status='watched')
    api('POST',f'/movies/{m}/rating',201,a,stars=5)
    stats=api('GET','/me/statistics',token=a)
    assert stats['watched']==stats['rated']==1 and stats['stars']=={'5':1}
    assert stats['genres'][0]['n']==1 and stats['months'][0]['n']==1
    assert api('GET','/me/statistics',token=b)['rated']==0
    rows=api('GET',f'/movies/{m}/similar')
    assert len(rows)==len(set(x['id'] for x in rows))==3
    assert all(x['id']!=m and '同导演' in x['reason'] for x in rows)
    result=api('GET','/movies?page=1&year_min=2000&score_min=8&sort=votes')
    assert [x['id'] for x in result['items']]==[m]
    api('GET','/movies?year_min=2020&year_max=2000',422)
    api('GET','/movies?sort=invalid',422)
    seed[3].execute('UPDATE people SET name=%s WHERE name=%s',(seed[0]+'person',seed[0]))
    rows=api('GET','/movies?q='+seed[0]+'person')
    assert len(rows)==4

def test_like_unlike_two_sessions(api, seed, pair, isolated):
    (_,a),(uid,b)=pair
    rid=api("POST",f"/movies/{seed[1][0]}/reviews",201,a,content="overlap")["id"]
    gate=Barrier(2,timeout=10)
    def worker(insert):
        with isolated.begin() as session:
            backend=session.scalar(text("select pg_backend_pid()"))
            gate.wait()
            statement=("INSERT INTO review_likes(review_id,user_id) VALUES(:r,:u)" if insert else
                       "DELETE FROM review_likes WHERE review_id=:r AND user_id=:u")
            session.execute(text(statement),dict(r=rid,u=uid))
            return backend
    with ThreadPoolExecutor(2) as pool:
        assert len(set(pool.map(worker,[True,False])))==2
    n=seed[3].execute("select count(*) from review_likes where review_id=%s",(rid,)).fetchone()[0]
    assert n in (0,1)
    assert api('GET',f'/reviews/{rid}/likes')['like_count']==n


def test_statistics_contract(api, pair, seed):
    _, token = pair[0]
    spec = api("GET", "/openapi.json")
    schema = spec["paths"]["/me/statistics"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema == {"$ref": "#/components/schemas/PersonalStatistics"}
    paths = spec["paths"]
    assert len(paths) == 31 and sum(map(len, paths.values())) == 45
    from pathlib import Path
    doc = (Path(__file__).resolve().parents[1] / "docs/api_design.md").read_text(encoding="utf8")
    for path, methods in paths.items():
        for method in methods:
            assert f"{method.upper()} {path}" in doc
    empty = api("GET", "/me/statistics", token=token)
    assert set(empty) == set(spec["components"]["schemas"]["PersonalStatistics"]["required"])
    assert all(empty[key] is None for key in ("mean","stars","months","genres","favorites"))
    mid = seed[1][0]
    api("POST", f"/movies/{mid}/rating", 201, token, stars=4)
    api("PUT", f"/movies/{mid}/status", 200, token, status="watched")
    full = api("GET", "/me/statistics", token=token)
    assert full["mean"] == 4 and full["stars"] == {"4": 1}
    assert full["favorites"] == [{"id": mid, "title": seed[0], "stars": 4}]
    assert full["genres"] == [{"name": seed[0]+"A", "n": 1}]
    assert full["months"][0]["n"] == 1


def test_similar_contract(api, seed):
    spec = api("GET", "/openapi.json")
    schema = spec["paths"]["/movies/{movie_id}/similar"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema["type"] == "array" and schema["items"]["$ref"] == "#/components/schemas/SimilarMovie"
    fields = set(spec["components"]["schemas"]["SimilarMovie"]["required"])
    a,b,c,d = seed[1]
    results = api("GET", f"/movies/{b}/similar")
    assert [r["id"] for r in results] == [a,c,d]
    assert all(set(r) == fields and r["source_id"] is None and r["poster_url"] is None for r in results)
    assert [r["source_score"] for r in results] == [8.7,None,None]
    seed[3].execute("DELETE FROM movie_credits WHERE movie_id=%s", (d,))
    assert api("GET", f"/movies/{d}/similar") == []
    api("GET", "/movies/-1/similar", 404)


def test_session_storage_and_revocation(api, pair, seed):
    uid, first = pair[0]
    second = api("POST", "/auth/login", username=seed[0]+"a", password="test-secret7")["access_token"]
    assert first != second
    raw = seed[3].execute("SELECT digest,binding,expires_at-issued_at FROM login_sessions WHERE user_id=%s", (uid,)).fetchall()
    assert len(raw)==2 and all(len(k)==len(p)==32 and ttl==7200 for k,p,ttl in raw)
    assert all(token.encode() not in k+p for token in (first, second) for k,p,_ in raw)
    with pg.engine(pg.WRITE).connect() as conn:
        assert not conn.scalar(text("SELECT has_table_privilege('login_sessions','UPDATE')"))
    api("POST", "/auth/logout", 204, first)
    api("GET", "/me", 401, first)
    assert api("GET", "/me", token=second)["id"] == uid
    seed[3].execute("UPDATE users SET password_hash=%s WHERE id=%s",(auth.hasher.hash("another-pass7"),uid))
    api("GET", "/me", 401, second)


def test_session_expiry_and_account_binding(api, pair, seed, monkeypatch):
    from app import session_store
    (uid, first), (other, second) = pair
    seed[3].execute("UPDATE login_sessions SET user_id=%s WHERE user_id=%s", (other, uid))
    api("GET", "/me", 401, first)
    assert api("GET", "/me", token=second)["id"] == other
    later = session_store.time.time() + auth.TTL + 1
    with monkeypatch.context() as patch:
        patch.setattr(session_store.time, "time", lambda: later)
        api("GET", "/me", 401, second)
    api("GET", "/me", 401, second)


def test_category_ranking(api, pair, seed):
    a = pair[0][1]
    x, y, z, blank = seed[1]
    first, second = seed[2]
    for movie, stars in [(x, 5), (y, 3), (z, 4)]:
        api("PUT", f"/movies/{movie}/rating", 200, a, stars=stars)
    api("PUT", f"/movies/{y}/rating", 200, pair[1][1], stars=3)
    def ids(query):
        return [r["movie_id"] for r in api("GET", "/rankings?"+query)]
    assert ids(f"tag_id={first}") == [x, y]
    assert ids(f"tag_id={second}&sort=count") == [y,z]
    assert ids(f"tag_id={second}&sort=count&offset=1&limit=1") == [z]
    assert ids("tag_id=999999999") == []
    api("GET", "/rankings?tag_id=0", 422)


def concurrent_posts(token, requests):
    gate = Barrier(len(requests), timeout=10)

    def submit(request):
        path, payload = request
        with TestClient(app) as client:
            gate.wait()
            return client.post(path, headers={"Authorization": "Bearer " + token},
                               json=payload).status_code

    with ThreadPoolExecutor(len(requests)) as pool:
        return sorted(pool.map(submit, requests))


def test_parallel_different_movies(api, pair, seed):
    token = pair[0][1]
    movies = seed[1][:2]
    assert concurrent_posts(token, [(f"/movies/{mid}/rating", {"stars": i})
                                    for i, mid in enumerate(movies, 3)]) == [201, 201]
    for stars, mid in enumerate(movies, 3):
        assert api("GET", f"/movies/{mid}/rating", 200, token)["stars"] == stars
        assert api("GET", f"/movies/{mid}/stats")["rating_count"] == 1


def test_parallel_items(api, pair, seed):
    token = pair[0][1]
    lid = api("POST", "/lists", 201, token, title="parallel")["id"]
    path = f"/lists/{lid}"
    jobs = [(path + "/items", {"movie_id": mid}) for mid in seed[1][:3]]
    assert concurrent_posts(token, jobs[:2]) == [201, 201]
    assert concurrent_posts(token, [jobs[2]] * 2) == [201, 409]
    assert sorted(r["movie_id"] for r in api("GET", path)["items"]) == sorted(seed[1][:3])


def test_multiple_reviews_per_author(api, pair, seed):
    token = pair[0][1]
    path = f"/movies/{seed[1][0]}/reviews"
    ids = [api("POST", path, 201, token, content=c)["id"] for c in ("first", "second")]
    assert len(set(ids)) == 2
    assert {r["id"]: r["content"] for r in api("GET", path)} == dict(zip(ids, ("first","second")))
    api("DELETE", f"/reviews/{ids[0]}", 204, token)
    assert [r["id"] for r in api("GET", path)] == ids[1:]


def test_private_error_log(monkeypatch):
    from app import main
    from sqlalchemy.exc import OperationalError
    messages = []
    monkeypatch.setattr(main.logger, "error", lambda fmt,*args: messages.append(fmt % args))
    secret = token_hex(16)
    for error, status in [(RuntimeError(secret),500),
                          (OperationalError(secret, {}, ValueError(secret)),503)]:
        def fail():
            raise error
        prev = app.dependency_overrides.get(db.transaction)
        app.dependency_overrides[db.transaction] = fail
        try:
            with TestClient(app) as client:
                res = client.get("/me?value="+secret,headers={"Authorization":"Bearer "+secret})
                assert res.status_code == status and secret not in res.text
        finally:
            if prev is None:
                app.dependency_overrides.pop(db.transaction)
            else:
                app.dependency_overrides[db.transaction] = prev
    assert len(messages) == 2
    assert all("route=/me " in line and secret not in line for line in messages)
