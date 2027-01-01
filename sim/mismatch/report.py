#!/usr/bin/env python3
"""Reconcile the sampled dead-time campaign of DR-0002, counting missing samples as failures.

    report.py CONTROL.json RUNDIR... [--samples PER_SAMPLE.csv] [--json OUT.json]

One row per sampled case: coverage against the record's seed counts, the
per-sample verdicts, and for each edge direction the mean, sample standard
deviation and worst sample of the minimum gap and the maximum charge with the
case margin in standard deviations. The matched truncation control, when its
run is present, must pass settled repetition and reproduce the revised-stage
full-length baseline of its tuple. Exit 1 for any failed, pending or missing
sample, a failed control, or an adaptive trigger that fired.
"""

import argparse
import csv
import hashlib
import json
import platform
import re
import statistics
import sys
import tempfile
from functools import cache
from itertools import zip_longest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pvt-grid"))

import control
import grid
import select_cases as dr2
from harness import commutation, gate_stress, toolchain
from harness.corners import CORNERS, mos_mismatch
from harness.pdk import configured_pdk

KINDS = ("hs_off_ls_on", "ls_off_hs_on")
#: Short names of the two edge directions, as the records write them.
EDGE = {"hs_off_ls_on": "hl", "ls_off_hs_on": "lh"}
LIMIT_S = commutation.TARGET_OVERLAP_S
LIMIT_C = commutation.TARGET_Q_C
#: The precision the records report each measure at: 0.01 pC, 0.1 ps and 1 ns.
REPORTED = {"q_max_c": 0.01e-12, "dead_min_s": 0.1e-12, "q_max_at_s": 1e-9}
#: Revised-stage matched full-length runs, the baselines of the kept tuples.
BASELINES = {**dr2.load(dr2.RERUN), **dr2.load(dr2.HOLDOFF)}
LAST = len(dr2.STOP_LADDER_S) - 1
SIDES = ("hs", "ls")


def graded_periods(stop_s):
    """Edges of each direction a run stopping at ``stop_s`` must have measured."""
    return dr2.graded_edges(stop_s) // 2


def grade(run, stop_s):
    """Score one run's coverage before interpreting its electrical measurements."""
    if "aborted_at_s" in run:
        return "nonconverged"
    if run["ngspice_exit"] != 0 or "failed" in run:
        return "run_failed"
    if any(d["status"] == "violation" for d in run["stress"].values()):
        return "vgs_violation"
    edges, both = run["edges"], run["edges_whole_run"]
    periods = graded_periods(stop_s)
    if (run["duration_s"] < stop_s * (1 - 1e-6) or edges["count"] != 2 * periods
            or edges["unscored"] or edges["not_settled"] or edges["no_dead_time"]
            or any(both[k]["edges"] != periods for k in KINDS)):
        return "incomplete_edges"
    if any(run["holdoff"][side]["min_margin_v"] < 0 for side in SIDES):
        return "failed_holdoff"
    if (run["total_overlap_s"] > LIMIT_S
            or any(both[k]["overlap_max_s"] > LIMIT_S for k in KINDS)):
        return "overlap"
    if any(both[k]["q_max_c"] > LIMIT_C for k in KINDS):
        return "charge"
    if not run.get("edge_rows"):
        return "no_edge_rows"
    return "measured"


def verdict(runs):
    """(status, reason) of one sample from its runs by stop time.

    A failing edge in any run fails the sample. Otherwise the longest run is
    graded: it passes when it repeats and keeps its extrema out of its last
    periods, needs a longer window, or fails for good at the ladder's end.
    """
    for stop_s, run in sorted(runs.items()):
        status = grade(run, stop_s)
        if status != "measured":
            return status, f"at {stop_s * 1e6:g} us"
    stop_s = max(runs)
    reason = dr2.extend_reason(runs[stop_s]["edge_rows"], stop_s)
    if reason is None:
        return "pass", ""
    if dr2.stop_index(stop_s) == LAST:
        return "unsettled", reason
    return "pending_extension", reason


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
def written_deck(name, stop_s, seeded):
    """The whole deck this checkout writes for a tuple at a stop, portable across installs."""
    with tempfile.TemporaryDirectory() as tmp:
        case = (grid.mismatch_case(name, 1, stop_s) if seeded
                else grid.control_case(name, stop_s))
        return portable(grid.write_deck(case, Path(tmp), configured_pdk()).read_bytes())


