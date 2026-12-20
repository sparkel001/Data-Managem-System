# FilmNote 数据库设计

[关系图](erd.png)和[Mermaid 源文件](erd.mmd)列出全部关系。public 有 16 表、74 列、20 条外键、63 条约束和 17 个显式索引。默认库、正式库和历史库另有 enrichment 两表，合计 18 表、81 列和 22 条外键。单片样本只使用 public。

默认片库含 250 部真实电影、2,750 个人物、2,892 条演职关联、27 个类型、740 条分类关联、250 条豆瓣历史评分快照及 500 条署名外部短评（每片两条）。扩展表含 250 条影片资料和 380 条外文署名。默认在新库同一事务内导入 CSV 和模拟社区。24 个演示账号为 229 部电影打出 2,164 票，21 部零票。另有 257 条本站短评、620 个赞、155 条关注、26 个片单、108 条收录及 2,581 条观影记录。单片及自备历史输入初始无用户。已有配置重复安装只校验。


## 实体划分与关系

影片是目录中心，账号是互动主体。人员、标签、片单与影片均为多对多，分别通过 movie_credits、movie_tags、list_items 记录。职务、推荐语属于关系本身。用户与电影通过评分、短评、状态分别关联，三者可独立存在。用户拥有多个片单，可给多条短评点赞。关注用有向边表达，两个外键分别指向用户。

外部总分缺少本站逐人投票明细，量纲和人群均不同。原站署名也无法证明本站身份。单独保存快照和示例正文可避免重复计票、错误归属及外部内容进入点赞或动态。

## 字段与约束

PK 列按出现顺序组成一个主键。外键均引用所列父表的 id，删除动作逐列列出，更新采用 NO ACTION。无默认值的非空列由写入方提供。ER 图用 numeric 表示 numeric(4,2)。

### users · 用户

登录身份与口令摘要。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|id|bigint|是|—|是|`GENERATED ALWAYS AS IDENTITY`|用户编号|
|username|text|—|—|是|`CHECK (username ~ '^[^[:space:]]+$')`|登录名|
|nickname|text|—|—|是|`CHECK (nickname ~ '[^[:space:]]')`|昵称|
|password_hash|text|—|—|是|`CHECK (password_hash ~ '[^[:space:]]')`|加盐口令哈希|
|created_at|timestamptz|—|—|是|`DEFAULT CURRENT_TIMESTAMP`|注册时间|

### login_sessions · 登录会话

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|digest|bytea|是|—|是|长度 32 字节|数据库标识与随机令牌的 SHA-256 摘要|
|user_id|bigint|—|users.id CASCADE|是|—|所属账号|
|issued_at|bigint|—|—|是|—|签发时间，Unix 秒|
|expires_at|bigint|—|—|是|ck_session_lifetime|到期时间，介于签发时刻和其后 7200 秒之间|
|binding|bytea|—|—|是|长度 32 字节|用密码哈希对摘要、用户和起止时间计算的 HMAC 校验值|

一个账号能同时登录多个设备。每次登录创建独立记录，退出只删除对应行。服务器核验期限和当前账号的密码哈希，登录时清理过期记录。应用角色只获 SELECT、INSERT、DELETE。旧库使用[会话迁移](../sql/migrations/011_login_sessions.sql)。

### movies · 电影

全站共用的影片资料。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|id|bigint|是|—|是|`GENERATED ALWAYS AS IDENTITY`|电影编号|
|source_id|text|—|—|否|`UNIQUE`|豆瓣条目编号|
|title|text|—|—|是|`CHECK (title ~ '[^[:space:]]')`|片名|
|original_title|text|—|—|否|—|原名|
|release_year|integer|—|—|是|`CHECK (release_year BETWEEN 1 AND 9999)`|上映年份|
|synopsis|text|—|—|是|`CHECK (synopsis ~ '[^[:space:]]')`|简介|
|poster_url|text|—|—|否|—|海报地址|

### people · 人员

导演和演员可参与多部电影，同名人员可共存。导入时按已知豆瓣人物 ID 复用人员记录。缺失 ID 时可保留多条 NULL，姓名不能作为唯一身份依据。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|id|bigint|是|—|是|`GENERATED ALWAYS AS IDENTITY`|人员编号|
|name|text|—|—|是|`CHECK (name ~ '[^[:space:]]')`|姓名|
|source_person_id|text|—|—|否|`UNIQUE`|豆瓣人物 ID|

