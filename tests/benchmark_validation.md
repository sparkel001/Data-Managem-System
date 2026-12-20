# FilmNote 第六阶段 · 数据库实验验收

2026-12-12 至 2026-12-13，Asia/Shanghai。实验编号 r1。**E1～E8 已完成，正式库 15 张表一致，回归无失败或跳过。** 性能对照的验收标准为数据、语义、控制条件与证据可核对。即使有索引时更慢，仍保留观测并说明。

[复现步骤](../benchmarks/README.md) · [分析和六张图](../docs/performance_analysis.md) · [全部对照](../benchmarks/results/r1/comparison.md) · [证据目录](../benchmarks/results/r1/)

## 1. 范围与环境

审查原始课程 PDF、[建表文件](../sql/schema.sql)、[典型 SQL](../sql/analysis_queries.sql)、[设计](../docs/database_design.md)、[查询说明](../docs/query_design.md)、[接口说明](../docs/api_design.md)和现有[数据库](database_validation.md)、[后端](README.md)、[前端](README.md)验收记录。以实际业务 SQL 为主，人员反查单独作为关系查询。没有改动正式业务代码、原始课程资料、索引定义或角色权限。

- 2026-12-12 21:37 建立实验环境，21:39 完成三档各自的装载检查。Windows 11 家庭版、Ryzen 7 H 260、31.29 GiB、D 盘 KIOXIA SSD。PostgreSQL 14.24、pg_trgm 1.6、Python 3.14.4、psycopg 3.3.10。[服务端参数](../benchmarks/results/r1/environment.json)和[硬件](../benchmarks/results/r1/hardware.json)分开存档。
- [初始化和生成器](../benchmarks/generate_data.py)先以只读事务记录正式库快照，检查同名性能库不存在，再通过本机管理员连接创建 new_douban_benchmark，仅在新库执行当前 schema.sql。性能库 [OID 为 39632](../benchmarks/results/r1/identity.json)。清理数据或改变索引前核对 current_database()、OID 和建表文件指纹。密码使用本机 libpq 凭据文件。
- 2026-12-13 继续时核对 L 档实际行数与 [15 个显式索引定义](../benchmarks/results/r1/definitions.json)，复用已有 E1～E6 证据。11:15:06～11:15:25 运行 E7、E8，11:24 运行完整回归和保护检查。合成数据保留在独立性能库，未复制数据目录。

## 2. 读实验与数据完整性

可执行输入见 [queries.py](../benchmarks/queries.py)、[实际 SQL 与参数](../benchmarks/results/r1/cases.json)和[执行程序](../benchmarks/run_benchmarks.py)。A 保留目标索引，B 在事务内仅移除非唯一目标索引。按 ABBA 顺序对目标表 ANALYZE，每批每样本 3 次预热、10 次正式 EXPLAIN ANALYZE。回滚后对照原定义。查询返回值另用普通执行的结果校验。表内时间均为 L 档服务端执行中位数，毫秒，顺序 A / B。

|编号|输入与预期|实测及判定|
|---|---|---|
|V01 · E1|种子 42，COPY 装载三档，要求实际数量达标，拒绝孤儿和非法互动|通过。电影 100 / 1,000 / 10,000，评分 1,000 / 10,000 / 100,000。每档 19 条外键、自赞与自关注的违规数全为 0。两张外部表均空。[15 表行数与耗时](../benchmarks/results/r1/dataset_manifest.json)|
|V02 · E2|片名 ILIKE，长词、单字、稀有词、全匹配、无匹配。对照命中总数、首页、计划|通过。依次命中 500、9,500、1、10,000、0。稀有词 0.0950 / 10.8345。单字两侧顺序扫描，20.5070 / 20.1360，未提速。[A](../benchmarks/results/r1/execution_plans/L_E2_rare_1.json) 与 [B](../benchmarks/results/r1/execution_plans/L_E2_rare_2.json)|
|V03 · E3|标签 1、2、任一 [2,3]、全部 [1,3]、人员 1。多对多不能重复返回影片|通过。分别命中 8,000、103、3,402、2,667、14 部。全量 ID 无重复，首页等于有序结果切片。人员反查 0.1330 / 3.2405。[多标签计划](../benchmarks/results/r1/execution_plans/L_E3_all_1.json)|
|V04 · E4|用户和电影各取 1、2 两个 ID，检查评分、状态、作者短评、电影短评及排序|通过。对应数量为 3,240 / 1、1,598 / 1、1,982 / 1、3,575 / 1。L 各查询都仍有排序。热门电影短评 65.9905 / 66.6165，[点赞侧聚合 50,000 组](../benchmarks/results/r1/execution_plans/L_E4_film1_1.json)|
|V05 · E5|电影 2 的评分依次为空、1 星、改 5 星、删除。核对当前均分、人数及各星人数。对照单片和两个榜单|通过。[S](../benchmarks/results/r1/view_S.json)、[M](../benchmarks/results/r1/view_M.json)、[L](../benchmarks/results/r1/view_L.json) 均为空、1、5、空，票数依次 0、1、1、0。L 按基础表复算 10,000 部，统计差异为 0。均分榜 84.6515 / 87.2765，目标索引未被采用|
|V06 · E6|三位查看者各关注 2 人、15 人、半数用户。与基础表首次发表时间逐行核对，并比较前两页|通过。L 的 54、419、72,396 条完整有序事件均相符。每页 20 条，offset 0 和 20 一致。大量关注 89.1170 / 89.2150。[结果摘要](../benchmarks/results/r1/verification.json)|
|V07 · 对照完整性|25 个样本 × 3 档，核对每批有序摘要、次数和计划，B 不允许采用目标索引|通过。75 组摘要一致。900 次预热、3,000 次正式，共 [3,900 行](../benchmarks/results/r1/raw_measurements.csv)。[300 份计划](../benchmarks/results/r1/execution_plans/)对应每批第一次正式测量。150 条[条件汇总](../benchmarks/results/r1/summary.csv)每条 n=20|

