# 性能证据阅读说明

首选从根目录运行 python benchmarks/check_archive.py，仅读取归档。下文为第六阶段实验环境与命令，包含当时专用的库、角色及私有快照依赖。历史全量回归和在线 recheck 需要对应时期的外部输入与数据库，不能直接对独立安装库执行。新部署核心表采用 69 列，完整库采用 76 列，历史测量采用 64 列。

# FilmNote PostgreSQL 实验复现

本目录只涉及第六阶段。原始结果在 [results/r1](results/r1/) 中，可直接阅读[性能分析](../docs/performance_analysis.md)、[三档全部对照](results/r1/comparison.md)和[验收记录](../tests/benchmark_validation.md)。

## 离线复核

在 P2 根目录执行以下命令即可用 Python 标准库重算统计、核对每批首份正式计划并生成 SVG，无需连接数据库。默认读取 config.json 的 run，也可直接指定已有结果目录。

```powershell
.\.venv\Scripts\python.exe benchmarks/plot_results.py benchmarks/results/r1
```

程序只重建 summary.csv、write_summary.csv、peaks.csv、comparison.md 和 figures。保留原始 CSV、JSON 和回归日志，不手填计时。应输出 3,900 行观测、75 组结果一致和 10 个峰值标记。重新绘制 r1 已核实逐文件 SHA-256 不变。

## 本机只读复验

保留原两库、r1 结果和现有项目环境时，可验证原有证据与当前数据库是否仍一致。下面的命令不生成新数据、不重新计时、不重写验收文件。它重读正式库 15 表、性能库目录和 L 行数，逐星复算评分，复核动态与 25 个查询，对照已有回归日志和 OpenAPI。如果后续正常使用改变过正式库，快照差异会使检查停止。

```powershell
.\.venv\Scripts\python.exe benchmarks/verify_results.py --recheck
```

## 在新环境重跑

本机已留存 r1 和独立性能库中的 L 档样本。重跑请使用尚无同名性能库的本地 PostgreSQL 实例，并在新的项目副本中将 config.json 的 run 改成未用的字母数字编号，如 r2。脚本拒绝覆盖已有实验目录和同名数据库，没有删库命令。保持当前机器数据不变时，使用上面的离线复核即可。

