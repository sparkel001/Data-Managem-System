from fastapi import APIRouter
from sqlalchemy import text

from .auth import Actor
from .catalog import REVIEW_SQL
from .db import DB, Limit, Offset, many, one, owner
from .models import (
    Rating,
    RatingInput,
    Status,
    StatusInput,
    Review,
    ReviewInput,
    LikeCount,
    Records,
)

router = APIRouter(tags=["观影、评分与短评"])


@router.get("/me/records")
def records(actor: Actor, db: DB) -> Records:
    """返回当前用户的全部评分、观影状态、短评和片单。"""
    return {
        "ratings": many(
            db, "SELECT * FROM ratings WHERE user_id=:u ORDER BY created_at DESC,movie_id", u=actor
        ),
        "statuses": many(
            db,
            "SELECT * FROM user_movie_status WHERE user_id=:u ORDER BY updated_at DESC,movie_id",
            u=actor,
        ),
        "reviews": many(
            db, REVIEW_SQL + "WHERE r.user_id=:u ORDER BY r.created_at DESC,r.id", u=actor
        ),
        "lists": many(
            db, "SELECT * FROM lists WHERE user_id=:u ORDER BY created_at DESC,id", u=actor
        ),
    }


@router.put("/movies/{movie_id}/status")
def set_status(movie_id: int, body: StatusInput, actor: Actor, db: DB) -> Status:
    return one(
        db,
        """INSERT INTO user_movie_status(user_id,movie_id,status) VALUES(:u,:m,:s)
               ON CONFLICT(user_id,movie_id) DO UPDATE SET status=excluded.status RETURNING *""",
        u=actor,
        m=movie_id,
        s=body.status,
    )


@router.get("/movies/{movie_id}/status")
def my_status(movie_id: int, actor: Actor, db: DB) -> Status:
    return one(
        db, "SELECT * FROM user_movie_status WHERE user_id=:u AND movie_id=:m", u=actor, m=movie_id
    )


@router.delete("/movies/{movie_id}/status", status_code=204)
def cancel_status(movie_id: int, actor: Actor, db: DB):
    db.execute(
        text("DELETE FROM user_movie_status WHERE user_id=:u AND movie_id=:m"),
        dict(u=actor, m=movie_id),
    )


@router.post("/movies/{movie_id}/rating", status_code=201)
def add_rating(movie_id: int, body: RatingInput, actor: Actor, db: DB) -> Rating:
    """首次打分，已有评分时返回 409。"""
    return one(
        db,
        "INSERT INTO ratings(user_id,movie_id,stars) VALUES(:u,:m,:s) RETURNING *",
        u=actor,
        m=movie_id,
        s=body.stars,
    )


@router.put("/movies/{movie_id}/rating")
def rate(movie_id: int, body: RatingInput, actor: Actor, db: DB) -> Rating:
    """原子设置或修改星级，保留首次评分时间。"""
    return one(
        db,
        """INSERT INTO ratings(user_id,movie_id,stars) VALUES(:u,:m,:s)
               ON CONFLICT(user_id,movie_id) DO UPDATE SET stars=excluded.stars RETURNING *""",
        u=actor,
        m=movie_id,
        s=body.stars,
    )


@router.get("/movies/{movie_id}/rating")
def my_rating(movie_id: int, actor: Actor, db: DB) -> Rating:
    return one(db, "SELECT * FROM ratings WHERE user_id=:u AND movie_id=:m", u=actor, m=movie_id)


@router.delete("/movies/{movie_id}/rating", status_code=204)
def delete_rating(movie_id: int, actor: Actor, db: DB):
    db.execute(
        text("DELETE FROM ratings WHERE user_id=:u AND movie_id=:m"), dict(u=actor, m=movie_id)
    )


@router.get("/movies/{movie_id}/reviews")
def reviews(movie_id: int, db: DB, limit: Limit = 20, offset: Offset = 0) -> list[Review]:
    one(db, "SELECT id FROM movies WHERE id=:id", id=movie_id)
    return many(
        db,
        REVIEW_SQL + """WHERE r.movie_id=:m ORDER BY r.created_at DESC,r.id DESC
                LIMIT :limit OFFSET :offset""",
        m=movie_id,
        limit=limit,
        offset=offset,
    )


@router.post("/movies/{movie_id}/reviews", status_code=201)
def publish(movie_id: int, body: ReviewInput, actor: Actor, db: DB) -> Review:
    return one(
        db,
        """INSERT INTO reviews(user_id,movie_id,content) VALUES(:u,:m,:c)
               RETURNING *,0 AS like_count""",
        u=actor,
        m=movie_id,
        c=body.content,
    )


def check_author(db, review_id, actor):
    owner(db, "SELECT user_id FROM reviews WHERE id=:id FOR UPDATE", review_id, actor)


@router.patch("/reviews/{review_id}")
def edit_review(review_id: int, body: ReviewInput, actor: Actor, db: DB) -> Review:
    check_author(db, review_id, actor)
    db.execute(
        text("UPDATE reviews SET content=:c WHERE id=:id"), dict(c=body.content, id=review_id)
    )
    return one(db, REVIEW_SQL + "WHERE r.id=:id", id=review_id)


@router.delete("/reviews/{review_id}", status_code=204)
def delete_review(review_id: int, actor: Actor, db: DB):
    check_author(db, review_id, actor)
    db.execute(text("DELETE FROM reviews WHERE id=:id"), dict(id=review_id))


@router.get("/reviews/{review_id}/likes")
def like_count(review_id: int, db: DB) -> LikeCount:
    return one(db, "SELECT * FROM v_review_like_counts WHERE review_id=:id", id=review_id)


@router.post("/reviews/{review_id}/likes", status_code=201)
def like(review_id: int, actor: Actor, db: DB) -> LikeCount:
    """仅限本站短评；数据库检查作者及重复点赞。"""
    db.execute(
        text("INSERT INTO review_likes(review_id,user_id) VALUES(:r,:u)"),
        dict(r=review_id, u=actor),
    )
    return like_count(review_id, db)


@router.delete("/reviews/{review_id}/likes", status_code=204)
def unlike(review_id: int, actor: Actor, db: DB):
    db.execute(
        text("DELETE FROM review_likes WHERE review_id=:r AND user_id=:u"),
        dict(r=review_id, u=actor),
    )