def expected_deck(name, seed, stop_s):
    """Only the seed card differs between the samples of one tuple and stop."""
    card = f".options seed={seed}".encode()
    return [card if line == b".options seed=1" else line
            for line in written_deck(name, stop_s, True)]


def check_deck(path, run, expected):
    deck = path.with_suffix(".spice")
    contents = deck.read_bytes()
    if hashlib.sha256(contents).hexdigest() != run["deck_sha256"]:
        raise ValueError(f"{deck}: deck hash differs from the run")
    # Compare every line: a supply parameter or control command outside
    # the circuit fragment changes the simulation just as much.
    actual = portable(contents)
    if actual != expected:
        at, got, want = next((n, x, y) for n, (x, y) in enumerate(
            zip_longest(actual, expected, fillvalue=b"<end of deck>"), 1) if x != y)
        raise ValueError(f"{deck}: differs from the requested run at line {at}: "
                         f"{got[:80].decode(errors='replace')!r}, expected "
                         f"{want[:80].decode(errors='replace')!r}")


def check_provenance(path, run, controls, order, corner, seeded):
    sections = list((mos_mismatch(corner) if seeded else corner).sections)
    if run["device_order"] != order or run["sections"] != sections:
        raise ValueError(f"{path}: model sections or device order differ")
    if any(run[k] != controls[k] for k in ("pdk_version", "ngspice", "osdi_sha256")):
        raise ValueError(f"{path}: toolchain differs from the live-model control")
    if "stress" in run and set(run["stress"]) != set(order):
        raise ValueError(f"{path}: incomplete device stress coverage")


def samples(controls, roots):
    """Reconcile every collected run: {tuple: {seed: {stop_s: run}}} and {tuple: control run}."""
    control.verify(controls["trials"])
    drifts = toolchain.check(controls["pdk_version"], controls["ngspice"], platform.python_version())
    if drifts:
        raise ValueError("\n".join(map(str, drifts)))
    order = [d.name for d in gate_stress.devices(grid.bench.DESIGN.read_text())]
    by_tuple = {name: {} for name in dr2.SEEDS}
    matched = {}
    for root in roots:
        if not root.is_dir():
            raise ValueError(f"missing result directory {root}")
        paths = [*root.rglob("*-s???.json"), *root.rglob("*-ctl.json")]
        for path in sorted(paths):
            run = json.loads(path.read_bytes(), parse_constant=reject_nonfinite)
            case = run["case"]
            name, stop_s = case["tuple_id"], case["stop_s"]
            if dr2.stop_index(stop_s) is None:
                raise ValueError(f"{path}: stop {stop_s!r} s is not on the DR-0002 ladder")
            corner = CORNERS[case["corner"]]
            if "seed" in case:
                seed = case["seed"]
                if (name not in dr2.SEEDS or path.stem != case["id"]
                        or case != grid.mismatch_case(name, seed, stop_s)):
                    raise ValueError(f"{path}: unexpected sample or fixture")
                runs = by_tuple[name].setdefault(seed, {})
                if stop_s in runs:
                    raise ValueError(f"duplicate result for {case['id']} at {stop_s * 1e6:g} us")
                check_deck(path, run, expected_deck(name, seed, stop_s))
                check_provenance(path, run, controls, order, corner, True)
                runs[stop_s] = run
            else:
                if name not in dr2.SEEDS or path.stem != case["id"] or case != grid.control_case(name, stop_s):
                    raise ValueError(f"{path}: unexpected run or fixture")
                if name in matched:
                    raise ValueError(f"duplicate matched control for {name}")
                check_deck(path, run, written_deck(name, stop_s, False))
                check_provenance(path, run, controls, order, corner, False)
                matched[name] = (stop_s, run)
    return by_tuple, matched


