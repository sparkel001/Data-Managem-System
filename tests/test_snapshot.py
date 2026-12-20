"""Portable input regression, independent of local archives or credentials."""
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from manual_validation import validate_batch


def sample(**fields):
    url="https://movie.douban.com/subject/90000000001/"
    return dict(source_id="90000000001",title="TEST",source_url=url,release_year=2020,
                verified_on="2026-01-01",synopsis="TEST",external_reviews=[],tags=["TEST"],
                people=[dict(name="TEST",source_person_id="90000000002",credit_role="director")],
                source_score="8.1",vote_count=1,field_sources=dict.fromkeys(
                    "source_id title release_year synopsis people tags source_score vote_count".split(),url),**fields)


@pytest.mark.parametrize("fields",[
    dict(captured_at="2026-05-14T01:30:00+08:00"),dict(capture_precision="date",capture_date="2026-05-14"),
    dict(capture_precision="year",capture_year=2026),dict(capture_precision="unknown"),
    dict(capture_precision="range",capture_date="2025-01-01",capture_end="2026-01-01")])
def test_times(fields):
    validate_batch([sample(**fields)])


@pytest.mark.parametrize("fields",[
    dict(captured_at="2026-05-14T01:30:00"),dict(capture_precision="date",capture_date="2026-02-30"),
    dict(capture_precision="year",capture_year=False),dict(capture_precision="unknown",capture_year=2026),
    dict(capture_precision="range",capture_date="2026-05-14",capture_end="2025-05-14")])
def test_invalid_times(fields):
    with pytest.raises(ValueError):
        validate_batch([sample(**fields)])
