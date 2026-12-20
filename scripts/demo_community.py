"""初始化或移除本机 FilmNote 的演示社区。用法见 scripts/demo_community.md。"""
import argparse
import base64
import hashlib
import json
import math
import os
import random
import re
import secrets
from collections import defaultdict
from datetime import timedelta as delta
from pathlib import Path

import psycopg
from argon2 import PasswordHasher
from psycopg import sql

if __package__:
    from .demo_notes import COMMENTS, SHELVES
else:
    from demo_notes import COMMENTS, SHELVES


ROOT = Path(__file__).resolve().parents[1]
def target(root):
    config = root / ".filmnote/config.json"
    require(config.is_file(), "请先从解压目录执行 setup.ps1 安装新库")
    cfg = json.loads(config.read_bytes())
    name = cfg["database"]
    require(re.fullmatch("[a-z][a-z0-9_]{0,48}", name)
            and name not in {"postgres", "template0", "template1", "new_douban_test",
                             "new_douban_api_test", "new_douban_benchmark"}
            and cfg["role"] == "fn_" + name and cfg["host"] in ("127.0.0.1", "localhost"),
            "目标不是本机独立安装库")
    return dict(host=cfg["host"], port=int(cfg["port"]), dbname=name)



PASSWORD = "FilmNoteDemo26"
PROFILES = {key: (name + "（演示）", set(tags.split()))
            for key, name, tags, *_ in SHELVES if name}
BUSINESS = {
    "users": "id", "ratings": "user_id", "reviews": "user_id",
    "user_movie_status": "user_id", "lists": "user_id",
    "list_items": "list_id IN (SELECT id FROM lists WHERE user_id = ANY(%s))",
    "follows": "follower_id", "review_likes": "user_id",
}
CATALOG = ("movies", "people", "movie_credits", "source_movie_stats", "external_reviews",
           "tags", "movie_tags", "enrichment.film", "enrichment.credit_name")
HASHER = PasswordHasher()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def salt_tag(key):
    # 普通注册生成的随机盐不带这个专用标记。每个演示密码还包含独立随机盐。
    return b"FilmNoteDemo1:" + key.encode() + b":"


def participants(conn):
    keys = list(PROFILES)
    return keys[:4] if conn.execute("SELECT count(*) FROM movies").fetchone()[0] == 1 else keys


def existing(conn):
    names = {"demo_" + key: key for key in participants(conn)}
    rows = conn.execute("""SELECT id,username,nickname,password_hash FROM users
                           WHERE lower(username)=ANY(%s)""", (list(names),)).fetchall()
    users = {}
    for uid, username, nickname, digest in rows:
        key = names.get(username)
        require(key and nickname == PROFILES[key][0], "存在同名非演示账号，已停止")
        encoded = digest.split("$")[-2]
        salt = base64.b64decode(encoded + "===")
        require(salt.startswith(salt_tag(key)) and HASHER.verify(digest, PASSWORD),
                "账号不属于本脚本，已停止")
        users[key] = uid
    require(not users or len(users) == len(names), "演示账号不完整，已停止以免误操作")
    return users


def fingerprint(conn, ids, demo=False):
    """逐表比较目录和原有业务行。只输出数量及摘要，不记录用户明文。"""
    result = {}
    for table in (list(BUSINESS) if demo else [*CATALOG, *BUSINESS]):
        if table.startswith("enrichment.") and not conn.execute(
                "SELECT to_regclass(%s)", (table,)).fetchone()[0]:
            continue
        query = sql.SQL("SELECT to_jsonb(t)::text FROM {} AS t").format(
            sql.Identifier(*table.split(".")))
        params = ()
        if table in BUSINESS:
            predicate = BUSINESS[table]
            if "%s" not in predicate:
                predicate += " = ANY(%s)"
            query += sql.SQL(" WHERE " + ("" if demo else "NOT ") + "(" + predicate + ")")
            params = (ids,)
        digest = hashlib.sha256()
        count = 0
        for row, in conn.execute(query + sql.SQL(' ORDER BY to_jsonb(t)::text COLLATE "C"'), params):
            digest.update(row.encode() + b"\n")
            count += 1
        result[table] = (count, digest.hexdigest())
    return result