def reject_nonfinite(value):
    raise ValueError(f"nonfinite JSON measurement {value}")


def measures(run):
    """{direction: (minimum gap, maximum charge, time of the maximum)} of one whole run."""
    w = run["edges_whole_run"]
    return {k: (w[k]["dead_min_s"], w[k]["q_max_c"], w[k]["q_max_at_s"]) for k in KINDS}


def spread(values, limit, lower_is_worse):
    """Mean, sample standard deviation and worst of one measure, with margins in sigmas.

    A sample's margin is its distance to the limit and the case margin is the
    mean of them. The adaptive trigger fires when the spread exceeds a tenth
    of the case margin or the worst sample sits inside five standard
    deviations. With no spread the sigma margins are undefined and the case
    must repeat its live-model control before it is accepted.
    """
    mean = statistics.fmean(values)
    sd = statistics.stdev(values) if len(values) > 1 else None
    margins = [v - limit if lower_is_worse else limit - v for v in values]
    margin, worst = statistics.fmean(margins), min(margins)
    if not sd:
        return {"mean": mean, "sd": sd, "margin": margin, "worst_margin": worst, "sigma": None,
                "worst_sigma": None, "extend": False, "zero_spread": sd == 0}
    return {"mean": mean, "sd": sd, "margin": margin, "worst_margin": worst, "sigma": margin / sd,
            "worst_sigma": worst / sd, "extend": sd > 0.1 * margin or worst < 5 * sd,
            "zero_spread": False}


def case_row(name, runs, baseline):
    """Coverage, verdicts and per-direction statistics of one sampled case."""
    verdicts = {seed: verdict(r) for seed, r in sorted(runs.items())}
    failed = [f"{seed}:{status}" for seed, (status, _) in verdicts.items() if status != "pass"]
    passed = [seed for seed, (status, _) in verdicts.items() if status == "pass"]
    pending = [f"{seed}@{max(runs[seed]) * 1e6:g}us:{reason}" for seed, (status, reason)
               in verdicts.items() if status == "pending_extension"]
    row = {"tuple": name, "seeds": dr2.SEEDS[name], "ran": len(runs), "passed": len(passed),
           "failed_runs": len(failed), "pending": len(pending),
           "missing": dr2.SEEDS[name] - len(runs), "failures": dr2.SEEDS[name] - len(passed),
           "baseline": "yes" if baseline else "missing",
           "failed_seeds": " ".join(failed), "pending_seeds": " ".join(pending)}
    # Only samples that pass contribute: a pending sample's window may still move its extrema.
    done = [(seed, measures(runs[seed][max(runs[seed])])) for seed in passed]
    for kind in KINDS:
        for index, field, limit, worse, unit in ((0, "gap", 0.0, True, "s"), (1, "q", LIMIT_C, False, "c")):
            tag = f"{field}_{EDGE[kind]}"
            if not done:
                row.update({f"{tag}_{k}": None for k in ("mean", "sd", "worst", "worst_seed",
                                                          "worst_at_s", "sigma", "worst_sigma", "extend")})
                continue
            s = spread([m[kind][index] for _, m in done], limit, worse)
            seed, worst = min(done, key=lambda p: p[1][kind][index] if worse else -p[1][kind][index])
            row.update({f"{tag}_mean": s["mean"], f"{tag}_sd": s["sd"], f"{tag}_worst": worst[kind][index],
                        f"{tag}_worst_seed": seed, f"{tag}_worst_at_s": worst[kind][2],
                        f"{tag}_sigma": s["sigma"], f"{tag}_worst_sigma": s["worst_sigma"],
                        f"{tag}_extend": "zero_spread" if s["zero_spread"] else int(s["extend"])})
    return row


def rows(by_tuple):
    return [case_row(name, runs, name in BASELINES) for name, runs in by_tuple.items()]