### movie_credits · 演职关系

同一人员可兼任多个职务。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|movie_id|bigint|是|movies.id CASCADE|是|—|电影|
|person_id|bigint|是|people.id RESTRICT|是|—|人员|
|credit_role|text|是|—|是|`CHECK (credit_role IN ('director', 'actor'))`|导演用 director，演员用 actor|
|billing_order|integer|—|—|否|`CHECK (billing_order > 0)`|署名顺序|

### tags · 标签

可重复用于不同电影的分类词。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|id|bigint|是|—|是|`GENERATED ALWAYS AS IDENTITY`|标签编号|
|name|text|—|—|是|`UNIQUE CHECK (name ~ '[^[:space:]]')`|标签名|

### movie_tags · 电影标签

将多值分类拆为可查询的关联行。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|movie_id|bigint|是|movies.id CASCADE|是|—|电影|
|tag_id|bigint|是|tags.id RESTRICT|是|—|标签|

### source_movie_stats · 豆瓣原始评分

每部电影至多一份外部快照，独立保留十分制。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|movie_id|bigint|是|movies.id CASCADE|是|—|电影|
|source_score|numeric(4,2)|—|—|否|`CHECK (source_score BETWEEN 0 AND 10)`|原站均分|
|vote_count|bigint|—|—|是|`CHECK (vote_count >= 0)`|原站评分人数|
|captured_at|timestamptz|—|—|否|有限时刻|仅 instant|
|capture_precision|text|—|—|是|默认 instant，ck_snapshot_precision|时间证据粒度|
|capture_date|date|—|—|否|date 或 range|采集日或起始日|
|capture_end|date|—|—|否|range|区间结束日|
|capture_year|integer|—|—|否|year，1～9999|采集年份|

表级 CHECK 包括 `vote_count > 0 OR source_score IS NULL` 及文末的 ck_snapshot_precision。

### external_reviews · 豆瓣示例短评

原站作者以文本展示，无本站账号关联。已知豆瓣短评 ID 在全表唯一，可据此识别重复导入。缺失 ID 时填 NULL，此时唯一约束无法判定是否重复。来源链接可供回查。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|id|bigint|是|—|是|`GENERATED ALWAYS AS IDENTITY`|示例编号|
|movie_id|bigint|—|movies.id CASCADE|是|—|电影|
|source_review_id|text|—|—|否|`UNIQUE`|豆瓣短评 ID|
|source_url|text|—|—|否|—|原站短评链接|
|author_name|text|—|—|否|—|来源署名|
|content|text|—|—|是|`CHECK (content ~ '[^[:space:]]')`|示例正文|
|published_at|timestamptz|—|—|否|—|有时区依据的发表时刻|
|published_raw|text|—|—|否|—|原页面时间原文，时区不明时只保存原文|

### ratings · 本站评分

每个用户与电影组合保留当前星级。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|user_id|bigint|是|users.id CASCADE|是|—|评分者|
|movie_id|bigint|是|movies.id CASCADE|是|—|电影|
|stars|smallint|—|—|是|`CHECK (stars BETWEEN 1 AND 5)`|星级|
|created_at|timestamptz|—|—|是|`DEFAULT CURRENT_TIMESTAMP`|首次评分时间|
|updated_at|timestamptz|—|—|是|`DEFAULT CURRENT_TIMESTAMP`|最近评分时间|

### reviews · 本站短评

每条短评独立编辑并接受点赞。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|id|bigint|是|—|是|`GENERATED ALWAYS AS IDENTITY`|短评编号|
|user_id|bigint|—|users.id CASCADE|是|—|作者|
|movie_id|bigint|—|movies.id CASCADE|是|—|电影|
|content|text|—|—|是|`CHECK (content ~ '[^[:space:]]')`|短评正文|
|created_at|timestamptz|—|—|是|`DEFAULT CURRENT_TIMESTAMP`|发表时间|
|updated_at|timestamptz|—|—|是|`DEFAULT CURRENT_TIMESTAMP`|最近编辑时间|

