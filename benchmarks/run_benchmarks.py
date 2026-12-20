import csv
from psycopg import sql
from generate_data import (
    OUT,
    CFG,
    save,
    now,
    digest,
    guard,
    indexes,
    counts,
    connect,
    generate,
    validate_config,
)
from queries import cases
from collections import defaultdict


def csvrow(name, row):
    path = OUT / (name + ".csv")
    new = not path.exists()
    with path.open("a", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def sizes(c, scale):
    for name, table, n in c.execute(
        """select indexname,tablename,pg_relation_size(indexname::regclass) from pg_indexes
        where schemaname='public' order by 1"""
    ).fetchall():
        if name in indexes(c):
            csvrow("index_sizes", dict(scale=scale, index=name, table=table, bytes=n))
    for table in counts(c):
        heap, idx, total = c.execute(
            "select pg_relation_size(%s::regclass),pg_indexes_size(%s::regclass),pg_total_relation_size(%s::regclass)",
            (table,) * 3,
        ).fetchone()
        csvrow("tables", dict(scale=scale, table=table, heap=heap, indexes=idx, total=total))


def nodes(p):
    yield p
    for child in p.get("Plans", []):
        yield from nodes(child)


def measure(c, scale, refs):
    grouped = defaultdict(list)
    for key, case in cases().items():
        grouped[tuple(case["indexes"])].append((key, case))
    for targets, queries in grouped.items():
        print(now(), scale, targets, flush=True)
        for batch, mode in enumerate("ABBA", 1):
            with c.transaction(force_rollback=True):
                guard(c)
                if mode == "B":
                    for target in targets:
                        assert target in refs and "UNIQUE" not in refs[target]
                        c.execute(sql.SQL("DROP INDEX public.{}").format(sql.Identifier(target)))
                for t in sorted(set(refs[x].split(" ON public.")[1].split()[0] for x in targets)):
                    c.execute(sql.SQL("ANALYZE {}").format(sql.Identifier(t)))
                for key, case in queries:
                    q, args = case["sql"], case["params"]
                    result = c.execute(q, args).fetchall()
                    check = digest(result)
                    assert check == seen.setdefault((scale, key), check)
                    total = len(result)
                    if key[:2] in ["E2", "E3", "E6"] or key.startswith("E4_film"):
                        full = c.execute(q.split(" LIMIT ")[0], args[:-2]).fetchall()
                        assert full[:20] == result
                        total = len(full)
                        if key.startswith("E6"):
                            assert full[20:40] == c.execute(q, (*args[:-1], 20)).fetchall()
                            assert all(row[0] == args[0] for row in result)
                        else:
                            assert len(set(x[0] for x in full)) == len(full)
                    explain = "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + q
                    for j in range(13):
                        plan = c.execute(explain, args).fetchone()[0][0]
                        root = plan["Plan"]
                        walk = list(nodes(root))
                        if j == 3:
                            save(f"execution_plans/{scale}_{key}_{batch}.json", plan)
                        csvrow(
                            "raw_measurements",
                            dict(
                                scale=scale,
                                query=key,
                                mode=mode,
                                batch=batch,
                                iteration=j - 2,
                                planning_ms=plan["Planning Time"],
                                ms=plan["Execution Time"],
                                actual=root["Actual Rows"],
                                estimated=root["Plan Rows"],
                                matches=total,
                                hit=root["Shared Hit Blocks"],
                                read=root["Shared Read Blocks"],
                                result_hash=check,
                                nodes=">".join(
                                    p["Node Type"] + ":" + p.get("Relation Name", "") for p in walk
                                ),
                                idx=" ".join(p["Index Name"] for p in walk if "Index Name" in p),
                                sort="|".join(
                                    str(
                                        (
                                            p.get("Sort Method"),
                                            p["Actual Total Time"],
                                            p["Actual Loops"],
                                        )
                                    )
                                    for p in walk
                                    if "Sort" in p["Node Type"]
                                ),
                            ),
                        )
            assert indexes(c) == refs


def view_check(c, scale):
    with c.transaction(force_rollback=True):
        guard(c)
        rows = []
        for statement in [
            "delete from ratings where movie_id=2",
            "insert into ratings(user_id,movie_id,stars) values(2,2,1)",
            "update ratings set stars=5 where movie_id=2",
            "delete from ratings where movie_id=2",
        ]:
            c.execute(statement)
            rows.append(c.execute("select * from v_movie_rating_stats where movie_id=2").fetchone())
        empty = (2, None, 0, 0, 0, 0, 0, 0)
        assert rows == [empty, (2, 1, 1, 1, 0, 0, 0, 0), (2, 5, 1, 0, 0, 0, 0, 1), empty], rows
        save("view_" + scale + ".json", rows)


def run():
    global seen
    validate_config(CFG)
    seen = {}
    if not __debug__:
        raise RuntimeError()
    (OUT / "execution_plans").mkdir()
    save("cases.json", cases())
    manifest = {}
    with connect() as c:
        refs = indexes(c)
        assert len(refs) == 15 and not any(counts(c).values())
        save("definitions.json", refs)
        for scale in CFG["sizes"]:
            print(now(), scale, "loading", flush=True)
            manifest[scale] = generate(c, scale)
            save("dataset_manifest.json", manifest)
            sizes(c, scale)
            measure(c, scale, refs)
            view_check(c, scale)
            assert indexes(c) == refs
        print("E1-E6 complete", now())


if __name__ == "__main__":
    run()
