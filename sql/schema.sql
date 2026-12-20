-- New Douban | 空的目标 schema，首次部署
BEGIN;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE users (
    id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    username text CHECK (username ~ '^[^[:space:]]+$') NOT NULL,
    nickname text CHECK (nickname ~ '[^[:space:]]') NOT NULL,
    password_hash text CHECK (password_hash ~ '[^[:space:]]') NOT NULL,
    created_at timestamptz DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id)
);

CREATE TABLE login_sessions (
    digest bytea PRIMARY KEY CHECK (octet_length(digest) = 32),
    user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    issued_at bigint NOT NULL,
    expires_at bigint NOT NULL,
    binding bytea NOT NULL CHECK (octet_length(binding) = 32),
    CONSTRAINT ck_session_lifetime CHECK (expires_at BETWEEN issued_at AND issued_at + 7200)
);
CREATE INDEX ix_login_sessions_user ON login_sessions(user_id);
CREATE INDEX ix_login_sessions_expiry ON login_sessions(expires_at);

CREATE TABLE movies (
    id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    source_id text UNIQUE,
    title text CHECK (title ~ '[^[:space:]]') NOT NULL,
    original_title text,
    release_year integer CHECK (release_year BETWEEN 1 AND 9999) NOT NULL,
    synopsis text CHECK (synopsis ~ '[^[:space:]]') NOT NULL,
    poster_url text,
    PRIMARY KEY (id)
);

CREATE TABLE people (
    id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    name text CHECK (name ~ '[^[:space:]]') NOT NULL,
    source_person_id text UNIQUE,
    PRIMARY KEY (id)
);

CREATE TABLE movie_credits (
    movie_id bigint NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    person_id bigint NOT NULL REFERENCES people(id) ON DELETE RESTRICT,
    credit_role text CHECK (credit_role IN ('director', 'actor')) NOT NULL,
    billing_order integer CHECK (billing_order > 0),
    PRIMARY KEY (movie_id, person_id, credit_role)
);

CREATE TABLE tags (
    id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    name text UNIQUE CHECK (name ~ '[^[:space:]]') NOT NULL,
    PRIMARY KEY (id)
);

CREATE TABLE movie_tags (
    movie_id bigint NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    tag_id bigint NOT NULL REFERENCES tags(id) ON DELETE RESTRICT,
    PRIMARY KEY (movie_id, tag_id)
);

CREATE TABLE source_movie_stats (
    movie_id bigint NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    source_score numeric(4,2) CHECK (source_score BETWEEN 0 AND 10),
    vote_count bigint CHECK (vote_count >= 0) NOT NULL,
    captured_at timestamptz,
    capture_precision text NOT NULL DEFAULT 'instant',
    capture_date date,
    capture_end date,
    capture_year integer,
    CONSTRAINT ck_snapshot_precision CHECK (
        (captured_at IS NULL OR isfinite(captured_at))
        AND (capture_date IS NULL OR capture_date BETWEEN DATE '0001-01-01' AND DATE '9999-12-31')
        AND (capture_end IS NULL OR capture_end BETWEEN DATE '0001-01-01' AND DATE '9999-12-31')
        AND CASE capture_precision
            WHEN 'instant' THEN captured_at IS NOT NULL AND num_nonnulls(capture_date,capture_end,capture_year)=0
            WHEN 'date' THEN capture_date IS NOT NULL AND num_nonnulls(captured_at,capture_end,capture_year)=0
            WHEN 'year' THEN capture_year IS NOT NULL AND capture_year BETWEEN 1 AND 9999
                             AND num_nonnulls(captured_at,capture_date,capture_end)=0
            WHEN 'range' THEN captured_at IS NULL AND capture_year IS NULL AND capture_date IS NOT NULL
                              AND capture_end IS NOT NULL AND capture_end > capture_date
            WHEN 'unknown' THEN num_nonnulls(captured_at,capture_date,capture_end,capture_year)=0
            ELSE false
        END
    ),
    PRIMARY KEY (movie_id),
    CHECK (vote_count > 0 OR source_score IS NULL)
);

CREATE TABLE external_reviews (
    id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    movie_id bigint NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    source_review_id text UNIQUE,
    source_url text,
    author_name text,
    content text CHECK (content ~ '[^[:space:]]') NOT NULL,
    published_at timestamptz,
    published_raw text,
    PRIMARY KEY (id)
);

CREATE TABLE ratings (
    user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    movie_id bigint NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    stars smallint CHECK (stars BETWEEN 1 AND 5) NOT NULL,
    created_at timestamptz DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamptz DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (user_id, movie_id)
);

CREATE TABLE reviews (
    id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    movie_id bigint NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    content text CHECK (content ~ '[^[:space:]]') NOT NULL,
    created_at timestamptz DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamptz DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id)
);

CREATE TABLE user_movie_status (
    user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    movie_id bigint NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    status text CHECK (status IN ('want_to_watch', 'watching', 'watched')) NOT NULL,
    updated_at timestamptz DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (user_id, movie_id)
);