### user_movie_status · 观影状态

独立于评分和短评保存当前状态。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|user_id|bigint|是|users.id CASCADE|是|—|用户|
|movie_id|bigint|是|movies.id CASCADE|是|—|电影|
|status|text|—|—|是|`CHECK (status IN ('want_to_watch', 'watching', 'watched'))`|观影状态|
|updated_at|timestamptz|—|—|是|`DEFAULT CURRENT_TIMESTAMP`|最近标记时间|

### lists · 片单

保存片单所有者和描述，允许空片单。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|id|bigint|是|—|是|`GENERATED ALWAYS AS IDENTITY`|片单编号|
|user_id|bigint|—|users.id CASCADE|是|—|创建者|
|title|text|—|—|是|`CHECK (title ~ '[^[:space:]]')`|片单名|
|description|text|—|—|否|—|片单说明|
|created_at|timestamptz|—|—|是|`DEFAULT CURRENT_TIMESTAMP`|创建时间|

### list_items · 片单条目

电影可以出现在多个片单。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|list_id|bigint|是|lists.id CASCADE|是|—|所属片单|
|movie_id|bigint|是|movies.id CASCADE|是|—|收录电影|
|recommendation|text|—|—|否|—|推荐语|
|added_at|timestamptz|—|—|是|`DEFAULT CURRENT_TIMESTAMP`|加入时间|

### review_likes · 短评点赞

每行表示仍有效的一次赞。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|review_id|bigint|是|reviews.id CASCADE|是|—|目标短评|
|user_id|bigint|是|users.id CASCADE|是|—|点赞者|
|created_at|timestamptz|—|—|是|`DEFAULT CURRENT_TIMESTAMP`|点赞时间|

### follows · 关注

有方向的用户自关联，互关对应两行。

|字段|类型|PK|外键及 ON DELETE|非空|默认值或约束|含义|
|---|---|---|---|---|---|---|
|follower_id|bigint|是|users.id CASCADE|是|—|关注者|
|followee_id|bigint|是|users.id CASCADE|是|—|被关注者|
|created_at|timestamptz|—|—|是|`DEFAULT CURRENT_TIMESTAMP`|关注时间|

表级 CHECK 约束为 `follower_id <> followee_id`。

## 索引与访问路径

主键和 UNIQUE 自动生成 B-tree 索引。关联表主键的首列可用于查电影的标签和人员、片单内容、短评获赞及关注列表，无需同列再建索引。外键不会自动建立子表索引。下表列出额外索引。

|索引名|表与键|用途|
|---|---|---|
|ix_login_sessions_user|login_sessions (user_id)|按账号定位会话，支持级联删除|
|ix_login_sessions_expiry|login_sessions (expires_at)|按到期时间清理记录|
|uq_users_username_ci|`users (lower(username))`|登录与注册按小写比较，保留原始拼写|
|ix_movies_title|`movies USING gin (title gin_trgm_ops)`|Q01 原片名 ILIKE 可用，当前规范化查询不直接使用该索引|
|ix_movie_credits_person_id|`movie_credits (person_id, movie_id)`|按人员查作品|
|ix_movie_tags_tag_id|`movie_tags (tag_id, movie_id)`|按标签筛选电影|
|ix_external_reviews_movie_id|`external_reviews (movie_id, published_at DESC NULLS LAST)`|详情页分开展示原站短评|
|ix_ratings_movie_id|`ratings (movie_id, stars)`|按电影统计星级|
|ix_ratings_user_id|`ratings (user_id, created_at DESC)`|个人评分和关注动态|
|ix_reviews_movie_id|`reviews (movie_id, created_at DESC)`|按电影查看最新短评|
|ix_reviews_user_id|`reviews (user_id, created_at DESC)`|作者近期短评与动态|
|ix_user_movie_status_user_id|`user_movie_status (user_id, status, updated_at DESC)`|按状态查看个人记录|
|ix_user_movie_status_movie_id|`user_movie_status (movie_id)`|电影删除时定位标记|
|ix_lists_user_id|`lists (user_id, created_at DESC)`|个人片单|
|ix_list_items_movie_id|`list_items (movie_id)`|反查收录片单|
|ix_review_likes_user_id|`review_likes (user_id)`|个人点赞及账号清理|
|ix_follows_followee_id|`follows (followee_id)`|反查粉丝及账号清理|

