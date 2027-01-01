"""The sampled case list of DR-0002 must keep matching its evidence and its record."""

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mismatch"))

import select_cases

RECORD = (Path(__file__).resolve().parents[2]
          / "spec/decision-records/DR-0002-mismatch-sampling.md")


@pytest.fixture
def evidence():
    """A fresh copy of the committed evidence, in the order check() takes it."""
    revised = {**select_cases.load(select_cases.RERUN),
               **select_cases.load(select_cases.HOLDOFF)}
    return {"grid": select_cases.load(select_cases.GRID),
            "revised": {k: v for k, v in revised.items() if k in select_cases.SEEDS},
            "pilot": select_cases.pilot_samples(), "trace": select_cases.load_trace()}


def test_claims_still_hold(evidence):
    """Check the selection, window and budget against committed evidence."""
    assert select_cases.check(**evidence) == []


@pytest.mark.parametrize("stage", ["grid", "revised"])
@pytest.mark.parametrize("kind", [select_cases.BINDING, select_cases.QUIET])
@pytest.mark.parametrize("at", [149.4981e-6, 200.4981e-6])
def test_late_gap_minimum_in_a_kept_baseline_is_rejected(evidence, stage, kind, at):
    """A shortest gap after soft start fails, inside the window or beyond it."""
    edge = evidence[stage]["ff_p125_v315_i250"]["edges"][f"{kind}/after_soft_start"]
    edge["dead_min_s"], edge["dead_min_at"]["time_s"] = 1e-9, at
    problems = select_cases.check(**evidence)
    assert any("ff_p125_v315_i250" in p and kind in p and "extend the window" in p
               for p in problems)


def test_late_gap_minimum_in_a_dropped_tuple(evidence):
    """Five dropped tuples reach theirs at 143-150 us. The last 40 periods are too late."""
    edge = evidence["grid"]["ss_p27_v270_i0"]["edges"]["ls_off_hs_on/after_soft_start"]
    assert select_cases.SOFT_END_S < edge["dead_min_at"]["time_s"] < 150e-6
    edge["dead_min_at"]["time_s"] = 153.4981e-6
    assert any("ss_p27_v270_i0" in p for p in select_cases.check(**evidence))


def test_missing_evidence_is_rejected(evidence):
    problems = select_cases.check(evidence["grid"], {}, {}, evidence["trace"])
    for name in set(select_cases.SEEDS) - select_cases.NO_BASELINE:
        assert f"the revised-stage baseline of {name} is missing" in problems
    for name in select_cases.PILOT_SAMPLES:
        assert f"pilot sample {name} is missing" in problems


def test_window_grades_whole_periods():
    """The stop time keeps 240 soft-start periods and 100 after them per direction."""
    soft = select_cases.graded_edges(select_cases.SOFT_END_S + select_cases.TAIL_S)
    total = select_cases.graded_edges(select_cases.STOP_S)
    assert soft == 480
    assert total - soft == 200
    assert select_cases.graded_edges(select_cases.B_STOP_S) == 1208


def test_settled_repetition_on_the_nominal_trace(evidence):
    trace = evidence["trace"]
    assert select_cases.repeats(trace, select_cases.STOP_S)
    # 20 periods after soft start are still ringing, however many are compared.
    assert not select_cases.repeats(trace, 133.045e-6, periods=20)
    assert not select_cases.repeats(trace, 143.045e-6)
    # At the ring's turning point 20 periods look settled, so 40 are required.
    assert select_cases.repeats(trace, 143.045e-6, periods=20)


@pytest.mark.parametrize("field,step", [("q_c", 1.5e-12), ("dead_time_s", 3e-12)])
@pytest.mark.parametrize("kind", [select_cases.BINDING, select_cases.QUIET])
def test_drift_before_the_stop_is_not_settled(evidence, kind, field, step):
    trace = evidence["trace"]
    last = [e for e in trace if e["kind"] == kind and e["command_off_s"] < select_cases.STOP_S][-1]
    last[field] += step
    assert not select_cases.repeats(trace, select_cases.STOP_S)
    assert any("does not repeat" in p for p in select_cases.check(**evidence))


def test_incomplete_edges_are_not_settled(evidence):
    trace = evidence["trace"]
    last = [e for e in trace if e["command_off_s"] < select_cases.STOP_S][-1]
    assert not select_cases.repeats([e for e in trace if e is not last], select_cases.STOP_S)


@pytest.mark.parametrize("field", ["q_c", "dead_time_s", "command_off_s"])
@pytest.mark.parametrize("kind", [select_cases.BINDING, select_cases.QUIET])
def test_nonfinite_edge_is_not_settled(evidence, kind, field):
    """min() and max() skip a trailing NaN, so the last edge is the one to break."""
    [e for e in evidence["trace"] if e["kind"] == kind][-1][field] = float("nan")
    assert not select_cases.repeats(evidence["trace"], select_cases.B_STOP_S)
    assert any("does not repeat" in p for p in select_cases.check(**evidence))


