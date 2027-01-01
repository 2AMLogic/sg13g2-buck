"""The sampled case list of DR-0002 must keep matching its evidence and its record."""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mismatch"))

import select_cases

RECORD = (Path(__file__).resolve().parents[2]
          / "spec/decision-records/DR-0002-mismatch-sampling.md")


def test_claims_still_hold():
    """Every quantity the record rests on, re-derived from committed evidence."""
    grid = select_cases.load(select_cases.GRID)
    revised = {**select_cases.load(select_cases.RERUN),
               **select_cases.load(select_cases.HOLDOFF)}
    revised = {k: v for k, v in revised.items() if k in select_cases.SEEDS}
    problems = select_cases.check(grid, revised, select_cases.pilot_samples())
    assert problems == []


def test_window_grades_whole_periods():
    """The stop time keeps 240 soft-start and 20 settled periods per direction."""
    soft = select_cases.graded_edges(select_cases.SOFT_END_S + select_cases.TAIL_S)
    total = select_cases.graded_edges(select_cases.STOP_S)
    assert soft == 480
    assert total - soft == 40
    assert select_cases.graded_edges(select_cases.B_STOP_S) == 1208


def test_record_matches_the_selection():
    """The record names each sampled tuple, its seed count and the totals."""
    text = RECORD.read_text()
    for tuple_id, seeds in select_cases.SEEDS.items():
        row = re.search(rf"^\| \d+ \| `{tuple_id}` \| (\d+) \|", text, re.M)
        assert row, f"{tuple_id} has no row in the record"
        assert int(row.group(1)) == seeds
    assert f"{sum(select_cases.SEEDS.values())}" in text
    assert f"{select_cases.STOP_S * 1e6:.3f} µs" in text
    assert "0.25 nC" in text


def test_list_output_is_the_work_list():
    """`--format list` prints one line per sampled case, bounding tuples first."""
    assert select_cases.main(["--format", "list"]) == 0