## 完整性与删除策略

- 登录使用 lower(username) 与 lower(输入值) 比较，大小写映射遵循数据库区域设置。用户名禁止空白，昵称可以重名。正文正则要求至少一个非空白字符。数据库保存密码哈希，哈希算法和身份核验由应用负责。
- ratings、user_movie_status、list_items、review_likes、follows 的复合主键分别防止重复评分、并存多个状态、重复收录、重复点赞及重复关注。关注表另行排除自环。状态 want_to_watch、watching、watched 依次对应想看、在看、看过。
- 普通 CHECK 无法直接读取另一表的作者。review_likes_guard 在插入或更新时调用 guard_review_like，对非空 review_id 查找目标短评并加 FOR KEY SHARE 锁。查无记录时显式抛出外键异常（SQLSTATE 23503），作者相同时抛出检查约束异常（23514）。空 review_id 交由 NOT NULL 约束处理。reviews_author_guard 调用 guard_review_author 禁止换作者。身份与操作权限仍须由应用从登录上下文确认。
- ratings_touch、reviews_touch、status_touch 在更新前调用 touch_updated_at，将更新时间设为语句开始时间。创建时间默认取事务开始时间。
- 删除账号会级联移除其评分、短评、标记、片单、点赞和双向关联的关注行。删除短评同时删除所有收到的赞。删除片单只清理条目，保留电影。取消点赞或关注只删除对应关系。
- 硬删除电影将清理该片的演职关系、标签关联、外部资料、评分、短评及其点赞、状态和片单条目，保留人员、标签、账号和片单。此操作会丢失互动数据，应限于管理维护。仍被引用的人员与标签采用 RESTRICT，先解除关联再删。所有级联均由父到子。
- 来源编号可为空，已知时唯一。来源快照允许均分缺失，零票时均分必须为空。原站总人数只作展示，不能据此推算本站星级分布。

## 视图与查询口径

三个普通视图按查询所见的事务快照计算，无需刷新。movies 不保存平均分或人数。

### v_movie_rating_stats

按 movie_id 从 movies 左连接 ratings。avg_rating 是原始星级的 numeric 均值，rating_count 统计非空星级。star_1_count 至 star_5_count 用 FILTER 分档，计数均为 bigint。联合主键保证一票一人。新增一票人数加一，改星仅改变均值和档位，删除最后一票后均值为 NULL、六项计数均为零。高分榜查询使用以下排序，展示时再舍入。

```sql
SELECT movie_id, avg_rating, rating_count
FROM v_movie_rating_stats
WHERE rating_count > 0
ORDER BY avg_rating DESC, rating_count DESC, movie_id ASC;
```

### v_review_like_counts

按 review_id 从 reviews 左连接 review_likes。like_count 为非空点赞者编号数量，类型 bigint。无赞时仍返回该短评，取消最后一赞后归零。

### v_following_activity

按 follows.followee_id 分别连接 ratings 和 reviews，再用 UNION ALL 合并，避免同一作者的评分和短评相乘。viewer_id 为关注者，actor_id 为作者，movie_id 标明电影。activity_type 为 rating 或 review，activity_at 在两个分支分别取 ratings.created_at 和 reviews.created_at，表示该记录首次发表的时刻。updated_at 表示最近修改时刻。课程要求查看“最近发表”的内容，因此修改旧评分或短评只更新展示内容，不会让记录重新进入近期动态的顶部；删除后重新发表形成新记录。评分行提供 stars，短评行提供 review_id、content，另一类字段置 NULL。

查询须将 viewer_id 限定为当前登录用户，再按 activity_at DESC、actor_id、movie_id、activity_type、review_id 排序并分页。视图反映当前关系和现存记录，包含关注前发布的内容，不保存历史版本。

## 数据库规范化与冗余控制

**第一范式（1NF）。** 在本项目的查询粒度下，每列保存一个值。将电影的多个标签、多个职务及名单中的多部电影分别写入 movie_tags、movie_credits、list_items，每条关联可以单独检查外键、删除或去重。简介、短评和推荐语按一段文本使用。详情查询临时聚合出数组，底表仍逐行保存关系。

