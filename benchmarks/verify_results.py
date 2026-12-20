"""Read-only acceptance checks after E8 and regression. No setup or cleanup from this file."""

from importlib.metadata import version
import argparse
import hashlib
import re
import xml.etree.ElementTree as ET
import csv
from collections import Counter
from generate_data import (
    OUT,
    REAL,
    NAME,
    SCHEMA,
    read,
    save,
    inventory,
    admin,
    audit,
    digest,
    indexes,
    counts,
    connect,
    now,
)
from queries import cases
from app.main import app


def verify_database(recheck=False):
    if not recheck and any((OUT / f).exists() for f in ("after.json", "verification.json")):
        raise RuntimeError("Preserve the existing completed run")
    data = {"verified_at": now(), "schema_sha256": hashlib.sha256(SCHEMA).hexdigest()}
    before = read("before.json")
    after = audit()
    assert before == after and len(after) == 15
    if recheck:
        assert after == read("after.json")
    data["unchanged_tables"] = sorted(after)
    with admin(REAL) as c:
        c.execute("BEGIN READ ONLY")
        assert c.execute("select current_database()").fetchone()[0] == REAL
        post = inventory(c)
        assert digest(post) == digest(read("catalog_before.json"))
        data["catalog_sha256"] = digest(post)
        data["catalog_counts"] = {k: len(v) for k, v in post.items()}
        data["actual_movies"] = c.execute(
            "select id,source_id,title from movies order by id"
        ).fetchall()
        data["other_project_sessions"] = c.execute("""SELECT datname,state,count(*)
          FROM pg_stat_activity WHERE datname IN ('new_douban_test','new_douban_api_test','new_douban_benchmark')
          AND pid<>pg_backend_pid() GROUP BY datname,state""").fetchall()
    with connect() as c:
        c.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        assert indexes(c) == read("definitions.json") and len(indexes(c)) == 15
        assert digest(inventory(c)) == data["catalog_sha256"]
        data["benchmark_indexes_restored"] = sorted(indexes(c))
        data["benchmark_database"] = NAME
        assert counts(c) == read("dataset_manifest.json")["L"]["rows"]
        assert c.execute("select to_regclass('public.bench_copy')").fetchone()[0] is None
        # Reconstruct the statistics via a different grouping and weighted sum of buckets.
        # Keep zero-count positions so a shifted star bucket cannot pass by accident.
        reference = """WITH buckets AS (
          SELECT movie_id,stars,count(*) AS cnt FROM ratings GROUP BY movie_id,stars),
        truth AS (
          SELECT m.id AS movie_id,coalesce(sum(cnt),0) AS n,sum(cnt*stars)/sum(cnt) AS avg,
            ARRAY[coalesce(max(cnt) FILTER (WHERE stars=1),0),
                  coalesce(max(cnt) FILTER (WHERE stars=2),0),
                  coalesce(max(cnt) FILTER (WHERE stars=3),0),
                  coalesce(max(cnt) FILTER (WHERE stars=4),0),
                  coalesce(max(cnt) FILTER (WHERE stars=5),0)] AS observed
          FROM movies m LEFT JOIN buckets b ON m.id=b.movie_id GROUP BY m.id)
        SELECT count(*) FROM v_movie_rating_stats v FULL JOIN truth t USING(movie_id)
        WHERE v.rating_count IS DISTINCT FROM t.n OR v.avg_rating IS DISTINCT FROM t.avg
        OR ARRAY[v.star_1_count,v.star_2_count,v.star_3_count,v.star_4_count,v.star_5_count]
           IS DISTINCT FROM t.observed"""
        data["rating_errors"] = c.execute(reference).fetchone()[0]
        assert data["rating_errors"] == 0
        data["rated_and_unrated"] = c.execute("""select count(*) filter(where rating_count>0),
          count(*) filter(where rating_count=0 and avg_rating is null),sum(rating_count)
          from v_movie_rating_stats""").fetchone()
        assert sum(data["rated_and_unrated"][:2]) == counts(c)["movies"]
        data["activity"] = {}
        for uid in (1, 2, 3):
            # Compare every event against source tables via independent user membership checks.
            q = cases()["E6_feed" + str(uid)]["sql"]
            view = c.execute(q.split(" LIMIT ")[0], (uid,)).fetchall()
            expected = c.execute(
                """WITH following AS (
              SELECT followee_id FROM follows WHERE follower_id=%s)
              SELECT %s AS viewer_id,user_id AS actor_id,movie_id,'rating' AS activity_type,
                     created_at AS activity_at,stars,NULL::bigint AS review_id,NULL::text AS content
              FROM ratings WHERE user_id IN (SELECT followee_id FROM following)
              UNION ALL SELECT %s,user_id,movie_id,'review',created_at,NULL,id,content FROM reviews
              WHERE user_id IN (SELECT followee_id FROM following)
              ORDER BY activity_at DESC,actor_id,movie_id,activity_type,review_id""",
                (uid, uid, uid),
            ).fetchall()
            assert expected == view
            assert view[:40] == sum(
                (c.execute(q, (uid, 20, offset)).fetchall() for offset in (0, 20)), []
            )
            data["activity"][uid] = dict(
                events=Counter(r[3] for r in view),
                ordered_sha256=digest(view),
                source_and_first_two_pages_equal=True,
            )
        # Re-read the fixed queries after the concurrency fixture and write clones are gone.
        with (OUT / "summary.csv").open(encoding="utf-8-sig") as f:
            reference = {
                r["query"]: r["result_hash"] for r in csv.DictReader(f) if r["scale"] == "L"
            }
        assert digest(cases()) == digest(read("cases.json"))
        for key, case in cases().items():
            assert digest(c.execute(case["sql"], case["params"]).fetchall()) == reference[key], key
        data["large_query_hashes_equal"] = len(reference)
    if not recheck:
        save("after.json", after)
    return data


