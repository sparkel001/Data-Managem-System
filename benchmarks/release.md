# 12 月 16 日检索和关联查询对照

在独立 new_douban_benchmark 中运行 python benchmarks/release.py。会话临时表模拟电影、人员、四条署名和三个类型，按确定性算式分配年份、分数及稀有关键词。基线保留原片名 GIN、编号及双向关联索引，候选组增加片名 B 树、规范化片名和人名三元组 GIN、年份与评分复合索引。推荐对子表自连接与半连接，单字替换对照比较逐窗与半串预筛。单次增删改至少保留一个连续半串，预筛只作用于编辑分支。各组共用统计信息，未禁用顺序扫描。

六项为精确、包含、错字、人员、组合筛选和共同类型推荐的独立 SQL，未测完整 HTTP 接口。每组预热一次再执行十次，先基线后候选，存在顺序效应。按完整有序结果比较，共 18 对相同。耗时以毫秒计，缓冲区为中位命中/读取块数。临时表使用 local 缓冲。原始 plans.json 中 samples 按规划、执行、shared 命中与读取、local 命中与读取排列，附 SQL 和第十次执行计划。

|规模与查询|行|规划|执行|执行标准差|共享|本地|扫描与索引|
|---|---:|---:|---:|---:|---|---|---|
|250-exact-base|1|0.0470|0.0340|0.0015|0.0/0.0|2.0/0.0|Seq Scan|
|250-contains-base|3|0.0500|0.3840|0.0697|0.0/0.0|2.0/0.0|Seq Scan|
|250-typo-base|1|0.0990|1.4655|0.1039|0.0/0.0|2.0/0.0|Seq Scan, CTE Scan, Function Scan, Function Scan|
|250-crew-base|8|0.1435|0.0625|0.0100|0.0/0.0|7.0/0.0|Seq Scan, Bitmap Heap Scan, credit_pid_movie_idx|
|250-filter-base|0|0.1990|0.0925|0.0159|0.0/0.0|8.0/0.0|Bitmap Heap Scan, genre_tag_movie_idx, Seq Scan|
|250-similar-base|6|0.1440|0.2255|0.0422|0.0/0.0|9.0/0.0|Seq Scan, Bitmap Heap Scan, genre_movie_tag_idx|
|250-exact-candidate|1|0.0700|0.0360|0.0011|0.0/0.0|2.0/0.0|Seq Scan|
|250-contains-candidate|3|0.0715|0.3980|0.1453|0.0/0.0|2.0/0.0|Seq Scan|
|250-typo-candidate|1|0.1240|0.5500|0.0921|0.0/0.0|2.0/0.0|Seq Scan, CTE Scan, Function Scan, Function Scan|
|250-crew-candidate|8|0.1505|0.0565|0.0139|0.0/0.0|7.0/0.0|Seq Scan, Bitmap Heap Scan, credit_pid_movie_idx|
|250-filter-candidate|0|0.1935|0.0700|0.0070|0.0/0.0|8.0/0.0|Bitmap Heap Scan, genre_tag_movie_idx, Seq Scan|
|250-similar-candidate|6|0.1625|0.2360|0.0352|0.0/0.0|9.0/0.0|Seq Scan, Bitmap Heap Scan, genre_movie_tag_idx|
|10000-exact-base|1|0.0515|0.0380|0.0033|0.0/0.0|16.0/0.0|Bitmap Heap Scan, film_title_idx|
|10000-contains-base|127|0.0865|17.5395|1.8295|0.0/0.0|74.0/0.0|Seq Scan|
|10000-typo-base|47|0.1665|80.6975|3.3009|0.0/0.0|74.0/0.0|Seq Scan, CTE Scan, Function Scan, Function Scan|
|10000-crew-base|496|0.1755|7.2955|0.4862|0.0/0.0|205.0/0.0|Seq Scan, Seq Scan|
|10000-filter-base|10|0.2065|1.2390|0.1311|0.0/0.0|212.0/0.0|Bitmap Heap Scan, genre_tag_movie_idx, Seq Scan|
|10000-similar-base|6|0.1970|2.7150|0.2803|0.0/0.0|419.0/0.0|genre_movie_tag_idx, Bitmap Heap Scan, genre_tag_movie_idx|
|10000-exact-candidate|1|0.0715|0.0245|0.0022|0.0/0.0|3.0/0.0|title_key|
|10000-contains-candidate|127|0.1215|18.0830|1.1346|0.0/0.0|74.0/0.0|Seq Scan|
|10000-typo-candidate|47|0.1935|23.5785|0.8937|0.0/0.0|74.0/0.0|Seq Scan, CTE Scan, Function Scan, Function Scan|
|10000-crew-candidate|496|0.1965|7.6965|0.5616|0.0/0.0|205.0/0.0|Seq Scan, Seq Scan|
|10000-filter-candidate|10|0.2215|0.4250|0.1055|0.0/0.0|200.0/0.0|Bitmap Heap Scan, genre_tag_movie_idx, Bitmap Heap Scan, score_key|
|10000-similar-candidate|6|0.2100|2.7480|0.6287|0.0/0.0|419.0/0.0|genre_movie_tag_idx, Bitmap Heap Scan, genre_tag_movie_idx|
|100000-exact-base|1|0.0575|0.0765|0.0063|0.0/0.0|19.0/0.0|Bitmap Heap Scan, film_title_idx|
|100000-contains-base|1270|0.0940|192.5050|5.1668|0.0/0.0|736.0/0.0|Seq Scan|
|100000-typo-base|470|0.1565|998.0080|29.8757|0.0/0.0|736.0/0.0|Seq Scan, CTE Scan, Function Scan, Function Scan|
|100000-crew-base|5000|0.3220|93.6060|3.3290|0.0/0.0|3.0/2038.0|Seq Scan, Seq Scan|
|100000-filter-base|81|0.3350|26.9700|1.2799|0.0/0.0|3.0/2094.0|Bitmap Heap Scan, genre_tag_movie_idx, Seq Scan|
|100000-similar-base|6|0.2150|52.3935|1.4781|0.0/0.0|8.0/4081.0|genre_movie_tag_idx, Bitmap Heap Scan, genre_tag_movie_idx|
|100000-exact-candidate|1|0.0745|0.0265|0.0097|0.0/0.0|4.0/0.0|title_key|
|100000-contains-candidate|1270|0.1340|195.1595|2.9162|0.0/0.0|736.0/0.0|Seq Scan|
|100000-typo-candidate|470|0.1960|268.5435|11.7104|0.0/0.0|736.0/0.0|Seq Scan, CTE Scan, Function Scan, Function Scan|
|100000-crew-candidate|5000|0.3410|98.8910|34.6188|0.0/0.0|3.0/2038.0|Seq Scan, Seq Scan|
|100000-filter-candidate|81|0.4190|17.2535|0.7246|0.0/0.0|2.0/2006.0|Bitmap Heap Scan, genre_tag_movie_idx, Bitmap Heap Scan, score_key|
|100000-similar-candidate|6|0.2445|54.6285|5.4979|0.0/0.0|10.0/4079.0|genre_movie_tag_idx, Bitmap Heap Scan, genre_tag_movie_idx|

10 万规模下精确和区间筛选受益。两字包含与人名检索缺少连续三元组或使用 strpos，候选索引没有稳定收益。推荐改写未见稳定优势。保留原索引和单次编辑预筛，未给 250 部正式目录添加候选索引。标题和人员规范化仍可能扫描全表。以上均为预热环境，不能推断冷缓存或吞吐量。
