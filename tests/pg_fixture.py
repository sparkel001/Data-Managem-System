"""Per-run PostgreSQL targets. No connection to an installed FilmNote database."""
import json
import os
from contextlib import contextmanager, ExitStack
from pathlib import Path
from secrets import token_hex, token_urlsafe

import psycopg
from psycopg import sql
from sqlalchemy import URL, create_engine
from scripts.deploy import GRANTS, write_movie

ROOT = Path(__file__).resolve().parents[1]
ADMIN = dict(host="127.0.0.1", port=int(os.getenv("PGPORT", "5432")),
             user=os.getenv("PGUSER", "postgres"), connect_timeout=5)
RUN = token_hex(8)
CATALOG = "fn_catalog_" + RUN
WRITE = "fn_write_" + RUN
PASSWORDS = {}


def admin():
    if WRITE not in PASSWORDS:
        raise RuntimeError("Use pytest to provision a fresh test database")
    return psycopg.connect(dbname=WRITE, autocommit=True, **ADMIN)


def engine(name):
    return create_engine(URL.create("postgresql+psycopg", username=name,
        password=PASSWORDS[name], host=ADMIN["host"], port=ADMIN["port"], database=name),
        connect_args={"options": "-c search_path=pg_catalog,public -c statement_timeout=15000"})


def populate(c):
    # The copy gets a long layout fixture and three extra comments. Never edit the seed.
    movie, = json.loads((ROOT / "data/samples/movie.json").read_bytes())
    movie["synopsis"] += "用于测试长简介展开和收起。" * 40
    with c.cursor() as cursor:
        write_movie(cursor, movie)
    c.execute((ROOT / "sql/archive_metadata.sql").read_text(encoding="utf8"))
    c.execute("""
        INSERT INTO movies(title, release_year, synopsis)
        SELECT CASE WHEN i=2 THEN '阿甘正传' ELSE '测试电影' || i END, 2001, '测试简介'
        FROM generate_series(2,250) i ORDER BY i;
        UPDATE movies SET source_id=CASE WHEN id=3 THEN '1889243' ELSE (98000000+id)::text END,
            title=CASE WHEN id BETWEEN 6 AND 12 THEN '哈利·波特与测试片' || id
                       WHEN id=3 THEN '星际穿越' WHEN id=4 THEN '霸王别姬' WHEN id=5 THEN '冰雪奇缘' ELSE title END,
            original_title=CASE WHEN id=3 THEN 'Interstellar' WHEN id BETWEEN 6 AND 12 THEN 'Harry Potter ' || id END
            WHERE id>1;
        UPDATE movies SET poster_url='/local-posters/'||source_id||'.webp';
        INSERT INTO source_movie_stats(movie_id,source_score,vote_count,capture_precision,capture_date)
            SELECT id,9.2,1000+id,'date','2026-05-14' FROM movies WHERE id>1;
        INSERT INTO movie_tags SELECT m.id,t.id FROM movies m CROSS JOIN tags t WHERE m.id>1 AND (m.id<=12 OR t.id=1);
        UPDATE movies SET title='测试目录片' || lpad(id::text,3,'0') WHERE id>12;
        INSERT INTO movie_credits SELECT id,1,'director',1 FROM movies WHERE id>1;
        INSERT INTO people(name) SELECT '测试演员' || i FROM generate_series(27,380) i;
        INSERT INTO movie_credits(movie_id,person_id,credit_role,billing_order)
        SELECT 2+(id-27)%249,id,'actor',1 FROM people WHERE id>=27;
        UPDATE people SET name=CASE id WHEN 28 THEN '克里斯托弗·诺兰' WHEN 29 THEN '周星驰'
            WHEN 30 THEN '宫崎骏' WHEN 31 THEN '张艺谋' ELSE name END WHERE id BETWEEN 28 AND 31;
        INSERT INTO enrichment.film
        SELECT id, '测试地区' || id, id || '分钟',
               CASE WHEN id=1 THEN ARRAY['刺激1995'] WHEN id=3 THEN ARRAY['星际效应'] ELSE ARRAY[]::text[] END, '2001'
        FROM movies;
        INSERT INTO enrichment.credit_name
        SELECT id, CASE WHEN id=27 THEN 'Tom Hanks' ELSE 'Test ' || id END FROM people;
        INSERT INTO external_reviews(movie_id,author_name,content,published_raw)
        SELECT id,'测试作者','测试短评' || i,
            to_char(timestamp '2001-01-01' + (id*5+i)*interval '1 second','YYYY-MM-DD HH24:MI:SS')
        FROM movies CROSS JOIN generate_series(1,5) i WHERE id<>1 OR i>2;
    """)


@contextmanager
def databases():
    # Register cleanup only after each CREATE succeeds. Never reuse a database or role.
    with psycopg.connect(dbname="postgres", autocommit=True, **ADMIN) as maintenance, ExitStack() as cleanup:
        for name in (CATALOG, WRITE):
            ident = sql.Identifier(name)
            password = token_urlsafe(32)
            verifier = maintenance.pgconn.encrypt_password(password.encode(), name.encode(), b"scram-sha-256").decode()
            maintenance.execute(sql.SQL("CREATE ROLE {} LOGIN NOINHERIT PASSWORD {}").format(ident, sql.Literal(verifier)))
            cleanup.callback(maintenance.execute, sql.SQL("DROP ROLE {}").format(ident))
            maintenance.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8'").format(ident))
            cleanup.callback(maintenance.execute, sql.SQL("DROP DATABASE {}").format(ident))
            with psycopg.connect(dbname=name, autocommit=True, **ADMIN) as c:
                assert c.execute("SELECT current_database()").fetchone() == (name,)
                c.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
                c.execute((ROOT / "sql/schema.sql").read_text(encoding="utf8"))
                with c.transaction():
                    for grant in GRANTS:
                        c.execute(sql.SQL("GRANT " + grant + " TO {}").format(ident))
                    if name == CATALOG:
                        populate(c)
                        c.execute(sql.SQL("GRANT USAGE ON SCHEMA enrichment TO {}").format(ident))
                        c.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA enrichment TO {}").format(ident))
            PASSWORDS[name] = password
            cleanup.callback(PASSWORDS.pop, name)
        yield
