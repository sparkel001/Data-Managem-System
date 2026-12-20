from pathlib import Path
import json, hashlib, platform, random, time, sys
from datetime import datetime, timezone, timedelta
import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.provision_api import admin, REAL, audit, inventory

NAME = "new_douban_benchmark"
HERE = ROOT / "benchmarks"
CFG = json.loads((HERE / "config.json").read_text())
OUT = HERE / "results" / CFG["run"]
SCHEMA = (ROOT / "sql/schema.sql").read_bytes()


def save(name, obj):
    (OUT / name).write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf8"
    )


def read(name):
    return json.loads((OUT / name).read_text(encoding="utf8"))


def digest(obj):
    return hashlib.sha256(json.dumps(obj, default=str, sort_keys=True).encode()).hexdigest()


def now():
    return datetime.now().astimezone().isoformat()


def guard(db):
    oid, name = db.execute(
        "select oid,current_database() from pg_database where datname=current_database()"
    ).fetchone()
    if (
        name != NAME
        or oid != read("identity.json")["oid"]
        or digest(SCHEMA.hex()) != read("identity.json")["schema"]
    ):
        raise RuntimeError("unexpected target or schema")


def connect():
    db = admin(NAME)
    guard(db)
    db.prepare_threshold = None
    db.execute("set application_name='FilmNote-E1-E8'")
    db.execute("set statement_timeout='120s'")
    return db


def validate_config(config):
    if not config["run"].isalnum() or list(config["sizes"]) != ["S", "M", "L"]:
        raise ValueError("Use an alphanumeric run ID and the S/M/L series")
    for m, u, n, r, l, f in config["sizes"].values():
        # Five different credits, 15 sampled followees, and a separate ID range for E8.
        if not (10 <= m <= 1000000 and u >= 18 and r >= 1):
            raise ValueError("Invalid scale for the configured fixture")
        if not (1 <= n <= 1 + (m - 1) * (u - 1) and 0 <= l <= r * (u - 1)):
            raise ValueError("Impossible number of distinct ratings or likes")
        fixed = 17 + u // 2
        if not fixed <= f <= fixed + (u - 3) * (u - 1):
            raise ValueError("Impossible number of directed edges")


def setup():
    validate_config(CFG)
    OUT.mkdir(parents=True, exist_ok=False)
    save("before.json", audit())
    with admin(REAL) as db:
        if db.execute("SELECT current_database()").fetchone()[0] != REAL:
            raise RuntimeError()
        if db.execute("SELECT 1 FROM pg_database WHERE datname=%s", (NAME,)).fetchone():
            raise RuntimeError("database exists")
        save("catalog_before.json", inventory(db))
        db.execute("CREATE DATABASE new_douban_benchmark TEMPLATE template0")
        oid = db.execute("select oid from pg_database where datname=%s", (NAME,)).fetchone()[0]
        save("identity.json", dict(oid=oid, schema=digest(SCHEMA.hex())))
    with connect() as c:
        c.execute(SCHEMA.decode("utf-8"))
        assert digest(inventory(c)) == digest(read("catalog_before.json"))
        settings = c.execute(
            """select name,setting,unit from pg_settings where name in
        ('work_mem','maintenance_work_mem','shared_buffers','effective_cache_size','random_page_cost','seq_page_cost','jit','enable_seqscan','max_parallel_workers_per_gather','track_io_timing','synchronous_commit','autovacuum','default_statistics_target','wal_level','server_encoding','data_directory','gin_pending_list_limit','lc_collate','block_size') order by name"""
        ).fetchall()
        save(
            "environment.json",
            dict(
                time=now(),
                os=platform.platform(),
                python=sys.version,
                psycopg=psycopg.__version__,
                settings=settings,
                postgres=c.execute("select version()").fetchone()[0],
                trgm=c.execute(
                    "select extversion from pg_extension where extname='pg_trgm'"
                ).fetchone()[0],
                config=CFG,
            ),
        )
        print("created and verified", NAME, oid)


def indexes(c):
    return dict(
        c.execute(
            """select indexname,indexdef from pg_indexes i where schemaname='public'
      and not exists(select from pg_constraint where conindid=('public.'||i.indexname)::regclass) order by 1"""
        ).fetchall()
    )


def counts(c):
    return {
        t: c.execute(sql.SQL("select count(*) from {}").format(sql.Identifier(t))).fetchone()[0]
        for t, in c.execute(
            "select tablename from pg_tables where schemaname='public' order by 1"
        ).fetchall()
    }


