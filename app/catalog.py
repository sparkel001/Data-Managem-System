from sqlalchemy import text
from .models import CatalogPage, CatalogTag
from fastapi import HTTPException
from typing import Annotated, Literal
from fastapi import APIRouter, Query
from pydantic import Field
from .db import DB, Limit, Offset, many, one
from .models import Detail, Movie, Ranked, Stats

router = APIRouter(tags=["电影与榜单"])
REVIEW_SQL = """SELECT r.*,l.like_count FROM reviews r
                JOIN v_review_like_counts l ON l.review_id=r.id """


# SQL fragments contain no user values. Keep punctuation-only queries literal.
def normalized(expression: str) -> str:
    return f"regexp_replace(lower(normalize({expression}, NFKC)), '[[:space:][:punct:]·•—…。，、！？《》「」“”‘’【】]+', '', 'g')"


def has_metadata(db):
    return db.scalar(text("SELECT to_regnamespace('enrichment') IS NOT NULL"))


def alias_matches(db, term):
    if has_metadata(db):
        movies = [x["movie_id"] for x in many(db,f"""
            SELECT DISTINCT movie_id FROM enrichment.film, unnest(aliases) AS a(label)
            WHERE {normalized('CAST(:term AS text)')} <> '' AND
            strpos({normalized('a.label')},{normalized('CAST(:term AS text)')})>0""",term=term)]
        people = [x["person_id"] for x in many(db,f"""
            SELECT person_id FROM enrichment.credit_name
            WHERE {normalized('CAST(:term AS text)')} <> '' AND
            strpos({normalized('original_name')},{normalized('CAST(:term AS text)')})>0""",term=term)]
        return {"alias_people":people,"alias_movies":movies}
    return {"alias_people": [], "alias_movies": []}


SEARCH_JOIN = f"""
CROSS JOIN (SELECT {normalized('CAST(:term AS text)')} AS needle) q
LEFT JOIN LATERAL (
  SELECT quality, sim FROM (
    SELECT CASE
      WHEN raw_title = :term THEN 0
      WHEN needle = '' THEN CASE WHEN strpos(raw_title, :term)>0 THEN 3 END
      WHEN folded = needle THEN 1
      WHEN starts_with(folded, needle) THEN 2
      WHEN strpos(folded, needle)>0 THEN 3
      WHEN length(needle) BETWEEN 5 AND length(folded)+1 AND sim >= 0.62 THEN 4
      WHEN length(needle) BETWEEN 3 AND 12 AND needle ~ '[一-龥]'
       AND (length(needle)>3 OR length(folded) IN (3,4))
       AND (strpos(folded,left(needle,length(needle)/2))>0
            OR strpos(folded,right(needle,length(needle)/2))>0)
       AND EXISTS (
         SELECT FROM generate_series(1, length(folded)-length(needle)+2) AS pos(i),
                     generate_series(0, length(needle)) AS cut(k),
                     (VALUES (1,1),(1,0),(0,1)) AS skip(a,b)
         WHERE k+a<=length(needle) AND i+length(needle)-a+b-1<=length(folded)
           AND substr(folded,i,k)=left(needle,k)
           AND substr(folded,i+k+b,greatest(0,length(needle)-k-a))=substr(needle,k+a+1)
       ) THEN 5
    END AS quality, sim
    FROM (VALUES (m.title),(m.original_title)) AS titles(raw_title)
    CROSS JOIN LATERAL (SELECT {normalized('raw_title')} AS folded) f
    CROSS JOIN LATERAL (SELECT word_similarity(needle,folded) AS sim) s
    WHERE raw_title IS NOT NULL
  ) ranked WHERE quality IS NOT NULL
  ORDER BY quality,sim DESC LIMIT 1
) hit ON true
LEFT JOIN (
 SELECT DISTINCT c.movie_id FROM people p JOIN movie_credits c ON c.person_id=p.id
 WHERE p.id=ANY(CAST(:alias_people AS bigint[])) OR strpos({normalized('p.name')},{normalized('CAST(:term AS text)')})>0
 AND {normalized('CAST(:term AS text)')}<>''
) crew ON crew.movie_id=m.id
"""


