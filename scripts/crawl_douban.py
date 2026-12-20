"""Collect public movie pages at a low rate. Stop the run on the first restriction."""

import argparse
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib import request, robotparser
from urllib.error import HTTPError, URLError

if __package__:
    from .clean_data import clean, parse_index
else:
    from clean_data import clean, parse_index

ROOT = Path(__file__).resolve().parents[1]
HOST = "https://movie.douban.com"
AGENT = "NewDoubanCourseProject/1.0"
INTERVAL = 8


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


FIRST = ROOT / "data/raw/20261211T093725Z"
CACHE = ROOT / "data/raw/top250_pages"


def url_path(offset):
    return "/top250" + (f"?start={offset}&filter=" if offset else "")


def collect(offset, cache=CACHE):
    # Fetch only the missing public list page. Never visit a subject link.
    if offset not in range(0, 250, 25):
        raise ValueError("invalid page offset")

    raw = cache / f"page-{offset:03d}"
    raw.mkdir(parents=True, exist_ok=False)
    opener = request.build_opener(request.ProxyHandler({}), NoRedirect)
    rules = robotparser.RobotFileParser()
    last = 0.0
    records = []

    def get(path, filename, kind):
        nonlocal last
        url = HOST + path
        if kind != "rules" and not rules.can_fetch(AGENT, url):
            raise ValueError("robots.txt disallows " + path)
        time.sleep(
            max(
                0,
                max(INTERVAL, rules.crawl_delay(AGENT) or 0)
                - (time.monotonic() - last),
            )
        )
        last = time.monotonic()
        req = request.Request(url, headers={"User-Agent": AGENT})
        try:
            response = opener.open(req, timeout=20)
        except HTTPError as exc:
            records.append(
                dict(
                    url=url,
                    status=exc.code,
                    redirected=bool(exc.headers.get("Location")),
                    at=datetime.now(timezone.utc).isoformat(),
                    kind=kind,
                )
            )
            raise ValueError("HTTP " + str(exc.code) + " at " + path) from exc
        with response:
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}")
            body = response.read(4000001)
            if len(body) > 4000000:
                raise ValueError("page size limit")
            entry = dict(
                url=url,
                status=response.status,
                at=datetime.now(timezone.utc).isoformat(),
                kind=kind,
                file=filename,
                sha256=hashlib.sha256(body).hexdigest(),
            )
            records.append(entry)
            (raw / filename).write_bytes(body)
        last = time.monotonic()
        return body

    interval = INTERVAL
    reason = None
    try:
        robots = get("/robots.txt", "robots.txt", "rules").decode("utf-8-sig")
        if not re.search(r"(?im)^user-agent:\s*\*\s*$", robots) or any(
            x in robots.lower() for x in ("<html", "captcha", "安全验证", "验证码")
        ):
            raise ValueError("unable to verify robots rules")
        rules.parse(robots.splitlines())
        interval = max(INTERVAL, rules.crawl_delay(AGENT) or 0)
        body = get(url_path(offset), "index.html", "index")
        rows = parse_index(body, records[-1])
        if not any(x["source_id"] for x in rows):
            raise ValueError("no verified links")
        if len(rows) != 25:
            raise ValueError("unexpected page length")
    except (OSError, URLError, ValueError) as exc:
        reason = str(exc)
    finally:
        result = dict(
            agent=AGENT, interval_seconds=interval, stopped=reason, requests=records
        )
        (raw / "manifest.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    if reason:
        raise ValueError(reason)
    return raw


def pages(limit=25, online=False, first=FIRST, cache=CACHE):
    if not 1 <= limit <= 250:
        raise ValueError("limit must be 1..250")
    entries = []
    seen = set()
    info = {"requested": limit, "online": online, "pages": [], "stopped": None}
    fetched = False
    for offset in range(0, 250, 25):
        folder = (
            first if not offset and first.exists() else cache / f"page-{offset:03d}"
        )
        try:
            if not folder.exists():
                if not online:
                    info["stopped"] = f"uncached offset {offset}"
                    break
                if fetched:
                    time.sleep(max(INTERVAL, info.get("interval_seconds", 0)))
                collect(offset, cache)
                fetched = True
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
            # Original first page is intact. Its historic stop applies to detail requests.
            if manifest.get("stopped") and not (
                folder == first
                and manifest["stopped"] == "HTTP 302 at /subject/1292052/"
            ):
                raise ValueError("previous stop: " + manifest["stopped"])
            info["interval_seconds"] = manifest.get("interval_seconds", INTERVAL)
            item = next(x for x in manifest["requests"] if x["kind"] == "index")
            if item["url"] != HOST + url_path(offset) or item["file"] != "index.html":
                raise ValueError("cache provenance mismatch")
            rows = clean(folder)
            info["pages"].append(
                dict(
                    url=item["url"],
                    sha256=item["sha256"],
                    at=item["at"],
                    rows=len(rows),
                )
            )
            duplicate = False
            for row in rows:
                if row["source_id"] and row["source_id"] in seen:
                    duplicate = True
                    row["rejection_reasons"].append("duplicate_source_id")
                seen.add(row["source_id"])
                entries.append(row)
                if len(entries) == limit:
                    break
            if duplicate or len(rows) != 25:
                raise ValueError("overlapping or incomplete page")
            if len(entries) == limit:
                break
        except (ValueError, OSError, KeyError, StopIteration, TypeError) as exc:
            info["stopped"] = f"offset {offset}: {type(exc).__name__} {exc}"
            break
    return entries, info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument(
        "--authorized-online",
        action="store_true",
        help="only for authorized list access",
    )
    args = parser.parse_args()
    rows, info = pages(args.limit, args.authorized_online)
    print(json.dumps(dict(info, loaded=len(rows)), ensure_ascii=False))
    raise SystemExit(1 if info["stopped"] else 0)
