"""Milestone C must never credit a matched, repeated or incomplete sample."""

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


def evidence():
    edge = {"edges": report.PERIODS, "q_max_c": 0.25e-9, "q_max_at_s": 5e-6,
            "overlap_max_s": 0, "overlap_max_at_s": 3.03e-6}
    return {"ngspice_exit": 0, "stress": {"xls": {"status": "unqualified"}}, "duration_s": grid.STOP, "total_overlap_s": 0,
            "edges": {"count": 1208, "unscored": 0, "no_dead_time": 0, "not_settled": 0},
            "edges_whole_run": {k: edge.copy() for k in report.KINDS},
            "settled": {"vout_doubling_delta_v": 0.35e-3},
            "holdoff": {side: {"min_margin_v": 0.4} for side in ("hs", "ls")}}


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


def test_sample_verdict_requires_complete_run_and_both_edges():
    assert report.grade(evidence()) == "pass"  # equality at 0.25 nC
    for updates, status in (({"aborted_at_s": 24e-6}, "nonconverged"),
                            ({"ngspice_exit": "timeout"}, "run_failed"),
                            ({"failed": "no waveform"}, "run_failed"),
                            ({"stress": {"xhs": {"status": "violation"}}}, "vgs_violation"),
                            ({"duration_s": 200e-6}, "incomplete_edges"),
                            ({"total_overlap_s": 0.1e-12}, "overlap"),
                            ({"settled": {"vout_doubling_delta_v": 0.36e-3}}, "unsettled")):
        assert report.grade({**evidence(), **updates}) == status
    for kind in report.KINDS:
        for field, value, status in (("edges", 603, "incomplete_edges"),
                                     ("overlap_max_s", 1e-12, "overlap"),
                                     ("q_max_c", 0.2501e-9, "charge")):
            sample = evidence()
            sample["edges_whole_run"][kind][field] = value
            assert report.grade(sample) == status
    sample = evidence()
    sample["holdoff"]["ls"]["min_margin_v"] = -0.001
    assert report.grade(sample) == "failed_holdoff"


def test_reconcile_all_seeds_and_refuse_duplicates(tmp_path, fake_pdk):
    case = grid.mismatch_case(NOMINAL, 2)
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
    table = list(report.rows(report.samples(model, [tmp_path])))
    row = next(r for r in table if r["tuple"] == NOMINAL)
    assert (row["failed_runs"], row["missing"], row["failed_seeds"]) == (1, 199, "2:charge")
    assert (row["q_max_seed"], row["q_max_edge"]) == (2, "ls_off_hs_on")
    assert len(table) == 135
    assert sum(r["failures"] for r in table) == 27000
    with pytest.raises(ValueError, match="duplicate"):
        report.samples(model, [tmp_path, tmp_path])
    with pytest.raises(ValueError, match="toolchain differs"):
        report.samples({**model, "osdi_sha256": {"test": "different"}}, [tmp_path])
    # Stale decks can carry a valid hash and still exercise a different fixture.
    original = deck.read_text()
    for old, new, diagnostic in (("mos_tt_mismatch\n", "mos_tt\n", "mos_tt'"),
                                 (".temp 27.0", ".temp 125.0", r"\.temp 125"),
                                 ("305.0450u 0 1n", "305.0450u 0 5n", "0 5n"),
                                 ("reltol=1e-4", "reltol=1e-3", "reltol=1e-3"),
                                 (".param vdd_val=3.0", ".param vdd_val=2.7", "vdd_val=2.7"),
                                 (".control\n", ".control\n  alterparam vdd_val=2.7\n", "alterparam")):
        assert old in original
        deck.write_text(original.replace(old, new, 1))
        sample["deck_sha256"] = hashlib.sha256(deck.read_bytes()).hexdigest()
        path.write_text(json.dumps(sample))
        with pytest.raises(ValueError, match=diagnostic):
            report.samples(model, [tmp_path])


def test_batch_image_pdk_marker(fake_pdk):
    (fake_pdk / ".fetched-version").unlink()
    (fake_pdk / ".pdk-store.json").write_text('{"name":"ihp-sg13g2","version":"0.3.0"}')
    assert grid.find_pdk().version == "0.3.0"


def test_deck_from_another_install_is_accepted(tmp_path, fake_pdk):
    deck = grid.write_deck(grid.mismatch_case(NOMINAL, 7), tmp_path)
    assert str(fake_pdk) in deck.read_text()
    assert report.portable(deck.read_bytes()) == report.expected_deck(NOMINAL, 7)


def test_release_marker_above_the_variant_directory(fake_pdk):
    (fake_pdk / ".fetched-version").rename(fake_pdk.parent / ".fetched-version")
    assert grid.find_pdk().version == "0.3.0"
    (fake_pdk / ".pdk-store.json").write_text('{"name":"ihp-sg13g2","version":"0.4.0"}')
    assert grid.find_pdk().version == "0.4.0"  # the variant's own marker wins
