# FilmNote 电影评分与兴趣社区

## Windows 本地安装

默认片库含 250 部真实电影、2,750 个人物、2,892 条演职关联、27 个类型、740 条分类关联、250 条豆瓣历史评分快照及 500 条署名外部短评（每片两条）。扩展表含 250 条影片资料和 380 条外文署名。安装自动导入[随包资料](data/README.md)，无需另备电影文件。目录共 17 页，首页展示热门电影及最新公开动态。默认使用本地通用封面，不分发第三方海报。限课程内部评阅。

1. 解压到可写目录，在解压根目录打开 PowerShell。需要 Python 3.12、3.13 或 3.14 和 PostgreSQL 14（含 pg_trgm、psql、pg_isready）。启动 PostgreSQL，确保上述命令在 PATH 中。准备可用的 pip 源或本机离线 wheel 目录。无需私有电影文件、Node.js 或现有数据库。
2. 默认连接 127.0.0.1 端口 5432，管理用户 postgres。将认证信息保存在本机 `%APPDATA%\postgresql\pgpass.conf`，分别为维护库 postgres 和所选新库配置 `主机:端口:数据库:用户名:密码`。管理用户需有建库、建角色及安装扩展权限。不要把凭据放入项目。
3. 选择未使用的数据库名。安装会创建虚拟环境、安装运行依赖、建库建表、导入真实片库和社区记录、分配独立应用角色并检查连接。

~~~powershell
.\setup.ps1 -Database filmnote_final_course
.\verify.ps1
.\start.ps1
~~~

打开 http://127.0.0.1:8000 ，接口文档位于 [/docs](http://127.0.0.1:8000/docs)。Ctrl+C 停止。再次启动使用 start.bat 或 start.ps1。初始化可传 -Admin、-DbPort、-PgBin、-Python。已配置目录再次执行同一安装命令仅校验，不会换库或重放种子。请勿打包或共享 .filmnote。

浏览器在当前标签页的 sessionStorage 中保存令牌。PostgreSQL 的 login_sessions 保存令牌摘要、用户编号、签发时间、到期时间和身份校验值。重启服务后原会话在两小时期限内有效。退出立即撤销当前令牌，账号删除或密码哈希变化也会使令牌失效。

### 旧库升级

新建数据库无需迁移。升级已有安装时，先停止服务并做好备份，在恢复副本验证后再对目标库执行下列命令。把数据库名和应用角色替换为 .filmnote/config.json 中的 database 和 role，使用具备建表和授权权限的管理员。升级前的本地会话需重新登录。

~~~powershell
psql -X -U postgres -d filmnote_final_course -v ON_ERROR_STOP=1 -v app_role=fn_filmnote_final_course -f sql/migrations/011_login_sessions.sql
~~~

认证失败时检查 pgpass.conf 是否同时匹配维护库和新库。权限不足时检查管理角色的建库、建角色及扩展权限。依赖安装失败时核对解释器版本和 pip 源，修正后可重新运行安装命令。

## 另选真实样本或历史片库

每个模式从**另一份干净解压目录**启动，并为新库配置管理认证。下列命令任选一条，之后执行 verify.ps1 和 start.ps1。

~~~powershell
.\setup.ps1 -Database filmnote_final_sample -Seed data/samples/movie.json
.\setup.ps1 -Database filmnote_final_archive -Archive ..\private\external_datasets
~~~

- [单片清洗样本](data/samples/movie.json)包含《肖申克的救赎》的年份、导演和演员、类型、简介、9.7 分及 3,372,489 人的历史快照和两条署名短评。外部短评只供阅读。
- 历史模式需自备[三套固定输入](data/README.md)。它保留课程样本两条短评，增加 249 部历史电影，不批量导入外部评论。另可用 -Seed 指向具备使用条件的完整原片文件。作者本机正式库有 250 部电影和 1,250 条外部短评，不能用公开历史输入完整恢复。第三方海报库和私人快照不随包提供。

## 模拟社区与游客访问

默认片库安装后可直接登录。单片和历史模式初始均为零用户，确需演示时才在独立安装库运行下列命令。第一条也可用于清理后恢复演示社区，第二条用于核验。脚本沿用本机管理认证，默认 postgres，其他角色通过 PGUSER 指定。

~~~powershell
.\.venv\Scripts\python.exe scripts\demo_community.py seed
.\.venv\Scripts\python.exe scripts\demo_community.py verify
~~~