@router.get("/movies")
def movies(
    db: DB,
    q: Annotated[str, Query(max_length=200)] = "",
    tag_id: Annotated[
        list[Annotated[int, Field(gt=0, le=9223372036854775807)]] | None, Query(max_length=50)
    ] = None,
    match: Literal["any", "all"] = "any",
    movie_id: Annotated[list[Annotated[int, Field(gt=0,le=9223372036854775807)]] | None, Query(max_length=100)] = None,
    year_min: Annotated[int | None, Query(ge=1,le=9999)] = None,
    year_max: Annotated[int | None, Query(ge=1,le=9999)] = None,
    score_min: Annotated[float | None, Query(ge=0,le=10)] = None,
    score_max: Annotated[float | None, Query(ge=0,le=10)] = None,
    sort: Literal["default","high","low","new","old","votes","title"] = "default",
    limit: Limit | None = None,
    offset: Offset | None = None,
    page: Annotated[int | None, Query(ge=1, le=100000000)] = None,
    page_size: Annotated[int | None, Query(ge=1, le=100)] = None,
) -> CatalogPage | list[Movie]:
    """按片名及原名规范化检索，支持短中文词单字容错。多次传入 tag_id，match 指定任一或全部标签。"""
    filters = []
    params = {"limit": limit or 15, "offset": offset or 0}
    if page is not None or page_size is not None:
        db.connection(execution_options={"isolation_level":"REPEATABLE READ"})
    term = q.strip()
    sorts = {"high":"s.source_score DESC","low":"s.source_score ASC",
             "new":"m.release_year DESC","old":"m.release_year ASC",
             "votes":"s.vote_count DESC","title":"m.title ASC"}
    ordering = sorts[sort]+" NULLS LAST," if sort in sorts else ""
    for field,lo,hi,key in [("m.release_year",year_min,year_max,"year"),
                            ("s.source_score",score_min,score_max,"score")]:
        if lo is not None and hi is not None and lo>hi:
            raise HTTPException(422,"区间下限不能高于上限")
        for bound,value,op in [("_min",lo,">="),("_max",hi,"<=")]:
            if value is not None:
                filters.append(field+op+":"+key+bound)
                params[key+bound]=value
    if term:
        params["term"] = term
        params.update(alias_matches(db,term))
        filters.append("(hit.quality IS NOT NULL OR crew.movie_id IS NOT NULL OR m.id=ANY(CAST(:alias_movies AS bigint[])))")
        if sort=="default":
            ordering = "hit.quality ASC NULLS LAST,hit.sim DESC,"
    order = " ORDER BY "+ordering+"m.title,m.id LIMIT :limit OFFSET :offset"
    if movie_id:
        filters.append("m.id=ANY(:movie_ids)")
        params["movie_ids"]=movie_id
    if tag_id:
        params["ids"] = sorted(set(tag_id))
        if match == "any":
            filters.append(
                "EXISTS (SELECT FROM movie_tags WHERE movie_id=m.id AND tag_id=ANY(:ids))"
            )
        else:
            filters.append(
                """NOT EXISTS (SELECT FROM unnest(CAST(:ids AS bigint[])) AS t(id)
                            WHERE NOT EXISTS (SELECT FROM movie_tags WHERE movie_id=m.id AND tag_id=t.id))"""
            )
    where = " WHERE " + " AND ".join(filters) if filters else ""
    if term:
        where = SEARCH_JOIN + where
    where = " LEFT JOIN source_movie_stats s ON s.movie_id=m.id " + where
    if page is not None or page_size is not None:
        if limit is not None or offset is not None:
            raise HTTPException(422, "请使用同一套分页参数")
        total = one(db, "SELECT count(*) AS n FROM movies m"+where, **params)["n"]
        size = page_size or 15
        pages = (total+size-1)//size
        current = min(page or 1, max(pages,1))
        params.update(limit=size, offset=(current-1)*size)
        items = many(db, """
            SELECT m.id,m.source_id,m.title,m.original_title,m.release_year,m.poster_url,
                   s.source_score,ARRAY(SELECT t.name FROM movie_tags mt JOIN tags t ON t.id=mt.tag_id
                     WHERE mt.movie_id=m.id ORDER BY t.name,t.id) AS genres
            FROM movies m"""
            +where+order, **params)
        return CatalogPage(items=items,total=total,page=current,page_size=size,pages=pages)
    return many(
        db,
        "SELECT m.id,m.title,m.original_title,m.release_year,m.poster_url FROM movies m"
        + where
        + order,
        **params
    )