def materials(films, keys):
    if len(films) == 1 and "肖申克的救赎" in films:
        title = "肖申克的救赎"
        picks = [("耐心的力量", "看看安迪怎样用一封封信改变图书馆。"),
                 ("值得重听的配乐", "听一听歌剧穿过围墙的那一刻。"),
                 ("雨中的电影", "留意雨声和雷声怎样改变画面节奏。"),
                 ("最好的搭档", "从瑞德的旁白里找一段长久的友情。")]
        return [(k, None, None, name, reason, title + "|" + reason)
                for k, (name, reason) in zip(keys, picks)], {title: COMMENTS[title]}
    require(len(films) == 250 and COMMENTS.keys() <= films.keys(), "未识别的片库，拒绝生成")
    return SHELVES, COMMENTS


def create(conn):
    rng = random.Random(20261218)
    now = conn.execute("SELECT now()").fetchone()[0]
    films = {title: (mid, votes, set(tags)) for mid, title, votes, tags in conn.execute("""
        SELECT m.id,m.title,s.vote_count,array_agg(t.name ORDER BY t.name)
        FROM movies m JOIN source_movie_stats s ON s.movie_id=m.id
        JOIN movie_tags mt ON mt.movie_id=m.id JOIN tags t ON mt.tag_id=t.id
        GROUP BY m.id,s.vote_count ORDER BY m.id""")}
    keys = participants(conn)
    shelves, remarks = materials(films, keys)
    users, featured, rows = {}, defaultdict(set), defaultdict(list)
    first_pick = {}
    for key in keys:
        nickname = PROFILES[key][0]
        users[key] = conn.execute("""INSERT INTO users(username,nickname,password_hash,created_at)
            VALUES (%s,%s,%s,%s) RETURNING id""",
            ("demo_" + key, nickname, HASHER.hash(PASSWORD, salt=salt_tag(key) + secrets.token_bytes(16)),
             now - delta(days=rng.randint(300, 520), minutes=rng.randrange(1440)))).fetchone()[0]
    for key, _, _, title, intro, notes in shelves:
        created = now - delta(days=rng.randint(30, 85), minutes=rng.randrange(1440))
        lid = conn.execute("""INSERT INTO lists(user_id,title,description,created_at)
            VALUES (%s,%s,%s,%s) RETURNING id""",
            (users[key], "【演示】" + title, intro, created)).fetchone()[0]
        for line in notes.strip().splitlines():
            movie, reason = line.split("|")
            require(movie in remarks and reason.strip(), "缺少片单电影或推荐语 " + movie)
            featured[movie].add(key)
            if key not in first_pick.values() and movie not in first_pick:
                first_pick[movie] = key
            rows["list_items"].append((lid, films[movie][0], reason,
                                       created + delta(minutes=rng.randint(5, 36000))))
    for i, key in enumerate(keys):
        others = [k for k in keys if k != key]
        following = {keys[(i+1) % len(keys)]}
        following.update(rng.sample(others, min(len(others), 10 if key == "lin" else rng.randint(3, 8))))
        for other in sorted(following):
            rows["follows"].append((users[key], users[other],
                                    now - delta(days=rng.randint(222, 285), minutes=rng.randrange(1440))))

    # 以片库热度影响入选人数。星级来自本站人物偏好和独立随机波动。
    bias = {k: rng.uniform(-0.55, 0.4) for k in keys}
    freq = {k: rng.uniform(0.55, 1.6) for k in keys}
    selected = defaultdict(dict)
    for title, comments in remarks.items():
        mid, votes, tags = films[title]
        quality = rng.gauss(3.72, 0.38)
        n = min(22, max(5, round(4 + 3.3 * math.log(votes / 150000) + rng.gauss(0, 2))))
        weight = {k: freq[k] * (1 + 0.6 * len(tags & PROFILES[k][1])) for k in keys}
        order = sorted(keys, key=lambda k: rng.expovariate(weight[k]))
        voters = sorted(featured[title]) + [k for k in order if k not in featured[title]]
        voters = voters[:max(n, len(featured[title]))]
        writers = rng.sample(voters, len(comments))
        if title in first_pick:
            owner = first_pick[title]
            writers = [owner] + [k for k in writers if k != owner]
        notes = dict(zip(writers, comments))
        if len(films) == 1:
            notes = dict(zip(keys, comments))
        for k in voters:
            score = round(rng.gauss(quality + bias[k] + 0.16 * len(tags & PROFILES[k][1]), 0.86))
            floor = 4 if k in featured[title] else 3 if k in notes else 1
            score = min(5, max(floor, score))
            if len(films) == 1:
                score = (5, 4, 4, 5)[keys.index(k)]
            selected[k][mid] = (score, notes.get(k), k in featured[title])

    # 按用户安排不重叠的观影日期，片单中的电影在建单前已看过。
    for key, uid in users.items():
        history = selected[key]
        choices = [mid for mid, _, _ in films.values() if mid not in history]
        rng.shuffle(choices)
        for _ in range(min(rng.randint(4, 10), max(0, len(choices)-4))):
            history[choices.pop()] = (None, None, False)
        early = [mid for mid, (_, _, featured_here) in history.items() if featured_here]
        dates = dict(zip(early, rng.sample(range(91, 218), len(early))))
        rest = [mid for mid in history if mid not in dates]
        recent = [mid for mid in rest if history[mid][1]]
        if recent and keys.index(key) % 2:
            mid = rng.choice(recent)
            dates[mid] = rng.choice([1, 1, 2, 3])
            rest.remove(mid)
        slots = [d for d in range(1, 218) if d not in dates.values()]
        dates.update(zip(rest, rng.sample(slots, len(rest))))
        for mid, (stars, note, _) in history.items():
            watched = (now - delta(days=dates[mid])).replace(hour=rng.choice([13, 16, 19, 20, 21, 22]),
                                                               minute=rng.randrange(60), second=rng.randrange(60),
                                                               microsecond=0)
            rows["user_movie_status"].append((uid, mid, "watched", watched))
            if not stars:
                continue
            rated = watched + delta(minutes=rng.randint(1, 29))
            rows["ratings"].append((uid, mid, stars, rated, rated))
            if note:
                posted = rated + delta(minutes=rng.randint(3, 130))
                rid = conn.execute("""INSERT INTO reviews(user_id,movie_id,content,created_at,updated_at)
                    VALUES (%s,%s,%s,%s,%s) RETURNING id""",
                    (uid, mid, "【演示】" + note, posted, posted)).fetchone()[0]
                fans = [u for u in users.values() if u != uid]
                likes = rng.choices([0, 1, 2, 3, 4, 5, 7], [12, 16, 25, 20, 14, 8, 5])[0]
                for fan in rng.sample(fans, min(likes, len(fans))):
                    lag = min((now - posted).total_seconds(), 21 * 86400)
                    rows["review_likes"].append((rid, fan, posted + delta(seconds=lag * rng.uniform(.01, .99))))
        for status, count in [("watching", rng.choice([1, 1, 2])), ("want_to_watch", rng.randint(6, 14))]:
            for _ in range(min(count, len(choices))):
                age = rng.randint(10, 3000 if status == "watching" else 85000)
                rows["user_movie_status"].append((uid, choices.pop(), status, now - delta(minutes=age)))
    for table, cols in {
        "ratings": "user_id,movie_id,stars,created_at,updated_at",
        "user_movie_status": "user_id,movie_id,status,updated_at",
        "review_likes": "review_id,user_id,created_at",
        "follows": "follower_id,followee_id,created_at",
        "list_items": "list_id,movie_id,recommendation,added_at",
    }.items():
        with conn.cursor() as cur:
            marks = ",".join(["%s"] * len(cols.split(",")))
            cur.executemany(f"INSERT INTO {table}({cols}) VALUES ({marks})", rows[table])
    return users


