"""Milestone C must never credit a matched, repeated or incomplete sample."""

import difflib
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mismatch"))

import control
import report
from report import grid

NOMINAL = "tt_p27_v300_i100"


STOP = grid.dr2.STOP_S
NEXT = grid.dr2.STOP_LADDER_S[1]


def repeating(stop_s, settled_q=1e-10, settled_gap=1.5e-9):
    """Edge rows that repeat over the last 40 periods, with the extrema in soft start."""
    start = grid.dr2.settled_from(stop_s)
    rows = [{"kind": "ls_off_hs_on", "command_off_s": 10e-6, "q_c": 0.25e-9, "dead_time_s": 1.4e-9},
            {"kind": "hs_off_ls_on", "command_off_s": 10.2e-6, "q_c": 1e-15, "dead_time_s": 1.9e-9}]
    for n in range(grid.dr2.SETTLED_PERIODS):
        base = start + n * grid.dr2.PERIOD_S
        rows.append({"kind": "ls_off_hs_on", "command_off_s": base + 0.498e-6,
                     "q_c": settled_q, "dead_time_s": settled_gap})
        rows.append({"kind": "hs_off_ls_on", "command_off_s": base + 0.2e-6,
                     "q_c": 1e-15, "dead_time_s": 2e-9})
    return rows


def evidence(stop_s=STOP, rows=None):
    periods = grid.dr2.graded_edges(stop_s) // 2
    edge = {"edges": periods, "q_max_c": 0.25e-9, "q_max_at_s": 1e-5,
            "overlap_max_s": 0, "overlap_max_at_s": 3.03e-6, "dead_min_s": 1.4e-9}
    return {"ngspice_exit": 0, "stress": {"xls": {"status": "unqualified"}}, "duration_s": stop_s,
            "edges": {"count": 2 * periods, "unscored": 0, "no_dead_time": 0, "not_settled": 0},
            "edges_whole_run": {k: edge.copy() for k in report.KINDS},
            "holdoff": {side: {"min_margin_v": 0.4} for side in ("hs", "ls")},
            "total_overlap_s": 0, "edge_rows": repeating(stop_s) if rows is None else rows}


def controls():
    trials = {}
    for name, base in grid.CORNERS.items():
        trials[name] = {}
        for label, enabled, seed in control.TRIALS:
            sections = grid.mos_mismatch(base).sections if enabled else base.sections
            trials[name][label] = {"sections": list(sections), "seed": seed,
                                   "current_a": {dev: seed if enabled else 1 for dev in control.CURRENTS}}
    return {"trials": trials, "pdk_version": "0.3.0", "osdi_sha256": {"test": "hash"},
            "ngspice": "ngspice-47"}


@pytest.mark.parametrize("name", [NOMINAL, "fs_m40_v300_i0", "ff_p125_v315_i250", "tt_p27_v300_i0"])
def test_deck_changes_only_mos_sections_seed_and_selected_retry(name, tmp_path, fake_pdk):
    base = grid.make_case(name)
    chosen = grid.mismatch_case(name, 200)
    if name == "fs_m40_v300_i0":
        assert chosen["solver_options"] == ["reltol=3e-4"]
        base["solver_options"] = chosen["solver_options"]
    if name == "tt_p27_v300_i0":
        assert chosen["max_step_ns"] == 0.5
        base["max_step_ns"] = 0.5
    original = grid.write_deck(base, tmp_path).read_text()
    sampled = grid.write_deck(chosen, tmp_path).read_text()
    mos = "mos_" + base["corner"]
    assert sampled.count(mos + "_mismatch\n") == 2
    assert sampled.count(".options seed=200\n") == 1
    assert sampled.replace(mos + "_mismatch\n", mos + "\n").replace(
        ".options seed=200\n", "").replace(", local MOS mismatch)", ")") == original


@pytest.mark.parametrize("seed", [-1, 0, 201, True, 1.5])
def test_protocol_seed_range(seed):
    with pytest.raises(ValueError, match="seed"):
        grid.mismatch_case(NOMINAL, seed)


