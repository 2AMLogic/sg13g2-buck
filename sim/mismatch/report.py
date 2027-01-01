#!/usr/bin/env python3
"""Reconcile the sampled dead-time campaign of DR-0002, counting missing samples as failures.

    report.py CONTROL.json RUNDIR... [--samples PER_RUN.csv] [--json OUT.json]
              [--prior EARLIER.json]... [--repeat-control CONTROL.json]

One row per sampled case: coverage of the seeds the record requires, by seed
number, the per-sample verdicts, the worst charge and overlap measured in any
run, and for each edge direction the mean, sample standard deviation and worst
sample of the minimum gap and the maximum charge with their margins. A case
whose adaptive trigger fired, now or in an earlier report, requires seeds 1 to
200. Exit 1, naming each reason, unless every required sample passes, every
sampled case has its revised-stage baseline and the matched truncation control
of DR-0002 reproduces its own. Every output is written either way.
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
#: Seeds of a case once its adaptive trigger has fired.
EXTENDED_SEEDS = 200
#: DR-0002's matched truncation control: this tuple at the unextended window.
CONTROL = ("ff_p125_v315_i250", dr2.STOP_LADDER_S[0])
#: The precision the records report each measure at: 0.01 pC, 0.1 ps and 1 ns.
REPORTED = {"q_max_c": 0.01e-12, "dead_min_s": 0.1e-12, "q_max_at_s": 1e-9}
#: Revised-stage matched full-length runs, the baselines of the kept tuples.
BASELINES = {**dr2.load(dr2.RERUN), **dr2.load(dr2.HOLDOFF)}
#: Retained reports: an extension one of them required stays required.
RECORDS = HERE / "results"
LAST = len(dr2.STOP_LADDER_S) - 1
SIDES = ("hs", "ls")
#: Graded measures per direction: (column, direction, field, limit, lower is worse).
GRADED = tuple((f"{field}_{EDGE[kind]}", kind, field, limit, lower) for kind in KINDS
               for field, limit, lower in (("gap", 0.0, True), ("q", LIMIT_C, False)))
UNITS = {"gap": "s", "q": "c", "overlap": "s"}
RUN_FIELDS = ("tuple", "seed", "stop_us", "run_grade", "sample_status", "reason", "runs",
              *(f"{field}_{EDGE[kind]}_{end}" for kind in KINDS for field, unit in UNITS.items()
                for end in (unit, "at_s")),
              "total_overlap_s", "holdoff_hs_v", "holdoff_ls_v", "edges", "ngspice_exit",
              "aborted_at_s", "failed", "ngspice_s", "total_s", "instance")


def graded_periods(stop_s):
    """Edges of each direction a run stopping at ``stop_s`` must have measured."""
    return dr2.graded_edges(stop_s) // 2


def complete(run, stop_s):
    """Whether a run finished and measured every edge of its window."""
    if "aborted_at_s" in run or "failed" in run or run["ngspice_exit"] != 0:
        return False
    edges, both = run["edges"], run["edges_whole_run"]
    periods = graded_periods(stop_s)
    return (run["duration_s"] >= stop_s * (1 - 1e-6) and edges["count"] == 2 * periods
            and not (edges["unscored"] or edges["not_settled"] or edges["no_dead_time"])
            and all(both[k]["edges"] == periods for k in KINDS))


def grade(run, stop_s):
    """Score one run's coverage before interpreting its electrical measurements."""
    if "aborted_at_s" in run:
        return "nonconverged"
    if run["ngspice_exit"] != 0 or "failed" in run:
        return "run_failed"
    if any(d["status"] == "violation" for d in run["stress"].values()):
        return "vgs_violation"
    if not complete(run, stop_s):
        return "incomplete_edges"
    both = run["edges_whole_run"]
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
    """Every collected run: {tuple: {seed: {stop_s: run}}} and controls {(tuple, stop_s): run}."""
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
            # One key per ladder step, however the stop was rounded on its way here.
            stop = dr2.STOP_LADDER_S[dr2.stop_index(stop_s)]
            corner = CORNERS[case["corner"]]
            if "seed" in case:
                seed = case["seed"]
                if (name not in dr2.SEEDS or path.stem != case["id"]
                        or case != grid.mismatch_case(name, seed, stop_s)):
                    raise ValueError(f"{path}: unexpected sample or fixture")
                runs = by_tuple[name].setdefault(seed, {})
                if stop in runs:
                    raise ValueError(f"duplicate result for {case['id']} at {stop_s * 1e6:g} us")
                check_deck(path, run, expected_deck(name, seed, stop_s))
                check_provenance(path, run, controls, order, corner, True)
                runs[stop] = run
            else:
                if name not in dr2.SEEDS or path.stem != case["id"] or case != grid.control_case(name, stop_s):
                    raise ValueError(f"{path}: unexpected run or fixture")
                if (name, stop) in matched:
                    raise ValueError(f"duplicate matched control for {name} at {stop_s * 1e6:g} us")
                check_deck(path, run, written_deck(name, stop_s, False))
                check_provenance(path, run, controls, order, corner, False)
                matched[name, stop] = run
    return by_tuple, matched


