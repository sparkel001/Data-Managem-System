"""Clean the saved public list offline. Preserve incomplete candidates for review."""

import argparse
import hashlib
import json
import re
import unicodedata
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from lxml import html


def tidy(value):
    value = "".join(c for c in value if unicodedata.category(c) != "Cc" or c.isspace())
    return " ".join(value.split())


def display_credits(text):
    # Keep truncated fragments for audit, never infer person identities.
    parts = re.split(r"主演\s*[:：]", text, maxsplit=1)
    head = (
        re.sub(r"^导演\s*[:：]\s*", "", parts[0])
        if re.match(r"^导演\s*[:：]", text)
        else ""
    )
    head = re.sub(r"\s+主(?:\.{3}|…)$", "", head)
    actors = parts[1].strip() if len(parts) == 2 else ""

    def names(value):
        return [
            name.strip()
            for name in value.split("/")
            if name.strip() and not re.search(r"\.{2,}|…", name)
        ]

    return dict(
        director_names=names(head),
        actor_names=names(actors),
        actor_display=actors if actors.strip(" .…/") else None,
        credits_truncated=bool(re.search(r"\.{2,}|…", text)),
    )


def by_class(name):
    return "contains(concat(' ',normalize-space(@class),' '),' " + name + " ')"


def clean(directory):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    index = next(
        r for r in manifest["requests"] if r["kind"] == "index" and r["status"] == 200
    )
    body = (directory / index["file"]).read_bytes()
    if hashlib.sha256(body).hexdigest() != index["sha256"]:
        raise ValueError("index digest mismatch")
    stamp = datetime.fromisoformat(index["at"])
    if stamp.tzinfo is None:
        raise ValueError("timestamp missing timezone")
    if not re.fullmatch(
        r"https://movie\.douban\.com/top250(?:\?start=\d+(?:&filter=)?)?", index["url"]
    ):
        raise ValueError("untrusted list URL")
    return parse_index(body, index)


def parse_index(body, index):
    decoded = body.decode("utf-8-sig")
    if any(
        marker in decoded
        for marker in (
            "安全验证",
            "验证码",
            "异常请求",
            "sec.douban.com/c",
            "访问受限",
            "访问被拒绝",
            "captcha",
        )
    ):
        raise ValueError("restricted list response")
    tree = html.fromstring(decoded, parser=html.HTMLParser(no_network=True))
    rows, seen = [], set()
    for node in tree.xpath(f'//ol[{by_class("grid_view")}]/li'):
        anchors = node.xpath(f'.//*[{by_class("hd")}]/a')
        url = anchors[0].get("href", "") if anchors else ""
        match = re.fullmatch(r"https://movie\.douban\.com/subject/([1-9]\d*)/?", url)
        titles = (
            [
                tidy(x.text_content()).lstrip("/ ")
                for x in anchors[0].xpath(f'./span[{by_class("title")}]')
            ]
            if anchors
            else []
        )
        title = titles[0] if titles else ""
        poster = node.xpath(f'.//*[{by_class("pic")}]//img/@src')
        poster = (
            poster[0]
            if poster and urlsplit(poster[0]).scheme in ("https", "http")
            else None
        )
        quote = tidy(node.xpath(f'string(.//p[{by_class("quote")}])')) or None
        descriptions = node.xpath(f'.//*[{by_class("bd")}]/p[1]')
        desc = descriptions[0] if descriptions else html.Element("p")
        display = tidy(desc.xpath("string(text()[1])"))
        metadata = tidy(desc.xpath("string(br/following-sibling::text()[1])"))
        parts = [p.strip() for p in metadata.split("/")]
        year = re.search(r"(?<!\d)(\d{4})(?!\d)", parts[0])
        rating = tidy(node.xpath('string(.//*[@property="v:average"])'))
        votes = re.search(r"(\d+)\s*人评价", node.text_content().replace(",", ""))
        score = Decimal(rating) if re.fullmatch(r"\d+(?:\.\d+)?", rating) else None
        sid = match.group(1) if match else None
        missing = ["synopsis"]
        if not sid:
            missing.append("source_id")
        if not title:
            missing.append("title")
        if not year:
            missing.append("release_year")
        if sid and sid in seen:
            missing.append("duplicate_source_id")
        seen.add(sid)
        rows.append(
            dict(
                source_id=sid,
                title=title,
                source_url=url,
                release_year=int(year[1]) if year else None,
                release_label=parts[0],
                source_score=(
                    str(score) if score is not None and 0 <= score <= 10 else None
                ),
                vote_count=int(votes[1]) if votes else None,
                captured_at=index["at"],
                tags=list(dict.fromkeys(parts[-1].split())) if len(parts) >= 3 else [],
                credit_display=display,
                **display_credits(display),
                original_title=titles[1] if len(titles) > 1 and titles[1] else None,
                poster_url=poster,
                quote=quote,
                list_url=index["url"],
                synopsis=None,
                people=[],
                external_reviews=[],
                rejection_reasons=missing,
            )
        )
    if not rows:
        raise ValueError("unexpected or restricted list structure")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = clean(args.raw)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(rows, out, ensure_ascii=False, indent=2)
    print(
        "candidates",
        len(rows),
        "eligible",
        sum(not r["rejection_reasons"] for r in rows),
    )