def test_model_control_checks_each_family_and_replay():
    for label, bad in (("off2", 2), ("on2", 1), ("replay1", 2)):
        sample = controls()["trials"]
        sample["fs"][label]["current_a"]["lp"] = bad
        with pytest.raises(ValueError, match="fs/lp"):
            control.verify(sample)


def test_run_grade_requires_complete_run_and_both_edges():
    assert report.grade(evidence(), STOP) == "measured"  # equality at 0.25 nC
    assert report.graded_periods(STOP) == 340 and report.graded_periods(grid.dr2.B_STOP_S) == 604
    for updates, status in (({"aborted_at_s": 24e-6}, "nonconverged"),
                            ({"ngspice_exit": "timeout"}, "run_failed"),
                            ({"failed": "no waveform"}, "run_failed"),
                            ({"stress": {"xhs": {"status": "violation"}}}, "vgs_violation"),
                            ({"duration_s": 150e-6}, "incomplete_edges"),
                            ({"total_overlap_s": 0.1e-12}, "overlap"),
                            ({"edge_rows": None}, "no_edge_rows")):
        assert report.grade({**evidence(), **updates}, STOP) == status
    for kind in report.KINDS:
        for field, value, status in (("edges", 339, "incomplete_edges"),
                                     ("overlap_max_s", 1e-12, "overlap"),
                                     ("q_max_c", 0.2501e-9, "charge")):
            sample = evidence()
            sample["edges_whole_run"][kind][field] = value
            assert report.grade(sample, STOP) == status
    sample = evidence()
    sample["edges"]["count"] = 679
    assert report.grade(sample, STOP) == "incomplete_edges"
    sample = evidence()
    sample["holdoff"]["ls"]["min_margin_v"] = -0.001
    assert report.grade(sample, STOP) == "failed_holdoff"


def test_sample_verdict_grades_the_longest_run_but_any_failing_edge_fails():
    assert report.verdict({STOP: evidence()}) == ("pass", "")
    late = [{"kind": "ls_off_hs_on", "command_off_s": grid.dr2.settled_from(STOP) + 0.2e-6,
             "q_c": 0.25e-9, "dead_time_s": 1.4e-9}, *repeating(STOP)[1:]]
    late[0]["q_c"], late[1]["q_c"] = 0.2e-9, 0.2e-9
    assert report.verdict({STOP: evidence(rows=late)})[0] == "pending_extension"  # maximum too late
    for kind in report.KINDS:
        rows = repeating(STOP)
        rows = [e for e in rows if not (e["kind"] == kind and e["command_off_s"] < grid.dr2.SOFT_END_S)]
        edge = next(e for e in rows if e["kind"] == kind)
        edge["dead_time_s"] = 1.2e-9  # the shortest gap now sits in the last 40 periods
        assert report.verdict({STOP: evidence(rows=rows)})[0] == "pending_extension"
    uneven = repeating(STOP)
    for e in [e for e in uneven[2:] if e["kind"] == "ls_off_hs_on"][::2]:
        e["dead_time_s"] = 1.6e-9
    for rows in (repeating(STOP)[:-1], uneven):  # a missing period, then a spread past 2 ps
        assert report.verdict({STOP: evidence(rows=rows)}) == ("pending_extension", "does not repeat")
    full = grid.dr2.B_STOP_S
    assert report.verdict({full: evidence(full, rows=repeating(full)[:-1])})[0] == "unsettled"  # the cap
    # The longer run is graded once both are on record, unless either has a failing edge.
    short = evidence(rows=repeating(STOP)[:-1])  # measured, but it does not repeat
    assert report.verdict({STOP: short, NEXT: evidence(NEXT)}) == ("pass", "")
    bad = evidence()
    bad["edges_whole_run"]["ls_off_hs_on"]["q_max_c"] = 0.26e-9
    assert report.verdict({STOP: bad, NEXT: evidence(NEXT)}) == ("charge", f"at {STOP * 1e6:g} us")
    later = evidence(NEXT)
    later["edges_whole_run"]["ls_off_hs_on"]["q_max_c"] = 0.26e-9
    assert report.verdict({STOP: evidence(), NEXT: later}) == ("charge", f"at {NEXT * 1e6:g} us")