def reject_nonfinite(value):
    raise ValueError(f"nonfinite JSON measurement {value}")


def measures(run):
    """{direction: {gap, q, overlap and the time of each one's edge}} of one whole run.

    A run that failed before it could be scored has every value None.
    """
    out = {}
    for kind in KINDS:
        whole = (run.get("edges_whole_run") or {}).get(kind, {})
        # The shortest gap and the largest charge are usually on different edges.
        shortest = dr2.graded(run.get("edge_rows") or (), kind, "dead_time_s", min)
        out[kind] = {"gap": whole.get("dead_min_s"),
                     "gap_at_s": shortest["command_off_s"] if shortest else None,
                     "q": whole.get("q_max_c"), "q_at_s": whole.get("q_max_at_s"),
                     "overlap": whole.get("overlap_max_s"),
                     "overlap_at_s": whole.get("overlap_max_at_s")}
    return out


def spread(found, limit, lower_is_worse):
    """Mean, sample standard deviation and worst of [(value, seed, time)], with margins.

    A sample's margin is its distance to the limit and the case margin is the
    mean of them. The adaptive trigger fires when the spread exceeds a tenth
    of the case margin or the worst sample sits inside five standard
    deviations. With no spread the sigma margins are undefined, the absolute
    ones still hold, and the case must repeat its live-model control.
    """
    if not found:
        return dict.fromkeys(("mean", "sd", "margin", "worst", "worst_seed", "worst_at_s",
                              "worst_margin", "sigma", "worst_sigma", "extend"))
    values = [value for value, _, _ in found]
    worst, seed, at_s = (min if lower_is_worse else max)(found, key=lambda f: f[0])
    sign = 1 if lower_is_worse else -1
    margin = statistics.fmean(sign * (v - limit) for v in values)
    least = sign * (worst - limit)
    sd = statistics.stdev(values) if len(values) > 1 else None
    return {"mean": statistics.fmean(values), "sd": sd, "margin": margin, "worst": worst,
            "worst_seed": seed, "worst_at_s": at_s, "worst_margin": least,
            "sigma": margin / sd if sd else None, "worst_sigma": least / sd if sd else None,
            "extend": "zero_spread" if sd == 0
            else int(sd is not None and (sd > 0.1 * margin or least < 5 * sd))}


def case_spread(done, seeds):
    """{column: spread} of each graded measure over the completed samples among ``seeds``."""
    return {tag: spread([(m[kind][field], seed, m[kind][f"{field}_at_s"])
                         for seed, m in done.items() if seed in seeds], limit, lower)
            for tag, kind, field, limit, lower in GRADED}


def worst_measured(runs, field):
    """(value, seed, direction, time) of the largest measure in any run, failed or not."""
    return max(((m[field], seed, EDGE[kind], m[f"{field}_at_s"])
                for seed, by_stop in sorted(runs.items()) for run in by_stop.values()
                for kind, m in measures(run).items() if m[field] is not None),
               key=lambda f: f[0], default=(None,) * 4)


def ranges(seeds):
    """Seeds as text, consecutive ones joined: ``1 3-25``."""
    runs = []
    for seed in sorted(seeds):
        if runs and seed == runs[-1][1] + 1:
            runs[-1][1] = seed
        else:
            runs.append([seed, seed])
    return " ".join(f"{a}-{b}" if b > a else f"{a}" for a, b in runs)