演示账号 demo_lin，密码 FilmNoteDemo26。密码公开，请勿存入私人信息。24 个演示账号为 229 部电影打出 2,164 票，21 部零票。另有 257 条本站短评、620 个赞、155 条关注、26 个片单、108 条收录及 2,581 条观影记录。见[初始化与清理说明](scripts/demo_community.md)。

游客可从片单、动态或电影页进入公开片单和影友主页，查看作者昵称、推荐语、评分与短评。登录后默认进入我的片单和关注动态，可切换至公开视图。个人观影记录、统计、关注名单和点赞关系仅本人可读。业务写入要求登录，片单和短评仅所有者可修改。

## 操作与核验

默认库可搜索“肖申克”“诺兰”“Tom Hanks”，按类型筛选并从详情进入相似电影。排行榜按类型切换均分或评分人数。用演示账号查看观影比例、评分分布和月份统计。可注册两个普通账号验证评分、点赞、关注和片单。单片模式搜索“肖申克”，该模式没有其他候选影片。

## 独立完整回归

在解压根目录运行。使用上面的 Python 环境，核心测试需 psql 和 PostgreSQL。测试不读取私人快照或现有业务库，自动创建两个随机命名的 PostgreSQL 库与受限角色，结束时清理本次创建的对象。管理员需要建库、建角色及安装 pg_trgm 的权限。默认连接本机 127.0.0.1 的 5432 端口，维护库和管理用户均为 postgres。可用 PGUSER、PGPORT 调整用户和端口。为管理用户配置匹配随机库名的 libpq 认证，例如在当前会话设置仅供测试使用的 PGPASSFILE，数据库字段使用 *。不要将认证文件放进项目。

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-backend.txt
.\.venv\Scripts\python.exe -m pytest -q -m "not browser and not database"
.\.venv\Scripts\python.exe -m pytest -q -m database
~~~

也可用 `python -m pytest -q -m "not browser"` 在上述虚拟环境一次运行两组。普通组包含真实 API 集成，仍需 PostgreSQL。数据库专项涵盖 SQL、事务、导入及数据校验。两组都无需 Node.js、Playwright 或浏览器。

浏览器组另需 Node.js、npm 和本机 Edge。requirements-browser.txt 包含前述 Python 依赖，package.json 固定 Node Playwright 版本。按实际路径设置 ND_EDGE，Node 可执行文件需在 PATH 中。以下末两条分别运行浏览器组和完整回归，任选一条。

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-browser.txt
npm install --no-package-lock
$env:ND_EDGE = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
.\.venv\Scripts\python.exe -m pytest -q -m browser
.\.venv\Scripts\python.exe -m pytest -q --junitxml=regression.xml
~~~

完整测试会实际运行浏览器、SQL 和接口用例。仅需离线检查清洗与采集逻辑时可单独执行下列命令。第二条命令只读取归档性能数据。

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_course_sample.py tests/test_snapshot.py tests/test_browser_capture.py tests/test_top250_supplement.py tests/test_historical.py tests/test_wikidata_batch.py
.\.venv\Scripts\python.exe benchmarks/check_archive.py
~~~

## 安装后端到端验收

仅在专用的一次性验收目录和新库运行。按上文完成安装及浏览器依赖配置，保留管理认证，数据库名须以 filmnote_final_ 开头。请勿预先注册账号或修改数据，先停止该目录的手动服务。脚本创建两个测试账号并跨进程检查有效会话与撤销，再校验重复初始化、三种身份的 Edge 权限和清理保护。最后会实际删除该验收库中的演示账号，仅保留两个测试账号。日常展示无需运行此脚本。单片模式将参数 250 改为 1，自备历史输入的安装使用 250 --archive，后者另需三套输入及 250 张小图。

~~~powershell
.\.venv\Scripts\python.exe tests/final_check.py 250
~~~

## 设计与证据

- [数据库设计](docs/database_design.md)与[关系图](docs/erd.png)说明基础模式 16 表 74 列和完整模式 18 表 81 列。全新库直接使用 sql/schema.sql，默认安装和历史模式在同一事务内增加 sql/archive_metadata.sql。旧库迁移脚本无需在新库执行。
- [接口](docs/api_design.md)共 31 个路径、45 个操作。[来源](docs/data_source.md)与[治理](docs/governance.md)区分初始数据和本站互动。
- [测试与验收](tests/README.md)、[性能证据](benchmarks/README.md)、[AI 使用日志](docs/ai_usage_log.md)、[课程报告](report/FilmNote_课程报告.pdf)。
