from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import text

from .auth import Actor
from .db import DB, Limit, Offset, many, one, owner
from .models import Activity, AddMovie, Item, ListDetail, ListInput, MovieList, Note, Profile, PublicActivity, PublicList

router = APIRouter(tags=["片单与关注"])


def check_list(db, list_id, actor):
    owner(db, "SELECT user_id FROM lists WHERE id=:id FOR UPDATE", list_id, actor)


@router.post("/lists", status_code=201)
def create_list(body: ListInput, actor: Actor, db: DB) -> MovieList:
    return one(
        db,
        "INSERT INTO lists(user_id,title,description) VALUES(:u,:title,:description) RETURNING *",
        u=actor,
        **body.model_dump()
    )


@router.put("/lists/{list_id}")
def update_list(list_id: int, body: ListInput, actor: Actor, db: DB) -> MovieList:
    check_list(db, list_id, actor)
    return one(
        db,
        "UPDATE lists SET title=:title,description=:description WHERE id=:id RETURNING *",
        id=list_id,
        **body.model_dump()
    )


@router.delete("/lists/{list_id}", status_code=204)
def delete_list(list_id: int, actor: Actor, db: DB):
    check_list(db, list_id, actor)
    db.execute(text("DELETE FROM lists WHERE id=:id"), dict(id=list_id))


@router.get("/lists")
def public_lists(db: DB, movie_id: int | None = Query(default=None, gt=0),
                 limit: Limit = 20, offset: Offset = 0) -> list[PublicList]:
    """公开片单、作者昵称与首部电影，可按收录的电影筛选。"""
    return listed(db, movie_id, None, limit, offset)


def listed(db, movie_id, author, limit, offset):
    return many(db, """
        SELECT l.id,l.user_id,l.title,l.description,l.created_at,u.nickname,
               (SELECT count(*) FROM list_items i WHERE i.list_id=l.id) AS item_count,
               (SELECT json_build_object('id',m.id,'title',m.title,'release_year',m.release_year,
                                         'source_id',m.source_id,'poster_url',m.poster_url)
                FROM list_items i JOIN movies m ON m.id=i.movie_id
                WHERE i.list_id=l.id ORDER BY i.added_at,i.movie_id LIMIT 1) AS preview
        FROM lists l JOIN users u ON u.id=l.user_id
        WHERE (CAST(:author AS bigint) IS NULL OR l.user_id=:author)
          AND (CAST(:mid AS bigint) IS NULL OR EXISTS (
            SELECT 1 FROM list_items i WHERE i.list_id=l.id AND i.movie_id=:mid))
        ORDER BY l.created_at DESC,l.id LIMIT :l OFFSET :o""",
        mid=movie_id, author=author, l=limit, o=offset)


@router.get("/public/activity")
def public_activity(db: DB, user_id: int | None = Query(default=None, gt=0),
                    kind: Literal["rating", "review"] | None = None,
                    limit: Limit = 20, offset: Offset = 0) -> list[PublicActivity]:
    """本站公开评分与短评。只按发表人筛选，与浏览者及其关注关系无关。"""
    return many(db, """
        SELECT a.actor_id,u.nickname,a.movie_id,a.activity_type,a.activity_at,
               a.stars,a.review_id,a.content
        FROM (
            SELECT user_id AS actor_id,movie_id,'rating' AS activity_type,
                   created_at AS activity_at,stars,NULL::bigint AS review_id,NULL::text AS content
            FROM ratings
            UNION ALL
            SELECT user_id,movie_id,'review',created_at,NULL::smallint,id,content
            FROM reviews
        ) a JOIN users u ON u.id=a.actor_id
        WHERE (CAST(:uid AS bigint) IS NULL OR a.actor_id=:uid)
          AND (CAST(:kind AS text) IS NULL OR a.activity_type=:kind)
        ORDER BY a.activity_at DESC,a.actor_id,a.movie_id,a.activity_type,a.review_id
        LIMIT :l OFFSET :o""", uid=user_id, kind=kind, l=limit, o=offset)


@router.get("/users/{user_id}/lists")
def user_lists(user_id: int, db: DB, limit: Limit = 20, offset: Offset = 0) -> list[PublicList]:
    one(db, "SELECT id FROM users WHERE id=:id", id=user_id)
    return listed(db, None, user_id, limit, offset)