def case_row(name, runs, baseline, held=(), repeated=False):
    """Coverage, verdicts and per-direction statistics of one sampled case.

    ``held`` names the measures whose adaptive trigger fired in an earlier
    report: DR-0002 keeps the added seeds required whatever the spread is now.
    ``repeated`` says the live-model control was run again.
    """
    verdicts = {seed: verdict(by_stop) for seed, by_stop in sorted(runs.items())}
    # A pending sample's longer run may still move its extrema; a failed one's are final.
    done = {seed: next(measures(runs[seed][s]) for s in sorted(runs[seed], reverse=True)
                       if complete(runs[seed][s], s))
            for seed, (status, _) in verdicts.items() if status != "pending_extension"
            and any(complete(run, s) for s, run in runs[seed].items())}
    planned = set(range(1, dr2.SEEDS[name] + 1))
    # The planned seeds decide on their own, so later samples cannot dilute a trigger away.
    fired = sorted({tag for seeds in (planned, done) for tag, s in case_spread(done, seeds).items()
                    if s["extend"] == 1} | set(held))
    required = set(range(1, EXTENDED_SEEDS + 1)) if fired else planned

    def graded(seeds, wanted):
        return [seed for seed in verdicts if seed in seeds and wanted(verdicts[seed][0])]

    def reasons(seeds):
        return " ".join(f"{seed}:{verdicts[seed][0]}" for seed in seeds)

    def is_failed(status):
        return status not in ("pass", "pending_extension")

    passed = graded(required, lambda status: status == "pass")
    pending = graded(required, lambda status: status == "pending_extension")
    failed = graded(required, is_failed)
    missing, extra = required - set(runs), set(runs) - required
    spreads = case_spread(done, required)
    flat = any(s["extend"] == "zero_spread" for s in spreads.values())
    row = {"tuple": name, "seeds": len(required), "ran": len(required & set(runs)),
           "passed": len(passed), "failed": len(failed), "pending": len(pending),
           "missing": len(missing), "failures": len(required) - len(passed),
           "extra": len(extra), "baseline": "yes" if baseline else "missing",
           "extension": "" if not fired else "outstanding" if missing or pending else "fulfilled",
           "extension_triggers": " ".join(fired),
           "control_repeat": "" if not flat else "done" if repeated else "required",
           "failed_seeds": reasons(failed),
           "pending_seeds": " ".join(f"{seed}@{max(runs[seed]) * 1e6:g}us:{verdicts[seed][1]}"
                                     for seed in pending),
           "missing_seeds": ranges(missing), "extra_seeds": ranges(extra),
           "extra_failed_seeds": reasons(graded(extra, is_failed))}
    for field in ("q", "overlap"):
        row.update(zip((f"worst_{field}_{UNITS[field]}", f"worst_{field}_seed",
                        f"worst_{field}_edge", f"worst_{field}_at_s"), worst_measured(runs, field)))
    row.update({f"{tag}_{k}": v for tag, s in spreads.items() for k, v in s.items()})
    return row


def rows(by_tuple, held=None, repeated=False):
    return [case_row(name, runs, name in BASELINES, (held or {}).get(name, ()), repeated)
            for name, runs in by_tuple.items()]


def run_rows(by_tuple):
    """One row per run on record, shortest stop first; what a failed run lacks is None."""
    for name, runs in by_tuple.items():
        for seed, by_stop in sorted(runs.items()):
            status, reason = verdict(by_stop)
            for stop_s, run in sorted(by_stop.items()):
                found = measures(run)
                holdoff = run.get("holdoff") or {}
                row = {"tuple": name, "seed": seed, "stop_us": stop_s * 1e6,
                       "run_grade": grade(run, stop_s), "sample_status": status,
                       "reason": reason, "runs": len(by_stop),
                       "edges": (run.get("edges") or {}).get("count"),
                       **{f"holdoff_{side}_v": holdoff.get(side, {}).get("min_margin_v")
                          for side in SIDES}}
                for kind, m in found.items():
                    for field, unit in UNITS.items():
                        row[f"{field}_{EDGE[kind]}_{unit}"] = m[field]
                        row[f"{field}_{EDGE[kind]}_at_s"] = m[f"{field}_at_s"]
                yield {field: row.get(field, run.get(field)) for field in RUN_FIELDS}


def earlier_triggers(paths):
    """{tuple: measures} whose extension an earlier report already required."""
    held = {}
    for path in paths:
        extensions = json.loads(path.read_bytes()).get("extensions")
        if extensions is None or set(extensions) - set(dr2.SEEDS):
            raise ValueError(f"{path}: not a report of this campaign")
        for name, extension in extensions.items():
            held.setdefault(name, set()).update(extension["triggers"])
    return held


def check_repeat(first, second):
    """A repeated live-model control: another run of control.py on the same toolchain."""
    if first.samefile(second):
        raise ValueError(f"{second}: the repeated control is the first one")
    controls, again = (json.loads(path.read_bytes()) for path in (first, second))
    control.verify(again["trials"])
    if any(again[k] != controls[k] for k in ("pdk_version", "ngspice", "osdi_sha256")):
        raise ValueError(f"{second}: toolchain differs from the live-model control")


