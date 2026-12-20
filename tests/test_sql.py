"""Run original SQL and dual-session probes only in the pytest databases."""
import json
import os
import subprocess
import sys
import pytest

pytestmark = pytest.mark.database


def run(pg, *args):
    env = dict(os.environ, PGCLIENTENCODING="UTF8", FILMNOTE_WRITE_DB=pg.WRITE,
               FILMNOTE_CATALOG_DB=pg.CATALOG)
    completed = subprocess.run(args, env=env, cwd=pg.ROOT, encoding="utf8",
                               stdout=subprocess.PIPE, timeout=90)
    print(completed.stdout)
    completed.check_returncode()
    return completed.stdout.splitlines()


def test_sql_assertions(postgres_pair):
    pg = postgres_pair
    lines = run(pg, "psql", "-X", "-w", "-h", pg.ADMIN["host"], "-p", str(pg.ADMIN["port"]),
                "-U", pg.ADMIN["user"], "-d", pg.WRITE, "-f", "tests/database_validation.sql")
    rows = [json.loads(line) for line in lines if line.startswith("{")]
    probes = [row for row in rows if "pass" in row]
    assert len(probes) == len({row["id"] for row in probes}) == 87
    assert [row for row in probes if row["pass"] is not True] == []
    assert rows[-1] == {"fixture_users": 0, "fixture_movies": 0}


def test_sql_sessions(postgres_pair):
    lines = run(postgres_pair, sys.executable, "tests/scripts/concurrency_validation.py")
    probes = [json.loads(line) for line in lines if line.startswith("{")]
    assert [row["id"] for row in probes if row["passed"]] == ["CC01","CC02","CC03"]
    assert lines[-1] == "cleanup ['0|0|0']"


def test_sql_precision(postgres_pair):
    lines = run(postgres_pair, sys.executable, "tests/phase9_time.py")
    assert sum(line.endswith(" OK") for line in lines[:13]) == 5
    assert sum(line.endswith("expected 23514") for line in lines[:13]) == 8
    assert "15 prepared; detail instant and date OK" in lines