CREATE TABLE lists (
    id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title text CHECK (title ~ '[^[:space:]]') NOT NULL,
    description text,
    created_at timestamptz DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (id)
);

CREATE TABLE list_items (
    list_id bigint NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
    movie_id bigint NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    recommendation text,
    added_at timestamptz DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (list_id, movie_id)
);

CREATE TABLE review_likes (
    review_id bigint NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at timestamptz DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (review_id, user_id)
);

CREATE TABLE follows (
    follower_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    followee_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at timestamptz DEFAULT CURRENT_TIMESTAMP NOT NULL,
    PRIMARY KEY (follower_id, followee_id),
    CHECK (follower_id <> followee_id)
);

CREATE UNIQUE INDEX uq_users_username_ci ON users (lower(username));
CREATE INDEX ix_movies_title ON movies USING gin (title gin_trgm_ops);
CREATE INDEX ix_movie_credits_person_id ON movie_credits (person_id, movie_id);
CREATE INDEX ix_movie_tags_tag_id ON movie_tags (tag_id, movie_id);
CREATE INDEX ix_external_reviews_movie_id ON external_reviews (movie_id, published_at DESC NULLS LAST);
CREATE INDEX ix_ratings_movie_id ON ratings (movie_id, stars);
CREATE INDEX ix_ratings_user_id ON ratings (user_id, created_at DESC);
CREATE INDEX ix_reviews_movie_id ON reviews (movie_id, created_at DESC);
CREATE INDEX ix_reviews_user_id ON reviews (user_id, created_at DESC);
CREATE INDEX ix_user_movie_status_user_id ON user_movie_status (user_id, status, updated_at DESC);
CREATE INDEX ix_user_movie_status_movie_id ON user_movie_status (movie_id);
CREATE INDEX ix_lists_user_id ON lists (user_id, created_at DESC);
CREATE INDEX ix_list_items_movie_id ON list_items (movie_id);
CREATE INDEX ix_review_likes_user_id ON review_likes (user_id);
CREATE INDEX ix_follows_followee_id ON follows (followee_id);

-- 禁止改署名，防止已有点赞因作者变更成为自赞。
CREATE FUNCTION guard_review_author() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.user_id IS DISTINCT FROM OLD.user_id THEN
        RAISE EXCEPTION '短评作者不可变更' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER reviews_author_guard
BEFORE UPDATE ON reviews
FOR EACH ROW EXECUTE FUNCTION guard_review_author();

CREATE FUNCTION guard_review_like() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    author_id bigint;
BEGIN
    IF NEW.review_id IS NULL THEN
        RETURN NEW; -- 交由 review_id 的 NOT NULL 约束处理。
    END IF;
    SELECT user_id INTO author_id
    FROM reviews WHERE id = NEW.review_id FOR KEY SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION '目标短评不存在（review_id=%）', NEW.review_id
            USING ERRCODE = '23503';
    END IF;
    IF NEW.user_id = author_id THEN
        RAISE EXCEPTION '不能给自己的短评点赞' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER review_likes_guard
BEFORE INSERT OR UPDATE ON review_likes
FOR EACH ROW EXECUTE FUNCTION guard_review_like();

CREATE FUNCTION touch_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := statement_timestamp();
    RETURN NEW;
END;
$$;

CREATE TRIGGER ratings_touch BEFORE UPDATE ON ratings
FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE TRIGGER reviews_touch BEFORE UPDATE ON reviews
FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE TRIGGER status_touch BEFORE UPDATE ON user_movie_status
FOR EACH ROW EXECUTE FUNCTION touch_updated_at();

CREATE VIEW v_movie_rating_stats AS
SELECT m.id AS movie_id,
       avg(r.stars) AS avg_rating,
       count(r.stars) AS rating_count,
       count(*) FILTER (WHERE r.stars = 1) AS star_1_count,
       count(*) FILTER (WHERE r.stars = 2) AS star_2_count,
       count(*) FILTER (WHERE r.stars = 3) AS star_3_count,
       count(*) FILTER (WHERE r.stars = 4) AS star_4_count,
       count(*) FILTER (WHERE r.stars = 5) AS star_5_count
FROM movies AS m
LEFT JOIN ratings AS r ON r.movie_id = m.id
GROUP BY m.id;

CREATE VIEW v_review_like_counts AS
SELECT r.id AS review_id, count(l.user_id) AS like_count
FROM reviews AS r
LEFT JOIN review_likes AS l ON l.review_id = r.id
GROUP BY r.id;

CREATE VIEW v_following_activity AS
SELECT f.follower_id AS viewer_id, r.user_id AS actor_id, r.movie_id,
       'rating'::text AS activity_type, r.created_at AS activity_at,
       r.stars, NULL::bigint AS review_id, NULL::text AS content
FROM follows AS f JOIN ratings AS r ON r.user_id = f.followee_id
UNION ALL
SELECT f.follower_id, c.user_id, c.movie_id,
       'review'::text, c.created_at,
       NULL::smallint, c.id, c.content
FROM follows AS f JOIN reviews AS c ON c.user_id = f.followee_id;

COMMIT;