def test_control_verdict_requires_repetition_and_the_baseline():
    whole = {k: {"edges": 340, "dead_min_s": 1.5e-9, "q_max_c": 1.087616e-10, "q_max_at_s": 94.4981e-6,
                 "overlap_max_s": 0, "overlap_max_at_s": 0} for k in report.KINDS}
    baseline = {"edges_whole_run": whole}
    run = {**evidence(), "edges_whole_run": baseline["edges_whole_run"]}
    assert report.check_control("ff_p125_v315_i250", STOP, run, baseline) == ("control_pass", "")
    for field, value in (("q_max_c", 1.0877e-10), ("q_max_c", 1.088e-10), ("dead_min_s", 1.5006e-9),
                         ("q_max_at_s", 94.5e-6)):
        moved = {k: {**v, field: value} for k, v in baseline["edges_whole_run"].items()}
        status, reason = report.check_control("ff_p125_v315_i250", STOP, {**run, "edges_whole_run": moved}, baseline)
        assert status == ("control_drift" if field != "q_max_at_s" or value != 94.4981e-6 else status) and field in reason
    assert report.check_control("ff_p125_v315_i250", STOP, {**run, "edge_rows": repeating(STOP)[:-1]}, baseline) == (
        "control_pending_extension", "does not repeat")
    assert report.check_control("ff_p125_v315_i250", STOP, {**run, "aborted_at_s": 1e-6}, baseline) == ("nonconverged", "")


def test_reconcile_all_seeds_and_refuse_duplicates(tmp_path, fake_pdk):
    case = grid.mismatch_case(NOMINAL, 2, STOP)
    deck = grid.write_deck(case, tmp_path)
    model = controls()
    sample = {**evidence(), **{k: model[k] for k in ("ngspice", "osdi_sha256", "pdk_version")},
              "case": case, "deck_sha256": hashlib.sha256(deck.read_bytes()).hexdigest(),
              "sections": ["mos_tt_mismatch", "cap_typ"],
              "device_order": [d.name for d in grid.gate_stress.devices(deck.read_text())]}
    sample["stress"] = {dev: {"status": "unqualified"} for dev in sample["device_order"]}
    sample["edges_whole_run"]["ls_off_hs_on"]["q_max_c"] = 0.26e-9
    path = deck.with_suffix(".json")
    path.write_text(json.dumps(sample))
    by_tuple, matched = report.samples(model, [tmp_path])
    table = list(report.rows(by_tuple))
    assert len(table) == 10 and sum(r["failures"] for r in table) == 375
    assert [r["tuple"] for r in table] == list(grid.dr2.SEEDS)
    row = next(r for r in table if r["tuple"] == NOMINAL)
    assert (row["seeds"], row["ran"], row["failed_runs"], row["missing"], row["failures"]) == (25, 1, 1, 24, 25)
    assert row["failed_seeds"] == "2:charge" and row["baseline"] == "yes"
    assert next(r for r in table if r["tuple"] == "fs_p125_v315_i250")["baseline"] == "missing"
    assert matched == {}
    with pytest.raises(ValueError, match="duplicate"):
        report.samples(model, [tmp_path, tmp_path])
    with pytest.raises(ValueError, match="toolchain differs"):
        report.samples({**model, "osdi_sha256": {"test": "different"}}, [tmp_path])
    # Stale decks can carry a valid hash and still exercise a different fixture.
    original = deck.read_text()
    for old, new, diagnostic in (("mos_tt_mismatch\n", "mos_tt\n", "mos_tt'"),
                                 (".temp 27.0", ".temp 125.0", r"\.temp 125"),
                                 ("173.0450u 0 1n", "173.0450u 0 5n", "0 5n"),
                                 ("reltol=1e-4", "reltol=1e-3", "reltol=1e-3"),
                                 (".param vdd_val=3.0", ".param vdd_val=2.7", "vdd_val=2.7"),
                                 (".control\n", ".control\n  alterparam vdd_val=2.7\n", "alterparam")):
        assert old in original
        deck.write_text(original.replace(old, new, 1))
        sample["deck_sha256"] = hashlib.sha256(deck.read_bytes()).hexdigest()
        path.write_text(json.dumps(sample))
        with pytest.raises(ValueError, match=diagnostic):
            report.samples(model, [tmp_path])
    # A sample at a stop off the ladder is refused.
    deck.write_text(original)
    sample["deck_sha256"] = hashlib.sha256(deck.read_bytes()).hexdigest()
    off = {**sample, "case": {**case, "stop_s": 183.045e-6}}
    path.write_text(json.dumps(off))
    with pytest.raises(ValueError, match="ladder"):
        report.samples(model, [tmp_path])
    pilot = grid.write_deck(grid.mismatch_case(NOMINAL, 2), tmp_path)
    full = grid.dr2.B_STOP_S
    old = {**evidence(full), **{k: sample[k] for k in ("ngspice", "osdi_sha256", "pdk_version", "stress",
                                                       "device_order", "sections")},
           "case": grid.mismatch_case(NOMINAL, 2), "edge_rows": None,
           "deck_sha256": hashlib.sha256(pilot.read_bytes()).hexdigest()}
    pilot.with_suffix(".json").write_text(json.dumps(old))
    by_tuple, _ = report.samples(model, [tmp_path])
    assert report.verdict(by_tuple[NOMINAL][2]) == ("no_edge_rows", f"at {full * 1e6:g} us")