def regression():
    xml = ET.parse(OUT / "regression.xml").find("testsuite")
    text = (OUT / "regression.log").read_text(encoding="utf-8-sig")
    actual = set()
    for verb, url, status in re.findall(r"(GET|POST|DELETE|PATCH|PUT) (/[^\s]+) (2\d\d)", text):
        actual.add(verb + " " + re.sub(r"/\d+(?=/|$)", "/{}", url))
    expected = {
        op.upper() + " " + re.sub(r"{[^}]+}", "{}", url)
        for url, ops in app.openapi()["paths"].items()
        for op in ops
    }
    assert not expected - actual, expected - actual
    assert all(xml.get(k) == "0" for k in ["failures", "errors", "skipped"])
    return dict(
        junit={
            k: xml.get(k) for k in ["tests", "failures", "errors", "skipped", "time", "timestamp"]
        },
        http_get_200=len(re.findall(r"HTTP /\S* 200 ", text)),
        api_operations=sorted(expected),
        missing=sorted(expected - actual),
        js_errors=re.findall("JS errors (\\d+)", text),
        pytest=text.strip().splitlines()[-1],
        versions={p: version(p) for p in ("pytest", "fastapi", "SQLAlchemy", "psycopg", "uvicorn")},
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recheck", action="store_true", help="Verify a saved run without writing files")
    args = parser.parse_args()
    results = regression()
    db = verify_database(args.recheck)
    if args.recheck:
        original = read("verification.json")
        for key in db.keys() - {"verified_at", "other_project_sessions"}:
            assert digest(db[key]) == digest(original["database"][key]), key
        for key in results.keys() - {"versions"}:
            assert results[key] == original["regression"][key], key
        print("Read-only recheck matches saved evidence. No files updated.")
    else:
        save("verification.json", dict(database=db, regression=results))
    print(db)
    print(
        results["junit"],
        len(results["api_operations"]),
        results["http_get_200"],
        results["js_errors"],
    )
