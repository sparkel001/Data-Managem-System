# 课程样本与可选历史输入

## 单片清洗样本

samples/movie.json 是一条完整清洗记录，来源为项目通过正常浏览器保存的[豆瓣电影条目 1292052](https://movie.douban.com/subject/1292052/)。本机解析结果的 SHA-256 为 `7d0f7082e6d3ad9c4765f3d209e4865b2d80d9a02a3070fee3000f0131edfe62`。保留基本事实、署名顺序、类型、评分与票数，剧情概述另行撰写。2026-12-12T05:13:36.485232Z 是页面文件时间近似值，不代表电影或短评的发布时间。

课堂教学只取该页五条短评中两条较短的原文，用于演示同片多条短评、来源编号去重和外部内容与本站账号的隔离。两条均为《肖申克的救赎》豆瓣短评，署名及原站索引分别为 [711|湯不餓，233959689](https://movie.douban.com/comment/233959689/) 和 [艾小柯，3728484](https://movie.douban.com/comment/3728484/)。保留原文、显示署名和原始时间，去除链接跟踪参数，不附用户主页或账户资料。原时间无时区，写入 published_raw，published_at 保持空值。课程副本只供授课教师内部验收，不公开分发。使用范围见[来源说明](../docs/data_source.md)。

按根目录 README 执行 setup.ps1 并指定 -Seed data/samples/movie.json 即可建库并导入，不需 HTML、私有文件或外部电影数据源。随包 JSON 的 SHA-256 为 `4127e47e62b5c2ffb74a0c4e18f6626c1d24f392e7da1181457abf694ff7cc04`。若需检查自行保存且有权使用的 HTML，安装 requirements-backend.txt 后执行 `python scripts/parse_douban_html.py 输入目录 --output 输出目录`，核对输出的 quality.json 和 movies.json。用 -Seed 指定清洗文件时，每条记录均须有来源评分和示例短评。

## 默认真实片库

默认片库含 250 部真实电影、2,750 个人物、2,892 条演职关联、27 个类型、740 条分类关联、250 条豆瓣历史评分快照及 500 条署名外部短评（每片两条）。扩展表含 250 条影片资料和 380 条外文署名。[catalog](catalog/) 下九个 CSV 由本机已清洗的 PostgreSQL 片库在同一只读事务导出，保留原有内部编号、来源编号、关联键和日期精度。外部短评按影片分组，从本机 1,250 条记录中优先保留单片样本的两条，其余按正文长度、内部编号选取。352 条保留全文，148 条取前 32 字并标明节选。372 条具有原站编号，128 条保留空编号。每条都保留署名、时间原文及原始来源链接（去除跟踪参数）。仅供本课程教师内部评阅，海报地址留空。未导出账户、密码、令牌和用户活动。来源见[数据说明](../docs/data_source.md)。

不传 -Seed 或 -Archive 时，程序校验文件摘要、加载关系表并校准身份序列，随后在同一事务生成带标识的社区数据。24 个演示账号为 229 部电影打出 2,164 票，21 部零票。另有 257 条本站短评、620 个赞、155 条关注、26 个片单、108 条收录及 2,581 条观影记录。

## 三套固定历史输入

使用自有、允许本地研究的副本。将三个目录并列置于 -Archive 指向的目录下。已具备的文件无需重新下载。缺失时从下列固定版本的文件树取得对应文件，解压后去掉版本号后缀。不要运行第三方程序。audit/inventory.json 每行为相对路径、字节数和 SHA-256，记录完整原始文件树供校验，不要求执行或安装其中的软件。

|固定版本|-Archive 路径下的子目录|主要输入|
|---|---|---|
|[A · dengfuping](https://github.com/dengfuping/douban-movies-spider/tree/671045f9470ed41394c635589e3b65388ff11e46)|douban-movies-spider|data/douban_all_movies.json|
|[B · iphysresearch](https://github.com/iphysresearch/TOP250movie_douban/tree/0c6734620ce3d06cddd46de5d48ffb7f79fb62ae)|TOP250movie_douban|case_data/movie_item.json 和评论文件|
|[C · mollywprld](https://github.com/mollywprld/douban/tree/f759c0a3f55141b2322b988666f37e77649747f3)|douban|data/processed/cleaned_movies.json、原始榜单、详情与海报|

B 读取 case_data/movie_comment*.json。C 还需 data/raw/douban_top250_raw.json、scrapy_douban/scrapy_douban/douban_scrapy.json 和 logs/crawler_20260514_17.log。data/images 中的图片可缺省。audit/posters.json 记录实测格式、尺寸和摘要。请勿改动源文件编码、行尾或文件名。部署脚本不下载资料。

在干净解压目录执行 README 的 -Archive 命令。程序核对原始数据、按豆瓣 ID 关联、核对标题和年份、清理占位署名、按来源去重、验证中间 JSON 与审核摘要，再在新库事务中导入。原片默认使用随包的两条短评，另可通过 -Seed 指定同一条目完整清洗文件，其他 249 部采用 2026-05-14 日期级评分。离线评论只参与原整合复核，不写入历史扩展行。缺图时保留映射与本地回退封面。生成的 data/external_datasets 和 .filmnote 只留本机。导入完成后不要将运行目录作为发布包。

三套固定来源不能复原项目独有的浏览器快照。未提供完整原片时，电影编号集合可以重建，该历史导入流程只使用单片样本的两条短评。使用范围见 [来源说明](../docs/data_source.md)。
