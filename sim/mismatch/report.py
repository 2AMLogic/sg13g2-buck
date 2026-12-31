#!/usr/bin/env python3
"""Reconcile the full 135 × 200 campaign, including missing samples as failures."""

import argparse
import csv
import hashlib
import json
import platform
import re
import sys
import tempfile
from functools import cache
from itertools import zip_longest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pvt-grid"))

import control
import grid
from harness import commutation, gate_stress, toolchain
from harness.pdk import configured_pdk

SEEDS = range(1, 201)
KINDS = ("hs_off_ls_on", "ls_off_hs_on")
PERIODS = round((grid.END - grid.bench.T_EN) / grid.bench.PERIOD)


def grade(run):
    """Score coverage before interpreting the electrical measurements."""
    if "aborted_at_s" in run:
        return "nonconverged"
    if run["ngspice_exit"] != 0 or "failed" in run:
        return "run_failed"
    if any(d["status"] == "violation" for d in run["stress"].values()):
        return "vgs_violation"
    edges = run["edges"]
    both = run["edges_whole_run"]
    if (run["duration_s"] < grid.STOP * (1 - 1e-6) or edges["count"] != 2 * PERIODS
            or edges["unscored"] or edges["not_settled"] or edges["no_dead_time"]
            or any(both[k]["edges"] != PERIODS for k in KINDS)):
        return "incomplete_edges"
    if any(run["holdoff"][side]["min_margin_v"] < 0 for side in ("hs", "ls")):
        return "failed_holdoff"
    if run["settled"]["vout_doubling_delta_v"] >= 0.36e-3:
        return "unsettled"
    if (run["total_overlap_s"] > commutation.TARGET_OVERLAP_S
            or any(both[k]["overlap_max_s"] > commutation.TARGET_OVERLAP_S for k in KINDS)):
        return "overlap"
    if any(both[k]["q_max_c"] > commutation.TARGET_Q_C for k in KINDS):
        return "charge"
    return "pass"


def portable(deck):
    """Deck lines without what depends on where the PDK is installed."""
    lines = []
    for line in deck.splitlines():
        if line.startswith(b"* temp="):
            line = line.split(b"  pdk=")[0]
        elif line.lstrip().startswith((b".lib ", b".include ", b"pre_osdi ", b"osdi ")):
            line = re.sub(rb'(?<=[ "])/[^"]*(?=/libs\.tech/)', b"<pdk>", line)
        lines.append(line)
    return lines


@cache
def reference_deck(name):
    """The whole deck the grid writes for seed 1 of this tuple, portable across installs."""
    with tempfile.TemporaryDirectory() as tmp:
        path = grid.write_deck(grid.mismatch_case(name, 1), Path(tmp), configured_pdk())
        return portable(path.read_bytes())


def expected_deck(name, seed):
    """Only the seed card differs between the samples of one tuple."""
    card = f".options seed={seed}".encode()
    return [card if line == b".options seed=1" else line for line in reference_deck(name)]


def samples(controls, roots):
    control.verify(controls["trials"])
    drifts = toolchain.check(controls["pdk_version"], controls["ngspice"], platform.python_version())
    if drifts:
        raise ValueError("\n".join(map(str, drifts)))
    order = [d.name for d in gate_stress.devices(grid.bench.DESIGN.read_text())]
    by_tuple = {name: {} for name in grid.GRID}
    for root in roots:
        if not root.is_dir():
            raise ValueError(f"missing result directory {root}")
        for path in sorted(root.rglob("*-s???.json")):
            run = json.loads(path.read_bytes(), parse_constant=reject_nonfinite)
            case = run["case"]
            name, seed = case["tuple_id"], case["seed"]
            if name not in grid.GRID or case != grid.mismatch_case(name, seed) or path.stem != case["id"]:
                raise ValueError(f"{path}: unexpected sample or fixture")
            if seed in by_tuple[name]:
                raise ValueError(f"duplicate result for {case['id']}")
            deck = path.with_suffix(".spice")
            contents = deck.read_bytes()
            if hashlib.sha256(contents).hexdigest() != run["deck_sha256"]:
                raise ValueError(f"{deck}: deck hash differs from the run")
            # Compare every line: a supply parameter or control command outside
            # the circuit fragment changes the simulation just as much.
            actual, expected = portable(contents), expected_deck(name, seed)
            if actual != expected:
                at, got, want = next((n, x, y) for n, (x, y) in enumerate(
                    zip_longest(actual, expected, fillvalue=b"<end of deck>"), 1) if x != y)
                raise ValueError(f"{deck}: differs from the requested sample at line {at}: "
                                 f"{got[:80].decode(errors='replace')!r}, expected "
                                 f"{want[:80].decode(errors='replace')!r}")
            sections = list(grid.mos_mismatch(grid.CORNERS[case["corner"]]).sections)
            if run["device_order"] != order or run["sections"] != sections:
                raise ValueError(f"{path}: model sections or device order differ")
            if any(run[k] != controls[k] for k in ("pdk_version", "ngspice", "osdi_sha256")):
                raise ValueError(f"{path}: toolchain differs from the live-model control")
            status = grade(run)
            if "stress" in run and set(run["stress"]) != set(order):
                raise ValueError(f"{path}: incomplete device stress coverage")
            # Keep only the edge extrema in memory for the 27,000-sample report.
            by_tuple[name][seed] = (status, run.get("edges_whole_run", {}))
    return by_tuple


def reject_nonfinite(value):
    raise ValueError(f"nonfinite JSON measurement {value}")


def rows(by_tuple):
    for name, runs in by_tuple.items():
        failed = [f"{seed}:{status}" for seed, (status, _) in sorted(runs.items()) if status != "pass"]
        missing = len(SEEDS) - len(runs)
        row = {"tuple": name, "ran": len(runs), "passed": len(runs) - len(failed),
               "failed_runs": len(failed), "missing": missing, "failures": missing + len(failed),
               "failed_seeds": " ".join(failed),
               "attempted_seeds": " ".join(str(s) for s in sorted(runs))}
        for key, unit, at in (("q_max", "c", "q_max_at_s"), ("overlap_max", "s", "overlap_max_at_s")):
            metric = f"{key}_{unit}"
            candidates = [(e[metric], seed, kind, e[at]) for seed, (_, edges) in sorted(runs.items())
                          for kind, e in edges.items()]
            worst = max(candidates, key=lambda x: x[0], default=(None, None, None, None))
            for field, value in zip((metric, f"{key}_seed", f"{key}_edge", at), worst):
                row[field] = value
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path, help="live control.json from control.py")
    parser.add_argument("run_dirs", type=Path, nargs="+", help="collected grid.py --mismatch-seed outputs")
    args = parser.parse_args()
    measurements = samples(json.loads(args.control.read_bytes()), args.run_dirs)
    table = list(rows(measurements))
    writer = csv.DictWriter(sys.stdout, table[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)
    counts = {field: sum(row[field] for row in table)
              for field in ("ran", "passed", "failed_runs", "missing", "failures")}
    print(", ".join(f"{v} {k}" for k, v in counts.items()), file=sys.stderr)
    return int(counts["failures"] != 0)


if __name__ == "__main__":
    sys.exit(main())
