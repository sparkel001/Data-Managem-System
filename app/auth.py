import secrets
from . import session_store
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text

from .db import DB, one
from .models import Account, Credentials, Profile, Registration, Token

router = APIRouter(tags=["账号与认证"])
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_hex(32))
TTL = 7200
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def unauthorized():
    return HTTPException(401, "登录信息无效或已过期", headers={"WWW-Authenticate": "Bearer"})


def current(auth: Bearer, db: DB, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    uid = session_store.resolve(db, auth.credentials if auth else "", TTL)
    if uid is None:
        raise unauthorized()
    return uid


Actor = Annotated[int, Depends(current)]


@router.post("/auth/register", status_code=201)
def register(body: Registration, db: DB) -> Account:
    """注册账号，用户名按 PostgreSQL lower 表达式唯一。"""
    return one(
        db,
        """INSERT INTO users(username,nickname,password_hash)
               VALUES (:name,:nick,:digest) RETURNING id,username,nickname,created_at""",
        name=body.username,
        nick=body.nickname,
        digest=hasher.hash(body.password),
    )


@router.post("/auth/login")
def login(body: Credentials, db: DB, response: Response) -> Token:
    """返回两小时有效的 Bearer 令牌。"""
    response.headers["Cache-Control"] = "no-store"
    row = db.execute(
        text("SELECT id,password_hash FROM users WHERE lower(username)=lower(:name)"),
        {"name": body.username},
    ).one_or_none()
    try:
        hasher.verify(row.password_hash if row else dummy_hash, body.password)
    except (VerificationError, InvalidHashError):
        raise unauthorized()
    if not row:
        raise unauthorized()
    token = secrets.token_urlsafe(32)
    session_store.issue(db, token, row, TTL)
    return Token(access_token=token, expires_in=TTL)


@router.post("/auth/logout", status_code=204)
def logout(actor: Actor, auth: Bearer, db: DB):
    """立即撤销当前登录令牌。"""
    session_store.revoke(db, auth.credentials)


@router.get("/me")
def me(actor: Actor, db: DB) -> Account:
    return one(db, "SELECT id,username,nickname,created_at FROM users WHERE id=:id", id=actor)


@router.get("/users/{user_id}")
def public_profile(user_id: int, db: DB) -> Profile:
    return one(db, "SELECT id,nickname,created_at FROM users WHERE id=:id", id=user_id)
