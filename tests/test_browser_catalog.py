"""Replay the browser probes against disposable data and synthetic WebP files."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from contextlib import contextmanager

import pytest
import psycopg
pytestmark = pytest.mark.browser
from app import web
from test_frontend import serve


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf8")


@pytest.fixture(scope="module")
def media(tmp_path_factory, postgres_pair):
    from PIL import Image
    root = tmp_path_factory.mktemp("media")
    local = root / "data/external_datasets"
    merged = local / "merged"
    small = merged / "posters"
    large = local / "hd_posters/detail"
    for directory in [small, large, local / "phase9"]:
        directory.mkdir(parents=True)
    manifest, hd, facts = {}, {}, []
    for i in range(1,251):
        sid = {1: "1292052", 3: "1889243"}.get(i, str(98000000+i))
        facts.append(dict(source_id=sid, historical=dict(snapshot_date="2026-05-14",score=9.2,votes=1000+i)))
        def swatch(folder, width):
            path = folder / (sid+".webp")
            Image.new("RGB", (width,width*3//2), (i,80,90)).save(path, lossless=True)
            return hashlib.sha256(path.read_bytes()).hexdigest()
        digest = swatch(small,270)
        manifest[sid] = dict(sha256=digest)
        if i in (1,3,4):
            hd[sid] = dict(base=digest,width=810,sha256=swatch(large,810))
    dump(merged / "posters.json", manifest)
    dump(merged / "movies.json", facts)
    dump(large / "index.json", hd)
    dump(root / ".filmnote/poster-approvals.json", {k:v["sha256"] for k,v in manifest.items()})
    return root


@contextmanager
def archive_subset(pg, enabled):
    if not enabled:
        yield
        return
    # Reproduce the archive mode with just the two course comments in this fixture.
    with psycopg.connect(dbname=pg.CATALOG, autocommit=True, **pg.ADMIN) as c:
        assert c.info.dbname == pg.CATALOG
        with c.transaction():
            c.execute("CREATE TEMP TABLE extra AS SELECT * FROM external_reviews WHERE source_review_id IS NULL")
            assert c.execute("DELETE FROM external_reviews WHERE source_review_id IS NULL").rowcount == 1248
        try:
            yield
        finally:
            c.execute("INSERT INTO external_reviews OVERRIDING SYSTEM VALUE SELECT * FROM extra")


@pytest.mark.parametrize("probe", ["ux_browser","hd_browser","release","governance","phase9_live"])
def test_catalog_browser(probe, postgres_pair, media, monkeypatch):
    monkeypatch.setattr(web, "ROOT", media)
    script = Path(__file__).with_name(probe+".cjs").resolve()
    # Keep generated screenshots outside the supplied evidence directories.
    archive = probe == "phase9_live"
    with archive_subset(postgres_pair, archive), serve() as origin:
        subprocess.run([os.getenv("ND_NODE","node"), str(script), origin, "2"],
                       cwd=media, timeout=210, check=True)