def sample_rows(by_tuple):
    """One row per run on record, shortest stop first."""
    for name, runs in by_tuple.items():
        for seed, by_stop in sorted(runs.items()):
            status, reason = verdict(by_stop)
            for stop_s, run in sorted(by_stop.items()):
                m = measures(run)
                yield {"tuple": name, "seed": seed, "stop_us": stop_s * 1e6,
                       "run_grade": grade(run, stop_s), "sample_status": status,
                       "reason": reason, "runs": len(by_stop),
                       **{f"{f}_{EDGE[k]}_{u}": m[k][i] for k in KINDS
                          for i, f, u in ((0, "gap", "s"), (1, "q", "c"))},
                       **{f"q_{EDGE[k]}_at_s": m[k][2] for k in KINDS},
                       "holdoff_hs_v": run.get("holdoff", {}).get("hs", {}).get("min_margin_v"),
                       "holdoff_ls_v": run.get("holdoff", {}).get("ls", {}).get("min_margin_v"),
                       "edges": run.get("edges", {}).get("count"),
                       "ngspice_s": run.get("ngspice_s"), "total_s": run.get("total_s"),
                       "instance": run.get("instance")}


def check_control(name, stop_s, run, baseline):
    """Verdict of the matched truncation control against the revised-stage baseline."""
    status = grade(run, stop_s)
    if status != "measured":
        return status, ""
    reason = dr2.extend_reason(run["edge_rows"], stop_s)
    if reason is not None:
        return "control_" + ("unsettled" if dr2.stop_index(stop_s) == LAST else "pending_extension"), reason
    got, want = measures(run), measures(baseline)
    moved = [f"{k} {f}: {got[k][i]!r} against the full-length {want[k][i]!r}" for k in KINDS
             for i, f in enumerate(("dead_min_s", "q_max_c", "q_max_at_s"))
             if round(got[k][i] / REPORTED[f]) != round(want[k][i] / REPORTED[f])]
    if moved:
        return "control_drift", "; ".join(moved)
    return "control_pass", ""


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("control", type=Path, help="live control.json from control.py")
    parser.add_argument("run_dirs", type=Path, nargs="+", help="collected grid.py run outputs")
    parser.add_argument("--samples", type=Path, help="write one row per run on record here")
    parser.add_argument("--json", type=Path, help="write the reconciled report here")
    args = parser.parse_args()
    by_tuple, matched = samples(json.loads(args.control.read_bytes()), args.run_dirs)
    table = rows(by_tuple)
    every = list(sample_rows(by_tuple))
    controls = {name: check_control(name, stop_s, run, BASELINES[name]) if name in BASELINES
                else ("no_baseline", "") for name, (stop_s, run) in matched.items()}
    writer = csv.DictWriter(sys.stdout, table[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)
    if args.samples:
        with args.samples.open("w", newline="") as fh:
            w = csv.DictWriter(fh, every[0], lineterminator="\n")
            w.writeheader()
            w.writerows(every)
    counts = {field: sum(row[field] for row in table)
              for field in ("seeds", "ran", "passed", "failed_runs", "pending", "missing", "failures")}
    # A case with no passing sample has no spread to judge, so no trigger either.
    triggers = [f"{row['tuple']} {k[:-7]}" for row in table for k in row
                if k.endswith("_extend") and row[k] not in ("", 0, None)]
    print(", ".join(f"{v} {k}" for k, v in counts.items()), file=sys.stderr)
    for name, (status, reason) in sorted(controls.items()):
        print(f"control {name}: {status} {reason}", file=sys.stderr)
    for line in triggers:
        print(f"adaptive trigger: {line}", file=sys.stderr)
    if args.json:
        args.json.write_text(json.dumps({
            "cases": table, "runs": every, "counts": counts, "triggers": triggers,
            "controls": {name: {"status": status, "reason": reason,
                                "stop_s": stop_s, "measures": measures(run)}
                         for name, (stop_s, run) in sorted(matched.items())
                         for status, reason in [controls[name]]}}, indent=1) + "\n")
    failed_controls = [s for s, _ in controls.values() if s != "control_pass"]
    return int(bool(counts["failures"] or triggers or failed_controls or not controls))


if __name__ == "__main__":
    sys.exit(main())
