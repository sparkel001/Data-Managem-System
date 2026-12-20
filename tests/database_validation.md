# 历史验证口径

以下为迁移前的 64 列记录，现行核心表 74 列及完整库 81 列见 [独立环境](final_evidence/archive.log)。现行复测入口为 [test_sql.py](test_sql.py)，仅使用自动创建的隔离库。

# FilmNote PostgreSQL 约束与查询验证

**2026-12-11 17:28（上海）**。主脚本 87/87 项断言通过，其中功能、视图、事务及删除 31 项，预备查询 56 项。独立双会话并发测试 3/3 项通过。没有观察到需要修改数据库设计的错误。

|运行条件|实测记录|
|---|---|
|数据库与身份|Windows 64 位，PostgreSQL 14.24，127.0.0.1:5432/new_douban_test，postgres，public；psql 14.24，通过 PGPASSFILE 认证|
|建表来源|沿用 [schema_execution.log](schema_execution.log) 已完成的部署，本次读取系统目录并执行测试|
|执行文件|[事务验证 SQL](database_validation.sql) 使用 psql 的相对路径指令载入 [15 条 PREPARE](../sql/analysis_queries.sql)|
|原始证据|[主会话输出与五份 EXPLAIN](database_run_20261211_172820.log)、[双连接脚本](scripts/concurrency_validation.py)、[并发输出](concurrency_run.log)|
|安全边界|主脚本显式负数 ID，不取应用序列值；REPEATABLE READ 事务结束 ROLLBACK，回读夹具用户和电影各 0 行。并发测试的单独清理记录见后文。|

## 系统目录核验

实际读取 pg_class、pg_attribute、pg_constraint、pg_index、pg_trigger、pg_views 和 pg_extension。逐表比较字段名称及类型、主键列、唯一约束列、外键目标与删除动作，并核对显式索引名。完整索引定义和约束表达式保存在原始日志 CATALOG 行。

|项目|预期|实际|结论|
|---|---:|---:|---|
|表|15|15|通过|
|字段|64|64|通过|
|主键|15|15|通过|
|外键|19|19|通过|
|CHECK|19|19|通过|
|UNIQUE 约束|4|4|通过|
|显式索引|15|15|通过|
|用户触发器|5|5|通过|
|视图|3|3|通过|
|pg_trgm|1.6|1.6|通过|

索引共 34 个，其中约束自带 19 个，显式创建 15 个。20 个唯一索引由 15 个主键索引、4 个 UNIQUE 索引和独立表达式唯一索引 uq_users_username_ci 组成。四个 UNIQUE 约束分别在 movies.source_id、people.source_person_id、external_reviews.source_review_id、tags.name 上。

|表|字段数|实际主键|外键及 ON DELETE|
|---|---:|---|---|
|tags|2|PRIMARY KEY (id)|—|
|lists|5|PRIMARY KEY (id)|FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE|
|users|5|PRIMARY KEY (id)|—|
|movies|7|PRIMARY KEY (id)|—|
|people|3|PRIMARY KEY (id)|—|
|follows|3|PRIMARY KEY (follower_id, followee_id)|FOREIGN KEY (followee_id) REFERENCES users(id) ON DELETE CASCADE<br>FOREIGN KEY (follower_id) REFERENCES users(id) ON DELETE CASCADE|
|ratings|5|PRIMARY KEY (user_id, movie_id)|FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE<br>FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE|
|reviews|6|PRIMARY KEY (id)|FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE<br>FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE|
|list_items|4|PRIMARY KEY (list_id, movie_id)|FOREIGN KEY (list_id) REFERENCES lists(id) ON DELETE CASCADE<br>FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE|
|movie_tags|2|PRIMARY KEY (movie_id, tag_id)|FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE<br>FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE RESTRICT|
|review_likes|3|PRIMARY KEY (review_id, user_id)|FOREIGN KEY (review_id) REFERENCES reviews(id) ON DELETE CASCADE<br>FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE|
|movie_credits|4|PRIMARY KEY (movie_id, person_id, credit_role)|FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE<br>FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE RESTRICT|
|external_reviews|7|PRIMARY KEY (id)|FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE|
|user_movie_status|4|PRIMARY KEY (user_id, movie_id)|FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE<br>FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE|
|source_movie_stats|4|PRIMARY KEY (movie_id)|FOREIGN KEY (movie_id) REFERENCES movies(id) ON DELETE CASCADE|