def generate(c, scale):
    guard(c)
    validate_config(CFG)
    start = time.perf_counter()
    m, u, n, r, l, f = CFG["sizes"][scale]
    rng = random.Random(CFG["seed"])
    ids = lambda x: range(1, x + 1)
    stamp = lambda i: datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=i)
    people = m // 2

    def copy(name, cols, rows):
        with c.cursor().copy(f"COPY {name}({cols}) FROM STDIN") as cp:
            for row in rows:
                cp.write_row(row)

    with c.transaction():
        guard(c)
        tables = counts(c)
        assert len(tables) == 15
        c.execute(
            sql.SQL("TRUNCATE {} RESTART IDENTITY").format(
                sql.SQL(",").join(map(sql.Identifier, tables))
            )
        )
        copy(
            "users",
            "id,username,nickname,password_hash,created_at",
            (
                (i, "synthetic" + str(i), "benchmark" + str(i), "!synthetic", stamp(i))
                for i in ids(u)
            ),
        )
        copy(
            "movies",
            "id,title,release_year,synopsis",
            (
                (
                    i,
                    f"synthetic {'流浪星河' if i%20==0 else '城市'} {i:06d}",
                    rng.randint(1950, 2025),
                    "benchmark " + str(i),
                )
                for i in ids(m)
            ),
        )
        copy("people", "id,name", ((i, "synthetic" + str(i)) for i in ids(people)))
        copy("tags", "id,name", ((i, "benchmark" + str(i)) for i in ids(32)))
        copy(
            "movie_credits",
            "movie_id,person_id,credit_role,billing_order",
            (
                (i, p, "actor" if j else "director", j + 1)
                for i in ids(m)
                for j, p in enumerate(rng.sample(ids(people), 5))
            ),
        )
        copy(
            "movie_tags",
            "movie_id,tag_id",
            (
                (i, t)
                for i in ids(m)
                for t in ([1] if i % 5 else [])
                + ([2] if i % 97 == 0 else [])
                + ([3] if i % 3 == 0 else [])
                + rng.sample(range(4, 33), 2)
            ),
        )

        def pair():
            return (
                1 if rng.random() < 0.04 else rng.randint(3, u),
                1 if rng.random() < 0.07 else rng.randint(3, m),
            )

        pairs = {(2, 2): 0}
        while len(pairs) < n:
            pairs[pair()] = 0
        copy(
            "ratings",
            "user_id,movie_id,stars,created_at,updated_at",
            (
                (a, b, rng.choice([1, 2, 3, 3, 4, 4, 4, 5]), stamp(i), stamp(i))
                for i, (a, b) in enumerate(pairs)
            ),
        )
        copy(
            "user_movie_status",
            "user_id,movie_id,status,updated_at",
            (
                (a, b, rng.choice(["watching", "watched", "want_to_watch"]), stamp(i))
                for i, (a, b) in enumerate(pairs)
                if not i % 2
            ),
        )
        reviews = [(2, 2)] + [pair() for _ in range(r - 1)]
        copy(
            "reviews",
            "id,user_id,movie_id,content,created_at,updated_at",
            (
                (i, a, b, "benchmark review " + str(i), stamp(i), stamp(i))
                for i, (a, b) in enumerate(reviews, 1)
            ),
        )
        likes = {}
        while len(likes) < l:
            x, y = rng.randint(1, r), rng.randint(1, u)
            if reviews[x - 1][0] != y:
                likes[x, y] = 0
        copy(
            "review_likes",
            "review_id,user_id,created_at",
            ((a, b, stamp(i)) for i, (a, b) in enumerate(likes)),
        )
        edges = {}
        for a, k in [(1, 2), (2, 15), (3, u // 2)]:
            for b in rng.sample(range(4, u + 1), k):
                edges[a, b] = 0
        while len(edges) < f:
            a, b = rng.randint(4, u), rng.randint(1, u)
            if a != b:
                edges[a, b] = 0
        copy(
            "follows",
            "follower_id,followee_id,created_at",
            ((a, b, stamp(i)) for i, (a, b) in enumerate(edges)),
        )
        copy(
            "lists",
            "id,user_id,title,created_at",
            ((i, i, "benchmark list " + str(i), stamp(i)) for i in ids(u)),
        )
        copy(
            "list_items",
            "list_id,movie_id,recommendation,added_at",
            (
                (i, b, "synthetic " + str(b), stamp(i))
                for i in ids(u)
                for b in rng.sample(ids(m), 5)
            ),
        )
        for table in ("users", "movies", "people", "reviews", "tags", "lists"):
            c.execute(f"select setval(pg_get_serial_sequence('{table}','id'),max(id)) from {table}")
    elapsed = time.perf_counter() - start
    for t in tables:
        c.execute(sql.SQL("VACUUM ANALYZE {}").format(sql.Identifier(t)))
    rows = counts(c)
    assert [
        rows[x] for x in ["movies", "users", "ratings", "reviews", "review_likes", "follows"]
    ] == [m, u, n, r, l, f]
    checks = {}
    for table, col, parent in c.execute(
        """select conrelid::regclass::text,attname,confrelid::regclass::text from pg_constraint
       join pg_attribute on attrelid=conrelid and attnum=conkey[1] where contype='f' and connamespace='public'::regnamespace"""
    ).fetchall():
        checks[table + "." + col] = c.execute(
            f"select count(*) from {table} a left join {parent} b on a.{col}=b.id where b.id is null"
        ).fetchone()[0]
    checks["self_like"] = c.execute(
        "select count(*) from review_likes l join reviews r on l.review_id=r.id where l.user_id=r.user_id"
    ).fetchone()[0]
    checks["self_follow"] = c.execute(
        "select count(*) from follows where follower_id=followee_id"
    ).fetchone()[0]
    assert len(checks) == 21 and not any(checks.values())
    assert digest(inventory(c)) == digest(read("catalog_before.json"))
    return dict(
        time=now(),
        seconds=elapsed,
        rows=rows,
        seed=CFG["seed"],
        violations=checks,
        bytes=c.execute("select pg_database_size(current_database())").fetchone()[0],
        follow_counts=c.execute(
            "select follower_id,count(*) from follows where follower_id<=3 group by 1 order by 1"
        ).fetchall(),
    )


if __name__ == "__main__":
    setup()