def check(conn, users):
    ids = list(users.values())
    require(ids, "未找到演示账号")
    def scalar(query, *params):
        return conn.execute(query, params).fetchone()[0]

    for label, query in {
        "评分与观影": """SELECT count(*) FROM ratings r JOIN users u ON r.user_id=u.id
            LEFT JOIN user_movie_status s USING(user_id,movie_id) WHERE r.user_id=ANY(%s)
            AND (s.status IS DISTINCT FROM 'watched' OR s.updated_at>r.created_at
            OR s.updated_at<u.created_at OR r.updated_at>now() OR r.created_at>r.updated_at)""",
        "观影时间": """SELECT count(*) FROM user_movie_status s JOIN users u ON s.user_id=u.id
            WHERE u.id=ANY(%s) AND s.updated_at NOT BETWEEN u.created_at AND now()""",
        "短评与评分": """SELECT count(*) FROM reviews c LEFT JOIN ratings r USING(user_id,movie_id)
            WHERE c.user_id=ANY(%s) AND (r.stars IS NULL OR c.created_at<r.created_at
            OR c.updated_at>now() OR c.created_at>c.updated_at OR NOT starts_with(c.content,'【演示】'))""",
        "点赞": """SELECT count(*) FROM review_likes l JOIN reviews c ON c.id=l.review_id
            JOIN users u ON u.id=l.user_id WHERE u.id=ANY(%s) AND (l.user_id=c.user_id
            OR l.created_at<=c.created_at OR l.created_at NOT BETWEEN u.created_at AND now())""",
        "关注": """SELECT count(*) FROM follows f JOIN users a ON a.id=f.follower_id
            JOIN users b ON b.id=f.followee_id WHERE a.id=ANY(%s) AND (a.id=b.id OR
            f.created_at NOT BETWEEN greatest(a.created_at,b.created_at) AND now())""",
        "片单": """SELECT count(*) FROM lists l LEFT JOIN list_items i ON l.id=i.list_id
            JOIN users u ON u.id=l.user_id LEFT JOIN user_movie_status s
            ON s.user_id=l.user_id AND s.movie_id=i.movie_id WHERE l.user_id=ANY(%s) AND
            (s.status IS DISTINCT FROM 'watched' OR s.updated_at>i.added_at
            OR l.created_at<u.created_at OR i.added_at NOT BETWEEN l.created_at AND now()
            OR coalesce(trim(i.recommendation),'')='' OR NOT starts_with(l.title,'【演示】'))""",
        "个人页面": """SELECT count(*) FROM users u WHERE id=ANY(%s) AND (
            (SELECT count(DISTINCT status) FROM user_movie_status WHERE user_id=u.id)<>least(3,(SELECT count(*) FROM movies))
            OR NOT EXISTS(SELECT FROM reviews WHERE user_id=u.id)
            OR NOT EXISTS(SELECT FROM lists WHERE user_id=u.id)
            OR NOT EXISTS(SELECT FROM follows WHERE followee_id=u.id)
            OR (SELECT count(DISTINCT activity_type) FROM v_following_activity WHERE viewer_id=u.id)<>2)""",
    }.items():
        require(not scalar(query, ids), label + "关联或时间异常")
    require(not scalar("""SELECT count(*) FROM v_movie_rating_stats s JOIN LATERAL
        (SELECT count(*) n, avg(stars) mean, array_agg(stars) a FROM ratings
        WHERE movie_id=s.movie_id) r ON true WHERE s.rating_count<>r.n OR s.avg_rating IS DISTINCT FROM r.mean
        OR ARRAY[s.star_1_count,s.star_2_count,s.star_3_count,s.star_4_count,s.star_5_count]
        <> ARRAY(SELECT coalesce(cardinality(array_positions(r.a,v::smallint)),0)::bigint FROM generate_series(1,5) v)"""), "评分统计不一致")
    require(not scalar("""SELECT count(*) FROM v_review_like_counts v WHERE like_count<>
        (SELECT count(*) FROM review_likes WHERE review_id=v.review_id)"""), "点赞统计不一致")
    counts = fingerprint(conn, ids, demo=True)
    stars = dict(conn.execute("SELECT stars,count(*) FROM ratings WHERE user_id=ANY(%s) GROUP BY 1 ORDER BY 1",
                              (ids,)).fetchall())
    films = scalar("SELECT count(DISTINCT movie_id) FROM ratings WHERE user_id=ANY(%s)", ids)
    size = scalar("SELECT count(*) FROM movies")
    require(films == {1: 1, 250: len(COMMENTS)}.get(size)
            and len(stars) >= {1: 2, 250: 5}[size], "星级或电影覆盖不完整")
    return {
        "demo": {k: v[0] for k, v in counts.items()}, "stars": stars, "demo_rated_movies": films,
        "all_unrated": scalar("SELECT count(*) FROM v_movie_rating_stats WHERE rating_count=0"),
        "statuses": dict(conn.execute("""SELECT status,count(*) FROM user_movie_status
             WHERE user_id=ANY(%s) GROUP BY 1""", (ids,)).fetchall()),
        "account": users["lin"], "feed": dict(conn.execute("""SELECT activity_type,count(*)
             FROM v_following_activity WHERE viewer_id=%s GROUP BY 1""", (users["lin"],)).fetchall()),
        "demo_sha256": hashlib.sha256(repr(counts).encode()).hexdigest(),
    }