两条 RESTRICT 分别保护被引用的人员和标签，其余 17 条为 CASCADE。实际触发器为 ratings_touch、review_likes_guard、reviews_author_guard、reviews_touch、status_touch。实际视图为 v_following_activity、v_movie_rating_stats、v_review_like_counts。

## 功能、视图、事务与删除

夹具用户 -11 至 -15，电影 -21 至 -24，短评 -51/-52。电影 -21 初始收到 1～5 星各一票。V00～V03 的数组顺序为均分、人数、1～5 星人数；D01～D04 数组的每个位置对应链接所示 SELECT 中依次出现的子表或保留行。A01/A02 在 UTC 下核对发表时间到微秒，并以完整事件序列作比较。下表 SQL 链接指向执行语句，测试输入及前置写入位于相邻语句中。

|编号|目的|执行 SQL|预期|实测及错误消息|结果|
|---|---|---|---|---|---|
|U01|创建五个独立测试用户|[第 63 行](database_validation.sql#L63)|`5`|`5`|通过|
|C01|用户名大小写冲突|[第 64 行](database_validation.sql#L64)|`"23505"`|`"23505"` · duplicate key value violates unique constraint "uq_users_username_ci"|通过|
|V00|零票电影仍出现|[第 65 行](database_validation.sql#L65)|`[null,0,0,0,0,0,0]`|`[null,0,0,0,0,0,0]`|通过|
|V01|每个星级各一人|[第 67 行](database_validation.sql#L67)|`[3,5,1,1,1,1,1]`|`[3,5,1,1,1,1,1]`|通过|
|C02|重复评分|[第 68 行](database_validation.sql#L68)|`"23505"`|`"23505"` · duplicate key value violates unique constraint "ratings_pkey"|通过|
|C03|星级越界|[第 69 行](database_validation.sql#L69)|`"23514"`|`"23514"` · new row for relation "ratings" violates check constraint "ratings_stars_check"|通过|
|C04|星级越界|[第 70 行](database_validation.sql#L70)|`"23514"`|`"23514"` · new row for relation "ratings" violates check constraint "ratings_stars_check"|通过|
|A01|首次发表时间及顺序|[第 73 行](database_validation.sql#L73)|`[["rating",-22,null,"2020-01-04 00:00:00.000000"],["review",-21,-52,"2020-01-03 00:00:00.000000"],["review",-21,-51,"2020-01-02 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"]]`|`[["rating",-22,null,"2020-01-04 00:00:00.000000"],["review",-21,-52,"2020-01-03 00:00:00.000000"],["review",-21,-51,"2020-01-02 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"]]`|通过|
|V02|原子改分后人数与分布|[第 75 行](database_validation.sql#L75)|`[3.8,5,0,1,1,1,2]`|`[3.8,5,0,1,1,1,2]`|通过|
|A02|编辑旧评分与短评后，逐条时间及顺序不变|[第 77 行](database_validation.sql#L77)|`[["rating",-22,null,"2020-01-04 00:00:00.000000"],["review",-21,-52,"2020-01-03 00:00:00.000000"],["review",-21,-51,"2020-01-02 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"]]`|`[["rating",-22,null,"2020-01-04 00:00:00.000000"],["review",-21,-52,"2020-01-03 00:00:00.000000"],["review",-21,-51,"2020-01-02 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"],["rating",-21,null,"2020-01-01 00:00:00.000000"]]`|通过|
|A03|动态展示编辑后的评分与正文|[第 78 行](database_validation.sql#L78)|`[5,"edited review"]`|`[5,"edited review"]`|通过|
|V03|删分后人数与分布|[第 80 行](database_validation.sql#L80)|`[3.5,4,0,1,1,1,1]`|`[3.5,4,0,1,1,1,1]`|通过|
|C05|重复点赞|[第 82 行](database_validation.sql#L82)|`"23505"`|`"23505"` · duplicate key value violates unique constraint "review_likes_pkey"|通过|
|C06|自赞|[第 83 行](database_validation.sql#L83)|`"23514"`|`"23514"` · 不能给自己的短评点赞|通过|
|C07|目标短评不存在|[第 84 行](database_validation.sql#L84)|`"23503"`|`"23503"` · 目标短评不存在（review_id=-9999）|通过|
|C08|重复关注|[第 85 行](database_validation.sql#L85)|`"23505"`|`"23505"` · duplicate key value violates unique constraint "follows_pkey"|通过|
|C09|自关注|[第 86 行](database_validation.sql#L86)|`"23514"`|`"23514"` · new row for relation "follows" violates check constraint "follows_check"|通过|
|C10|非法观影状态|[第 87 行](database_validation.sql#L87)|`"23514"`|`"23514"` · new row for relation "user_movie_status" violates check constraint "user_movie_status_status_check"|通过|
|C11|电影外键缺失|[第 88 行](database_validation.sql#L88)|`"23503"`|`"23503"` · insert or update on table "ratings" violates foreign key constraint "ratings_movie_id_fkey"|通过|
|C12|引用中人员禁止删除|[第 89 行](database_validation.sql#L89)|`"23503"`|`"23503"` · update or delete on table "people" violates foreign key constraint "movie_credits_person_id_fkey" on table "movie_credits"|通过|
|C13|引用中标签禁止删除|[第 90 行](database_validation.sql#L90)|`"23503"`|`"23503"` · update or delete on table "tags" violates foreign key constraint "movie_tags_tag_id_fkey" on table "movie_tags"|通过|
|V04|重复添加点赞保持一赞|[第 92 行](database_validation.sql#L92)|`1`|`1`|通过|
|V05|取消最后一赞并重复取消|[第 95 行](database_validation.sql#L95)|`0`|`0`|通过|
|T01|重复关注与撤销后的关系数|[第 100 行](database_validation.sql#L100)|`0`|`0`|通过|
|T02|批次无效电影|[第 104 行](database_validation.sql#L104)|`"23503"`|`"23503"` · insert or update on table "list_items" violates foreign key constraint "list_items_movie_id_fkey"|通过|
|T03|批次回滚无残留片单|[第 106 行](database_validation.sql#L106)|`0`|`0`|通过|
|V06|两位用户点赞|[第 220 行](database_validation.sql#L220)|`2`|`2`|通过|
|D01|短评删除后的从属行及保留行|[第 223 行](database_validation.sql#L223)|`[0,1]`|`[0,1]`|通过|
|D02|片单删除后的从属行及保留行|[第 227 行](database_validation.sql#L227)|`[0,2]`|`[0,2]`|通过|
|D03|电影删除后的从属行及保留行|[第 231 行](database_validation.sql#L231)|`[0,0,0,0,0,0,0,0,0,1,1,1]`|`[0,0,0,0,0,0,0,0,0,1,1,1]`|通过|
|D04|用户删除后的从属行及保留行|[第 238 行](database_validation.sql#L238)|`[0,0,0,0,0,0,0,0,1,1]`|`[0,0,0,0,0,0,0,0,1,1]`|通过|

## 15 条原始查询

每条查询都先 PREPARE，再从 pg_prepared_statements 核对参数数量和类型。调用实参如下，完整结果断言核对业务列与行序；P1/P2 分别以 LIMIT 1、OFFSET 0/1 检查相邻两页。Q11 的分页单位为片单，第二页包含同一片单的两部电影。Q05、Q06 为单电影查询。比较结果来自数据库实际执行后的输出。

|编号与调用|实测参数类型（依次）|预期结果投影|实际结果投影|分页|结果|
|---|---|---|---|---|---|
|Q01 `EXECUTE nd_search('ndv%_1211',100,0)`|text, integer, integer|`[-24,-23,-22,-21]`|`[-24,-23,-22,-21]`|两页通过|通过|
|Q02 `EXECUTE nd_tag(-41,100,0)`|bigint, integer, integer|`[-23,-22,-21]`|`[-23,-22,-21]`|两页通过|通过|
|Q03 `EXECUTE nd_any_tags(ARRAY[-42,-41,-41]::bigint[],100,0)`|bigint[], integer, integer|`[-23,-22,-21]`|`[-23,-22,-21]`|两页通过|通过|
|Q04 `EXECUTE nd_all_tags(ARRAY[-42,-41,-41]::bigint[],100,0)`|bigint[], integer, integer|`[-22,-21]`|`[-22,-21]`|两页通过|通过|
|Q05 `EXECUTE nd_detail(-21)`|bigint|`[[-21,[{"id":-31,"name":"fixture person"}],[{"id":-31,"name":"fixture person"}],["ndv_tag_a","ndv_tag_b"],8.5,100]]`|`[[-21,[{"id":-31,"name":"fixture person"}],[{"id":-31,"name":"fixture person"}],["ndv_tag_a","ndv_tag_b"],8.5,100]]`|单行|通过|
|Q06 `EXECUTE nd_stats(-21)`|bigint|`[[-21,3.5,4,0,1,1,1,1]]`|`[[-21,3.5,4,0,1,1,1,1]]`|单行|通过|
|Q07 `EXECUTE nd_ranking(100,0)`|integer, integer|`[[-21,3.5,4],[-24,3,2],[-23,3,1],[-22,3,1]]`|`[[-21,3.5,4],[-24,3,2],[-23,3,1],[-22,3,1]]`|两页通过|通过|
|Q08 `EXECUTE nd_reviews(-21,100,0)`|bigint, integer, integer|`[[-52,"new review",0],[-51,"edited review",0]]`|`[[-52,"new review",0],[-51,"edited review",0]]`|两页通过|通过|
|Q09 `EXECUTE nd_my_ratings(-11,100,0)`|bigint, integer, integer|`[[-22,3],[-21,5]]`|`[[-22,3],[-21,5]]`|两页通过|通过|
|Q10 `EXECUTE nd_my_status(-11,'watched',100,0)`|bigint, text, integer, integer|`[-22,-21]`|`[-22,-21]`|两页通过|通过|
|Q11 `EXECUTE nd_lists(-11,100,0)`|bigint, integer, integer|`[[-72,null],[-71,-22],[-71,-21]]`|`[[-72,null],[-71,-22],[-71,-21]]`|两页通过|通过|
|Q12 `EXECUTE nd_following(-12,100,0)`|bigint, integer, integer|`[-13,-11]`|`[-13,-11]`|两页通过|通过|
|Q13 `EXECUTE nd_fans(-11,100,0)`|bigint, integer, integer|`[-13,-12]`|`[-13,-12]`|两页通过|通过|
|Q14 `EXECUTE nd_activity(-12,100,0)`|bigint, integer, integer|`[[-11,-22,"rating",null],[-11,-21,"review",-52],[-11,-21,"review",-51],[-13,-21,"rating",null],[-11,-21,"rating",null]]`|`[[-11,-22,"rating",null],[-11,-21,"review",-52],[-11,-21,"review",-51],[-13,-21,"rating",null],[-11,-21,"rating",null]]`|两页通过|通过|
|Q15 `EXECUTE nd_external(-21,100,0)`|bigint, integer, integer|`[[-62,"external-b"],[-61,"external-a"]]`|`[[-62,"external-b"],[-61,"external-a"]]`|两页通过|通过|

Q03 的重复输入标签没有产生重复电影，Q04 只返回同时有两个标签的两部电影。Q05 用兼任导演和演员的一人、两个标签检查多表连接；每种职务各一人，电影只有一行。Q07 故意构造均分相同且票数也可能相同的电影，次级排序结果符合预期。Q14 验证首次发表时间优先及同一时刻多作者的稳定顺序。上述分页结果针对同一事务快照。

## 双连接并发

两个 psql 后端会话 PID 分别为 28596、38640。为使两连接可见，先提交专属用户 -8001/-8002、电影 -8001、短评 -8001。每项先由 A 写入并保持事务开放，B 发送同键写入。A 实查 pg_blocking_pids 确认自己阻塞 B 后提交；B 查询事务内结果再回滚。三项实测均观察到等待，最后仅按专属 ID 和标记删除夹具。清理后用户、电影、短评残留计数为 0/0/0。

|编号|输入与执行 SQL|预期|实际|结果|
|---|---|---|---|---|
|CC01|A 写 2 星，B 写 5 星，均 ON CONFLICT DO UPDATE|B 更新一行，评分人数仍为 1|B 返回 5，行数 1，星级 5|通过|
|CC02|两会话为同一短评点赞，ON CONFLICT DO NOTHING|B 无新增行，赞数 1|B RETURNING 为空，行数 1|通过|
|CC03|两会话写同向关注，ON CONFLICT DO NOTHING|B 无新增行，关注关系 1 条|B RETURNING 为空，行数 1|通过|

## 执行计划与测量边界

已对 Q01、Q02、Q07、Q08、Q14 执行 EXPLAIN (COSTS OFF) EXECUTE，计划逐行保存在主会话日志 PLANS 段。本轮未执行 EXPLAIN ANALYZE、大规模负载、跨快照分页或长时间压力测试。夹具规模下的计划不提供性能提升比例。

**失败项目清单为空。** 唯一性冲突 23505、CHECK 或自赞异常 23514、外键缺失及 RESTRICT 拒删 23503 均为测试预期；消息原文见功能表。
