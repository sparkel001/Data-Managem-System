"""E7 existing-row locking and E8 transactional write trials on logged movie clones."""

import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
from psycopg import sql

from generate_data import OUT, CFG, save, read, guard, connect, now, indexes, counts
from run_benchmarks import csvrow


def concurrency(a):
    events = []

    def event(step, **values):
        events.append(dict(at=now(), step=step, **values))
        save("concurrency.json", events)

    # Only remove this job's own newly inserted movie. A collision aborts before try.
    guard(a)
    with a.transaction():
        a.execute("""INSERT INTO movies(id,title,release_year,synopsis)
                     OVERRIDING SYSTEM VALUE VALUES(-601,'synthetic race',2020,'benchmark')""")
        a.execute("INSERT INTO ratings(user_id,movie_id,stars) VALUES(2,-601,1)")
    try:
        event("initial committed", stars=1)
        with connect() as b, ThreadPoolExecutor(1) as pool:
            guard(b)

            def modify():
                with b.transaction():
                    guard(b)
                    row = b.execute(
                        """UPDATE ratings SET stars=4
                                      WHERE user_id=2 AND movie_id=-601 RETURNING stars"""
                    ).fetchone()
                return row[0]

            with a.transaction():
                a.execute("UPDATE ratings SET stars=3 WHERE user_id=2 AND movie_id=-601")
                event("A updated, uncommitted", pid=a.info.backend_pid, stars=3)
                fut = pool.submit(modify)
                for _ in range(300):
                    blockers = a.execute(
                        "SELECT pg_blocking_pids(%s)", (b.info.backend_pid,)
                    ).fetchone()[0]
                    if a.info.backend_pid in blockers:
                        break
                    time.sleep(0.01)
                else:
                    raise RuntimeError("B did not block")
                event("B blocked by A", pid=b.info.backend_pid, blockers=blockers)
            event("A commit returned")
            event("B commit confirmed", stars=fut.result())
        view = "SELECT * FROM v_movie_rating_stats WHERE movie_id=-601"
        result = a.execute(view).fetchone()
        assert result == (-601, 4, 1, 0, 0, 0, 1, 0)
        event("view after both commits", row=result)
        try:
            with a.transaction():
                a.execute("UPDATE ratings SET stars=2 WHERE movie_id=-601")
                a.execute("INSERT INTO ratings(user_id,movie_id,stars) VALUES(1,-601,0)")
        except psycopg.errors.CheckViolation as e:
            event("second statement failed", state=e.sqlstate, error=e.diag.message_primary)
        else:
            raise AssertionError("zero star not rejected")
        final = a.execute(view).fetchone()
        assert final == result
        event("batch rollback confirmed", row=final)
    finally:
        guard(a)
        a.execute("DELETE FROM movies WHERE id=-601 AND title='synthetic race'")
        assert a.execute(view).fetchone() is None
        event("fixture removed")


def writes(c, movies):
    # Each sample starts from a new logged clone; no earlier dead tuples or stale GIN pending list.
    base = "INSERT INTO bench_copy(id,title,release_year,synopsis) OVERRIDING SYSTEM VALUE "
    insert = base + """SELECT 1000000+i,'synthetic benchmark write '||i,2000+i%20,'synthetic '||i
                        FROM generate_series(1,1000) i ORDER BY i"""

    def sizes():
        return c.execute(
            "SELECT pg_relation_size('bench_copy'),pg_indexes_size('bench_copy')"
        ).fetchone()

    for i, mode in enumerate("ABBA" * 12):
        with c.transaction(force_rollback=True):
            guard(c)
            c.execute("CREATE TABLE public.bench_copy (LIKE public.movies INCLUDING ALL)")
            gin = c.execute("""SELECT indexname FROM pg_indexes WHERE tablename='bench_copy'
                            AND schemaname='public' AND indexdef LIKE '% USING gin %'""").fetchall()
            assert len(gin) == 1
            idx = gin[0][0]
            if mode == "B":
                c.execute(sql.SQL("DROP INDEX public.{}").format(sql.Identifier(idx)))
            c.execute(base + "SELECT id,title,release_year,synopsis FROM public.movies ORDER BY id")
            if mode == "A":
                c.execute("SELECT gin_clean_pending_list(%s::regclass)", (idx,))
            c.execute("ANALYZE bench_copy")
            heap, ix = sizes()
            plan = c.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + insert).fetchone()[0][0]
            if i in [8, 9]:
                save("write_" + mode + ".json", plan)
            after, iy = sizes()
            assert c.execute("SELECT count(*) FROM bench_copy").fetchone()[0] == movies + 1000
            fingerprint = c.execute("""SELECT md5(string_agg(row_to_json(t)::text, '' ORDER BY id))
                                       FROM bench_copy t WHERE id>1000000""").fetchone()[0]
            build = None
            if mode == "B":
                start = time.perf_counter_ns()
                c.execute("CREATE INDEX bench_copy_gin ON bench_copy USING gin(title gin_trgm_ops)")
                build = (time.perf_counter_ns() - start) / 1e6
            csvrow(
                "write",
                dict(
                    time=now(),
                    trial=i,
                    mode=mode,
                    warm=int(i < 8),
                    ms=plan["Execution Time"],
                    planning_ms=plan["Planning Time"],
                    before_heap=heap,
                    after_heap=after,
                    before_indexes=ix,
                    after_indexes=iy,
                    build_client_ms=build,
                    rebuilt_indexes=sizes()[1],
                    insert_hash=fingerprint,
                ),
            )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions must be enabled")
    with connect() as c:
        guard(c)
        manifest = read("dataset_manifest.json")
        baseline = manifest[list(CFG["sizes"])[-1]]["rows"]
        assert counts(c) == baseline and indexes(c) == read("definitions.json")
        if not (OUT / "concurrency.json").exists():
            concurrency(c)
        assert read("concurrency.json")[-2]["step"] == "batch rollback confirmed"
        if (OUT / "write.csv").exists():
            raise RuntimeError("write trials already exist")
        writes(c, baseline["movies"])
        assert counts(c) == baseline and indexes(c) == read("definitions.json")
        assert c.execute("SELECT to_regclass('public.bench_copy')").fetchone()[0] is None
        print(now(), "E7 and E8 complete")
