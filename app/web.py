"""HTML entry points and read-only presentation data missing from the original API."""
from pathlib import Path
from fastapi import APIRouter, FastAPI, Request, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from .models import PersonalStatistics, SimilarMovie
from .auth import Actor
from .db import DB, one, many

ROOT = Path(__file__).resolve().parents[1]
templates = Jinja2Templates(directory=str(ROOT / "templates"))
router = APIRouter(tags=["页面辅助查询"])


class Counts(BaseModel):
    following: int
    followers: int


@router.get("/users/{user_id}/counts")
def counts(user_id: int, db: DB) -> Counts:
    """公开数字，不返回其他用户的关注名单。"""
    return one(db, """SELECT (SELECT count(*) FROM follows WHERE follower_id=u.id) AS following,
                       (SELECT count(*) FROM follows WHERE followee_id=u.id) AS followers
                       FROM users u WHERE u.id=:id""", id=user_id)


@router.get("/me/liked-reviews")
def liked(actor: Actor, db: DB, movie_id: int = Query(gt=0)) -> list[int]:
    """当前账号在指定电影下已点赞的本站短评。"""
    rows = many(db, """SELECT review_id FROM review_likes l JOIN reviews r ON r.id=l.review_id
                        WHERE l.user_id=:viewer AND r.movie_id=:movie ORDER BY review_id""",
                viewer=actor, movie=movie_id)
    return [row["review_id"] for row in rows]


PAGES = {
    "/": ("home", "发现电影"),
    "/film/{id:int}": ("film", "电影详情"),
    "/charts": ("charts", "排行榜"),
    "/login": ("login", "登录"),
    "/register": ("register", "注册"),
    "/profile": ("profile", "个人中心"),
    "/records": ("records", "观影记录"),
    "/collections": ("collections", "片单"),
    "/collection/{id:int}": ("collection", "片单详情"),
    "/people/{id:int}": ("people", "影友主页"),
    "/activity": ("activity", "动态"),
}


def page(request: Request, db: DB):
    name, title = PAGES[request.scope["route"].path]
    context = {"page": name, "title": title, "item": request.path_params.get("id", "")}
    if name in ("film", "charts"):
        # 只查本站评分的实际归属，不依赖可编辑的短评内容。
        context["demo_ratings"] = one(db, """
            SELECT EXISTS (
                SELECT 1 FROM ratings r JOIN users u ON u.id=r.user_id
                WHERE starts_with(u.username, 'demo_') AND right(u.nickname, 4)='（演示）'
                AND (:all_films OR r.movie_id=:movie)
            ) AS present""", all_films=name == "charts",
            movie=request.path_params.get("id", 0))["present"]
    return templates.TemplateResponse(
        request=request, name="base.html",
        context=context,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                 "Content-Security-Policy": "default-src 'self'; img-src 'self' https://*.doubanio.com; "
                 "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"},
    )


def install(app: FastAPI):
    # Hash allowlist for a loopback-only local library. Never mount the dataset directory.
    @app.get("/local-posters/{sid}.webp", include_in_schema=False)
    def approved_poster(sid: str, request: Request):
        import hashlib, json, re
        from fastapi import HTTPException, Response
        if (not request.client or request.client.host not in {'127.0.0.1', '::1'}
                or request.url.hostname not in {'127.0.0.1','localhost','::1'}
                or request.headers.get('sec-fetch-site') == 'cross-site'):
            raise HTTPException(404, '仅本地访问')
        local = ROOT / 'data/external_datasets/phase9'
        approvals = ROOT / ".filmnote" / "poster-approvals.json"
        if (local/'enable-loopback').is_file():
            approvals = local/'local-posters.json'
        if re.fullmatch(r"[1-9][0-9]{0,18}", sid) and approvals.is_file():
            try:
                expected = json.loads(approvals.read_text(encoding="utf8")).get(sid)
            except (OSError, ValueError, AttributeError):
                raise HTTPException(404, '本地配置不可用')
            if expected and request.query_params.get("size") == "detail":
                folder = ROOT / "data/external_datasets/hd_posters/detail"
                hd = folder / (sid + ".webp")
                try:
                    record = json.loads((folder / "index.json").read_text(encoding="utf8"))[sid]
                    if hd.resolve() == hd and hd.is_file() and not hd.is_symlink():
                        blob = hd.read_bytes()
                        if (blob[8:12] == b"WEBP" and record["base"] == expected
                                and hashlib.sha256(blob).hexdigest() == record["sha256"]):
                            return Response(blob, media_type="image/webp", headers={
                                "Cache-Control": "private, no-store",
                                "Cross-Origin-Resource-Policy": "same-origin",
                                "X-Content-Type-Options": "nosniff"})
                except (OSError, KeyError, ValueError, TypeError):
                    pass  # Missing or invalid detail file: try the verified thumbnail.
            path = ROOT / "data/external_datasets/merged/posters" / (sid + ".webp")
            if expected and path.is_file() and not path.is_symlink() and path.resolve()==path:
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() == expected and data[8:12] == b"WEBP":
                    return Response(data, media_type="image/webp", headers={"Cache-Control": "private, no-store", "Cross-Origin-Resource-Policy":"same-origin", "X-Content-Type-Options":"nosniff"})
        raise HTTPException(404, "海报未启用")

    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    app.include_router(router)
    for path, (name, _) in PAGES.items():
        app.add_api_route(path, page, name=name, response_class=HTMLResponse, include_in_schema=False)