def test_control_run_is_reconciled_against_its_own_deck(tmp_path, fake_pdk):
    case = grid.control_case("ff_p125_v315_i250", STOP)
    deck = grid.write_deck(case, tmp_path)
    model = controls()
    run = {**evidence(), **{k: model[k] for k in ("ngspice", "osdi_sha256", "pdk_version")},
           "case": case, "deck_sha256": hashlib.sha256(deck.read_bytes()).hexdigest(),
           "sections": list(grid.CORNERS["ff"].sections),
           "device_order": [d.name for d in grid.gate_stress.devices(deck.read_text())]}
    run["stress"] = {dev: {"status": "unqualified"} for dev in run["device_order"]}
    deck.with_suffix(".json").write_text(json.dumps(run))
    _, matched = report.samples(model, [tmp_path])
    assert set(matched) == {"ff_p125_v315_i250"}
    report.BASELINES["ff_p125_v315_i250"] = {"edges_whole_run": run["edges_whole_run"]}
    assert report.check_control("ff_p125_v315_i250", STOP, matched["ff_p125_v315_i250"][1],
                                report.BASELINES["ff_p125_v315_i250"])[0] == "control_pass"
    seeded = grid.write_deck(grid.mismatch_case("ff_p125_v315_i250", 1, STOP), tmp_path).read_bytes()
    deck.write_bytes(seeded)  # a seeded deck under the control's name, hash updated to match
    run["deck_sha256"] = hashlib.sha256(seeded).hexdigest()
    deck.with_suffix(".json").write_text(json.dumps(run))
    with pytest.raises(ValueError, match="differs from the requested run"):
        report.samples(model, [tmp_path])


