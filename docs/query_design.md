# 典型 SQL 查询设计

[查询脚本](../sql/analysis_queries.sql) 包含 15 条 PostgreSQL 参数化查询，覆盖 11 类业务需求。Q03/Q04 分别实现任一标签和全部标签；个人评分与状态、关注与粉丝各分为两条；Q15 单独展示豆瓣示例短评。

在部署了 schema 的数据库会话内加载脚本即可定义各 PREPARE 语句，再用 EXECUTE 传入参数。例如 `EXECUTE nd_search('关键词', 20, 0);`。预备语句作用于当前会话，重复加载可换新会话。这里仅给出调用设计。页长为正整数，偏移从 0 开始；调用方传入非 NULL 参数，标签数组不含 NULL，状态取字段字典中的合法代码。

| 编号 | 预备语句 | 输入（按位置） | 查询语义、去重与可用索引 |
| --- | --- | --- | --- |
| Q01 | `nd_search` | 关键词、页长、偏移 | 按字面匹配关键词，转义反斜杠、% 与 _。ix_movies_title 可加速 ILIKE；短词和宽匹配可能顺序扫描。 |
| Q02 | `nd_tag` | 标签 ID、页长、偏移 | ix_movie_tags_tag_id 从标签查电影，再按电影主键取片名。复合主键保证同片同标签只有一行。 |
| Q03 | `nd_any_tags` | 标签 ID 数组、页长、偏移 | 任一标签匹配即可。EXISTS 对每部电影最多返回一次；可用标签反向索引或 movie_tags 主键。空集合无命中。 |
| Q04 | `nd_all_tags` | 标签 ID 数组、页长、偏移 | 同时具有每一个指定标签才命中。双重 NOT EXISTS 用 movie_tags 主键查某片是否缺少某个标签。重复输入不影响结果；空集合表示无筛选，未知标签使结果为空。 |
| Q05 | `nd_detail` | 电影 ID | 按电影主键取详情。演职与标签各自先聚合，使用两张关联表的主键前缀及人员、标签主键。人员保留 ID 以区分同名，空集合返回空数组。快照按主键左连接；外部短评另见 Q15。 |
| Q06 | `nd_stats` | 电影 ID | 电影主键及 ix_ratings_movie_id 支持按片聚合。已有电影无票时均分 NULL，各项计数为零；不存在的电影没有结果行。 |
| Q07 | `nd_ranking` | 页长、偏移 | 按未舍入均分、人数、电影编号依次打破并列。实时整体聚合可能扫描 ratings 并排序；ix_ratings_movie_id 支持按片读取，电影主键用于取标题。 |
| Q08 | `nd_reviews` | 电影 ID、页长、偏移 | ix_reviews_movie_id 定位电影短评；用户主键取昵称，点赞视图按短评汇总后连接。review_likes 主键以 review_id 开头，零赞短评仍可见。 |
| Q09 | `nd_my_ratings` | 用户 ID、页长、偏移 | ix_ratings_user_id 按作者与发表时间检索；同一用户内 movie_id 唯一。 |
| Q10 | `nd_my_status` | 用户 ID、状态、页长、偏移 | ix_user_movie_status_user_id 按用户、状态、更新时间查记录。电影主键取标题。与评分分查可保留仅标记或仅评分的电影。 |
| Q11 | `nd_lists` | 创建者 ID、页长、偏移 | ix_lists_user_id 先分页选片单，再由 list_items 主键前缀查条目、电影主键取片名。空片单也返回，电影列为空；每个有条目的片单按条目展开。 |
| Q12 | `nd_following` | 用户 ID、页长、偏移 | follows 主键以 follower_id 开头。按目标用户主键取昵称，同向关系唯一。 |
| Q13 | `nd_fans` | 用户 ID、页长、偏移 | ix_follows_followee_id 支持反向查找，用户主键取粉丝昵称。关注与粉丝可能仍需按时间排序。 |
| Q14 | `nd_activity` | 当前登录用户 ID、页长、偏移 | follows 主键找关注对象；ix_ratings_user_id、ix_reviews_user_id 分别支持按作者与首次发表时间读取。UNION ALL 合并后可能仍需全局排序。类型与两类记录键共同消除同一时刻的并列。 |
| Q15 | `nd_external` | 电影 ID、页长、偏移 | ix_external_reviews_movie_id 以电影和原站发表时间检索示例，保留来源链接，与 Q08 的本站点赞分开展示。 |

分页的最后排序键区分同一结果集中的不同记录。Q11 以片单为分页单位，随后展开电影；Q14 中一条评分由作者和电影唯一确定，一条短评由 review_id 唯一确定。LIMIT/OFFSET 的稳定顺序针对同一数据快照，并发插入或删除可能改变下一页边界。表中列的是可用访问路径，具体计划和耗时须在导入真实数据后检查。


## Q05 评分快照

nd_detail 的评分投影新增 capture_precision、capture_date、capture_end 和 capture_year。captured_at 可空。以字段名读取；外部评分仍为一片至多一行，沿用 source_movie_stats 的主键，无新增排序和索引。已在独立库 PREPARE 全部 15 项，并实际查询 instant 和 date 两类电影。