@router.get("/me/statistics")
def statistics(db: DB, actor: Actor) -> PersonalStatistics:
    """当前账号的状态、打分、类型及最后标记月份。"""
    return one(db, """
    WITH st AS (SELECT * FROM user_movie_status WHERE user_id=:uid),
    votes AS (SELECT * FROM ratings WHERE user_id=:uid)
    SELECT count(*) FILTER(WHERE status='watched') AS watched,
           count(*) FILTER(WHERE status='watching') AS watching,
           count(*) FILTER(WHERE status='want_to_watch') AS wanted,
           (SELECT count(*) FROM votes) AS rated,
           (SELECT round(avg(stars),2) FROM votes) AS mean,
           (SELECT count(*) FROM reviews WHERE user_id=:uid) AS reviewed,
           (SELECT count(*) FROM lists WHERE user_id=:uid) AS lists,
           (SELECT json_object_agg(stars,n) FROM
             (SELECT stars,count(*) n FROM votes GROUP BY stars) d) AS stars,
           (SELECT json_agg(g) FROM (SELECT t.name,count(*) n FROM st
             JOIN movie_tags mt USING(movie_id) JOIN tags t ON t.id=mt.tag_id
             WHERE status='watched' GROUP BY t.name ORDER BY n DESC,t.name LIMIT 6) g) AS genres,
           (SELECT json_agg(g) FROM (SELECT to_char(updated_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM') name,
             count(*) n FROM st GROUP BY 1 ORDER BY 1 DESC LIMIT 12) g) AS months,
           (SELECT json_agg(g) FROM (SELECT m.id,m.title,v.stars FROM votes v JOIN movies m ON m.id=v.movie_id
             WHERE v.stars>=4 ORDER BY v.stars DESC,m.title,m.id LIMIT 6) g) AS favorites
    FROM st""", uid=actor)


RELATED = """
WITH signals AS (
 SELECT b.movie_id, 3 points, '同类型' reason FROM movie_tags a JOIN movie_tags b USING(tag_id)
 WHERE a.movie_id=:mid
 UNION ALL
 SELECT b.movie_id,CASE WHEN a.credit_role='director' THEN 5 ELSE 2 END,
 CASE WHEN a.credit_role='director' THEN '同导演' ELSE '共同演员' END
 FROM movie_credits a JOIN movie_credits b USING(person_id,credit_role)
 WHERE a.movie_id=:mid AND a.credit_role IN ('director','actor')
), scores AS (
 SELECT movie_id,sum(points) FILTER(WHERE points<>2) AS main,
 least(count(*) FILTER(WHERE points=2),2)*2 AS cast_points,
 string_agg(DISTINCT reason,' · ' ORDER BY reason) reason
 FROM signals WHERE movie_id<>:mid GROUP BY movie_id
)
SELECT m.id,m.source_id,m.title,m.poster_url,m.release_year,s.source_score,r.reason
FROM scores r JOIN movies m ON m.id=r.movie_id LEFT JOIN source_movie_stats s ON s.movie_id=m.id
ORDER BY coalesce(main,0)+cast_points DESC,s.source_score DESC NULLS LAST,m.id LIMIT 6
"""


@router.get("/movies/{movie_id}/similar")
def similar(movie_id: int, db: DB) -> list[SimilarMovie]:
    """按共享类型和人员编号推荐，演员最多贡献四分。"""
    one(db,"SELECT id FROM movies WHERE id=:mid",mid=movie_id)
    return many(db, RELATED, mid=movie_id)
