"""Initialize one explicitly selected local database. Never reset or update a populated database."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from import_data import write_movie
from manual_validation import validate_batch
from provision_api import inventory

LOCAL = ROOT / ".filmnote"
DEFAULT = ROOT / "data/samples/movie.json"
PROTECTED = {
    "postgres",
    "template0",
    "template1",
    "new_douban_test",
    "new_douban_api_test",
    "new_douban_benchmark",
}
GRANTS = [
    "SELECT,INSERT,DELETE ON login_sessions",
    "USAGE ON SCHEMA public",
    "SELECT ON movies,people,movie_credits,tags,movie_tags,source_movie_stats,external_reviews,"
    "users,ratings,reviews,user_movie_status,lists,list_items,review_likes,follows,"
    "v_movie_rating_stats,v_review_like_counts,v_following_activity",
    "INSERT(username,nickname,password_hash) ON users",
    "INSERT,DELETE ON ratings,reviews,user_movie_status,lists,list_items,review_likes,follows",
    "UPDATE(stars) ON ratings",
    "UPDATE(status) ON user_movie_status",
    "UPDATE(content) ON reviews",
    "UPDATE(title,description) ON lists",
    "UPDATE(recommendation) ON list_items",
]


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


CATALOG = ROOT / "data/catalog"
COUNTS = {'movies': 250, 'people': 2750, 'tags': 27, 'movie_tags': 740, 'movie_credits': 2892, 'source_movie_stats': 250, 'external_reviews': 500, 'enrichment.film': 250, 'enrichment.credit_name': 380}
CATALOG_SHA256 = "4a183c40a2deae75dca7ed62291ff63d6c46af3581acfdef3627a8a01b16d6dc"


def load_catalog(cur):
    """Restore only the reviewed catalogue into empty tables inside the setup transaction."""
    files = {table: (CATALOG / (table + ".csv")).read_bytes() for table in COUNTS}
    require(hashlib.sha256(b"".join(files.values())).hexdigest() == CATALOG_SHA256,
            "Catalogue digest mismatch")
    cur.execute((ROOT / "sql/archive_metadata.sql").read_text(encoding="utf8"))
    for table, raw in files.items():
        name = sql.Identifier(*table.split("."))
        with cur.copy(sql.SQL("COPY {} FROM STDIN WITH (FORMAT csv, HEADER, ENCODING 'UTF8')").format(name)) as stream:
            stream.write(raw)
        cur.execute(sql.SQL("SELECT count(*) FROM {}").format(name))
        require(cur.fetchone()[0] == COUNTS[table], "Unexpected count: " + table)
        if table in ("movies", "people", "tags", "external_reviews"):
            cur.execute(sql.SQL("SELECT setval(pg_get_serial_sequence(%s,'id'), max(id)) FROM {}").format(name), (table,))



def seed_rows(path):
    require(
        path.is_file(), "Missing seed. Provide an authorized movies.json with --seed."
    )
    raw = path.read_bytes()
    if path.resolve() == DEFAULT.resolve():
        require(
            hashlib.sha256(raw).hexdigest()
            == "4127e47e62b5c2ffb74a0c4e18f6626c1d24f392e7da1181457abf694ff7cc04",
            "Default seed digest differs.",
        )
    rows = json.loads(raw.decode("utf8"))
    validate_batch(rows)
    require(
        all(x.get("source_score") is not None and x["external_reviews"] for x in rows),
        "Missing source score or sample reviews.",
    )
    print("Seed checked:", len(rows), "SHA256", hashlib.sha256(raw).hexdigest())
    return rows


def secure_folder():
    require(
        not LOCAL.exists(),
        "Local configuration already exists. Inspect it before setup.",
    )
    LOCAL.mkdir(mode=0o700)
    if os.name == "nt":
        tools = Path(os.environ["SystemRoot"]) / "System32"
        user = subprocess.check_output(
            [tools / "whoami.exe", "/user", "/fo", "csv", "/nh"]
        )
        sid = re.search(rb"S-1-[0-9-]+", user)[0].decode("ascii")
        subprocess.run(
            [
                tools / "icacls.exe",
                LOCAL,
                "/inheritance:r",
                "/grant:r",
                f"*{sid}:(OI)(CI)F",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )




def replay_credits(c, names):
    """Only replay the reviewed bilingual groups, independent of generated PKs."""
    from collections import defaultdict
    groups = defaultdict(list)
    for pid, name, ext, sid, role, pos in c.execute("""
            SELECT p.id,p.name,p.source_person_id,m.source_id,c.credit_role,c.billing_order
            FROM public.movie_credits c JOIN public.movies m ON m.id=c.movie_id
            JOIN public.people p ON p.id=c.person_id"""):
        if pid in names:
            groups[name+'|'+names[pid]].append((pid,ext,sid,role,pos))
    actions = []
    evidence = {}
    for label, rows in groups.items():
        if len(rows)<2 or len(set((r[2],r[3]) for r in rows))!=len(rows):
            continue
        if len({r[1] for r in rows if r[1]})>1:
            continue
        evidence[label] = sorted([sid,role,pos] for _,_,sid,role,pos in rows)
        keep = min(rows,key=lambda r:(not r[1],r[0]))[0]
        actions.extend((keep,pid) for pid,*_ in rows if pid!=keep)
    digest = hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest()
    require(digest=="139fd69bbaeec72f963b94f20651d08f8a6ca1fe1b5689c61184ede5d9e224d5" and len(actions)==142,"Unreviewed credits. Verify original snapshot before merging.")
    for keep,old in actions:
        require(c.execute("UPDATE movie_credits SET person_id=%s WHERE person_id=%s",(keep,old)).rowcount==1,"Unexpected credit")
        require(c.execute("DELETE FROM people WHERE id=%s AND source_person_id IS NULL",(old,)).rowcount==1,"Protected person")
        del names[old]
    print("Verified credit groups and redirects",len(evidence),len(actions))

def archive_metadata(c, ident):
    from app.metadata import records
    src = json.loads((ROOT/"data/external_datasets/merged/provenance.json").read_bytes())
    films, names = records(src, c.execute("SELECT source_id,id,title FROM movies").fetchall(),
        c.execute("""SELECT m.source_id,p.id,p.name,c.credit_role FROM movie_credits c
        JOIN movies m ON m.id=c.movie_id JOIN people p ON p.id=c.person_id""").fetchall())
    replay_credits(c,names)
    c.execute((ROOT/"sql/archive_metadata.sql").read_text(encoding="utf8"))
    with c.cursor() as cur:
        cur.executemany("INSERT INTO enrichment.film VALUES(%s,%s,%s,%s,%s)",
                        [(k,*v[:3],v[4]) for k,v in films.items()])
        cur.executemany("UPDATE movies SET original_title=%s WHERE id=%s AND original_title IS NULL",
                        [(v[3],k) for k,v in films.items() if v[3]])
        cur.executemany("INSERT INTO enrichment.credit_name VALUES(%s,%s)", list(names.items()))
    c.execute(sql.SQL("GRANT USAGE ON SCHEMA enrichment TO {}").format(ident))
    c.execute(sql.SQL("GRANT SELECT ON enrichment.film,enrichment.credit_name TO {}").format(ident))
    print("Archive film and person metadata",len(films),len(names))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument(
        "--host", default="127.0.0.1", choices=["127.0.0.1", "localhost"]
    )
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--admin", default="postgres")
    parser.add_argument("--maintenance", default="postgres")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--seed", type=Path)
    a = parser.parse_args()
    if a.seed is None:
        a.seed = DEFAULT if a.archive else CATALOG
    name = a.database
    require(
        re.fullmatch("[a-z][a-z0-9_]{0,48}", name)
        and name not in PROTECTED
        and name != a.maintenance,
        "Choose a new, dedicated lowercase database name. Existing project databases are protected.",
    )
    role = "fn_" + name
    cfg = dict(database=name, role=role, host=a.host, port=a.port)
    config = LOCAL / "config.json"
    if config.is_file():
        require(
            json.loads(config.read_text(encoding="utf8")) == cfg,
            "Configuration already targets a different instance.",
        )
        from scripts.launch import check

        check()
        print("Already configured. Read-only check complete. No schema or seed replay.")
        return
    require(
        not LOCAL.exists(),
        "Incomplete local setup. Inspect .filmnote before proceeding.",
    )
    bundled = a.seed == CATALOG
    rows = [] if bundled else seed_rows(a.seed)
    if a.archive:
        from archive_seed import seeds
        require(len(rows)==1 and rows[0]['source_id']=='1292052','Expected the original film only')
        extra,notes,approved=seeds(a.archive)
        rows[0]['poster_url']='/local-posters/1292052.webp'
        rows.extend(extra)
        require(len({r['source_id'] for r in rows})==250,'Unexpected source IDs')

    ddl = (ROOT / "sql/schema.sql").read_text(encoding="utf8").strip()
    # Put the original DDL, grants and seed in one transaction, stripping only its outer pair.
    head, sep, body = ddl.partition("BEGIN;")
    require(
        sep
        and body.endswith("COMMIT;")
        and all(l.startswith("--") for l in head.strip().splitlines()),
        "Unexpected schema transaction boundary.",
    )
    kw = dict(
        host=a.host, port=a.port, user=a.admin, connect_timeout=5, autocommit=True
    )
    with psycopg.connect(dbname=a.maintenance, **kw) as c:
        require(c.info.server_version >= 140000, "PostgreSQL 14+ required.")
        require(
            c.execute(
                "select 1 from pg_available_extensions where name='pg_trgm'"
            ).fetchone(),
            "Install PostgreSQL pg_trgm first.",
        )
        require(
            not c.execute(
                "select 1 from pg_roles where rolname=%s", (role,)
            ).fetchone(),
            "Role already exists. No changes made.",
        )
        if not c.execute(
            "select 1 from pg_database where datname=%s", (name,)
        ).fetchone():
            c.execute(
                sql.SQL("CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8'").format(
                    sql.Identifier(name)
                )
            )
            print("Created database", name)
        oid = c.execute(
            "select oid from pg_database where datname=%s", (name,)
        ).fetchone()[0]
    with psycopg.connect(dbname=name, **kw) as c, c.transaction():
        require(
            c.execute(
                "select current_database(),oid from pg_database where datname=current_database()"
            ).fetchone()
            == (name, oid),
            "Target mismatch.",
        )
        c.execute("select pg_advisory_xact_lock(731824)")
        require(
            not c.execute(
                """select 1 from pg_namespace where nspname not in ('public','information_schema') and nspname !~ '^pg_'
            union all select 1 from pg_class where relnamespace='public'::regnamespace
            union all select 1 from pg_proc where pronamespace='public'::regnamespace
            union all select 1 from pg_type where typnamespace='public'::regnamespace
            union all select 1 from pg_extension where extname <> 'plpgsql'
            union all select 1 from pg_largeobject_metadata limit 1"""
            ).fetchone(),
            "Nonempty database. No changes made.",
        )
        c.execute("SET LOCAL search_path=public,pg_temp")
        c.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        c.execute(body[: -len("COMMIT;")])
        objects = {k: len(v) for k, v in inventory(c).items()}
        require(
            objects == dict(columns=74, keys=63, indexes=17, triggers=5, views=3),
            "Unexpected catalog.",
        )
        require(
            c.execute(
                "select count(*) from pg_tables where schemaname='public'"
            ).fetchone()
            == (16,),
            "Missing tables.",
        )
        with c.cursor() as cur:
            if bundled:
                load_catalog(cur)
                # New, empty database only. Roll back films and community together.
                from scripts.demo_community import run
                result = run(c, "seed")
                require(result["created"] and result["demo"]["users"] == 24, "Incomplete demo")
                print("Demo community", result["demo"], "rated films", result["demo_rated_movies"])
                c.execute("SET LOCAL search_path=public,pg_temp")
            else:
                for row in rows:
                    write_movie(cur, row)
        password = secrets.token_urlsafe(36)
        verifier = c.pgconn.encrypt_password(
            password.encode(), role.encode(), b"scram-sha-256"
        ).decode()
        ident = sql.Identifier(role)
        c.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD {}"
            ).format(ident, sql.Literal(verifier))
        )
        c.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(name), ident
            )
        )
        for grant in GRANTS:
            c.execute(sql.SQL("GRANT " + grant + " TO {}").format(ident))
        if a.archive:
            archive_metadata(c,ident)
        elif bundled:
            c.execute(sql.SQL("GRANT USAGE ON SCHEMA enrichment TO {}").format(ident))
            c.execute(sql.SQL("GRANT SELECT ON enrichment.film,enrichment.credit_name TO {}").format(ident))
        secure_folder()
        if a.archive:
            (LOCAL/'poster-approvals.json').write_text(json.dumps(approved),encoding='utf8')
        with (LOCAL / "app.conf").open("x", encoding="utf8") as f:
            f.write(f"{a.host}:{a.port}:{name}:{role}:{password}\n")
        with config.open("x", encoding="utf8") as f:
            json.dump(cfg, f, indent=2)
    print("Initialized", 18 if a.archive or bundled else 16, "tables, public schema:", objects, "role", role, "movies", 250 if bundled else len(rows))
    from scripts.launch import check

    check()


if __name__ == "__main__":
    try:
        main()
    except psycopg.Error as exc:
        state = exc.sqlstate
        reason = str(exc).lower()
        if state in ("28P01","28000") or "password" in reason or "authentication" in reason:
            sys.exit("Authentication failed. Check -Admin and pgpass.conf entries for maintenance and target databases.")
        if state == "42501":
            sys.exit("Insufficient privileges. The installer needs CREATEDB, CREATEROLE and permission to install pg_trgm.")
        if state == "3D000":
            sys.exit("Database not found. Verify -Maintenance and -Database.")
        if not state:
            sys.exit("Connection failed. Check PostgreSQL service, -DbHost, -DbPort and pgpass.conf.")
        sys.exit(f"PostgreSQL {state}. Verify schema, input files and admin privileges. Existing databases are not reset.")
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(
            f"{type(exc).__name__}: check catalogue files and local file permissions."
        )