def test_case_statistics_and_adaptive_trigger():
    """Mean, spread, worst sample and the record's extension triggers, per direction."""
    def runs(gaps, qs):
        return {seed: {STOP: {**evidence(), "edges_whole_run": {
            "ls_off_hs_on": {"edges": 340, "q_max_c": q, "q_max_at_s": 1e-5, "overlap_max_s": 0,
                             "overlap_max_at_s": 0, "dead_min_s": g},
            "hs_off_ls_on": {"edges": 340, "q_max_c": 1e-15, "q_max_at_s": 1e-5, "overlap_max_s": 0,
                             "overlap_max_s": 0, "dead_min_s": 2e-9}}}}
                for seed, (g, q) in enumerate(zip(gaps, qs), 1)}
    wide = runs([1.50e-9, 1.55e-9, 1.60e-9, 1.40e-9, 1.45e-9], [1e-10] * 5)
    row = report.case_row(NOMINAL, wide, True)
    tag = "gap_lh"
    assert (row["passed"], row["failures"], row["missing"]) == (5, 20, 20)
    assert row[f"{tag}_mean"] == pytest.approx(1.5e-9) and row[f"{tag}_sd"] == pytest.approx(0.0791e-9, rel=1e-3)
    assert (row[f"{tag}_worst"], row[f"{tag}_worst_seed"]) == (1.40e-9, 4)
    assert row[f"{tag}_sigma"] == pytest.approx(1.5e-9 / 0.0791e-9, rel=1e-3) and row[f"{tag}_extend"] == 0
    tight = runs([1.50e-9, 1.55e-9, 1.60e-9, 1.40e-9, 1.499e-9], [1e-10] * 4 + [2.4e-10])
    row = report.case_row(NOMINAL, tight, True)
    assert row["q_lh_worst_seed"] == 5 and row["q_lh_extend"] == 1  # 240 pC: worst inside 5 sd
    same = runs([1.5e-9] * 3, [1e-10] * 3)
    row = report.case_row(NOMINAL, same, True)
    assert (row[f"{tag}_sd"], row[f"{tag}_sigma"], row[f"{tag}_extend"]) == (0, None, "zero_spread")
    one = runs([1.5e-9], [1e-10])
    row = report.case_row(NOMINAL, one, True)
    assert (row[f"{tag}_sd"], row[f"{tag}_sigma"], row[f"{tag}_extend"]) == (None, None, 0)
    bare = report.case_row(NOMINAL, {}, False)
    assert bare["failures"] == 25 and bare["gap_lh_extend"] is None and bare["gap_lh_sigma"] is None
    # A sample that has not repeated yet is neither passing nor contributing to the spread.
    pending = {1: {STOP: evidence(rows=repeating(STOP)[:-1])}}
    row = report.case_row(NOMINAL, pending, True)
    assert (row["passed"], row["pending"], row["failures"]) == (0, 1, 25)
    assert row["pending_seeds"] == "1@173.045us:does not repeat" and row["gap_lh_extend"] is None


def test_batch_image_pdk_marker(fake_pdk):
    (fake_pdk / ".fetched-version").unlink()
    (fake_pdk / ".pdk-store.json").write_text('{"name":"ihp-sg13g2","version":"0.3.0"}')
    assert grid.find_pdk().version == "0.3.0"


def test_deck_from_another_install_is_accepted(tmp_path, fake_pdk):
    deck = grid.write_deck(grid.mismatch_case(NOMINAL, 7, STOP), tmp_path)
    assert str(fake_pdk) in deck.read_text()
    assert report.portable(deck.read_bytes()) == report.expected_deck(NOMINAL, 7, STOP)
    ctl = grid.write_deck(grid.control_case(NOMINAL, STOP), tmp_path)
    assert report.portable(ctl.read_bytes()) == report.written_deck(NOMINAL, STOP, False)


def test_release_marker_above_the_variant_directory(fake_pdk):
    (fake_pdk / ".fetched-version").rename(fake_pdk.parent / ".fetched-version")
    assert grid.find_pdk().version == "0.3.0"
    (fake_pdk / ".pdk-store.json").write_text('{"name":"ihp-sg13g2","version":"0.4.0"}')
    assert grid.find_pdk().version == "0.4.0"  # the variant's own marker wins


