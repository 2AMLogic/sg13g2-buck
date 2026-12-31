"""The full-filter grid: its tuple list, stimulus and retry bookkeeping."""

import gzip
import json
import sys
from pathlib import Path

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