@pytest.mark.parametrize("text", ["NaN", ""])
@pytest.mark.parametrize("column", ["q_c", "dead_time_s"])
def test_unmeasured_edge_in_the_csv_fails_the_check(monkeypatch, tmp_path, column, text):
    header, *rows = select_cases.TRACE.read_text().splitlines()
    last = rows[-1].split(",")
    last[header.split(",").index(column)] = text
    copy = tmp_path / "edges.csv"
    copy.write_text("\n".join([header, *rows[:-1], ",".join(last)]) + "\n")
    monkeypatch.setattr(select_cases, "TRACE", copy)
    assert not select_cases.repeats(select_cases.load_trace(), select_cases.B_STOP_S)
    assert select_cases.main(["--check"]) == 1


@pytest.mark.parametrize("kind", [select_cases.BINDING, select_cases.QUIET])
def test_duplicate_edge_does_not_replace_a_missing_period(evidence, kind):
    """The edge count stays at 40 per window, but one period has two and one has none."""
    edges = [e for e in evidence["trace"] if e["kind"] == kind]
    for i in range(1, len(edges), select_cases.SETTLED_PERIODS):
        edges[i].update(edges[i - 1])
    assert not select_cases.repeats(evidence["trace"], select_cases.B_STOP_S)
    assert any("does not repeat" in p for p in select_cases.check(**evidence))


@pytest.mark.parametrize("stage", ["grid", "revised"])
def test_nonfinite_case_measure_is_rejected(evidence, stage):
    run = evidence[stage]["tt_p27_v300_i100"]
    run["edges_whole_run"][select_cases.QUIET]["q_max_c"] = float("nan")
    assert any("tt_p27_v300_i100 has a measure that is not finite" in p
               for p in select_cases.check(**evidence))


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
    calibration = len(select_cases.SEEDS)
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
    settled = [line for line in report.splitlines() if re.match(r"\| \d+–\d+ \|", line)]
    assert len(settled) == 6
    for row in settled:
        assert row in record


def test_spend_gate_counts_the_approved_reruns(capsys):
    """The allowance covers the repository: three baselines fit beside C, all 102 do not."""
    cost = select_cases.cost()
    worst, mean = cost["worst_s"], cost["mean_s"]
    campaign = cost["rows"]["worst job"][3]
    assert select_cases.repository_cost(0, worst)[2] == pytest.approx(campaign)
    for reruns, needs_decision in ((len(select_cases.NO_BASELINE), False),
                                   (select_cases.APPROVED_RERUNS, True)):
        for full_s in (worst, mean):
            total = select_cases.repository_cost(reruns, full_s)[2]
            # A rerun keeps milestone B's full window, so it is not scaled by the ratio.
            rerun_usd = reruns * full_s / 3600 * select_cases.ONDEMAND_USD_H
            own = select_cases.price(cost["runs"], full_s)[2]
            assert total == pytest.approx(own + rerun_usd)
            assert (total > select_cases.BUDGET_USD) is needs_decision

    assert select_cases.main([]) == 0
    record = RECORD.read_text()
    rows = [line for line in capsys.readouterr().out.splitlines()
            if line.startswith("| Campaign a")]
    assert [row.endswith("| required |") for row in rows] == [False, False, True]
    for row in rows:
        assert row in record


def test_extension_crosses_the_allowance():
    """The record's example of why the spend gate covers extensions too."""
    cost = select_cases.cost()
    runs = cost["runs"] + 200 - 50
    hours, spot, on_demand = select_cases.price(runs, cost["worst_s"])
    assert cost["rows"]["worst job"][3] < select_cases.BUDGET_USD < on_demand
    gate = RECORD.read_text().split("### Spend gate")[1].split("\n### ")[0]
    assert f"{runs} runs, {hours:.1f} h, ${spot:.2f} Spot or ${on_demand:.2f} on demand" in gate
    fits = select_cases.repository_cost(len(select_cases.NO_BASELINE), cost["worst_s"])[2]
    assert f"${select_cases.BUDGET_USD - fits:.2f} of headroom" in gate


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


@pytest.mark.parametrize("check", [[], ["--check"]])
def test_list_output_is_the_work_list(capsys, check):
    """`--format list` prints one line per sampled case, bounding tuples first."""
    assert select_cases.main(["--format", "list", *check]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"{case} {select_cases.SEEDS[case]}"
        for case in select_cases.BOUNDING + select_cases.SENSITIVITY
    ]