@pytest.mark.parametrize("stop_us", [173.045, 293.045, 305.045])
def test_sampled_window_changes_only_the_stop(stop_us, tmp_path, fake_pdk):
    """A DR-0002 sample is the pilot's full-window sample with a shorter tran and PWL."""
    full = grid.mismatch_case("ff_p125_v315_i250", 1)
    sampled = grid.mismatch_case("ff_p125_v315_i250", 1, stop_us * 1e-6)
    assert sampled == {**full, "stop_s": pytest.approx(stop_us * 1e-6)}
    before = grid.write_deck(full, tmp_path).read_text()
    after = grid.write_deck(sampled, tmp_path).read_text()
    assert f"tran 1n {stop_us:.4f}u 0 1n" in after
    if stop_us == 305.045:
        assert after == before  # the ladder ends at B's stop: the pilot's sample
        return
    diff = [l for l in difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=0)
            if l[:1] in "+-" and not l.startswith(("+++", "---"))]
    pwl = lambda l: l[1:].lstrip().startswith("+")  # a continuation line of the PWL
    # Apart from PWL points past the stop, only the tran line moves.
    assert [l for l in diff if not pwl(l)] == [
        "-  tran 1n 305.0450u 0 1n", f"+  tran 1n {stop_us:.4f}u 0 1n"]
    # Each command's PWL is cut at the stop; every point added or removed lies past it.
    assert len([l for l in diff if pwl(l) and l.startswith("+")]) == 2
    assert all(float(l[2:].split()[0][:-1]) > stop_us * 1e3 for l in diff if pwl(l))
    expected = grid.SETTLED if stop_us == 305.045 else (stop_us - 0.045) * 1e-6 - 40 * grid.bench.PERIOD
    assert grid.settled_from(sampled["stop_s"]) == pytest.approx(expected)


@pytest.mark.parametrize("stop_us", [173.0, 183.045, 313.045, 0, -1, "173.045"])
def test_window_ladder_rejects_other_stops(stop_us):
    with pytest.raises(ValueError, match="ladder"):
        grid.mismatch_case(NOMINAL, 1, stop_us * 1e-6 if not isinstance(stop_us, str) else stop_us)
    with pytest.raises(ValueError, match="ladder"):
        grid.control_case(NOMINAL, 1.0)
    assert [round(s * 1e6, 3) for s in grid.dr2.STOP_LADDER_S] == [
        173.045, 193.045, 213.045, 233.045, 253.045, 273.045, 293.045, 305.045]


def test_control_is_the_matched_b_case_at_the_window(tmp_path, fake_pdk):
    """The truncation control differs from seed 1 only by the model sections and seed."""
    ctl = grid.control_case("ff_p125_v315_i250", 173.045e-6)
    base = {**grid.selected_cases()["ff_p125_v315_i250"], "stop_s": 173.045e-6}
    assert ctl == {**base, "tuple_id": "ff_p125_v315_i250", "id": "ff_p125_v315_i250-ctl"}
    assert "seed" not in ctl
    matched = grid.write_deck(ctl, tmp_path).read_text()
    seeded = grid.write_deck(grid.mismatch_case("ff_p125_v315_i250", 1, 173.045e-6), tmp_path).read_text()
    assert matched == seeded.replace("mos_ff_mismatch\n", "mos_ff\n").replace(
        ".options seed=1\n", "").replace(", local MOS mismatch)", ")")


def test_sampled_runs_are_graded_per_edge():
    """Every seeded or control case is a DR-0002 run; a milestone B case is not."""
    assert grid.sampled(grid.mismatch_case(NOMINAL, 1, 173.045e-6))
    assert grid.sampled(grid.control_case(NOMINAL, 173.045e-6))
    assert not grid.sampled(grid.make_case(NOMINAL))
    assert grid.sampled(grid.mismatch_case(NOMINAL, 1))  # the ladder ends at B's stop
    edge = {"kind": "ls_off_hs_on", "command_off_s": 1e-6, "q_c": 1e-12, "dead_time_s": 1e-9,
            "gates_settled": True, "status": "complete", "overlap_s": 0.0, "start_s": 1e-6}
    assert grid.edge_rows([edge, {"kind": "hs_off_ls_on"}]) == [
        {k: edge[k] for k in grid.EDGE_ROWS}, {"kind": "hs_off_ls_on", "command_off_s": None,
                                               "q_c": None, "dead_time_s": None,
                                               "gates_settled": None, "status": None}]