**第二范式（2NF）。** 下表检查所有复合主键。仅凭某一个成员无法确定对应的非键属性。

| 关联表 | 候选键（此处为主键） | 完全依赖的依据 |
| --- | --- | --- |
| movie_tags | movie_id, tag_id | 只有两个键列，关系本身即事实。 |
| movie_credits | movie_id, person_id, credit_role | billing_order 表示某人以该职务在该片中的署名次序，兼任导演、演员时可各有次序。 |
| ratings | user_id, movie_id | 星级、首次评分和最后修改时间属于该用户对该片的评分。 |
| user_movie_status | user_id, movie_id | 当前状态和标记时间随用户及电影而变。 |
| list_items | list_id, movie_id | 推荐语和加入时间属于该次收录。同片在不同片单可有不同推荐语。 |
| review_likes | review_id, user_id | 时间属于该用户对该条短评的赞。 |
| follows | follower_id, followee_id | 时间属于该方向的关注，反向关注可发生在不同时间。 |

**第三范式（3NF）与权衡。** movie_credits 只存人员键，姓名及来源编号由 people 保存；在关联行抄写姓名会使一次更名涉及多部电影。评分行同理通过电影键取得片名，通过用户键取得昵称。外部十分制评分是采集时观察到的汇总，本站一至五星评分的粒度是用户与电影，两种事实的决定因素不同。原站短评署名只是来源文本，无法据此推导本站账号。电影平均分、人数与短评赞数可由现存互动行决定，用普通视图聚合避免第二份数值失去同步，代价是读榜单时要聚合排序。

可空来源 ID 只保证已知值唯一，不能作为覆盖所有行的候选键。快照选择以 movie_id 为主键，仅保存最新一次采集；如果要表达历史，决定一条观察记录所需的键也会改变。上述判断基于当前业务语义，不能从列类型或表数量单独推出。

## 事务处理与并发控制

下列 SQL 展示 PUT 评分、POST 点赞和关注的语义，应用通过驱动绑定参数，编号在每条语句内独立。默认 READ COMMITTED 配合唯一索引、行锁和外键即可处理这些写入。会话身份决定 user_id。应用在写入时验证资源归属，例如编辑短评须同时限定短评编号和登录用户编号；数据库负责行级数据完整性。

```sql
INSERT INTO ratings (user_id, movie_id, stars) VALUES ($1, $2, $3)
ON CONFLICT (user_id, movie_id) DO UPDATE SET stars = EXCLUDED.stars
RETURNING stars, created_at, updated_at;

INSERT INTO review_likes (review_id, user_id) VALUES ($1, $2);
DELETE FROM review_likes WHERE review_id = $1 AND user_id = $2;

INSERT INTO follows (follower_id, followee_id) VALUES ($1, $2);
DELETE FROM follows WHERE follower_id = $1 AND followee_id = $2;

UPDATE reviews SET content = $3 WHERE id = $1 AND user_id = $2;
```

POST 新增评分只执行 INSERT，重复返回 409。同一用户对同片的两个 PUT 评分请求在同一唯一键上协调，后执行更新者的星级成为当前值，人数仍为一。不同用户可各自评分。更新分支保留 created_at，触发器维护 updated_at。点赞与关注的两个并发新增最多落一行；重复键触发 23505，应用回滚并返回 409。非法自赞、自关注或无效外键仍报错。取消操作按完整键删除，重复执行影响零行即已达到目标。并发的新增与撤销以实际写入顺序决定最终状态。

**批量事务示例（独立 SQL）。** 实际 API 将创建片单和添加单项分为两个请求，各自提交。以下演示批量 SQL 的事务边界。 同一连接开启事务，将 RETURNING 返回的新片单 ID 绑定为第二条语句的 $1，电影编号数组绑定为 $2。任何电影不存在、数组含重复编号或其他写入失败时回滚整笔事务，不留下半成品。空数组表示建立空片单。

```sql
BEGIN;
INSERT INTO lists (user_id, title, description) VALUES ($1, $2, $3) RETURNING id;
INSERT INTO list_items (list_id, movie_id)
SELECT $1, movie_id FROM unnest($2::bigint[]) AS requested(movie_id);
COMMIT;
-- 失败分支由调用方执行 ROLLBACK。
```