def clean(conn, ids):
    # 防止 ON DELETE CASCADE 带走原有账号的关注或点赞。
    linked = conn.execute("""SELECT EXISTS(
        SELECT FROM follows WHERE (follower_id=ANY(%s))<>(followee_id=ANY(%s))
        UNION ALL SELECT FROM review_likes l JOIN reviews c ON c.id=l.review_id
        WHERE (l.user_id=ANY(%s))<>(c.user_id=ANY(%s)))""", (ids,)*4).fetchone()[0]
    require(not linked, "演示账号与其他账号之间存在关注或点赞，为保留这些关联已取消清理")
    conn.execute("DELETE FROM users WHERE id=ANY(%s)", (ids,))
    require(not existing(conn), "清理后仍有演示账号")


def run(conn, action):
    conn.execute("SET LOCAL search_path=pg_catalog,public")
    conn.execute("SET LOCAL TIME ZONE 'Asia/Shanghai'")
    conn.execute("SET LOCAL lock_timeout='5s'")
    if action == "verify":
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    else:
        conn.execute("LOCK TABLE " + ",".join(BUSINESS) + " IN SHARE ROW EXCLUSIVE MODE")
    users = existing(conn)
    before = fingerprint(conn, list(users.values()))
    result = {"action": action, "original": {k: v[0] for k, v in before.items()},
              "original_sha256": hashlib.sha256(repr(before).encode()).hexdigest()}
    if action in ("clean", "check-clean"):
        if users:
            clean(conn, list(users.values()))
            result["removed" if action == "clean" else "rollback_preview"] = len(users)
            users = {}
        else:
            result["removed"] = 0
    else:
        if action == "seed":
            result["created"] = not users
            if not users:
                users = create(conn)
        result.update(check(conn, users))
    require(fingerprint(conn, list(users.values())) == before, "原有记录发生变化，停止并回滚")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seed", "verify", "check-clean", "clean"))
    args = parser.parse_args()
    cfg = target(ROOT)
    with psycopg.connect(**cfg, user=os.getenv("PGUSER", "postgres"), connect_timeout=5) as db:
        require(db.info.dbname == cfg["dbname"], "数据库名称不符")
        with db.transaction(force_rollback=args.action == "check-clean"):
            report = run(db, args.action)
    print(json.dumps(report, ensure_ascii=False, indent=2))

