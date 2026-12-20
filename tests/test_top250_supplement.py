"""Local snapshots and in-memory HTTP fixtures only. No Douban network traffic."""

from pathlib import Path
import json
import sys
from unittest.mock import Mock
from urllib.error import HTTPError
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import crawl_douban as crawl
from clean_data import parse_index
from supplement_douban import classify, coverage, validate_complete

FIRST = ROOT / "tests/fixtures/top250"
META = json.loads((FIRST / "manifest.json").read_bytes())["requests"][0]
INDEX = (FIRST / "index.html").read_bytes()
DETAIL = FIRST / "detail.html"


def test_snapshot_and_credits():
    rows, info = crawl.pages(first=FIRST)
    assert (
        info["stopped"] is None
        and len(rows) == len({r["source_id"] for r in rows}) == 25
    )
    old = json.loads((ROOT / "tests/fixtures/top250/expected.json").read_bytes())
    for new, prev in zip(rows, old):
        assert all(new[k] == v for k, v in prev.items())
        assert new["quote"] and new["synopsis"] is None and not new["people"]
    assert rows[0]["original_title"] == "The Shawshank Redemption"
    assert rows[1]["original_title"] is None and rows[0]["quote"] == "希望让人自由。"
    assert len(rows[13]["director_names"]) == 2
    assert rows[2]["actor_display"] and not rows[2]["actor_names"]
    assert coverage(rows)["poster_url"] == 25
    assert coverage(rows)["actor_names"] == 14
    assert coverage(rows)["actor_display"] == 23


def test_malformed_list_item():
    fragment = INDEX.replace(b'class="hd"', b'class="not_hd"', 1)
    rows = parse_index(fragment, META)
    good, partial, bad, _ = classify(rows, [])
    assert not good and len(partial) == 24 and len(bad) == 1


def test_batch_routing():
    rows, _ = crawl.pages(first=FIRST)
    good, b, c, _ = classify(rows, [DETAIL])
    assert [len(good), len(b), len(c)] == [1, 24, 0]
    validate_complete(good)
    assert all(x["source_id"] != "1292052" for x in b)
    with pytest.raises(ValueError):
        validate_complete(b)
    with pytest.raises(ValueError):
        validate_complete([dict(good[0], external_reviews=[])])
    good, b, c, _ = classify(rows, [DETAIL, DETAIL])
    assert not good and len(b) == 25 and len(c) == 2


@pytest.mark.parametrize("limit", [20, 50, 100, 250])
def test_offline_limits(limit, tmp_path, monkeypatch):
    monkeypatch.setattr(crawl.request, "build_opener", Mock(side_effect=AssertionError))
    rows, info = crawl.pages(limit, first=FIRST, cache=tmp_path)
    assert len(rows) == min(limit, 25)
    assert info["stopped"] == (None if limit == 20 else "uncached offset 25")


@pytest.mark.parametrize("code", [302, 403, 418, 429])
def test_stop_and_no_retry(tmp_path, monkeypatch, code):
    op = Mock()
    op.open.side_effect = [
        reply(b"User-agent: *\nAllow: /"),
        HTTPError("test", code, "stop", {}, None),
    ]
    monkeypatch.setattr(crawl.request, "build_opener", lambda *args: op)
    monkeypatch.setattr(crawl.time, "sleep", lambda x: None)
    for _ in range(2):
        rows, state = crawl.pages(100, True, first=FIRST, cache=tmp_path)
        assert len(rows) == 25 and f"HTTP {code}" in state["stopped"]
    assert op.open.call_count == 2
    assert op.open.call_args.args[0].full_url.endswith("/top250?start=25&filter=")


def reply(body):
    from io import BytesIO

    response = BytesIO(body)
    response.status = 200
    return response


@pytest.mark.parametrize(
    "robots,body,expected",
    [
        (b"User-agent: *\nDisallow: /top250", b"", 1),
        (b"User-agent: *\nAllow: /", "安全验证".encode(), 2),
        (b"<html>captcha</html>", b"", 1),
        (b"User-agent: *\nAllow: /", b"<html>unknown response</html>", 2),
    ],
)
def test_restrictions(tmp_path, monkeypatch, robots, body, expected):
    op = Mock()
    op.open.side_effect = [reply(robots), reply(body)]
    monkeypatch.setattr(crawl.request, "build_opener", lambda *args: op)
    monkeypatch.setattr(crawl.time, "sleep", lambda x: None)
    rows, info = crawl.pages(250, True, first=FIRST, cache=tmp_path)
    assert len(rows) == 25 and info["stopped"] and op.open.call_count == expected


def test_page_cache_and_integrity(tmp_path, monkeypatch):
    op = Mock()
    op.open.side_effect = [reply(b"User-agent: *\nAllow: /"), reply(INDEX)]
    monkeypatch.setattr(crawl.request, "build_opener", lambda *args: op)
    monkeypatch.setattr(crawl.time, "sleep", lambda x: None)
    missing = tmp_path / "unused"
    for limit in (20, 25):
        rows, state = crawl.pages(limit, True, missing, tmp_path)
        assert len(rows) == limit and state["stopped"] is None
    (tmp_path / "page-000/index.html").write_bytes(b"corrupt")
    rows, state = crawl.pages(50, True, missing, tmp_path)
    assert (
        not rows and "digest mismatch" in state["stopped"] and op.open.call_count == 2
    )


def test_repeat_page_stops(tmp_path, monkeypatch):
    op = Mock()
    op.open.side_effect = [reply(b"User-agent: *\nAllow: /"), reply(INDEX)]
    monkeypatch.setattr(crawl.request, "build_opener", lambda *args: op)
    monkeypatch.setattr(crawl.time, "sleep", lambda x: None)
    rows, info = crawl.pages(250, True, first=FIRST, cache=tmp_path)
    assert "overlapping" in info["stopped"] and op.open.call_count == 2
    assert len(classify(rows, [])[1]) == 25


@pytest.mark.parametrize("target", [20, 50, 100, 250])
def test_page_schedule_without_real_records(target, monkeypatch, tmp_path):
    # Test the scheduler only. Tokens have no movie metadata or usable Douban IDs.
    offsets = []

    def page(offset, cache):
        offsets.append(offset)
        folder = cache / f"page-{offset:03d}"
        folder.mkdir()
        meta = dict(META, url=crawl.HOST + crawl.url_path(offset))
        (folder / "manifest.json").write_text(
            json.dumps(dict(requests=[meta])), encoding="utf8"
        )

    def records(folder):
        return [{"source_id": f"test-only:{folder.name}:{i}"} for i in range(25)]

    monkeypatch.setattr(crawl, "collect", page)
    monkeypatch.setattr(crawl, "clean", records)
    monkeypatch.setattr(crawl.time, "sleep", lambda x: None)
    for _ in range(2):
        batch, state = crawl.pages(target, True, tmp_path / "no-first", tmp_path)
        assert len(batch) == target and state["stopped"] is None
    assert offsets == list(range(0, target, 25))
