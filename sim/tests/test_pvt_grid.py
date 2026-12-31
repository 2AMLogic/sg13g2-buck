"""The full-filter grid: its tuple list, stimulus and retry bookkeeping."""

import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pvt-grid"))

import grid  # noqa: E402
import grid_report  # noqa: E402


def test_one_case_per_tuple_at_the_selected_timing():
    cases = [grid.make_case(name) for name in grid.GRID]
    assert len(cases) == 135
    assert len({(c["corner"], c["temp_c"], c["vin"], c["load_a"]) for c in cases}) == 135
    assert {(c["dt_hl_ns"], c["dt_lh_ns"], c["soft_us"], c["max_step_ns"])
            for c in cases} == {(7.0, 2.0, 120.0, 1.0)}
    assert grid.make_case("tt_p27_v300_i100")["duty"] == grid.DUTY_NOMINAL


def test_a_retry_keeps_the_first_outcome(tmp_path):
    name = "tt_p27_v300_i0"

    def write(where, **result):
        where.mkdir()
        (where / f"{name}.json").write_text(json.dumps(result))

    write(tmp_path / "run", failed="timestep", case={"max_step_ns": 1.0})
    write(tmp_path / "retry", case={"max_step_ns": 0.5})
    grid_report.pack(tmp_path / "out", tmp_path / "run", tmp_path / "retry")
    with gzip.open(tmp_path / "out" / "cases.json.gz", "rt") as handle:
        packed = json.load(handle)[name]
    assert "failed" not in packed
    assert packed["first_attempt"]["failed"] == "timestep"
    assert packed["first_attempt"]["max_step_ns"] == 1.0


def test_an_option_retry_replaces_only_failures_and_keeps_history(tmp_path):
    bad, good = "tt_p27_v300_i0", "tt_p27_v300_i100"
    base = tmp_path / "base"
    base.mkdir()
    with gzip.open(base / "cases.json.gz", "wt") as handle:
        json.dump({bad: {"failed": "timestep", "case": {"max_step_ns": 0.5}},
                   good: {"case": {"max_step_ns": 1.0}}}, handle)
    for shard, (name, option) in enumerate([(bad, "reltol=3e-4"), (bad, "method=trap"),
                                            (good, "reltol=3e-4")]):
        (tmp_path / "run" / str(shard)).mkdir(parents=True)
        (tmp_path / "run" / str(shard) / f"{name}.json").write_text(
            json.dumps({"case": {"id": name, "solver_options": [option]}}))
    grid_report.merge(tmp_path / "out", base, "reltol=3e-4", tmp_path / "run")
    merged = grid_report.load(tmp_path / "out")
    assert merged[bad]["previous_attempt"]["failed"] == "timestep"
    assert merged[good] == {"case": {"max_step_ns": 1.0}}
    assert grid_report.load(base)[bad]["failed"] == "timestep"


def test_retry_options_checked_in_deck_and_wave_scoring(tmp_path, fake_pdk):
    case = {**grid.make_case("fs_m40_v300_i0"), "solver_options": ["interp"]}
    with pytest.raises(SystemExit, match="interp.*solver's timesteps"):
        grid.write_deck(case, tmp_path)
    with pytest.raises(SystemExit, match="interp.*solver's timesteps"):
        grid.score_case(case, tmp_path / "unused.raw", tmp_path, {})

    case["solver_options"] = ["reltol=3e-4"]
    deck = grid.write_deck(case, tmp_path).read_text()
    assert deck.count(".options reltol=3e-4") == 1
    assert deck.index("reltol=1e-4") < deck.index("reltol=3e-4")


def test_merge_preserves_all_trace_sources_and_refuses_overwrite(tmp_path):
    bad, good = "tt_p27_v300_i250", "ss_p27_v300_i250"
    base, run, out = (tmp_path / p for p in ("base", "jobs", "merged"))
    (base / "currents").mkdir(parents=True)
    good_file = f"{good}.currents.csv.gz"
    (base / "currents" / good_file).write_bytes(b"original")
    original = {good: {"trace": {"file": good_file}},
                bad: {"failed": "timestep", "case": {"max_step_ns": 0.5}}}
    with gzip.open(base / "cases.json.gz", "wt") as handle:
        json.dump(original, handle)
    archive = (base / "cases.json.gz").read_bytes()

    for name, option in ((good, "chosen"), (bad, "alternate"), (bad, "chosen")):
        job = run / name / option
        job.mkdir(parents=True)
        filename = f"{name}.currents.csv.gz"
        (job / filename).write_bytes(option.encode())
        (job / f"{name}.json").write_text(json.dumps({
            "case": {"id": name, "solver_options": [option]}, "trace": {"file": filename}}))

    with pytest.raises(FileExistsError):
        grid_report.merge(base, base, "chosen", run)
    with pytest.raises(ValueError, match="outside the base"):
        grid_report.merge(base / "nested", base, "chosen", run)
    assert (base / "cases.json.gz").read_bytes() == archive
    grid_report.merge(out, base, "chosen", run)

    def contents(result):
        return (out / "currents" / result["trace"]["file"]).read_bytes()

    merged = grid_report.load(out)
    assert contents(merged[good]) == b"original"
    assert contents(merged[bad]) == b"chosen"
    with gzip.open(out / "retries.json.gz", "rt") as handle:
        for retry in json.load(handle):
            assert contents(retry) == retry["case"]["solver_options"][0].encode()
    with pytest.raises(FileExistsError):
        grid_report.merge(out, base, "chosen", run)

    (run / bad / "chosen" / f"{bad}.currents.csv.gz").unlink()
    with pytest.raises(FileNotFoundError):
        grid_report.merge(tmp_path / "incomplete", base, "chosen", run)
    assert not (tmp_path / "incomplete").exists()
    assert (base / "cases.json.gz").read_bytes() == archive
