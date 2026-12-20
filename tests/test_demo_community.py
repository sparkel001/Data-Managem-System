"""Exercise the packaged community initializer only in a disposable database."""
from pathlib import Path
import json

import pytest
from scripts import demo_community as demo
from scripts.deploy import DEFAULT, CATALOG, seed_rows, load_catalog, write_movie


def test_demo_target(tmp_path):
    with pytest.raises(ValueError):
        demo.target(tmp_path)
    folder = tmp_path / ".filmnote"
    folder.mkdir()
    for host, name in [("127.0.0.1", "new_douban_test"), ("remote.invalid", "filmnote_final_example")]:
        (folder / "config.json").write_text(json.dumps(dict(
            database=name, role="fn_" + name, host=host, port=5432)), encoding="utf8")
        with pytest.raises(ValueError):
            demo.target(tmp_path)


@pytest.mark.database
@pytest.mark.parametrize("source,count,films", [(DEFAULT, 4, 1), (CATALOG, 24, 229)])
def test_demo_cycle(postgres_pair, source, count, films):
    pg = postgres_pair
    with pg.admin() as conn, conn.transaction(force_rollback=True):
        assert conn.info.dbname == pg.WRITE
        assert not conn.execute("SELECT 1 FROM movies").fetchone()
        with conn.cursor() as cur:
            if source == DEFAULT:
                write_movie(cur, seed_rows(source)[0])
            else:
                load_catalog(cur)
        uid = conn.execute("""INSERT INTO users(username,nickname,password_hash)
              VALUES ('demo_other','ordinary','fixture') RETURNING id""").fetchone()[0]
        before = demo.fingerprint(conn, [])
        first = demo.run(conn, "seed")
        assert first["created"] and first["demo"]["users"] == count
        assert first["demo_rated_movies"] == films
        again = demo.run(conn, "seed")
        assert not again["created"] and again["demo_sha256"] == first["demo_sha256"]
        with conn.transaction(force_rollback=True):
            conn.execute("INSERT INTO follows(follower_id,followee_id) VALUES (%s,%s)", (uid, first["account"]))
            with pytest.raises(ValueError, match="取消清理"):
                demo.run(conn, "clean")
        assert demo.run(conn, "clean")["removed"] == count
        assert demo.fingerprint(conn, []) == before
        assert demo.run(conn, "clean")["removed"] == 0

