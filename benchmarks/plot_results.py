"""Rebuild summaries and SVG figures offline, without PostgreSQL or a chart dependency."""

from collections import Counter, defaultdict
from pathlib import Path
from html import escape
from math import log10, floor, ceil
from statistics import mean, median, quantiles, stdev
from xml.etree import ElementTree as ET
import csv
import json
import sys

HERE = Path(__file__).resolve().parent
P = (
    Path(sys.argv[1])
    if len(sys.argv) > 1
    else HERE / "results" / json.loads((HERE / "config.json").read_text())["run"]
)
FIG = P / "figures"
FIG.mkdir(exist_ok=True)
labels = {
    "E2": (
        "片名包含匹配",
        {
            "long": "流浪星河",
            "short": "城",
            "rare": "000042",
            "common": "synthetic",
            "none": "notfound",
        },
    ),
    "E3": (
        "标签与演职关联",
        {
            "hot": "高频标签",
            "cold": "低频标签",
            "any": "标签任一",
            "all": "标签全部",
            "person": "人员反查",
        },
    ),
    "E4": (
        "个人记录和电影短评",
        {
            "ratings1": "个人评分 · 密集",
            "ratings2": "个人评分 · 稀疏",
            "status1": "状态 · 密集",
            "status2": "状态 · 稀疏",
            "author1": "作者短评 · 密集",
            "author2": "作者短评 · 稀疏",
            "film1": "电影短评 · 热",
            "film2": "电影短评 · 冷",
        },
    ),
    "E5": (
        "实时评分与排行榜",
        {"movie1": "热门电影", "movie2": "冷门电影", "avg": "全站均分榜", "count": "全站人数榜"},
    ),
    "E6": ("关注动态", {"feed1": "关注 2 人", "feed2": "关注 15 人", "feed3": "关注半数用户"}),
}
sizes = "SML"


def load(name):
    with (P / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def dump(name, rows):
    with (P / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: round(v, 8) if isinstance(v, float) else v for k, v in row.items()})


def stats(xs):
    q1, mid, q3 = quantiles(xs, n=4, method="inclusive")
    return dict(
        n=len(xs),
        median_ms=mid,
        mean_ms=mean(xs),
        sd_ms=stdev(xs),
        min_ms=min(xs),
        max_ms=max(xs),
        q1_ms=q1,
        q3_ms=q3,
    )


