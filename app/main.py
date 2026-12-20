"""New Douban course API. Run one local Uvicorn worker."""

import logging
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError, DataError

from . import auth, catalog, community, interactions, web
from .db import engine
from .models import PASSWORD_RULE

logger = logging.getLogger("uvicorn.error")


def log_failure(request, exc, state=None):
    route = getattr(request.scope.get("route"), "path", "unmatched")
    logger.error("FilmNote route=%s exception=%s sqlstate=%s", route, type(exc).__name__, state)


app = FastAPI(
    title="FilmNote",
    version="1.0",
    description="FilmNote 电影社区。登录后通过 Authorize 填写 Bearer 令牌。电影目录支持 page 和 page_size，兼容 limit 和 offset。",
    responses={
        401: {"description": "未登录或会话失效"},
        403: {"description": "无操作权限"},
        404: {"description": "资源不存在"},
        409: {"description": "重复记录"},
        422: {"description": "参数或业务规则错误"},
    },
)
app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(interactions.router)
app.include_router(community.router)


@app.exception_handler(RequestValidationError)
async def bad_input(request: Request, exc: RequestValidationError):
    if request.url.path == "/auth/register" and any(e["loc"][-1:] == ("password",) for e in exc.errors()):
        return JSONResponse({"detail": PASSWORD_RULE}, status_code=422)
    return JSONResponse({"detail": "请求参数不合法"}, status_code=422)


@app.exception_handler(SQLAlchemyError)
async def sql_error(request: Request, exc: SQLAlchemyError):
    code = getattr(getattr(exc, "orig", None), "sqlstate", None)
    if isinstance(exc, IntegrityError) and code == "23505":
        return JSONResponse({"detail": "记录已存在"}, status_code=409)
    if code == "23503":
        return JSONResponse({"detail": "关联资源不存在"}, status_code=404)
    if code in {"23514", "23502"} or isinstance(exc, DataError):
        return JSONResponse({"detail": "数据不符合业务规则"}, status_code=422)
    log_failure(request, exc, code)
    return JSONResponse({"detail": "数据库操作失败"}, status_code=503)


@app.middleware("http")
async def unexpected(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception as exc:
        log_failure(request, exc)
        return JSONResponse({"detail": "服务器内部错误"}, status_code=500)


web.install(app)
