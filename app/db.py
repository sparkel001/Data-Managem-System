import os
import json
from sqlalchemy import URL
from pathlib import Path
from typing import Annotated

from fastapi import Depends, HTTPException, Query
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session


def make_engine(test=False):
    database, role = (
        ("new_douban_api_test", "nd_api_test")
        if test
        else ("new_douban_test", "nd_app")
    )
    home = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData/Local"))
    passfile = home / "NewDoubanP2" / f"{role}.conf"
    host, port = "127.0.0.1", 5432
    config = Path(__file__).resolve().parents[1] / ".filmnote" / "config.json"
    if not test and config.exists():
        cfg = json.loads(config.read_text(encoding="utf8"))
        database, role = cfg["database"], cfg["role"]
        host, port = cfg["host"], cfg["port"]
        if not role.startswith("fn_") or database in {
            "new_douban_api_test",
            "new_douban_benchmark",
        }:
            raise ValueError("Invalid FilmNote application identity")
        passfile = config.with_name("app.conf")
        # Windows libpq may not open a non-ASCII absolute path. Both launchers
        # set the working directory to this project before loading the engine.
        if os.name == "nt" and Path.cwd().resolve() == config.parent.parent:
            passfile = Path(".filmnote") / "app.conf"
    return create_engine(
        URL.create(
            "postgresql+psycopg", username=role, host=host, port=port, database=database
        ),
        connect_args={
            "passfile": str(passfile),
            "connect_timeout": 5,
            "options": "-c search_path=pg_catalog,public -c statement_timeout=15000",
        },
        pool_pre_ping=True,
        hide_parameters=True,
    )


engine = make_engine()
sessions = sessionmaker(engine)


def transaction():
    with sessions.begin() as session:
        yield session


DB = Annotated[Session, Depends(transaction, scope="function")]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=9223372036854775807)]


def one(db, statement, **params):
    row = db.execute(text(statement), params).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "资源不存在")
    return dict(row)


def many(db, statement, **params):
    return [dict(r) for r in db.execute(text(statement), params).mappings()]


def owner(db, sql, resource_id, actor):
    row = one(db, sql, id=resource_id)
    if row["user_id"] != actor:
        raise HTTPException(403, "仅所有者可操作")
