-- New Douban · PostgreSQL 查询设计。每条 PREPARE 定义一项只读查询。
-- 在已部署 schema 的新会话中加载一次，按编号使用 EXECUTE；参数见 query_design.md。

-- Q01 参数依次为关键词、页长、偏移
PREPARE nd_search (text, integer, integer) AS
SELECT m.id, m.title, m.original_title, m.release_year, m.poster_url
FROM movies AS m
WHERE m.title ILIKE '%' || replace(replace(replace($1, E'\\', E'\\\\'), '%', E'\\%'), '_', E'\\_') || '%' ESCAPE E'\\'
ORDER BY m.title, m.id LIMIT $2 OFFSET $3;

-- Q02 参数依次为标签 ID、页长、偏移
PREPARE nd_tag (bigint, integer, integer) AS
SELECT m.id, m.title
FROM movie_tags AS mt JOIN movies AS m ON m.id = mt.movie_id
WHERE mt.tag_id = $1
ORDER BY m.title, m.id LIMIT $2 OFFSET $3;

-- Q03 参数依次为标签 ID 数组、页长、偏移
PREPARE nd_any_tags (bigint[], integer, integer) AS
SELECT m.id, m.title FROM movies AS m
WHERE EXISTS (SELECT 1 FROM movie_tags AS mt
              WHERE mt.movie_id = m.id AND mt.tag_id = ANY($1))
ORDER BY m.title, m.id LIMIT $2 OFFSET $3;

-- Q04 参数依次为标签 ID 数组、页长、偏移
PREPARE nd_all_tags (bigint[], integer, integer) AS
SELECT m.id, m.title FROM movies AS m
WHERE NOT EXISTS (
    SELECT 1 FROM unnest($1) AS wanted(tag_id)
    WHERE NOT EXISTS (
        SELECT 1 FROM movie_tags AS mt
        WHERE mt.movie_id = m.id AND mt.tag_id = wanted.tag_id))
ORDER BY m.title, m.id LIMIT $2 OFFSET $3;

-- Q05 参数依次为电影 ID
PREPARE nd_detail (bigint) AS
SELECT m.*, s.source_score, s.vote_count, s.captured_at, s.capture_precision, s.capture_date, s.capture_end, s.capture_year,
       COALESCE(c.directors, '[]'::jsonb) AS directors,
       COALESCE(c.actors, '[]'::jsonb) AS actors,
       ARRAY(SELECT t.name FROM movie_tags AS mt JOIN tags AS t ON t.id = mt.tag_id
             WHERE mt.movie_id = m.id ORDER BY t.name, t.id) AS tags
FROM movies AS m
LEFT JOIN source_movie_stats AS s ON s.movie_id = m.id
CROSS JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object('id', p.id, 'name', p.name)
                     ORDER BY mc.billing_order NULLS LAST, p.id)
               FILTER (WHERE mc.credit_role = 'director') AS directors,
           jsonb_agg(jsonb_build_object('id', p.id, 'name', p.name)
                     ORDER BY mc.billing_order NULLS LAST, p.id)
               FILTER (WHERE mc.credit_role = 'actor') AS actors
    FROM movie_credits AS mc JOIN people AS p ON p.id = mc.person_id
    WHERE mc.movie_id = m.id
) AS c
WHERE m.id = $1;

-- Q06 参数依次为电影 ID
PREPARE nd_stats (bigint) AS
SELECT s.* FROM v_movie_rating_stats AS s WHERE s.movie_id = $1;

-- Q07 参数依次为页长、偏移
PREPARE nd_ranking (integer, integer) AS
SELECT m.id, m.title, s.avg_rating, s.rating_count
FROM v_movie_rating_stats AS s JOIN movies AS m ON m.id = s.movie_id
WHERE s.rating_count > 0
ORDER BY s.avg_rating DESC, s.rating_count DESC, m.id LIMIT $1 OFFSET $2;

-- Q08 参数依次为电影 ID、页长、偏移
PREPARE nd_reviews (bigint, integer, integer) AS
SELECT r.id, r.user_id, u.nickname, r.content, r.created_at, r.updated_at, l.like_count
FROM reviews AS r JOIN users AS u ON u.id = r.user_id
JOIN v_review_like_counts AS l ON l.review_id = r.id
WHERE r.movie_id = $1
ORDER BY r.created_at DESC, r.id DESC LIMIT $2 OFFSET $3;

-- Q09 参数依次为用户 ID、页长、偏移
PREPARE nd_my_ratings (bigint, integer, integer) AS
SELECT r.movie_id, m.title, r.stars, r.created_at, r.updated_at
FROM ratings AS r JOIN movies AS m ON m.id = r.movie_id
WHERE r.user_id = $1
ORDER BY r.created_at DESC, r.movie_id LIMIT $2 OFFSET $3;

-- Q10 参数依次为用户 ID、状态、页长、偏移
PREPARE nd_my_status (bigint, text, integer, integer) AS
SELECT s.movie_id, m.title, s.status, s.updated_at
FROM user_movie_status AS s JOIN movies AS m ON m.id = s.movie_id
WHERE s.user_id = $1 AND s.status = $2
ORDER BY s.updated_at DESC, s.movie_id LIMIT $3 OFFSET $4;

-- Q11 参数依次为创建者 ID、页长、偏移
PREPARE nd_lists (bigint, integer, integer) AS
SELECT l.id, l.title, l.description, l.created_at, i.movie_id, m.title AS movie_title,
       i.recommendation, i.added_at
FROM (SELECT * FROM lists WHERE user_id = $1
      ORDER BY created_at DESC, id LIMIT $2 OFFSET $3) AS l
LEFT JOIN list_items AS i ON i.list_id = l.id
LEFT JOIN movies AS m ON m.id = i.movie_id
ORDER BY l.created_at DESC, l.id, i.added_at, i.movie_id;

-- Q12 参数依次为用户 ID、页长、偏移
PREPARE nd_following (bigint, integer, integer) AS
SELECT u.id, u.nickname, f.created_at FROM follows AS f
JOIN users AS u ON u.id = f.followee_id WHERE f.follower_id = $1
ORDER BY f.created_at DESC, u.id LIMIT $2 OFFSET $3;

-- Q13 参数依次为用户 ID、页长、偏移
PREPARE nd_fans (bigint, integer, integer) AS
SELECT u.id, u.nickname, f.created_at FROM follows AS f
JOIN users AS u ON u.id = f.follower_id WHERE f.followee_id = $1
ORDER BY f.created_at DESC, u.id LIMIT $2 OFFSET $3;

-- Q14 参数依次为当前登录用户 ID、页长、偏移
PREPARE nd_activity (bigint, integer, integer) AS
SELECT a.* FROM v_following_activity AS a WHERE a.viewer_id = $1
ORDER BY a.activity_at DESC, a.actor_id, a.movie_id, a.activity_type, a.review_id
LIMIT $2 OFFSET $3;

-- Q15 参数依次为电影 ID、页长、偏移
PREPARE nd_external (bigint, integer, integer) AS
SELECT e.id, e.source_review_id, e.source_url, e.author_name, e.content, e.published_at
FROM external_reviews AS e WHERE e.movie_id = $1
ORDER BY e.published_at DESC NULLS LAST, e.id LIMIT $2 OFFSET $3;