@router.get("/me/lists")
def mine(actor: Actor, db: DB, limit: Limit = 20, offset: Offset = 0) -> list[PublicList]:
    return user_lists(actor, db, limit, offset)


@router.get("/lists/{list_id}")
def detail(list_id: int, db: DB) -> ListDetail:
    result = one(db, "SELECT * FROM lists WHERE id=:id", id=list_id)
    result["items"] = many(
        db,
        """SELECT i.list_id,i.movie_id,i.recommendation,i.added_at,m.title,s.avg_rating,s.rating_count
                           FROM list_items i JOIN movies m ON m.id=i.movie_id
                           JOIN v_movie_rating_stats s ON s.movie_id=i.movie_id
                           WHERE i.list_id=:id ORDER BY i.added_at,i.movie_id""",
        id=list_id,
    )
    return result


@router.post("/lists/{list_id}/items", status_code=201)
def add_item(list_id: int, body: AddMovie, actor: Actor, db: DB) -> Item:
    check_list(db, list_id, actor)
    return one(
        db,
        """INSERT INTO list_items(list_id,movie_id,recommendation)
               VALUES(:id,:movie_id,:recommendation) RETURNING *""",
        id=list_id,
        **body.model_dump()
    )


@router.patch("/lists/{list_id}/items/{movie_id}")
def change_note(list_id: int, movie_id: int, body: Note, actor: Actor, db: DB) -> Item:
    check_list(db, list_id, actor)
    return one(
        db,
        "UPDATE list_items SET recommendation=:r WHERE list_id=:id AND movie_id=:m RETURNING *",
        r=body.recommendation,
        id=list_id,
        m=movie_id,
    )


@router.delete("/lists/{list_id}/items/{movie_id}", status_code=204)
def remove_item(list_id: int, movie_id: int, actor: Actor, db: DB):
    check_list(db, list_id, actor)
    one(
        db,
        "DELETE FROM list_items WHERE list_id=:id AND movie_id=:m RETURNING movie_id",
        id=list_id,
        m=movie_id,
    )


@router.post("/users/{user_id}/follow", status_code=201)
def follow(user_id: int, actor: Actor, db: DB) -> Profile:
    db.execute(
        text("INSERT INTO follows(follower_id,followee_id) VALUES(:u,:target)"),
        dict(u=actor, target=user_id),
    )
    return one(db, "SELECT id,nickname,created_at FROM users WHERE id=:id", id=user_id)


@router.delete("/users/{user_id}/follow", status_code=204)
def unfollow(user_id: int, actor: Actor, db: DB):
    db.execute(
        text("DELETE FROM follows WHERE follower_id=:u AND followee_id=:target"),
        dict(u=actor, target=user_id),
    )


@router.get("/me/following")
def following(actor: Actor, db: DB, limit: Limit = 20, offset: Offset = 0) -> list[Profile]:
    return many(
        db,
        """SELECT u.id,u.nickname,u.created_at FROM follows f JOIN users u ON u.id=f.followee_id
                WHERE f.follower_id=:u ORDER BY f.created_at DESC,u.id LIMIT :l OFFSET :o""",
        u=actor,
        l=limit,
        o=offset,
    )


@router.get("/me/followers")
def followers(actor: Actor, db: DB, limit: Limit = 20, offset: Offset = 0) -> list[Profile]:
    return many(
        db,
        """SELECT u.id,u.nickname,u.created_at FROM follows f JOIN users u ON u.id=f.follower_id
                WHERE f.followee_id=:u ORDER BY f.created_at DESC,u.id LIMIT :l OFFSET :o""",
        u=actor,
        l=limit,
        o=offset,
    )


@router.get("/me/activity")
def activity(actor: Actor, db: DB, limit: Limit = 20, offset: Offset = 0) -> list[Activity]:
    """按首次发表时间返回本人所关注用户的本站评分和短评。"""
    return many(
        db,
        """SELECT actor_id,movie_id,activity_type,activity_at,stars,review_id,content
                FROM v_following_activity WHERE viewer_id=:u
                ORDER BY activity_at DESC,actor_id,movie_id,activity_type,review_id
                LIMIT :l OFFSET :o""",
        u=actor,
        l=limit,
        o=offset,
    )
