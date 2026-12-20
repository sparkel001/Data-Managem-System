"""Classify authorized local Douban material. Only the explicit import command can write."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from lxml import etree

from crawl_douban import pages
from parse_douban_html import parse, dump, ROOT
from manual_validation import validate_batch
from import_data import import_batch

FIELDS = (
    "source_id title original_title director_names actor_display actor_names release_year "
    "tags source_score vote_count poster_url quote source_url synopsis people external_reviews"
).split()


def coverage(rows):
    return {k: sum(x.get(k) not in (None, [], "") for x in rows) for k in FIELDS}


def validate_complete(rows):
    validate_batch(rows)
    for x in rows:
        if x.get("source_score") is None or not x["external_reviews"]:
            raise ValueError("Missing score or sample reviews")
        if x.get("quote") and x["quote"] == x.get("synopsis"):
            raise ValueError("List quote used as synopsis")


def classify(rows, paths):
    bad = []
    partial = {}
    complete = {}
    detail_reports = []
    for row in rows:
        sid = row["source_id"]
        if not sid or not row["title"] or sid in partial:
            bad.append(
                dict(record=row, reason="unverified ID/title or duplicate list row")
            )
            continue
        missing = [
            k
            for k in (
                "release_year",
                "tags",
                "source_score",
                "vote_count",
                "synopsis",
                "people",
                "external_reviews",
            )
            if row.get(k) in (None, [], "")
        ]
        partial[sid] = dict(row, rejection_reasons=missing)
    details = []
    for path in paths:
        report = dict(file=path.name)
        detail_reports.append(report)
        try:
            report["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            x, notes = parse(path)
            report.update(source_id=x["source_id"], notes=notes)
            details.append((x, report))
        except (
            ValueError,
            TypeError,
            AttributeError,
            IndexError,
            KeyError,
            OSError,
            etree.LxmlError,
        ) as exc:
            report["error"] = str(exc)
            bad.append(report)
    counts = Counter(x["source_id"] for x, _ in details)
    for x, report in details:
        sid = x["source_id"]
        try:
            if counts[sid] > 1:
                raise ValueError("duplicate detail ID")
            base = partial.get(sid)
            if base and (base["quote"] == x["synopsis"] or base["title"] != x["title"]):
                raise ValueError("title conflict or synopsis equals quote")
            validate_complete([x])
            complete[sid] = x
            partial.pop(sid, None)
        except (KeyError, ValueError, TypeError) as exc:
            report["error"] = str(exc)
            if sid not in partial or counts[sid] > 1 or "conflict" in str(exc):
                bad.append(report)
    valid = list(complete.values())
    if valid:
        try:
            validate_complete(valid)
        except ValueError as exc:
            bad.extend(dict(source_id=x["source_id"], reason=str(exc)) for x in valid)
            valid = []
    return valid, list(partial.values()), bad, detail_reports


def process(limit, folder, out):
    if not folder.is_dir():
        raise ValueError("Missing directory of approved detail HTML files")
    rows, info = pages(limit)
    paths = sorted(
        f
        for f in folder.iterdir()
        if f.is_file() and f.suffix.lower() in (".html", ".htm")
    )
    good, partial, bad, reports = classify(rows, paths)
    if info["stopped"] and not info["stopped"].startswith("uncached"):
        bad.append(dict(reason=info["stopped"], kind="index"))
    out.mkdir(parents=True, exist_ok=False)
    for label, data in [("ranking", rows), ("A", good), ("B", partial), ("C", bad)]:
        dump(out / (label + ".json"), data)
    summary = dict(
        index=info,
        ranking=len(rows),
        ranking_fields=coverage(rows),
        truncated=sum(x["credits_truncated"] for x in rows),
        A=len(good),
        B=len(partial),
        C=len(bad),
        details=reports,
        actors_on_details=sum(
            any(p["credit_role"] == "actor" for p in r["people"]) for r in good
        ),
        hashes={
            k: hashlib.sha256((out / (k + ".json")).read_bytes()).hexdigest()
            for k in ("ranking", "A", "B", "C")
        },
    )
    if good:
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(ROOT / "scripts/import_data.py"),
                str(out / "A.json"),
                "--check-only",
            ],
            text=True,
            encoding="utf8",
            capture_output=True,
        )
        summary["check_only"] = dict(
            code=result.returncode, output=(result.stdout or result.stderr).strip()
        )
    dump(out / "quality.json", summary)
    print(
        "list",
        len(rows),
        "A",
        len(good),
        "B",
        len(partial),
        "C",
        len(bad),
        "stop",
        info["stopped"],
    )
    if bad or (good and result.returncode):
        raise SystemExit(1)


def add_only(out):
    import psycopg

    quality = json.loads((out / "quality.json").read_bytes())
    raw = (out / "A.json").read_bytes()
    if (
        not quality["A"]
        or quality["check_only"]["code"] != 0
        or hashlib.sha256(raw).hexdigest() != quality["hashes"]["A"]
    ):
        raise ValueError("No checked, unchanged A batch")
    rows = json.loads(raw)
    validate_complete(rows)
    with psycopg.connect(
        host="127.0.0.1",
        port=5432,
        user="postgres",
        dbname="new_douban_test",
        connect_timeout=5,
    ) as db:
        with db.transaction():
            if db.execute("select current_database()").fetchone() != (
                "new_douban_test",
            ):
                raise ValueError("wrong database")
            db.execute("SET LOCAL search_path TO pg_catalog,public,pg_temp")
            db.execute("SET LOCAL lock_timeout='3s'")
            ids = [r["source_id"] for r in rows]

            def existing():
                return {
                    s
                    for s, in db.execute(
                        "select source_id from movies where source_id=ANY(%s)", (ids,)
                    )
                }

            seen = existing()
            if len(seen) < len(ids):
                db.execute("LOCK TABLE movies,people IN SHARE ROW EXCLUSIVE MODE")
                seen = existing()
            new = [r for r in rows if r["source_id"] not in seen]
            if new:
                for row in new:
                    for person in row["people"]:
                        old = db.execute(
                            "SELECT name FROM people WHERE source_person_id=%s",
                            (person["source_person_id"],),
                        ).fetchone()
                        if old and old[0] != person["name"]:
                            raise ValueError("conflicting person name, batch stopped")
                import_batch(db, new)
            if existing() != set(ids):
                raise ValueError("source ID mismatch")
    print("checked", len(rows), "skipped existing", sorted(seen), "inserted", len(new))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--details", type=Path, default=ROOT / "data/raw/browser_capture")
    p.add_argument("--limit", type=int, default=25)
    p.add_argument(
        "--import-approved",
        action="store_true",
        help="add approved, checked A records only, never refresh old IDs",
    )
    a = p.parse_args()
    if a.import_approved:
        add_only(a.output)
    else:
        process(a.limit, a.details, a.output)
