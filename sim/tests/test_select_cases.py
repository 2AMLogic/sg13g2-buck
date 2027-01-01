"""The sampled case list of DR-0002 must keep matching its evidence and its record."""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mismatch"))

import select_cases

RECORD = (Path(__file__).resolve().parents[2]
          / "spec/decision-records/DR-0002-mismatch-sampling.md")


def test_claims_still_hold():
    """Check the selection, window and budget against committed evidence."""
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
    assert f"| Seeded samples | 27,000 | {sum(select_cases.SEEDS.values())}," in text
    assert f"{select_cases.STOP_S * 1e6:.3f} µs" in text
    assert "0.25 nC" in text


def test_staged_budget_matches_selection(capsys):
    """Only seeded runs provide coverage. The matched control also costs time."""
    samples = sum(select_cases.SEEDS.values())
    calibration = 2 * len(select_cases.BOUNDING)
    assert calibration == 10
    assert samples - calibration == 365

    assert select_cases.main([]) == 0
    report = capsys.readouterr().out
    record = RECORD.read_text()
    for stage, seeded, controls in (("Calibration", calibration, 1),
                                    ("Remainder", samples - calibration, 0),
                                    ("Total", samples, 1)):
        prefix = f"| {stage} | {seeded} | {controls} | {seeded + controls} |"
        row = next((line for line in report.splitlines() if line.startswith(prefix)), None)
        assert row, f"missing budget row starting with {prefix}"
        assert row in record


def test_cost_includes_matched_control():
    cost = select_cases.cost()
    assert cost["samples"] == sum(select_cases.SEEDS.values()) == 375
    assert cost["controls"] == 1
    assert cost["runs"] == 376
    for per_run, hours, spot, on_demand in cost["rows"].values():
        assert hours == pytest.approx(376 * per_run)
        assert spot == pytest.approx(hours * select_cases.SPOT_USD_H)
        assert on_demand == pytest.approx(hours * select_cases.ONDEMAND_USD_H)
    assert cost["untruncated_h"] == pytest.approx(376 * cost["worst_s"] / 3600)


def test_record_uses_per_case_confidence_bounds():
    """Each case starts at seed 1, so the largest seed count sets the distinct total."""
    counts = set(select_cases.SEEDS.values())
    counting = RECORD.read_text().split("## What the seed counts prove")[1].split("\n## ")[0]
    assert f"{max(counts)} distinct instances" in counting
    expected = {f"{1 - 0.05 ** (1 / n):.1%}" for n in counts | {200}}
    assert set(re.findall(r"\d+\.\d+%", counting)) == expected


def test_list_output_is_the_work_list(capsys):
    """`--format list` prints one line per sampled case, bounding tuples first."""
    assert select_cases.main(["--format", "list"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"{case} {select_cases.SEEDS[case]}"
        for case in select_cases.BOUNDING + select_cases.SENSITIVITY
    ]
