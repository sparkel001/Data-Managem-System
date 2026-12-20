"""Fixed SQL cases, positional parameters as in the application, except person lookup."""


def cases():
    out = {}

    def add(key, target, q, *args):
        out[key] = dict(indexes=["ix_" + s for s in target.split()], sql=q, params=args)

    movie = "SELECT m.id,m.title,m.original_title,m.release_year,m.poster_url FROM movies m WHERE "
    page = " ORDER BY m.title,m.id LIMIT %s OFFSET %s"
    for name, word in [
        ("long", "流浪星河"),
        ("short", "城"),
        ("rare", "000042"),
        ("common", "synthetic"),
        ("none", "notfound"),
    ]:
        add(
            "E2_" + name,
            "movies_title",
            movie + "m.title ILIKE %s ESCAPE '!'" + page,
            "%" + word + "%",
            20,
            0,
        )
    for name, tags in [("hot", [1]), ("cold", [2]), ("any", [2, 3])]:
        add(
            "E3_" + name,
            "movie_tags_tag_id",
            movie + "EXISTS (SELECT FROM movie_tags WHERE movie_id=m.id AND tag_id=ANY(%s))" + page,
            tags,
            20,
            0,
        )
    add(
        "E3_all",
        "movie_tags_tag_id",
        movie + """NOT EXISTS (SELECT FROM unnest(CAST(%s AS bigint[])) AS t(id)
      WHERE NOT EXISTS (SELECT FROM movie_tags WHERE movie_id=m.id AND tag_id=t.id))""" + page,
        [1, 3],
        20,
        0,
    )
    add(
        "E3_person",
        "movie_credits_person_id",
        movie + "EXISTS(SELECT FROM movie_credits WHERE movie_id=m.id AND person_id=%s)" + page,
        1,
        20,
        0,
    )
    review = (
        "SELECT r.*,l.like_count FROM reviews r JOIN v_review_like_counts l ON l.review_id=r.id "
    )
    for i in [1, 2]:
        add(
            "E4_ratings" + str(i),
            "ratings_user_id",
            "SELECT * FROM ratings WHERE user_id=%s ORDER BY created_at DESC,movie_id",
            i,
        )
        add(
            "E4_status" + str(i),
            "user_movie_status_user_id",
            "SELECT * FROM user_movie_status WHERE user_id=%s ORDER BY updated_at DESC,movie_id",
            i,
        )
        add(
            "E4_author" + str(i),
            "reviews_user_id",
            review + "WHERE r.user_id=%s ORDER BY r.created_at DESC,r.id",
            i,
        )
        add(
            "E4_film" + str(i),
            "reviews_movie_id",
            review + "WHERE r.movie_id=%s ORDER BY r.created_at DESC,r.id DESC LIMIT %s OFFSET %s",
            i,
            20,
            0,
        )
        add(
            "E5_movie" + str(i),
            "ratings_movie_id",
            "SELECT * FROM v_movie_rating_stats WHERE movie_id=%s",
            i,
        )
    for sort, order in [
        ("avg", "avg_rating DESC,rating_count DESC"),
        ("count", "rating_count DESC,avg_rating DESC"),
    ]:
        add(
            "E5_" + sort,
            "ratings_movie_id",
            "SELECT s.*,m.title FROM v_movie_rating_stats s JOIN movies m ON m.id=s.movie_id WHERE rating_count>0 ORDER BY "
            + order
            + ",movie_id LIMIT %s OFFSET %s",
            20,
            0,
        )
    for i in [1, 2, 3]:
        add(
            "E6_feed" + str(i),
            "ratings_user_id reviews_user_id",
            "SELECT * FROM v_following_activity WHERE viewer_id=%s ORDER BY activity_at DESC,actor_id,movie_id,activity_type,review_id LIMIT %s OFFSET %s",
            i,
            20,
            0,
        )
    return out