**删除边界。** 删除单个父行和其级联在同一事务生效。删除短评、片单可用 `DELETE FROM reviews WHERE id = $1 AND user_id = $2`、`DELETE FROM lists WHERE id = $1 AND user_id = $2` 限定所有者。管理员删除电影前应核对电影 ID 和受影响互动，账号注销需确认当前身份。所有 19 条外键的方向与动作见字段字典；其中 17 条 CASCADE、2 条 RESTRICT。账号删除还会经本人的短评清理他人给出的赞，经片单清理其收录条目；电影删除也会从其他人的片单移除该片。导入批次中缺少旧影片不应触发硬删除。管理操作如需多步确认关联数量和执行删除，应考虑并发写入，先锁定目标父行，检查后在同一事务完成。

## 来源追溯与重复导入

默认安装在空库导入九个 CSV，先校验文件摘要和行数，再校准身份序列。已有配置只读核验。下列语句说明单片导入时如何复用来源编号、保留已有字段和处理快照。

```sql
INSERT INTO movies (source_id, title, release_year, synopsis, original_title, poster_url)
VALUES ($1, $2, $3, $4, $5, $6)
ON CONFLICT (source_id) DO UPDATE SET
    title = EXCLUDED.title, release_year = EXCLUDED.release_year,
    synopsis = EXCLUDED.synopsis,
    original_title = COALESCE(EXCLUDED.original_title, movies.original_title),
    poster_url = COALESCE(EXCLUDED.poster_url, movies.poster_url)
RETURNING id;

INSERT INTO external_reviews (movie_id, source_review_id, source_url, author_name, content, published_at, published_raw)
VALUES ($1, $2, $3, $4, $5, $6, $7)
ON CONFLICT (source_review_id) DO NOTHING;

INSERT INTO source_movie_stats (movie_id, source_score, vote_count, captured_at)
VALUES ($1, $2, $3, $4)
ON CONFLICT (movie_id) DO UPDATE SET
    source_score = EXCLUDED.source_score, vote_count = EXCLUDED.vote_count,
    captured_at = EXCLUDED.captured_at
WHERE EXCLUDED.captured_at > source_movie_stats.captured_at;
```

遇到同一短评编号指向不同电影时回滚。缺失编号的 NULL 不参与唯一性判断，不能只凭同名或正文判定重复。

精确快照只有在新时刻更晚时才更新，其他精度见时间字段规则。目录导入与本站投票、短评和点赞分开处理。


## 部署前提

在空库执行 [schema.sql](../sql/schema.sql)，需要 PostgreSQL 14 和 pg_trgm。约束与事务用例见[数据库验证](../tests/database_validation.md)。

## 索引与统计视图的实测依据

在独立性能库的 10,000 部合成电影、100,000 条评分上，对照保留和临时移除目标性能索引时的服务端执行时间。以下为每种条件 20 次的中位数，单位为毫秒。详见[性能分析](performance_analysis.md)、[三档完整对照](../benchmarks/results/r1/comparison.md)及[验收记录](../tests/benchmark_validation.md)。

|访问路径|保留 / 移除|实测对设计的影响|
|---|---:|---|
|片名只命中 1 部|0.0950 / 10.8345|GIN 位图扫描先缩小范围，堆扫描复核。单字命中 9,500 部时两侧均顺序扫描，未提速|
|按人员反查电影|0.1330 / 3.2405|以 person_id 开头的反向索引可做 Index Only Scan。以 movie_id 开头的主键仍承担正向查询和去重|
|冷门电影单片统计|0.0350 / 6.4570|按 movie_id 过滤后用索引中的 stars 统计。v_movie_rating_stats 实时反映增改删，不需维护冗余均分|
|全站均分榜|84.6515 / 87.2765|两侧均顺序扫描评分表，再哈希聚合。目标索引未被使用，不能据此认定它改善全站排名|
|关注 2 人的动态|0.1445 / 7.2580|两条用户时间索引配合关注关系定位记录。关注 2,500 人时，两个条件都转为哈希连接与并行排序，比值仅 1.001×|