def summarize():
    cases = json.loads((P / "cases.json").read_text(encoding="utf8"))
    data = defaultdict(list)
    hashes = defaultdict(set)
    timestamps = set()
    for r in load("raw_measurements"):
        s, k, m = r["scale"], r["query"], r["mode"]
        b, i = int(r["batch"]), int(r["iteration"])
        assert m == "ABBA"[b - 1] and b in range(1, 5) and i in range(-2, 11)
        assert (s, k, b, i) not in timestamps
        timestamps.add((s, k, b, i))
        hashes[s, k].add((r["result_hash"], r["matches"], r["actual"]))
        if i == 1:
            plan = json.loads((P / "execution_plans" / f"{s}_{k}_{b}.json").read_text())
            assert plan["Execution Time"] == float(r["ms"]) and plan["Plan"]["Actual Rows"] == int(
                r["actual"]
            )
        if i > 0:
            data[s, k, m].append(r)
    assert len(timestamps) == 3 * len(cases) * 4 * 13 and all(len(h) == 1 for h in hashes.values())
    out = {}
    extremes = []
    for s in sizes:
        for k, case in cases.items():
            for m in "AB":
                rows = data[s, k, m]
                assert len(rows) == 20
                targets = set(case["indexes"])
                use = sum(bool(targets.intersection(r["idx"].split())) for r in rows)
                assert not (m == "B" and use)

                def numbers(field):
                    return [float(r[field]) for r in rows]

                def middle(field):
                    return median(numbers(field))

                a = stats(numbers("ms"))
                typical = Counter((r["nodes"], r["idx"]) for r in rows)
                peak = max(rows, key=lambda r: float(r["ms"]))
                if a["max_ms"] > 2 * a["median_ms"]:
                    extremes.append(
                        dict(
                            scale=s,
                            query=k,
                            mode=m,
                            batch=peak["batch"],
                            iteration=peak["iteration"],
                            median_ms=a["median_ms"],
                            peak_ms=a["max_ms"],
                            peak_to_median=a["max_ms"] / a["median_ms"],
                            same_as_modal_plan=(peak["nodes"], peak["idx"])
                            == typical.most_common(1)[0][0],
                            hit=peak["hit"],
                            read=peak["read"],
                            indexes=peak["idx"],
                        )
                    )
                out[s, k, m] = dict(
                    scale=s,
                    query=k,
                    mode=m,
                    **a,
                    planning_median_ms=middle("planning_ms"),
                    hit_median=middle("hit"),
                    read_median=middle("read"),
                    read_max=max(numbers("read")),
                    returned=rows[0]["actual"],
                    matched_or_returned=rows[0]["matches"],
                    root_est_median=middle("estimated"),
                    target_uses=use,
                    sort_plans=sum(bool(r["sort"]) for r in rows),
                    variants=len(typical),
                    modal_plan=typical.most_common(1)[0][0][0],
                    indexes=typical.most_common(1)[0][0][1],
                    result_hash=rows[0]["result_hash"],
                )
            a, b = (out[s, k, m] for m in "AB")
            for d in (a, b):
                d["speedup"] = b["median_ms"] / a["median_ms"]
                d["iqr_overlap"] = max(a["q1_ms"], b["q1_ms"]) <= min(a["q3_ms"], b["q3_ms"])
    dump("summary", list(out.values()))
    if extremes:
        dump("peaks", sorted(extremes, key=lambda x: -x["peak_to_median"]))
    print("raw rows", len(timestamps), "agreements", len(hashes), "peaks", len(extremes))
    for s in sizes:
        groups = [v for (scale, key, m), v in out.items() if m == "A" and scale == s]
        print(
            s,
            "ratio<1",
            sum(r["speedup"] < 1 for r in groups),
            "overlap",
            sum(r["iqr_overlap"] for r in groups),
            "no target",
            sum(r["target_uses"] == 0 for r in groups),
        )
    w = load("write")
    assert len(w) == 48 and len({r["insert_hash"] for r in w}) == 1
    assert [r["mode"] for r in w] == list("ABBA" * 12)
    wr = []
    for m, key in [("A", "ms"), ("B", "ms"), ("B", "build_client_ms")]:
        xs = [float(r[key]) for r in w if r["mode"] == m and r["warm"] == "0"]
        assert len(xs) == 20
        wr.append(dict(mode=m, timing=key, **stats(xs)))
    dump("write_summary", wr)
    return out


blue = "#08769B"
orange = "#BD541E"
ink = "#17304A"
grey = "#4D6277"


def text(x, y, val, sz=15, color=ink, weight=400, anchor="start"):
    return f'<text x="{x}" y="{y}" font-weight="{weight}" font-size="{sz}" fill="{color}" text-anchor="{anchor}">{escape(str(val))}</text>'


def line(x1, y1, x2, y2, color="#D9E3EB", w=1):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{w}" stroke-linecap="round"/>'


def save_svg(key, h, title, sub, body):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{h}" viewBox="0 0 1200 {h}" font-family="Segoe UI,Microsoft YaHei,PingFang SC,sans-serif">'
    svg += "<title>" + escape(title) + '</title><rect width="1200" height="100%" fill="white"/>'
    svg += text(28, 38, key + "   /   " + title, 24, ink, 700) + text(28, 68, sub, 15, grey)
    svg += "".join(body) + "</svg>"
    ET.fromstring(svg)
    (FIG / (key + ".svg")).write_text(svg, encoding="utf8")


