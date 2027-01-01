"""Milestone C must never credit a matched, repeated or incomplete sample."""

import csv
import difflib
import gzip
import hashlib
import io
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


def edges(stop_s, ls_off, hs_off):
    """Every edge of a window; ``ls_off`` and ``hs_off`` give (charge, gap) by period."""
    rows = []
    for n in range(grid.dr2.graded_edges(stop_s) // 2):
        for kind, at, (q, gap) in (("hs_off_ls_on", 0.2e-6, hs_off(n)), ("ls_off_hs_on", 0.498e-6, ls_off(n))):
            rows.append({"kind": kind, "command_off_s": edge_time(n, at), "q_c": q, "dead_time_s": gap,
                         "gates_settled": True, "status": "complete"})
    return rows


def edge_time(period, into=0.498e-6):
    return grid.dr2.T_EN_S + period * grid.dr2.PERIOD_S + into


def repeating(stop_s=STOP):
    """A window whose last 40 periods repeat, with the extrema in soft start."""
    return edges(stop_s, lambda n: (0.25e-9, 1.4e-9) if n == 14 else (1e-10, 1.5e-9),
                 lambda n: (1e-15, 1.9e-9 if n == 14 else 2e-9))


def unsettled(rows):
    """The same edges with the last gap 3 ps off, so the last periods do not repeat."""
    return [*rows[:-1], {**rows[-1], "dead_time_s": rows[-1]["dead_time_s"] + 3e-12}]


def evidence(stop_s=STOP, rows=None, overlap=0.0):
    """A finished run whose summaries follow from its edge rows, as the scorer writes them."""
    rows = repeating(stop_s) if rows is None else rows
    whole, phases = {}, {}
    for kind in report.KINDS:
        chosen = [e for e in rows if e["kind"] == kind and e["q_c"] is not None]
        most = max(chosen, key=lambda e: e["q_c"])
        for phase, later in (("soft_start", False), ("after_soft_start", True)):
            part = [e for e in chosen if e["command_off_s"] and (e["command_off_s"] >= 123e-6) == later]
            if not part:
                continue
            peak = max(part, key=lambda e: e["q_c"])
            short = min((e for e in part if e["dead_time_s"] is not None), key=lambda e: e["dead_time_s"])
            phases[f"{kind}/{phase}"] = {
                "edges": len(part), "q_max_c": peak["q_c"], "q_max_time_s": peak["command_off_s"],
                "dead_min_s": short["dead_time_s"], "dead_min_at": {"time_s": short["command_off_s"]},
                "overlap_max_s": overlap if kind == "ls_off_hs_on" and not later else 0.0}
        whole[kind] = {"edges": len(chosen), "q_max_c": most["q_c"], "q_max_at_s": most["command_off_s"],
                       "overlap_max_s": overlap if kind == "ls_off_hs_on" else 0.0, "overlap_max_at_s": chosen[0]["command_off_s"],
                       "dead_min_s": min(e["dead_time_s"] for e in chosen if e["dead_time_s"] is not None),
                       "not_settled": sum(not e["gates_settled"] for e in chosen)}
    return {"ngspice_exit": 0, "stress": {"xls": {"status": "unqualified"}}, "duration_s": stop_s,
            "edges": {"count": len(rows), "unscored": sum(e["q_c"] is None for e in rows),
                      "no_dead_time": sum(e["dead_time_s"] is None for e in rows),
                      "not_settled": sum(not e["gates_settled"] for e in rows), **phases},
            "edges_whole_run": whole, "edge_rows": rows,
            "holdoff": {side: {"min_margin_v": 0.4} for side in ("hs", "ls")}, "total_overlap_s": 0}


def case_row(*args):
    return report.reconcile_case(*args)[0]


def changed(n, rows=None, **values):
    """Edge rows with one edge's fields changed."""
    rows = list(repeating() if rows is None else rows)
    rows[n] = {**rows[n], **values}
    return rows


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
    assert report.grade(evidence(overlap=1e-12), STOP) == "overlap"
    for n in (28, 29):  # one edge of each direction
        assert report.grade(evidence(rows=changed(n, q_c=0.2501e-9)), STOP) == "charge"
    sample = evidence()
    sample["holdoff"]["ls"]["min_margin_v"] = -0.001
    assert report.grade(sample, STOP) == "failed_holdoff"


def test_every_edge_of_the_window_must_be_measured_in_order():
    """Consistent summaries do not make up for a window with a hole in it."""
    good = repeating()
    swapped = [*good[:40], good[41], good[40], *good[42:]]
    for rows in (good[:-1], good[1:], [*good, good[-1]], [*good[:-1], good[-3]], swapped,
                 changed(40, command_off_s=good[42]["command_off_s"]), changed(40, kind="ls_off_hs_on"),
                 changed(40, q_c=None), changed(40, dead_time_s=None), changed(40, command_off_s=None),
                 changed(40, gates_settled=False), changed(40, status="gates_not_settled")):
        run = evidence(rows=rows)
        assert report.edge_mismatch(run) is None
        assert report.grade(run, STOP) == "incomplete_edges"
        assert report.needs_longer(run, STOP) is None  # no window conclusion from it either


def test_record_ids_are_not_dated_before_their_fleet_jobs():
    """A hand-typed year once filed the calibration a year before the pilot it follows."""
    found = [*report.RECORDS.glob("*/attempts.json")]
    assert found
    for path in found:
        submitted = json.loads(path.read_text())["submitted"]  # e.g. 2027-01-01T20:02Z
        assert path.parent.name[:13] >= submitted.replace("-", "").replace(":", "").replace("T", "-")[:13], path
        assert (report.HERE / f"records/{path.parent.name}.md").is_file()


@pytest.mark.parametrize("name", ["ff_m40_v315_i250", "ff_p125_v315_i0", "ff_p125_v315_i250", "fs_p125_v315_i250",
                                  "sf_p125_v315_i250", "sf_p27_v300_i0", "tt_p125_v315_i250"])
def test_retained_samples_are_credited_only_as_their_edges_read(name):
    """Any edge row that its own summary does not reflect takes the credit away."""
    record = report.HERE / f"results/20270101-200226-1bb8be6/samples/{name}-s001.json.gz"
    run = json.loads(gzip.decompress(record.read_bytes()))
    assert report.edge_mismatch(run) is None and report.grade(run, STOP) == "measured"
    rows = run["edge_rows"]
    shortest = min(range(1, 680, 2), key=lambda n: rows[n]["dead_time_s"])
    for bad in (changed(1, rows, q_c=260e-12), rows[:1] + rows[2:], changed(0, rows, dead_time_s=1e-12),
                changed(shortest, rows, dead_time_s=3e-9), changed(5, rows, gates_settled=False),
                changed(5, rows, q_c=None), changed(5, rows, dead_time_s=None)):
        tampered = {**run, "edge_rows": bad}
        assert report.edge_mismatch(tampered) is not None
        assert report.verdict({STOP: tampered}) == ("inconsistent_edges", f"at {STOP * 1e6:g} us")
        # The shorter run of an extended sample is held to the same rule.
        assert report.verdict({STOP: tampered, NEXT: evidence(NEXT)})[0] == "inconsistent_edges"
    for tampered, _ in contradicted_phases(run):
        assert report.grade(tampered, STOP) == "inconsistent_edges"


def contradicted_phases(run):
    """Copies of a run with one summary field of one phase changed, and that field's name."""
    for kind in report.KINDS:
        for phase in ("soft_start", "after_soft_start"):
            key = f"{kind}/{phase}"
            held = run["edges"][key]
            for field, value in (("overlap_max_s", 1e-12), ("overlap_max_s", None), ("q_max_c", 260e-12),
                                 ("q_max_time_s", 1e-6), ("dead_min_s", 1e-12), ("dead_min_at", {"time_s": 1e-6}),
                                 ("edges", held["edges"] - 1)):
                yield {**run, "edges": {**run["edges"], key: {**held, field: value}}}, field
            yield {**run, "edges": {k: v for k, v in run["edges"].items() if k != key}}, "edges"


def test_phase_summaries_must_agree_with_the_run_and_its_edges():
    """An overlap shown only by a phase summary once left a run credited with none."""
    good = evidence()
    for tampered, field in contradicted_phases(good):
        assert field in report.edge_mismatch(tampered)
        assert report.grade(tampered, STOP) == "inconsistent_edges"
    # A run that stopped during soft start has no later phase, and is reported as what it is.
    stopped = {**evidence(rows=repeating()[:100]), "aborted_at_s": 28e-6}
    assert "ls_off_hs_on/after_soft_start" not in stopped["edges"]
    assert report.edge_mismatch(stopped) is None and report.grade(stopped, STOP) == "nonconverged"
    # The whole-run overlap has to be that of the phase holding the edge it names.
    worse = evidence(overlap=1e-12)
    assert report.edge_mismatch(worse) is None and report.grade(worse, STOP) == "overlap"
    for at_s in (edge_time(300), 12.6e-6, None):
        whole = {**worse["edges_whole_run"]}
        whole["ls_off_hs_on"] = {**whole["ls_off_hs_on"], "overlap_max_at_s": at_s}
        assert "overlap_max_s" in report.edge_mismatch({**worse, "edges_whole_run": whole})


def test_retained_report_holds_every_edge_of_its_samples():
    """The retained report identifies each retained sample by all its measurements, not its extrema."""
    root = report.HERE / "results/20270101-200226-1bb8be6"
    rows = json.loads((root / "report.json").read_text())["runs"]
    assert len(rows) == len([*(root / "samples").glob("*.json.gz")]) == 7
    for row in rows:
        path = root / f"samples/{row['tuple']}-s{row['seed']:03}.json.gz"
        run = json.loads(gzip.decompress(path.read_bytes()))
        again = report.attempt(row["tuple"], row["seed"], STOP, run)
        assert report.measured_by(again) == report.measured_by(row)
        quieter = {**run, "edge_rows": changed(5, run["edge_rows"], q_c=run["edge_rows"][5]["q_c"] / 2)}
        changes = report.attempt(row["tuple"], row["seed"], STOP, quieter)
        assert {k for k in row if changes[k] != again[k]} == {"edges_sha256"}


def test_sample_verdict_grades_the_longest_run_but_any_failing_edge_fails():
    assert report.verdict({STOP: evidence()}) == ("pass", "")
    late = len(repeating()) - 2 * grid.dr2.SETTLED_PERIODS  # the first edge of the last 40 periods
    for n, values in ((late + 1, {"q_c": 0.2505e-9}), (late + 1, {"dead_time_s": 1.3985e-9}),
                      (late, {"dead_time_s": 1.8985e-9})):
        # Everything repeats at the level of the extremum, which then falls in the last periods.
        rows = [{**e, "q_c": 0.24e-9 if e["kind"] == "ls_off_hs_on" else 1e-15, "dead_time_s":
                 1.4e-9 if e["kind"] == "ls_off_hs_on" else 1.9e-9} for e in repeating()]
        values = {"q_c": 0.2405e-9} if "q_c" in values else values
        status, reason = report.verdict({STOP: evidence(rows=changed(n, rows, **values))})
        assert status == "pending_extension" and "falls in the last 40 periods" in reason
    uneven = [{**e, "dead_time_s": 1.6e-9} if n % 4 == 1 else e for n, e in enumerate(repeating())]
    for rows in (unsettled(repeating()), uneven):  # a spread past 2 ps
        assert report.verdict({STOP: evidence(rows=rows)}) == ("pending_extension", "does not repeat")
    full = grid.dr2.B_STOP_S
    assert report.verdict({full: evidence(full, unsettled(repeating(full)))})[0] == "unsettled"  # the cap
    # The longer run is graded once both are on record, unless either has a failing edge.
    assert report.verdict({STOP: evidence(rows=unsettled(repeating())), NEXT: evidence(NEXT)}) == ("pass", "")
    bad = evidence(rows=changed(29, q_c=0.26e-9))
    assert report.verdict({STOP: bad, NEXT: evidence(NEXT)}) == ("charge", f"at {STOP * 1e6:g} us")
    later = evidence(NEXT, changed(29, repeating(NEXT), q_c=0.26e-9))
    assert report.verdict({STOP: evidence(), NEXT: later}) == ("charge", f"at {NEXT * 1e6:g} us")


def test_control_verdict_requires_repetition_and_the_baseline():
    name = report.CONTROL[0]
    baseline = measured_run(q=1.087616e-10)
    rows = baseline["edge_rows"]
    assert report.check_control(name, STOP, measured_run(q=1.087616e-10), baseline) == ("control_pass", "")
    for field, moved in (("q_max_c", measured_run(q=1.0877e-10)), ("q_max_c", measured_run(q=1.088e-10)),
                         ("dead_min_s", measured_run(q=1.087616e-10, gap=1.5006e-9)),
                         ("q_max_at_s", evidence(rows=changed(27, changed(29, rows, q_c=rows[27]["q_c"]),
                                                              q_c=rows[29]["q_c"])))):
        status, reason = report.check_control(name, STOP, moved, baseline)
        assert status == "control_drift" and field in reason
    assert report.check_control(name, STOP, evidence(rows=unsettled(rows)), baseline) == (
        "control_pending_extension", "does not repeat")
    assert report.check_control(name, STOP, {**baseline, "aborted_at_s": 1e-6}, baseline) == ("nonconverged", "")
    tampered = {**baseline, "edge_rows": changed(1, rows, q_c=260e-12)}
    assert report.check_control(name, STOP, tampered, baseline) == ("inconsistent_edges", "")


def test_reconcile_all_seeds_and_refuse_duplicates(tmp_path, fake_pdk):
    case = grid.mismatch_case(NOMINAL, 2, STOP)
    deck = grid.write_deck(case, tmp_path)
    model = controls()
    sample = {**evidence(rows=changed(29, q_c=0.26e-9)),
              **{k: model[k] for k in ("ngspice", "osdi_sha256", "pdk_version")}, "case": case, "deck_sha256": hashlib.sha256(deck.read_bytes()).hexdigest(),
              "sections": ["mos_tt_mismatch", "cap_typ"],
              "device_order": [d.name for d in grid.gate_stress.devices(deck.read_text())]}
    sample["stress"] = {dev: {"status": "unqualified"} for dev in sample["device_order"]}
    path = deck.with_suffix(".json")
    path.write_text(json.dumps(sample))
    by_tuple, matched = report.samples(model, [tmp_path])
    table = [case_row(name, runs, name in report.BASELINES) for name, runs in by_tuple.items()]
    assert len(table) == 10 and sum(r["failures"] for r in table) == 375
    assert [r["tuple"] for r in table] == list(grid.dr2.SEEDS)
    row = next(r for r in table if r["tuple"] == NOMINAL)
    assert (row["seeds"], row["ran"], row["failed"], row["missing"], row["failures"]) == (25, 1, 1, 24, 25)
    assert row["missing_seeds"] == "1 3-25"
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


def test_control_run_is_reconciled_against_its_own_deck(tmp_path, fake_pdk, monkeypatch):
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
    # 173.045e-6 and 173.045 * 1e-6 differ in the last bit and are one ladder step.
    assert set(matched) == {report.CONTROL} and report.CONTROL == ("ff_p125_v315_i250", pytest.approx(STOP))
    assert case["stop_s"] != report.CONTROL[1]
    monkeypatch.setitem(report.BASELINES, "ff_p125_v315_i250", {"edges_whole_run": run["edges_whole_run"]})
    assert report.check_control("ff_p125_v315_i250", STOP, matched[report.CONTROL],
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
        return {seed: {STOP: measured_run(q=q, gap=g)} for seed, (g, q) in enumerate(zip(gaps, qs), 1)}
    wide = runs([1.50e-9, 1.55e-9, 1.60e-9, 1.40e-9, 1.45e-9], [1e-10] * 5)
    row = case_row(NOMINAL, wide, True)
    tag = "gap_lh"
    assert (row["passed"], row["failures"], row["missing"], row["extension"]) == (5, 20, 20, "")
    assert row[f"{tag}_mean"] == pytest.approx(1.5e-9) and row[f"{tag}_sd"] == pytest.approx(0.0791e-9, rel=1e-3)
    assert (row[f"{tag}_worst"], row[f"{tag}_worst_seed"]) == (1.40e-9, 4)
    assert row[f"{tag}_sigma"] == pytest.approx(1.5e-9 / 0.0791e-9, rel=1e-3) and row[f"{tag}_extend"] == 0
    tight = runs([1.50e-9, 1.55e-9, 1.60e-9, 1.40e-9, 1.499e-9], [1e-10] * 4 + [2.4e-10])
    row = case_row(NOMINAL, tight, True)
    assert row["q_lh_worst_seed"] == 5 and row["q_lh_extend"] == 1  # 240 pC: worst inside 5 sd
    assert (row["seeds"], row["missing"], row["extension"]) == (200, 195, "outstanding")
    assert row["extension_triggers"] == "q_lh" and row["missing_seeds"] == "6-200"
    same = runs([1.5e-9] * 3, [1e-10] * 3)
    row = case_row(NOMINAL, same, True)
    assert (row[f"{tag}_sd"], row[f"{tag}_sigma"], row[f"{tag}_extend"]) == (0, None, "zero_spread")
    assert row[f"{tag}_margin"] == row[f"{tag}_worst_margin"] == pytest.approx(1.5e-9)
    assert row["q_lh_margin"] == row["q_lh_worst_margin"] == pytest.approx(1.5e-10)
    assert (row["control_repeat"], row["extension"]) == ("required", "")
    row = case_row(NOMINAL, runs([1.5e-9], [1e-10]), True)
    assert (row[f"{tag}_sd"], row[f"{tag}_sigma"], row[f"{tag}_extend"]) == (None, None, 0)
    bare = case_row(NOMINAL, {}, False)
    assert bare["failures"] == 25 and bare["gap_lh_extend"] is None and bare["gap_lh_sigma"] is None
    # A sample that has not repeated yet is neither passing nor contributing to the spread.
    row = case_row(NOMINAL, {1: {STOP: evidence(rows=unsettled(repeating()))}}, True)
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


def measured_run(stop_s=STOP, q=1e-10, gap=1.5e-9, overlap=0.0, settled=True):
    """A run whose LS-off charge maximum and shortest gap sit on different edges, periods 14 and 16."""
    rows = edges(stop_s, lambda n: (q if n == 14 else q - 2e-12, gap if n == 16 else gap + 2e-12),
                 lambda n: (q * 1e-5, gap + 0.1e-9) if n == 14 else (q * 0.9e-5, gap + 0.2e-9))
    return evidence(stop_s, rows if settled else unsettled(rows), overlap)


class Campaign:
    """A synthetic campaign on disk, reconciled through the report's command line."""

    def __init__(self, tmp_path, monkeypatch, capsys):
        self.root, self.capsys, self.decks = tmp_path / "runs", capsys, {}
        self.root.mkdir()
        self.out = {name: tmp_path / name for name in ("samples.csv", "report.json")}
        self.model = controls()
        self.control = tmp_path / "control.json"
        self.control.write_text(json.dumps(self.model))
        records = tmp_path / "results"
        records.mkdir()
        monkeypatch.setattr(report, "RECORDS", records)
        monkeypatch.setattr(report, "BASELINES", dict.fromkeys(grid.dr2.SEEDS, measured_run()))

    def write(self, name, seed, run, stop_s=STOP):
        """One seeded sample, or the matched control when ``seed`` is None."""
        key = name, seed is None, stop_s
        if key not in self.decks:
            case = grid.control_case(name, stop_s) if seed is None else grid.mismatch_case(name, 1, stop_s)
            deck = grid.write_deck(case, self.root)
            self.decks[key] = deck.read_bytes(), [d.name for d in grid.gate_stress.devices(deck.read_text())]
            deck.unlink()
        contents, order = self.decks[key]
        case = grid.control_case(name, stop_s) if seed is None else grid.mismatch_case(name, seed, stop_s)
        corner = grid.CORNERS[case["corner"]]
        contents = contents.replace(b".options seed=1\n", f".options seed={seed}\n".encode())
        run = {**run, **{k: self.model[k] for k in ("ngspice", "osdi_sha256", "pdk_version")},
               "case": case, "deck_sha256": hashlib.sha256(contents).hexdigest(), "device_order": order,
               "sections": list((corner if seed is None else grid.mos_mismatch(corner)).sections)}
        if "stress" in run:
            run["stress"] = {dev: {"status": "unqualified"} for dev in order}
        path = self.root / f"{case['id']}-{stop_s * 1e6:.0f}" / f"{case['id']}.json"
        path.parent.mkdir(exist_ok=True)
        path.with_suffix(".spice").write_bytes(contents)
        path.write_text(json.dumps(run))
        return path

    def sample(self, name, seed, **measures):
        # Every seed differs a little, so no case has zero spread.
        return self.write(name, seed, measured_run(**{"q": 1e-10 + seed * 1e-15, "gap": 1.5e-9 + seed * 1e-15,
                                                      **measures}))

    def fill(self):
        self.write(*report.CONTROL[:1], None, measured_run())
        for name, seeds in grid.dr2.SEEDS.items():
            for seed in range(1, seeds + 1):
                self.sample(name, seed)
        return self

    def report(self, *options, root=None):
        self.capsys.readouterr()
        self.out["samples.csv"].unlink(missing_ok=True)
        code = report.main([str(self.control), str(root or self.root), "--samples", str(self.out["samples.csv"]),
                            "--json", str(self.out["report.json"]), *map(str, options)])
        text = self.capsys.readouterr()
        self.table = {row["tuple"]: row for row in csv.DictReader(io.StringIO(text.out))}
        self.runs = list(csv.DictReader(self.out["samples.csv"].open()))
        self.json = json.loads(self.out["report.json"].read_text())
        assert bool(self.json["blockers"]) == bool(code) and len(self.table) == 10
        assert text.err.splitlines()[1:] == self.json["blockers"]
        return code

    def forget(self):
        self.out["report.json"].unlink(missing_ok=True)

    def keep(self, retained):
        """Move the last report away: among the retained ones, or to pass with --prior."""
        path = (report.RECORDS / "first" if retained else self.root.parent) / "earlier.json"
        if retained:
            path = path.with_name("report.json")
            path.parent.mkdir()
        path.write_bytes(self.out["report.json"].read_bytes())
        return path

    def afresh(self, *options):
        """Report without the one before it: another campaign, not a later state of this one."""
        self.forget()
        return self.report(*options)


@pytest.fixture
def full_campaign(tmp_path, fake_pdk, monkeypatch, capsys):
    return Campaign(tmp_path, monkeypatch, capsys)


@pytest.fixture
def campaign(tmp_path, fake_pdk, monkeypatch, capsys):
    """The ten cases with 25 seeds on the nominal one and a single seed on the others."""
    for name in grid.dr2.SEEDS:
        monkeypatch.setitem(grid.dr2.SEEDS, name, 25 if name == NOMINAL else 1)
    return Campaign(tmp_path, monkeypatch, capsys)


def test_cli_passes_only_the_whole_campaign(full_campaign):
    assert full_campaign.fill().report() == 0
    assert full_campaign.json["counts"] == {"seeds": 375, "ran": 375, "passed": 375, "failed": 0, "pending": 0,
                                            "missing": 0, "failures": 0, "extra": 0}
    assert len(full_campaign.runs) == 375 and full_campaign.json["extensions"] == {}
    assert full_campaign.json["uncollected"] == full_campaign.json["uncollected_controls"] == []


def test_cli_reconciles_the_required_seeds_by_number(campaign):
    # Extra passing seeds replace neither a failed required seed nor an absent one.
    extra = campaign.fill().sample(NOMINAL, 26)
    assert campaign.report() == 0 and campaign.table[NOMINAL]["extra_seeds"] == "26"
    first = campaign.sample(NOMINAL, 1, overlap=1e-12)
    assert campaign.afresh() == 1
    row = campaign.table[NOMINAL]
    assert [row[k] for k in ("seeds", "ran", "passed", "failed", "pending", "missing", "failures", "extra")] == [
        "25", "25", "24", "1", "0", "0", "1", "1"]
    assert row["failed_seeds"] == "1:overlap"
    assert (float(row["worst_overlap_s"]), row["worst_overlap_seed"], row["worst_overlap_edge"],
            float(row["worst_overlap_at_s"])) == (1e-12, "1", "lh", edge_time(0))
    first.unlink()
    assert campaign.afresh() == 1
    row = campaign.table[NOMINAL]
    assert (row["missing"], row["missing_seeds"], row["failures"], row["passed"]) == ("1", "1", "1", "24")
    # A failing edge beyond the required seeds still fails the campaign.
    campaign.sample(NOMINAL, 1)
    extra.unlink()
    campaign.sample(NOMINAL, 30, overlap=1e-12)
    assert campaign.afresh() == 1
    row = campaign.table[NOMINAL]
    assert (row["failures"], row["extra_failed_seeds"], row["worst_overlap_seed"]) == ("0", "30:overlap", "30")


def test_cli_keeps_a_sample_that_needs_a_longer_window_apart_from_failures(campaign):
    campaign.fill()
    campaign.write(NOMINAL, 3, measured_run(settled=False))
    assert campaign.report() == 1
    row = campaign.table[NOMINAL]
    assert [row[k] for k in ("passed", "failed", "pending", "missing", "failures")] == ["24", "0", "1", "0", "1"]
    campaign.write(NOMINAL, 3, measured_run(NEXT, q=1.001e-10), NEXT)
    assert campaign.report() == 0 and len(campaign.runs) == 35
    assert [(r["stop_us"], r["needs_longer"], r["sample_status"]) for r in campaign.runs if r["runs"] == "2"] == [
        ("173.045", "does not repeat", "pass"), ("193.045", "", "pass")]


@pytest.mark.parametrize("route", ["retained", "--prior", "--json"])
def test_cli_an_earlier_failure_stands_however_it_was_reported(campaign, route):
    """A 260 pC run cannot be cleared by a clean longer run, by leaving it out or by replacing it."""
    def report_after():
        if route == "--json":
            return campaign.report()
        return campaign.afresh(*(("--prior", earlier) if route == "--prior" else ()))

    failed = campaign.sample(NOMINAL, 1, q=260e-12)
    assert campaign.report() == 1
    earlier = campaign.keep(retained=route == "retained")
    original = failed.read_bytes()
    failed.unlink()
    campaign.fill()
    campaign.root.joinpath(f"{NOMINAL}-s001-173", f"{NOMINAL}-s001.json").unlink()
    campaign.write(NOMINAL, 1, measured_run(NEXT, q=1.001e-10), NEXT)
    for _ in range(2):  # the second report reads the obligation from the first when it replaces it
        assert report_after() == 1
        row = campaign.table[NOMINAL]
        assert (row["failed_seeds"], row["uncollected_runs"], row["passed"]) == (
            "1:charge", "1@173.045us:charge", "24")
        assert (float(row["worst_q_c"]), row["worst_q_seed"]) == (260e-12, "1")
        assert [r["run_grade"] for r in campaign.json["uncollected"]] == ["charge"]
    campaign.sample(NOMINAL, 1)  # a clean run under the failed one's name
    assert report_after() == 1 and campaign.table[NOMINAL]["uncollected_runs"] == "1@173.045us:charge"
    failed.write_bytes(original)
    assert report_after() == 1  # the failed run itself back on record
    row = campaign.table[NOMINAL]
    # A replaced report had also graded the clean stand-in, which is now the run that is absent.
    assert (row["failed_seeds"], row["uncollected_runs"]) == (
        "1:charge", "1@173.045us:measured" if route == "--json" else "")


@pytest.mark.parametrize("route", ["retained", "--prior", "--json"])
def test_cli_an_earlier_longer_run_cannot_be_left_out(campaign, route):
    """A shorter passing run does not clear a longer one that still has to settle."""
    def report_after():
        if route == "--json":
            return campaign.report()
        return campaign.afresh(*(("--prior", earlier) if route == "--prior" else ()))

    campaign.fill()
    longer = campaign.write(NOMINAL, 1, measured_run(NEXT, q=1.001e-10, settled=False), NEXT)
    assert campaign.report() == 1 and campaign.table[NOMINAL]["next_stop_us"] == "213.045"
    earlier = campaign.keep(retained=route == "retained")
    hidden = longer.rename(longer.with_suffix(".hidden"))
    for _ in range(2):
        assert report_after() == 1
        row = campaign.table[NOMINAL]
        assert (row["passed"], row["pending"], row["failed"], row["uncollected_runs"]) == (
            "24", "1", "0", "1@193.045us:measured")
        assert row["pending_seeds"] == "1@173.045us:193.045 us run of an earlier report"
        assert row["next_stop_us"] == "213.045"
    last = grid.dr2.STOP_LADDER_S[2]
    campaign.write(NOMINAL, 1, measured_run(last, q=1.001e-10), last)
    assert report_after() == 1  # the 193.045 us run still has to be on record
    hidden.rename(longer)
    assert report_after() == 0 and campaign.json["uncollected"] == []


def test_cli_an_earlier_report_needs_its_runs_and_controls_again(campaign, tmp_path):
    campaign.fill()
    assert campaign.report() == 0
    seventh = campaign.root / f"{NOMINAL}-s007-173" / f"{NOMINAL}-s007.json"
    again = json.loads(seventh.read_bytes())
    seventh.unlink()
    assert campaign.report() == 1
    row = campaign.table[NOMINAL]
    assert (row["missing_seeds"], row["uncollected_runs"]) == ("7", "7@173.045us:measured")
    # A rerun has to reproduce the measurements, not the wall time or the host.
    seventh.write_text(json.dumps({**again, "total_s": 1.0, "ngspice_s": 0.5, "instance": "another"}))
    assert campaign.report() == 0
    # A control that failed in an earlier report is not cleared by another one at the same stop.
    campaign.write(report.CONTROL[0], None, measured_run(q=1.001e-10))
    assert campaign.afresh() == 1 and campaign.json["controls"][0]["status"] == "control_drift"
    campaign.write(report.CONTROL[0], None, measured_run())
    for _ in range(2):
        assert campaign.report() == 1
        assert campaign.json["blockers"] == [f"control {report.CONTROL[0]} at 173.045 us: run of an earlier "
                                             "report (control_drift) absent or changed"]
    assert campaign.afresh() == 0


@pytest.mark.parametrize("route", ["retained", "--prior", "--json"])
def test_cli_a_rerun_must_reproduce_every_edge_not_only_the_extrema(campaign, route):
    """Settled repetition depends on edges that no extremum shows, in samples and controls alike."""
    def report_after():
        if route == "--json":
            return campaign.report()
        return campaign.afresh(*(("--prior", earlier) if route == "--prior" else ()))

    campaign.fill()
    name = report.CONTROL[0]
    unsettled_run = measured_run(settled=False)
    assert report.measures(unsettled_run) == report.measures(measured_run())
    first = campaign.write(name, None, unsettled_run)
    original = first.read_bytes()
    assert campaign.report() == 1 and campaign.json["controls"][0]["status"] == "control_pending_extension"
    earlier = campaign.keep(retained=route == "retained")
    campaign.write(name, None, measured_run())
    for _ in range(2):
        assert report_after() == 1
        assert campaign.json["controls"][0]["status"] == "control_pass"
        assert campaign.json["blockers"] == [f"control {name} at 173.045 us: run of an earlier report "
                                             "(control_pending_extension) absent or changed"]
    first.write_bytes(original)  # the unsettled control itself still does not pass
    assert report_after() == 1
    assert "control_pending_extension does not repeat" in campaign.json["blockers"][0]

    # A sample with one ordinary edge measured differently is another run too.
    campaign.write(name, None, measured_run())
    if route == "retained":
        (report.RECORDS / "first" / "report.json").unlink()
        (report.RECORDS / "first").rmdir()
    assert campaign.afresh() == 0
    earlier = campaign.keep(retained=route == "retained")
    path = campaign.root / f"{NOMINAL}-s003-173" / f"{NOMINAL}-s003.json"
    run = json.loads(path.read_bytes())
    halved = changed(5, run["edge_rows"], q_c=run["edge_rows"][5]["q_c"] / 2)
    path.write_text(json.dumps({**run, "edge_rows": halved}))
    for _ in range(2):
        assert report_after() == 1
        row = campaign.table[NOMINAL]
        assert (row["passed"], row["uncollected_runs"]) == ("24", "3@173.045us:measured")
    path.write_text(json.dumps({**run, "total_s": 1.0, "instance": "another"}))
    # A replaced report had also graded the changed run, which is now the one that is absent.
    assert report_after() == (1 if route == "--json" else 0)


@pytest.mark.parametrize("route", ["retained", "--prior", "--json"])
def test_cli_later_seeds_take_the_window_calibration_found(campaign, route):
    """DR-0002: samples of a case not yet submitted take the longer stop."""
    def report_after():
        if route == "--json":
            return campaign.report()
        return campaign.afresh(*(("--prior", earlier) if route == "--prior" else ()))

    campaign.write(NOMINAL, 1, measured_run(settled=False))
    campaign.sample(NOMINAL, 2)  # submitted before anyone knew, and it settles
    assert campaign.report() == 1
    assert campaign.table[NOMINAL]["next_stop_us"] == "193.045"
    assert {row["next_stop_us"] for name, row in campaign.table.items() if name != NOMINAL} == {"173.045"}
    earlier = campaign.keep(retained=route == "retained")
    campaign.fill()
    campaign.write(NOMINAL, 1, measured_run(settled=False))
    campaign.write(NOMINAL, 1, measured_run(NEXT, q=1.001e-10), NEXT)
    for _ in range(2):
        assert report_after() == 1
        row = campaign.table[NOMINAL]
        assert (row["passed"], row["pending"], row["failed"]) == ("2", "23", "0")
        assert row["pending_seeds"].startswith("3@173.045us:case needs 193.045 us 4@173.045us:")
        assert {(r["seed"], r["min_stop_us"]) for r in campaign.runs if r["tuple"] == NOMINAL} == {
            (str(seed), "173.045" if seed < 3 else "193.045") for seed in range(1, 26)}
    for seed in range(3, 26):
        campaign.write(NOMINAL, seed, measured_run(NEXT, q=1e-10 + seed * 1e-15, gap=1.5e-9 + seed * 1e-15), NEXT)
    assert report_after() == 0


def test_cli_refuses_a_run_whose_edges_contradict_its_summaries(campaign):
    campaign.fill()
    name = report.CONTROL[0]
    short = campaign.root / f"{NOMINAL}-s001-173" / f"{NOMINAL}-s001.json"
    campaign.write(NOMINAL, 1, measured_run(NEXT, q=1.001e-10), NEXT)
    assert campaign.report() == 0
    for path in (short, campaign.root / f"{name}-s001-173" / f"{name}-s001.json",
                 campaign.root / f"{name}-ctl-173" / f"{name}-ctl.json"):
        good = path.read_text()
        run = json.loads(good)
        for rows, field in ((changed(1, run["edge_rows"], q_c=260e-12), "q_max_c"),
                            (run["edge_rows"][:1] + run["edge_rows"][2:], "count"),
                            (changed(0, run["edge_rows"], dead_time_s=1e-12), "dead_min_s"),
                            (changed(0, run["edge_rows"], gates_settled=False), "not_settled")):
            path.write_text(json.dumps({**run, "edge_rows": rows}))
            with pytest.raises(ValueError, match=f"{path.name}: .*{field} is .* in the summary"):
                campaign.report()
        # No earlier report is needed to refuse an overlap that only a phase summary shows.
        phase = {**run["edges"]["ls_off_hs_on/soft_start"], "overlap_max_s": 1e-12}
        path.write_text(json.dumps({**run, "edges": {**run["edges"], "ls_off_hs_on/soft_start": phase}}))
        with pytest.raises(ValueError, match=f"{path.name}: .*overlap_max_s is 0.0 .* 1e-12 in its phase summaries"):
            campaign.afresh()
        path.write_text(good)
    assert campaign.report() == 0


def test_cli_requires_every_seed_an_extension_adds(campaign, tmp_path):
    campaign.fill()
    campaign.sample(NOMINAL, 7, q=245e-12)
    assert campaign.report() == 1
    row = campaign.table[NOMINAL]
    assert (row["seeds"], row["missing"], row["missing_seeds"], row["extension"], row["extension_triggers"]) == (
        "200", "175", "26-200", "outstanding", "q_lh")
    assert campaign.json["extensions"] == {
        NOMINAL: {"status": "outstanding", "seeds": 200, "triggers": ["q_lh"]}}
    # The obligation outlives the statistics that raised it: in the report being
    # replaced, in one passed explicitly and in one retained as evidence.
    campaign.sample(NOMINAL, 7)
    assert campaign.afresh() == 0
    plain = campaign.out["report.json"].read_text()
    fired = tmp_path / "fired.json"
    triggers = {"extensions": {NOMINAL: {"status": "outstanding", "seeds": 200, "triggers": ["q_lh"]}}}
    fired.write_text(json.dumps({**json.loads(plain), **triggers}))
    campaign.out["report.json"].write_bytes(fired.read_bytes())
    for options in ((), ("--prior", fired)):
        assert campaign.report(*options) == 1
        assert campaign.table[NOMINAL]["missing"] == "175" and campaign.table[NOMINAL]["q_lh_extend"] == "0"
        campaign.forget()
    assert campaign.report() == 0
    campaign.forget()
    (report.RECORDS / "first").mkdir()
    fired.rename(report.RECORDS / "first" / "report.json")
    assert campaign.report() == 1 and campaign.table[NOMINAL]["missing"] == "175"
    for seed in range(26, 200):
        campaign.sample(NOMINAL, seed)
    assert campaign.report() == 1 and campaign.table[NOMINAL]["missing_seeds"] == "200"
    campaign.sample(NOMINAL, 200)
    assert campaign.report() == 0
    row = campaign.table[NOMINAL]
    assert (row["passed"], row["missing"], row["extra"], row["extension"]) == ("200", "0", "0", "fulfilled")


def test_later_samples_cannot_dilute_a_trigger():
    runs = {seed: {STOP: measured_run(q=1e-10 + seed * 1e-15)} for seed in range(1, 26)}
    runs[7] = {STOP: measured_run(q=185e-12)}
    fired = case_row(NOMINAL, runs, True)
    assert fired["q_lh_extend"] == 1 and fired["missing"] == 175
    runs.update({seed: {STOP: measured_run(q=1e-10 + seed * 1e-15)} for seed in range(26, 201)})
    row = case_row(NOMINAL, runs, True)
    assert row["q_lh_extend"] == 0  # over all 200 the spread no longer crosses the trigger
    assert (row["seeds"], row["missing"], row["extension"]) == (200, 0, "fulfilled")


def test_earlier_report_must_be_one_of_this_campaign(tmp_path):
    path = tmp_path / "old.json"
    good = {"cases": [], "runs": [], "uncollected": [], "extensions": {}, "controls": [], "uncollected_controls": []}
    for bad in ({"triggers": []}, {**good, "extensions": {"tt_p27_v270_i0": {"triggers": ["q_lh"]}}},
                {**good, "runs": [{"tuple": "tt_p27_v270_i0", "seed": 1}]},
                {**good, "runs": [{"tuple": NOMINAL, "seed": 1, "stop_us": 173.045}]},
                {**good, "controls": [{"tuple": NOMINAL, "stop_s": STOP, "grade": "measured", "measures": {},
                                       "status": "control_pass"}]},  # without its edge digest
                {k: v for k, v in good.items() if k != "uncollected"}):
        path.write_text(json.dumps(bad))
        with pytest.raises(ValueError, match="not a report"):
            report.Earlier([path])
    path.write_text(json.dumps(good))
    report.Earlier([path])


def test_cli_requires_the_truncation_control_and_every_baseline(campaign, monkeypatch):
    campaign.fill()
    name, stop_s = report.CONTROL
    required = campaign.write(name, None, measured_run())
    required.unlink()
    for other in ((), (NOMINAL, STOP), (name, grid.dr2.B_STOP_S)):
        if other:
            path = campaign.write(other[0], None, measured_run(other[1]), other[1])
        assert campaign.afresh() == 1
        assert campaign.json["blockers"] == [f"control {name} at 173.045 us: missing"]
        assert [c["status"] for c in campaign.json["controls"]] == ["control_pass"] * bool(other)
        if other:
            path.unlink()
    campaign.write(name, None, measured_run(q=1.001e-10))
    assert campaign.afresh() == 1 and campaign.json["controls"][0]["status"] == "control_drift"
    campaign.write(name, None, measured_run())
    assert campaign.afresh() == 0
    monkeypatch.delitem(report.BASELINES, "fs_p125_v315_i250")
    assert campaign.afresh() == 1
    assert campaign.json["blockers"] == ["fs_p125_v315_i250: no revised-stage baseline"]


def test_cli_reports_failed_attempts_and_empty_collections(campaign, tmp_path):
    """What grid.py leaves after a timeout has no edges, stress or duration at all."""
    timeout = {"ngspice_exit": "timeout", "ngspice_s": 3000.0, "total_s": 3000.1,
               "failed": "FileNotFoundError: no waveform"}
    campaign.write(NOMINAL, 1, timeout)
    campaign.write(NOMINAL, 2, {**timeout, "ngspice_exit": 1, "aborted_at_s": 24e-6})
    campaign.write(report.CONTROL[0], None, timeout)
    assert campaign.afresh() == 1
    row = campaign.table[NOMINAL]
    assert (row["failed"], row["missing"], row["failed_seeds"]) == ("2", "23", "1:run_failed 2:nonconverged")
    assert row["worst_q_c"] == row["gap_lh_mean"] == ""
    assert [(r["run_grade"], r["gap_lh_s"], r["q_lh_c"], r["edges"]) for r in campaign.runs] == [
        ("run_failed", "", "", ""), ("nonconverged", "", "", "")]
    assert campaign.runs[0]["failed"] == timeout["failed"] and campaign.runs[1]["aborted_at_s"] == "2.4e-05"
    assert campaign.json["runs"][0]["gap_lh_s"] is None
    control_row, = campaign.json["controls"]
    assert control_row["status"] == "run_failed" and control_row["measures"]["ls_off_hs_on"]["q"] is None
    empty = tmp_path / "empty"
    empty.mkdir()
    campaign.forget()
    assert campaign.report(root=empty) == 1
    assert campaign.runs == [] and campaign.json["counts"]["missing"] == 34
    assert campaign.out["samples.csv"].read_text() == ",".join(report.RUN_FIELDS) + "\n"


def test_cli_zero_spread_needs_a_repeated_live_control(campaign, tmp_path):
    campaign.fill()
    for seed in range(1, 26):
        campaign.sample(NOMINAL, seed, gap=1.5e-9)
    assert campaign.afresh() == 1
    row = campaign.table[NOMINAL]
    assert (row["control_repeat"], row["extension"], row["gap_lh_extend"]) == ("required", "", "zero_spread")
    assert float(row["gap_lh_margin"]) == float(row["gap_lh_worst_margin"]) == 1.5e-9
    assert campaign.json["blockers"] == [f"{NOMINAL}: zero spread, repeat the live-model control"]
    with pytest.raises(ValueError, match="is the first one"):
        campaign.report("--repeat-control", campaign.control)
    again = tmp_path / "again.json"
    again.write_text(json.dumps({**campaign.model, "ngspice": "ngspice-48"}))
    with pytest.raises(ValueError, match="toolchain differs"):
        campaign.report("--repeat-control", again)
    again.write_text(json.dumps(campaign.model))
    assert campaign.afresh("--repeat-control", again) == 0
    assert campaign.table[NOMINAL]["control_repeat"] == "done"


def test_each_extremum_carries_its_own_edge_and_failures_stay_visible():
    record = report.HERE / "results/20270101-200226-1bb8be6/samples/ff_p125_v315_i250-s001.json.gz"
    run = json.loads(gzip.decompress(record.read_bytes()))
    found = report.measures(run)
    assert found["ls_off_hs_on"]["gap_at_s"] == pytest.approx(120.4981e-6)
    assert found["ls_off_hs_on"]["q_at_s"] == pytest.approx(94.4981e-6)
    for kind in report.KINDS:
        assert (found[kind]["gap"], found[kind]["gap_at_s"]) == grid.dr2.gap_minimum(run, kind)
    # A failed sample stays in the worst case and the spread; a pending one only in the former.
    runs = {seed: {STOP: measured_run(q=1e-10 + seed * 1e-15)} for seed in range(1, 6)}
    runs[3] = {STOP: measured_run(q=0.26e-9)}
    row = case_row(NOMINAL, runs, True)
    assert row["failed_seeds"] == "3:charge"
    assert (row["worst_q_c"], row["worst_q_seed"], row["worst_q_edge"], row["worst_q_at_s"]) == (
        0.26e-9, 3, "lh", edge_time(14))
    assert (row["q_lh_worst"], row["q_lh_worst_seed"], row["gap_lh_worst_at_s"]) == (
        0.26e-9, 3, edge_time(16))
    assert row["q_lh_worst_margin"] == pytest.approx(-0.01e-9) and row["extension_triggers"] == "q_lh"
    pending = measured_run(q=0.2e-9, settled=False)
    row = case_row(NOMINAL, {**runs, 3: {STOP: pending}}, True)
    assert (row["worst_q_seed"], row["q_lh_worst_seed"], row["pending"], row["failed"]) == (3, 5, 1, 0)