@router.get("/tags")
def tags(db: DB) -> list[CatalogTag]:
    return many(db, """SELECT t.id,t.name,count(mt.movie_id) AS movie_count
                       FROM tags t LEFT JOIN movie_tags mt ON mt.tag_id=t.id
                       GROUP BY t.id ORDER BY t.name,t.id""")


@router.get("/rankings")
def rankings(
    db: DB, sort: Literal["average", "count"] = "average", limit: Limit = 20, offset: Offset = 0,
    tag_id: Annotated[int | None, Query(gt=0, le=9223372036854775807)] = None
) -> list[Ranked]:
    """仅使用有本站投票的影片，均分排序使用未舍入数值。"""
    order = (
        "avg_rating DESC,rating_count DESC"
        if sort == "average"
        else "rating_count DESC,avg_rating DESC"
    )
    return many(
        db,
        """SELECT s.*,m.title FROM v_movie_rating_stats s JOIN movies m ON m.id=s.movie_id
                WHERE rating_count>0 AND (CAST(:tag AS bigint) IS NULL OR EXISTS (
                    SELECT 1 FROM movie_tags mt WHERE mt.movie_id=s.movie_id AND mt.tag_id=:tag))
                  ORDER BY """ + order + ",movie_id LIMIT :limit OFFSET :offset",
        tag=tag_id, limit=limit, offset=offset,
    )


@router.get("/movies/{movie_id}/stats")
def stats(movie_id: int, db: DB) -> Stats:
    return one(db, "SELECT * FROM v_movie_rating_stats WHERE movie_id=:id", id=movie_id)


@router.get("/movies/{movie_id}")
def movie_detail(movie_id: int, db: DB) -> Detail:
    """分别返回演职、标签、外部与本站评分、外部示例和本站短评。"""
    db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    result = one(db, "SELECT * FROM movies WHERE id=:id", id=movie_id)
    if has_metadata(db):
        rows=many(db,"SELECT region,runtime FROM enrichment.film WHERE movie_id=:id",id=movie_id)
        if rows:
            result.update(rows[0])
    result["credits"] = many(
        db,
        """SELECT p.id,p.name,c.credit_role,c.billing_order FROM movie_credits c
            JOIN people p ON p.id=c.person_id WHERE c.movie_id=:id
            ORDER BY c.credit_role,c.billing_order NULLS LAST,p.id""",
        id=movie_id,
    )
    result["tags"] = many(
        db,
        """SELECT t.id,t.name FROM movie_tags mt JOIN tags t ON t.id=mt.tag_id
            WHERE mt.movie_id=:id ORDER BY t.name,t.id""",
        id=movie_id,
    )
    source = many(
        db,
        "SELECT source_score,vote_count,captured_at,capture_precision,capture_date,capture_end,capture_year FROM source_movie_stats WHERE movie_id=:id",
        id=movie_id,
    )
    result["source_stats"] = source[0] if source else None
    result["local_stats"] = stats(movie_id, db)
    result["external_reviews"] = many(
        db,
        """SELECT * FROM external_reviews WHERE movie_id=:id
                                      ORDER BY published_at DESC NULLS LAST,id""",
        id=movie_id,
    )
    result["reviews"] = many(
        db, REVIEW_SQL + "WHERE r.movie_id=:id ORDER BY r.created_at DESC,r.id DESC", id=movie_id
    )
    return result