def check_control(name, stop_s, run, baseline):
    """Verdict of the matched truncation control against the revised-stage baseline."""
    status = grade(run, stop_s)
    if status != "measured":
        return status, ""
    reason = dr2.extend_reason(run["edge_rows"], stop_s)
    if reason is not None:
        return "control_" + ("unsettled" if dr2.stop_index(stop_s) == LAST else "pending_extension"), reason
    got, want = run["edges_whole_run"], baseline["edges_whole_run"]
    moved = [f"{k} {f}: {got[k][f]!r} against the full-length {want[k][f]!r}" for k in KINDS
             for f, precision in REPORTED.items()
             if round(got[k][f] / precision) != round(want[k][f] / precision)]
    if moved:
        return "control_drift", "; ".join(moved)
    return "control_pass", ""


def blockers(table, controls):
    """Everything that keeps the campaign from passing, one line each."""
    out = []
    for row in table:
        name = row["tuple"]
        if row["failures"]:
            out.append(f"{name}: {row['failures']} of {row['seeds']} required samples not passed "
                       f"({row['failed']} failed, {row['pending']} pending, {row['missing']} missing)")
        if row["extension"] == "outstanding":
            out.append(f"{name}: extension to {EXTENDED_SEEDS} seeds outstanding "
                       f"({row['extension_triggers']})")
        if row["extra_failed_seeds"]:
            out.append(f"{name}: failed beyond the required seeds ({row['extra_failed_seeds']})")
        if row["control_repeat"] == "required":
            out.append(f"{name}: zero spread, repeat the live-model control")
        if row["baseline"] == "missing":
            out.append(f"{name}: no revised-stage baseline")
    if CONTROL not in {(c["tuple"], c["stop_s"]) for c in controls}:
        out.append(f"control {CONTROL[0]} at {CONTROL[1] * 1e6:g} us: missing")
    out += [f"control {c['tuple']} at {c['stop_s'] * 1e6:g} us: {c['status']} {c['reason']}".rstrip()
            for c in controls if c["status"] != "control_pass"]
    return out


def write_csv(handle, fields, table):
    writer = csv.DictWriter(handle, fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("control", type=Path, help="live control.json from control.py")
    parser.add_argument("run_dirs", type=Path, nargs="+", help="collected grid.py run outputs")
    parser.add_argument("--samples", type=Path, help="write one row per run on record here")
    parser.add_argument("--json", type=Path, help="write the reconciled report here; extensions "
                        "already required by a report at this path are kept")
    parser.add_argument("--prior", type=Path, action="append", default=[],
                        help="earlier --json report whose extensions stay required, besides "
                             "those retained under results/")
    parser.add_argument("--repeat-control", type=Path,
                        help="second control.json, which a case with zero spread needs")
    args = parser.parse_args(argv)
    earlier = [*sorted(RECORDS.glob("*/report.json")), *args.prior]
    if args.json and args.json.exists():
        earlier.append(args.json)
    held = earlier_triggers(earlier)
    if args.repeat_control:
        check_repeat(args.control, args.repeat_control)
    by_tuple, matched = samples(json.loads(args.control.read_bytes()), args.run_dirs)
    table = rows(by_tuple, held, bool(args.repeat_control))
    runs = list(run_rows(by_tuple))
    controls = []
    for (name, stop_s), run in sorted(matched.items()):
        status, reason = (check_control(name, stop_s, run, BASELINES[name]) if name in BASELINES
                          else ("no_baseline", ""))
        controls.append({"tuple": name, "stop_s": stop_s, "status": status, "reason": reason,
                         "measures": measures(run)})
    counts = {field: sum(row[field] for row in table) for field in
              ("seeds", "ran", "passed", "failed", "pending", "missing", "failures", "extra")}
    blocked = blockers(table, controls)
    write_csv(sys.stdout, table[0], table)
    if args.samples:
        with args.samples.open("w", newline="") as fh:
            write_csv(fh, RUN_FIELDS, runs)
    if args.json:
        args.json.write_text(json.dumps({
            "cases": table, "runs": runs, "counts": counts,
            "extensions": {row["tuple"]: {"status": row["extension"], "seeds": row["seeds"],
                                          "triggers": row["extension_triggers"].split()}
                           for row in table if row["extension"]},
            "controls": controls, "blockers": blocked}, indent=1) + "\n")
    print(", ".join(f"{v} {k}" for k, v in counts.items()), file=sys.stderr)
    for line in blocked:
        print(line, file=sys.stderr)
    return int(bool(blocked))


if __name__ == "__main__":
    sys.exit(main())