def charts(out):
    manifest = json.loads((P / "dataset_manifest.json").read_text())
    for key, (title, parts) in labels.items():
        h = 174 + 64 * len(parts)
        body = [
            text(870, 38, "●  A  保留目标索引", 16, blue, 600),
            text(1040, 38, "◆  B  移除", 16, orange, 600),
        ]
        subset = [r for (s, k, m), r in out.items() if k.startswith(key)]
        lo = floor(log10(min(r["q1_ms"] for r in subset)))
        hi = ceil(log10(max(r["q3_ms"] for r in subset)))
        if lo == hi:
            hi += 1
        for i, (suffix, label) in enumerate(parts.items()):
            y = i * 64 + 154
            body.extend([line(24, y + 32, 1175, y + 32), text(28, y + 4, label, 16, ink, 600)])
        for j, s in enumerate(sizes):
            left = 195 + 334 * j
            scale = manifest[s]["rows"]["movies"]
            body.append(text(left, 105, f"{s}    {scale:,} 部电影", 17, ink, 600))

            def axis(v):
                return round(left + 208 * (log10(v) - lo) / (hi - lo), 2)

            for power in range(lo, hi + 1):
                x = axis(10**power)
                body.append(line(x, 119, x, h - 50))
                body.append(text(x, h - 23, f"{10**power:g}", 13, grey, 400, "middle"))
            for i, suffix in enumerate(parts):
                for m, color, dy in [("A", blue, -10), ("B", orange, 10)]:
                    r = out[s, key + "_" + suffix, m]
                    y = 154 + 64 * i + dy
                    x = axis(r["median_ms"])
                    body.append(line(axis(r["q1_ms"]), y, axis(r["q3_ms"]), y, color, 4))
                    if m == "A":
                        body.append(f'<circle cx="{x}" cy="{y}" r="5" fill="{color}"/>')
                    else:
                        body.append(f'<path d="M{x} {y-6}l6 6 -6 6 -6 -6Z" fill="{color}"/>')
                    body.append(
                        text(
                            left + 290, y + 5, format(r["median_ms"], ".4f"), 14, color, 600, "end"
                        )
                    )
        save_svg(
            key,
            h,
            title,
            "横轴为执行时间（毫秒，对数刻度），越靠左越快。点与数字为中位数，线段为第 25 至 75 百分位，每组 20 次。",
            body,
        )
    values = defaultdict(dict)
    for r in load("index_sizes"):
        values[r["index"]][r["scale"]] = int(r["bytes"]) / 1024
    assert len(values) == 15
    maxval = max(r["L"] for r in values.values())
    parts = [
        text(28, 109, "索引名称", 16, grey),
        text(395, 109, "L 规模空间（KiB，线性刻度）", 16, grey),
    ]
    for j, s in enumerate(sizes):
        parts.append(text(954 + 100 * j, 109, s, 16, ink, 600, "end"))
    for i, (idx, v) in enumerate(sorted(values.items(), key=lambda e: -e[1]["L"])):
        y = 146 + 34 * i
        parts.extend(
            [
                text(28, y, idx, 15),
                line(395, y - 5, 848, y - 5, "#EDF3F7", 10),
                line(395, y - 5, 395 + 453 * v["L"] / maxval, y - 5, blue, 10),
            ]
        )
        for j, s in enumerate(sizes):
            parts.append(text(954 + 100 * j, y, f"{v[s]:,.0f}", 15, ink, 600, "end"))
    save_svg(
        "E8",
        664,
        "显式索引存储空间",
        "pg_relation_size 实测，按大规模降序。右侧三列单位均为 KiB。包括用户名唯一索引，未计入主键及约束自动建立的索引。",
        parts,
    )


def table(out):
    lines = [
        "# 三档规模的实际执行时间",
        "",
        "每格依次为 A 中位数 / B 中位数（毫秒）及 B ÷ A。A 保留目标索引，B 移除目标索引。每种条件 20 次。标 * 的测量比值小于 1，未观察到加速。时间保留四位小数，比值按原始中位数计算。",
        "",
        "每项的均值、样本标准差、极值、四分位数、目标索引采用次数和缓冲区统计见 [summary.csv](summary.csv)。查询与参数见 [cases.json](cases.json)。",
        "",
    ]
    for key, (name, cases) in labels.items():
        lines.extend(["## " + key + " " + name, "", "|样本|S|M|L|", "|---|---:|---:|---:|"])
        for suffix, label in cases.items():
            k = key + "_" + suffix
            cols = []
            for s in sizes:
                a, b = (out[s, k, m] for m in "AB")
                mark = "＊" if a["speedup"] < 1 else ""
                cols.append(
                    f"{a['median_ms']:.4f} / {b['median_ms']:.4f} · {a['speedup']:.3f}×{mark}"
                )
            lines.append("|" + label + " `" + k + "`|" + "|".join(cols) + "|")
        lines.extend(["", f"![{name}](figures/{key}.svg)", ""])
    lines.extend(["## E8 显式索引", "", "![空间](figures/E8.svg)", ""])
    (P / "comparison.md").write_text("\n".join(lines), encoding="utf8")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions must be enabled")
    metrics = summarize()
    charts(metrics)
    table(metrics)
