# FilmNote 后端 API

本地服务根地址为 `http://127.0.0.1:8000`。交互文档位于 [/docs](http://127.0.0.1:8000/docs)，字段类型、可空性和响应模型由 [/openapi.json](http://127.0.0.1:8000/openapi.json) 提供。共 31 个路径、45 个方法与路径组合，含统计及推荐。auth、catalog、interactions、community、web 五个模块分别提供 5、5、15、16、4 项。页面与本机媒体未计入。

## 调用约定

请求体为 JSON，拒绝未声明的请求体字段。路径中的 ID 为内部整数编号，豆瓣编号只用于来源标识。先注册后登录，将 access_token 填入 Swagger 的 Authorize 或发送 `Authorization: Bearer <token>`。令牌自签发起 7200 秒失效，退出撤销本次令牌。同一目录重启不延长有效期，账号删除或口令哈希变化后原令牌失效。会话由 PostgreSQL 管理，数据库不可用时返回 503。除电影目录外，列表分页默认 limit=20、offset=0，范围为 1～100 和非负整数。表内的“分页”指这两个查询参数。未标明的成功响应为 200；204 无正文。

错误格式为 `{"detail":"原因"}`。401 表示会话无效，403 表示已登录但没有所有权，404 表示资源或外键目标不存在，409 表示唯一键冲突，422 表示参数、CHECK 或自赞规则不满足。数据库异常按 SQLSTATE 映射 23503、23505、23514、23502，其余数据库错误以通用 503 响应。取消状态、评分、关注和点赞按当前账号与目标键幂等删除，已无记录也返回 204。

## 身份与记录

|方法与路径|认证|输入|返回与数据库逻辑|
|---|---|---|---|
|POST /auth/register|公开|username、password、nickname|201 Account。users 存 Argon2id 哈希，lower(username) 唯一索引防并发重复。|
|POST /auth/login|公开|username、password|Token，包含 access_token、expires_in、token_type。数据库按 lower 匹配，应用校验哈希。|
|POST /auth/logout|登录|当前令牌|204，删除当前会话，再次使用返回 401。|
|GET /me|登录|无|Account，含 id、昵称、注册时间与用户名。|
|GET /users/{user_id}|公开|用户 ID|Profile，仅 id、nickname、created_at。|
|GET /users/{user_id}/counts|公开|用户 ID|Counts，按 follows 两个方向计数，返回 following 和 followers。|
|GET /me/liked-reviews|登录|movie_id，正整数|本人对指定电影点过赞的本站短评 ID 数组，关联 review_likes 和 reviews。|
|GET /me/records|登录|无|Records，按当前用户分别查 ratings、user_movie_status、reviews 与点赞视图、lists，返回 ratings、statuses、reviews、lists 四组。|

用户名 1～64 字符且无空白，注册密码 8～128 个字符且须同时包含 A–Z 或 a–z 中的字母和 0–9 中的数字，登录沿用原长度限制，昵称和片单标题去首尾空白后 1～100 字符。用户身份取决于会话，目标用户 ID 只指定被查看或关注的人。登录失败响应不区分用户名或口令错误。

## 电影与榜单

|方法与路径|认证|输入|返回与数据库逻辑|
|---|---|---|---|
|GET /movies|公开|q、tag_id、match、movie_id、年份与评分区间、sort、分页|CatalogPage 或兼容模式下的 Movie 数组。关键词按下文匹配质量排序，EXISTS 或双重 NOT EXISTS 选择任一或全部标签。|
|GET /tags|公开|无|CatalogTag 数组，含 id、name、movie_count，按名称和编号排序。|
|GET /movies/{movie_id}|公开|电影 ID|Detail。在同一可重复读快照内分查 movies、movie_credits/people、movie_tags/tags、source_movie_stats、external_reviews、两个统计视图与 reviews，避免多值连接相乘。|
|GET /movies/{movie_id}/stats|公开|电影 ID|Stats，从 v_movie_rating_stats 返回 avg_rating、rating_count、star_1_count 至 star_5_count。零票均分为 null。|
|GET /rankings|公开|sort=average（默认）或 count、可选正整数 tag_id、分页|Ranked 数组。先按指定类型过滤，排除零票，按未舍入均分或人数降序、另一指标降序、movie_id 升序。|

组合查询示例为 `GET /movies?q=电影&tag_id=1&tag_id=2&match=all&limit=10`，默认 match=any。详情的 credits 用 credit_role 区分 director 和 actor。source_stats 存放豆瓣历史评分快照，external_reviews 仅存外部短评；local_stats、reviews 专用于本站，点赞接口只接受本站 reviews.id。

## 个人状态、评分与短评

|方法与路径|认证|输入|返回与数据库逻辑|
|---|---|---|---|
|GET /movies/{movie_id}/status|登录|电影 ID|Status，查询本人观影状态。|
|PUT /movies/{movie_id}/status|登录|status 为 want_to_watch、watching、watched 之一|Status，在 user_movie_status 按用户、电影复合键原子设置。|
|DELETE /movies/{movie_id}/status|登录|电影 ID|204，取消标记。|
|GET /movies/{movie_id}/rating|登录|电影 ID|Rating，返回本人星级与两种时间。|
|POST /movies/{movie_id}/rating|登录|stars，严格整数 1～5|201 Rating，ratings 首次写入；重复 409。|
|PUT /movies/{movie_id}/rating|登录|stars，严格整数 1～5|Rating，ON CONFLICT 更新当前星级，保留 created_at。|
|DELETE /movies/{movie_id}/rating|登录|电影 ID|204，撤销本人评分。|
|GET /movies/{movie_id}/reviews|公开|电影 ID、分页|Review 数组，按发表时间和短评 ID 倒序，连接 v_review_like_counts。|
|POST /movies/{movie_id}/reviews|登录|content|201 Review，当前用户为作者，初始 0 赞。|
|PATCH /reviews/{review_id}|作者|content|Review，行锁核对作者后仅改正文，触发器维护 updated_at。|
|DELETE /reviews/{review_id}|作者|短评 ID|204，删除短评并级联 review_likes。|
|GET /reviews/{review_id}/likes|公开|短评 ID|LikeCount，读取 v_review_like_counts。|
|POST /reviews/{review_id}/likes|登录|短评 ID|201 LikeCount，review_likes 联合主键防重，触发器拒绝自赞。|
|DELETE /reviews/{review_id}/likes|登录|短评 ID|204，取消本人的赞。|

短评正文为去首尾空白后的 1～2000 个字符。关系变化在请求事务成功提交后对后续查询可见。

## 片单

|方法与路径|认证|输入|返回与数据库逻辑|
|---|---|---|---|
|POST /lists|登录|title、可选 description|201 MovieList，创建者来自当前会话。|
|GET /lists|公开|可选 movie_id、分页|PublicList 数组，按创建时间倒序、编号升序。返回 MovieList 字段、作者昵称 nickname、部数 item_count 和首部电影 preview（id、title、release_year、source_id、poster_url），空片单的 preview 为 null。|
|GET /me/lists|登录|分页|本人 PublicList 数组，含作者、部数与首片预览。|
|GET /users/{user_id}/lists|公开|用户 ID、分页|按 lists.user_id 查 PublicList 数组，含作者、部数与首片预览，创建时间倒序，编号升序。|
|GET /lists/{list_id}|公开|片单 ID|ListDetail，含按 added_at 和电影 ID 排列的 items。每项还含本站均分 avg_rating 和评分人数 rating_count。空片单返回空数组。|
|PUT /lists/{list_id}|所有者|title、可选 description|MovieList，替换标题与描述，省略描述将清空。|
|DELETE /lists/{list_id}|所有者|片单 ID|204，级联 list_items，保留电影。|
|POST /lists/{list_id}/items|所有者|movie_id、可选 recommendation|201 Item，联合主键限制重复收录。|
|PATCH /lists/{list_id}/items/{movie_id}|所有者|recommendation，可为 null|Item，替换或清空推荐语。|
|DELETE /lists/{list_id}/items/{movie_id}|所有者|两个路径 ID|204，仅移除这一项。|

片单全部公开。描述和推荐语最多 2000 字符。修改和删除前使用 SELECT FOR UPDATE 锁定父片单，在同一事务核对所有权。

## 关注

|方法与路径|认证|输入|返回与数据库逻辑|
|---|---|---|---|
|POST /users/{user_id}/follow|登录|目标用户 ID|201 Profile，写 follows；同向重复 409，自关注 422。|
|DELETE /users/{user_id}/follow|登录|目标用户 ID|204，删除单向边。|
|GET /me/following|登录|分页|出向关注的 Profile 数组，按关注时间倒序和用户 ID 升序。|
|GET /me/followers|登录|分页|入向粉丝的 Profile 数组，顺序同上。|
|GET /public/activity|公开|可选 user_id、kind、分页|PublicActivity 数组，只含 actor_id、nickname、movie_id、activity_type、activity_at、stars、review_id、content。user_id 指定发表人，kind 可选 rating 或 review。按首次发表时间倒序，同一时间按作者、电影、类型、短评编号升序。|
|GET /me/activity|登录|分页|Activity 数组，按 v_following_activity.viewer_id 过滤当前登录账号，按 activity_at DESC、actor_id、movie_id、activity_type、review_id 排序。|

公开动态只合并本站评分和短评，个人观影标记、点赞关系、关注名单、个人统计及登录名均不返回。关注动态反映当前关注对象现有的评分与短评，含关注前发表的内容。activity_at 取 created_at，编辑只改变内容。删除或取消关注后相应记录移出动态。


## 评分与媒体

GET /movies/{movie_id} 的 source_stats 允许为空。存在时 captured_at 可为空，增加 capture_precision、capture_date、capture_end、capture_year，字段组合见数据库设计。日期精度返回 ISO 日期，不在浏览器中做时区换算。缺原站评论的电影只提供由用户主动打开的来源入口。GET /local-posters/{sid}.webp 是不进入 OpenAPI 的本机资源路径，核对访问来源、数字 ID、文件路径、配置和摘要后返回 image/webp；未启用或无匹配时返回 404。


## 目录分页与外部短评

首页使用 GET /movies?page=1&page_size=15。page 从 1 起，最大 100000000。page_size 默认 15，范围 1～100，首页固定 15。传任一参数即返回 items、total、page、page_size、pages，超出末页时定位末页；空结果 pages=0、page=1。参数越界或混用 limit/offset 返回 422。未传新参数时保留数组形状，limit 默认 15。其他模块分页不变。

q 的匹配范围见下文。支持多次 tag_id，match=any 或 all。同级同分时以标题、内部编号稳定排序。总数及单页使用同一可重复读快照和相同谓词。CatalogItem 增加 source_id、genres 和 source_score，标签按影片子查询聚合，避免关联重复。GET /tags 增加 movie_count。热门标签按电影覆盖量选取。

GET /movies/{movie_id} 的 external_reviews 限定当前电影，返回原始作者、正文、原站编号和可空 published_at，新增可空 published_raw。published_raw 直接取 external_reviews 的同名字段。原时间没有时区时只返回原文，不推断时区。reviews 只含本站用户短评。历史评论不参与点赞或关注动态。详见[本地验收](../tests/README.md)。

## 目录检索与注册校验

GET /movies 同时检索 title 和非空 original_title，核心表无别名列，默认库、正式库及历史版另查 enrichment.film.aliases 和 enrichment.credit_name.original_name。统一 NFKC、转小写并去除空白和常用标点。纯标点保留字面搜索。按原文相同、规范化相同、前缀、子串、pg_trgm 的 word_similarity、单次编辑排序。相似度分支要求至少五字符，查询不超过标题长度加一，相似度至少 0.62。短中文分支对含汉字的 3～12 字符查询允许一次增删改，三字查询只比较三至四字片名。每片取最佳字段，同级按相似度降序，再以标题和编号稳定排序。无关键词按标题和编号排序。列表和计数共用条件。

该实现针对本机 250 部影片。规范化表达式不能直接利用原片名的普通三元组索引，查询可能扫描目录。旧版 ILIKE 实验仅对应原 SQL。

POST /auth/register 校验失败时返回 422，密码错误统一提示“密码需不少于8位，且同时包含字母和数字。”。未新增修改或重置密码接口。Argon2id 哈希及旧登录验证保持不变。

## 组合筛选、统计与推荐

GET /movies 的 q 同时按规范化人员姓名包含匹配，先按电影编号去重。默认标题命中优先。重复 movie_id 最多 100 个供批量读取。year_min、year_max 和 score_min、score_max 均含端点，外部评分 0 至 10。sort 白名单为 default、high、low、new、old、votes、title，依次为相关性、评分降升序、年份降升序、评分人数降序、片名。最后以片名和编号打破并列。输入区间倒置返回 422。联想复用 page_size=6。

### GET /me/statistics

登录后返回 200 和 PersonalStatistics 对象。无有效会话返回 401。所有键均会返回。

|字段|JSON 类型|统计范围|
|---|---|---|
|watched、watching、wanted|整数|已看、在看、想看的当前影片数|
|rated、reviewed、lists|整数|个人评分、短评及片单数|
|mean|数值或 null|当前评分平均星级，至多两位小数|
|stars|对象或 null|键为星数的字符串，值为该星级的电影数，仅列出本人有评分的星级，例如 {"4":2}|
|genres|StatisticGroup 数组或 null|已看电影中数量最多的六个类型，每片可属于多个类型|
|months|StatisticGroup 数组或 null|按上海时区的最后标记月份统计当前状态，取最近十二个有记录的月份|
|favorites|Favorite 数组或 null|四星及以上的前六部，依次按星级降序、片名和编号升序|

StatisticGroup 包含字符串 name 和整数 n。月份名称格式为 YYYY-MM。Favorite 包含整数 id、字符串 title 和整数 stars。没有对应记录时，六项计数为 0，其余各项独立返回 null。

### GET /movies/{movie_id}/similar

公开接口。返回 200 和 SimilarMovie 数组，最多六项。没有候选时返回空数组，电影不存在返回 404。每项包含整数 id、release_year，字符串 title、reason，可空字符串 source_id、poster_url 及可空数值 source_score。reason 汇总同类型、同导演、共同演员等命中依据，分值及排序见[数据库设计](database_design.md#统计与推荐)。

## 结构化资料

电影详情返回可空字符串 region 和 runtime。有 enrichment 时，目录搜索还会匹配 PostgreSQL 中的外文署名和译名。无扩展的核心库保留片名、原名和人员姓名检索。

## 详情页的外部短评

默认安装导入 250 部真实电影及 500 条豆瓣短评，每部两条。352 条保留全文，148 条只取前 32 字并标注节选。外部评论的编号可能为空，时间按 published_raw 展示。外部评论仅供阅读，本站评论及点赞按本站编号管理。