1. 按[项目说明](../README.md)准备本地 PostgreSQL、开发库、集成测试库、示例电影、现有应用角色与 .venv。本次实测 PostgreSQL 14.24、pg_trgm 1.6、Python 3.14.4、psycopg 3.3.10。管理员使用本地 libpq 密码文件，需具备建库和安装扩展能力。不要将密码、密码文件或数据库目录提交到项目。
2. 所有命令从 P2 根目录串行运行。默认服务器为 127.0.0.1:5432。不要用 Python 的 -O 参数关闭断言。配置的 S、M、L 顺序固定，六个整数依次为电影、用户、评分、短评、点赞和关注数。种子为 42，复现 r1 时保持六项规模和 Python 版本相同。程序检查样本空间边界。判读图表时应使用配置与清单中的实际规模。
3. generate_data.py 主程序先对 new_douban_test 创建只读行摘要和目录快照，用管理员在该连接执行 CREATE DATABASE，再仅对新建的 new_douban_benchmark 执行当前 sql/schema.sql。运行 run_benchmarks.py 时才分档调用生成函数。对新库的写操作会核对 current_database()、初始数据库 OID 和建表脚本指纹。若核验不符，停止并检查本机配置。identity.json 的 schema 字段是对建表文件十六进制文本作 JSON 编码后的摘要，verification.json 另存原始文件字节的 SHA-256。
4. 每轮从空的专用库起步，换档时只清理性能库的业务表，最后保留 L。读对照在可回滚事务内操作性能索引，写对照每次单独创建带约束的普通表副本，回滚清理。E7 使用专属负 ID，并在完成时清理该条测试记录。不要把性能库用作日常应用或数据导入目标。

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python benchmarks/generate_data.py
if ($LASTEXITCODE) { throw 'setup failed' }
& ./benchmarks/hardware.ps1
& $python benchmarks/run_benchmarks.py
if ($LASTEXITCODE) { throw 'E1-E6 failed' }
& $python benchmarks/transactions_writes.py
if ($LASTEXITCODE) { throw 'E7-E8 failed' }
& $python benchmarks/plot_results.py
if ($LASTEXITCODE) { throw 'analysis failed' }
```

hardware.ps1 通过本机 Windows CIM 记录 CPU、物理内存与 PostgreSQL 数据盘。在其他平台按实记录可得信息。实验不重启 PostgreSQL，不清缓存，不修改系统配置。换机器、变更排序规则或数据分布后，执行计划和数值可能变化。

## 原项目回归与保护核验

需要 Node 能解析 playwright，并有 Edge。若 Node 或模块在其他位置，设置 ND_NODE、NODE_PATH。完整运行必须设置 ND_BROWSER，否则浏览器业务测试会跳过。若未安装浏览器工具，请如实记录该限制。下例使用 PowerShell 7，当前目录仍为 P2。

```powershell
$env:ND_BROWSER = '1'
$env:ND_EDGE = (Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe')
$env:ND_EVIDENCE = ''
$run = (Get-Content -Raw benchmarks/config.json | ConvertFrom-Json).run
$out = "benchmarks/results/$run"
if ((Test-Path "$out/regression.xml") -or (Test-Path "$out/regression.log")) { throw 'Evidence exists' }
& ./.venv/Scripts/python.exe -m pytest tests -s -v --tb=short --junitxml="$out/regression.xml" 2>&1 | Tee-Object -FilePath "$out/regression.log"
if ($LASTEXITCODE) { throw 'Regression failed' }
& ./.venv/Scripts/python.exe benchmarks/verify_results.py
```

verify_results.py 对照正式库快照、目录和性能库索引，复核大规模评分分布与动态顺序，重查 25 组结果摘要，并将浏览器成功请求与 OpenAPI 比对。原有前端回归自行启停回环 Uvicorn，写入使用独立业务测试库，性能实验从未向该库注入负载。

## 证据说明

|路径（相对 results/r1）|口径|
|---|---|
|environment.json、hardware.json、identity.json|配置、版本、时间、物理硬件和库身份|
|before.json、after.json、catalog_before.json、verification.json|正式库行数、内容摘要、目录定义、恢复检查与回归覆盖|
|dataset_manifest.json、tables.csv、index_sizes.csv、definitions.json|实际行数、完整性、表和索引字节、原始显式索引定义|
|cases.json|语句、位置参数、对照索引名|
|raw_measurements.csv|iteration 为 -2、-1、0 时预热，1～10 为正式记录。batch 1、4 为 A，2、3 为 B。ms 为服务端 Execution Time，planning_ms 单独记录。hit 和 read 取根节点，避免对子树重复计数|
|execution_plans/|每个规模、样本和批次只留第一份正式计划，如 L_E2_rare_1.json。共 300 个文件，便于比较两个 A 批次的计划差异。其他各次记录节点、索引和排序摘要|
|summary.csv、peaks.csv、comparison.md、figures/|150 个条件的统计、峰值定位、75 组中位数比值和六张图。sd_ms 为样本标准差。matched_or_returned 对片名、关联、电影短评和动态为分页前总数，其他为实际输出行数。target_uses 为 20 次内至少用到一个目标索引的次数|
|view_S.json、view_M.json、view_L.json|每档评分视图四步结果，列顺序同 schema.sql|
|concurrency.json|两连接事件、阻塞方、提交结果、错误及回滚核验|
|write.csv、write_A.json、write_B.json、write_summary.csv|写入原始值、对照计划和统计。warm=1 不纳入统计，build_client_ms 只在 B 中测量|
|regression.log、regression.xml|当时的 pytest 全量输出与 JUnit|