性能实验时的 15 个显式索引共 25,224 KiB，其中片名 GIN 占 4,592 KiB。等量副本插入同一批 1,000 行，保留 GIN 增加 7.1415 ms，未计提交及后续维护。主键、唯一约束和用户名大小写唯一索引承担完整性职责，实验始终保留。已有评分并发修改后仍为一票，后续非法评分使整笔事务回滚。

个人页跨状态查询没有限定复合索引中间的 status，密集样本仍使用主键并排序。热门电影短评即使用到电影索引，点赞视图仍聚合 50,000 组。后续可分别测按状态过滤、先取短评页再聚合点赞，须保留稳定次序与零赞短评。单机固定种子、暖缓存和首屏查询的证据不足以据此删改正式索引。本轮保留原设计。


## 评分与短评时间迁移

[快照迁移](../sql/migrations/009_snapshot_precision.sql)允许 captured_at 为空，以四列补充时间精度和日期。原有精确时刻保持不变。timestamptz 不保存原时区名，输入时须注明偏移。

|capture_precision|必须赋值|其余时间列|
|---|---|---|
|instant|captured_at 有限时刻|NULL|
|date|capture_date 单日|NULL|
|year|capture_year 在 1～9999|NULL|
|range|capture_date、capture_end，结束日晚于起日，两端包含|NULL|
|unknown|无|全部 NULL|

date 字段限定公元 1 到 9999 年。没有快照时无行，已有评分但缺时间时写 unknown。历史日期不创建午夜值。旧的精确时间更新条件仅在双方都是时刻且新值更晚时成立，跨精度不会因 NULL 比较而自动覆盖；课程批次遇到同来源电影直接跳过，连同关联表一起保护。Q05 继续按 movie_id 主键连接单条快照，未新增时间筛选、索引或视图。三个统计视图仍忽略外部评分。应用以 SQLAlchemy 2.x 参数化文本及 Pydantic Source 读取，无单独映射 ORM 实体。

[短评时间迁移](../sql/migrations/010_review_time.sql)增加 published_raw。回填时逐条核对电影来源编号、短评编号、作者及正文。

## 统计与推荐

评分、状态、短评与片单分别聚合，避免连接放大计数。已看影片按类型分别计数。月份为上海时区下当前状态的最后更新时间，取最近十二个有记录的月份。高分列表取四星以上前六。推荐按共享类型每项 3 分、共享导演每人 5 分、共享演员每人 2 分且最多 4 分累加。同分以外部分降序和编号升序排序。人员只按 ID 匹配，正式库 2892 条署名对应 2750 个人物，推荐可匹配共同导演和演员。复用关联双向索引。性能证据见 [补充对照](../benchmarks/release.md)。

## 人物归并

结构未变。可信编号复用，空编号限同片重放，见 [治理记录](governance.md)。


## 正式库与历史资料扩展

[扩展定义](../sql/archive_metadata.sql)在默认及历史版安装中与主表一起提交。正式库从经过验证的恢复副本迁移，原表保留。两张表分别与主体形成一对零或一的关系。无扩展的核心库跳过译名及外文署名检索。

|表与字段|类型|约束与含义|
|---|---|---|
|film.movie_id|bigint|非空主键，外键指向 public.movies.id|
|film.region、film.runtime|text，各一列|可空，地区与片长原文，不推断数值或统一地区编码|
|film.aliases|text[]|非空，条目译名候选，空数组表示未取得，仅用于关键字检索|
|film.release_date_raw|text|可空，来源发行日期原文，可能含多个地区，区别于展示年份|
|credit_name.person_id|bigint|非空主键，外键指向 public.people.id|
|credit_name.original_name|text|非空且去除首尾空格后非空，来源中明确出现的外文署名|

~~~mermaid
erDiagram
    movies ||--o| film : movie_id
    people ||--o| credit_name : person_id
~~~

外键均为 ON DELETE CASCADE，随主体删除。应用角色只有扩展模式使用及两表读取权限。原始多值译名保留在单条文献记录内，检索时 unnest，不承担身份唯一性。两表按主键关联，未为小规模子串扫描另建索引。双语署名、来源电影编号、职务及顺序组成归并证据，按已核对批次摘要重放，批次不符则回滚。外部快照未给出全部人物编号，不以中文同名推断身份。