## 3. 事务与写入

[本轮实验代码](../benchmarks/transactions_writes.py)使用独立性能库。[原数据库并发证据](concurrency_run.log)只作历史对照。原 87 项数据库断言和 3 项并发断言未按本轮新增测试计数。

|编号|输入与预期|实测及判定|
|---|---|---|
|V08 · E7 首次写入冲突|重跑 [test_concurrent](test_backend.py)，每次两个请求。首次评分、点赞、关注只应有一个成功，同值修改可重复|通过。三个 POST 各返回 201 与 409，两个 PUT 均 200。人数、赞数、关注数各为 1。见[回归日志](../benchmarks/results/r1/regression.log)|
|V09 · E7 已有评分|用户 2、电影 -601。原有 1 星，A 改 3 星未提交，B 改 4 星。预期 B 等待 A，双方提交后仅 1 票|通过。PID 3360 的阻塞方为 25804。A 先提交，B 随后提交。均分 4，一至五星人数依序 [0,0,0,1,0]。见[事件序列](../benchmarks/results/r1/concurrency.json)|
|V10 · E7 整批回滚|同一事务先改成 2 星，再尝试插入 0 星。预期第二句违反 CHECK，前句同时撤销|通过。SQLSTATE 23514，约束 ratings_stars_check。回滚后仍为 4 星 1 票。已清理专用电影和关联评分|
|V11 · E8 存储|核对三种规模的 15 个显式索引及 15 张表|通过。各 45 条记录。[显式索引](../benchmarks/results/r1/index_sizes.csv)依次合计 472、2,824、25,224 KiB。[表级统计](../benchmarks/results/r1/tables.csv)含主文件、全部索引和总大小|
|V12 · E8 写入|每次新建带约束的普通副本，10,000 行基础上插入同一批 1,000 行并回滚，新增行摘要须相同|通过。[48 次](../benchmarks/results/r1/write.csv)新增摘要一致，含 8 次预热。写入 21.1300 / 13.9885。B 建 GIN 的客户端中位数 90.08765 ms，单列计时。[写入汇总](../benchmarks/results/r1/write_summary.csv)|

## 4. 回归、保护与证据复查

|编号|验收标准|实际结果|
|---|---|---|
|V13 · 测量复核|只用保存的原始记录再次生成图表和统计，不剔除峰值|通过。六张 SVG 与派生统计重建前后文件摘要相同。保留 [10 个超过组中位数两倍的峰值](../benchmarks/results/r1/peaks.csv)，没有据此推断物理 I/O|
|V14 · 回归|启用 ND_BROWSER，运行 pytest tests，核对日志和 JUnit|通过。40 个主测试及 15 个子测试，失败、错误、跳过均 0，用时 37.35 秒。1 条 Starlette TestClient 与 httpx 的既有弃用警告。[日志](../benchmarks/results/r1/regression.log) · [JUnit](../benchmarks/results/r1/regression.xml)|
|V15 · HTTP 和浏览器|实际启动回环 Uvicorn，检查页面资源、业务请求与脚本异常|通过。25 项 HTTP 200，OpenAPI 41 项均有 2xx。Playwright 使用 Edge 159.0.4402.55，1366 / 768 / 390 布局通过。读写流程 JS 异常各 0。日志包括预期 4xx 和主动中断请求后重试的用例|
|V16 · 正式库|对 new_douban_test 的 public 表按行 JSON 文本排序后计算 SHA-256，逐表核对数量及摘要，同时核对目录|通过。[前](../benchmarks/results/r1/before.json)与[后](../benchmarks/results/r1/after.json) 15/15 一致。[目录基线](../benchmarks/results/r1/catalog_before.json)和复查摘要相同。64 列、57 个约束、15 个显式索引、5 个触发器、3 个视图|
|V17 · 恢复与退出|性能库复查所有显式索引、L 行数、写入副本和查询结果，检查项目连接及服务|通过。15 个索引定义一致，bench_copy 不存在，25 个 L 查询有序摘要再次匹配。[复查记录](../benchmarks/results/r1/verification.json)中三个项目库的其他会话为 0。Uvicorn 测试线程退出，另查无残留 Python、pytest 或 Uvicorn 测试进程|

该实验时的正式库为《肖申克的救赎》（豆瓣 ID 1292052）1 部，人物及演职关联各 26，标签及关联各 2，外部评分快照 1，外部短评 5，其余表均为 0。集成回归使用原独立业务测试库和已有测试夹具，性能实验没有向该库导入合成负载。

2026-12-13 11:38:50 运行 `benchmarks/verify_results.py --recheck`。首轮复核的星级数组忽略零值位置，现改为固定五个位置逐项对照。复核输出 `rating_errors: 0`，10,000 部共 100,000 票，其中 1 部零票。其余结果也与原证据一致。该操作仅重新读取数据库和文件，保留 11:24 的原始验收 JSON。

未测试冷缓存、大规模并发压力、后台维护与持久提交总成本。未重新请求豆瓣、修改正式数据库设计或调整 API。实验的判断边界见[分析文档](../docs/performance_analysis.md)。
