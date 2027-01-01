#!/usr/bin/env python3
"""Derive and check the sampled dead-time mismatch case list of DR-0002.

This script reads committed evidence without running simulations.
`--check` verifies the selection, window and spend constraints.
"""

import argparse
import csv
import gzip
import json
import math
import statistics
import sys
import tarfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent

# Milestone B's 135 matched tuples (pre-Rkhq) and the revised-stage evidence.
GRID = SIM / "pvt-grid/results/20261231-155149-bfacaf3/cases.json.gz"
RERUN = SIM / "pvt-grid/results/20261231-235400-f7ecd9b/cases.json.gz"
RERUN_JOBS = SIM / "pvt-grid/results/20261231-235400-f7ecd9b/attempts.json"
HOLDOFF = SIM / "holdoff/results/20261231-205500-918a4f0/full.json.gz"
PILOT = SIM / "mismatch/results/20261231-190932-a8475d5/pilot.tar.gz"
# The only full-length run whose individual edges were kept: case 10, matched.
TRACE = SIM / "nominal-switching/corners/20261231-101659-96db7d9/tt_27c_3.00v.edges.csv"

# DR-0002 decision constants.
STOP_S = 173.045e-6          # per-sample stop time
STOP_STEP_S = 20e-6          # a sample that does not repeat is rerun this much longer
STOP_EXTENSIONS = 7          # ... up to seven times, then once more at B's stop
B_STOP_S = 305.045e-6        # milestone B's stop time, the longest a sample may run
STOP_LADDER_S = tuple((173.045 + 20 * k) * 1e-6 for k in range(STOP_EXTENSIONS)) + (B_STOP_S,)
T_EN_S = 3e-6                # first command pulse; graded periods start here
SOFT_S = 120e-6              # commanded soft start, so it ends at T_EN + SOFT_S
SOFT_END_S = T_EN_S + SOFT_S
PERIOD_S = 0.5e-6
TAIL_S = 45e-9               # lets the last commutation settle before the stop
LIMIT_C = 0.25e-9            # proposed per-edge charge bound
SETTLED_PERIODS = 40         # consecutive periods that must repeat before the stop
SETTLED_Q_C = 1e-12          # largest charge spread over those periods
SETTLED_GAP_S = 2e-12        # largest gap spread over those periods
BOUNDING = ("ff_p125_v315_i250", "ss_p125_v315_i250", "fs_p125_v315_i250",
            "sf_p125_v315_i250", "tt_p125_v315_i250")
SENSITIVITY = ("ff_m40_v315_i250", "ss_m40_v315_i250", "ff_p125_v315_i0",
               "sf_p27_v300_i0", "tt_p27_v300_i100")
SEEDS = {**{t: 50 for t in BOUNDING}, **{t: 25 for t in SENSITIVITY}}
# Sampled tuples with no matched full-length run on the revised stage yet.
NO_BASELINE = {"fs_p125_v315_i250", "sf_p125_v315_i250", "ff_p125_v315_i0"}
PILOT_SAMPLES = {"ff_p125_v315_i250-s001", "fs_m40_v300_i0-s001", "sf_p27_v300_i0-s001",
                 "ss_p125_v270_i250-s200", "tt_p27_v300_i100-s001", "tt_p27_v300_i100-s002"}
SPOT_USD_H = 0.30            # assumed Spot planning rate
ONDEMAND_USD_H = 0.714       # pinned c7i.4xlarge us-east-1 reference
BUDGET_USD = 100.0           # standing allowance for the whole repository
APPROVED_RERUNS = 102        # full-length matched reruns the operator approved on #3
TIMED_RERUNS = 29            # revised-stage fleet jobs whose run times set every price
CORNERS = ("tt", "ff", "ss", "fs", "sf")
TUPLES = {f"{corner}_{temp}_{vin}_{load}" for corner in CORNERS
          for temp in ("m40", "p27", "p125") for vin in ("v270", "v300", "v315")
          for load in ("i0", "i100", "i250")}
BINDING = "ls_off_hs_on"     # the only edge direction with material charge
QUIET = "hs_off_ls_on"
PHASES = ("soft_start", "after_soft_start")


class EvidenceError(Exception):
    """Committed evidence is too incomplete or invalid to draw a conclusion from."""


def finite(value):
    """True for a real measurement. The scorer writes null for one it could not take."""
    return isinstance(value, (int, float)) and math.isfinite(value)


def graded_edges(stop_s):
    """Edges the scorer grades for a stop time, as report.py counts them."""
    return 2 * round((stop_s - TAIL_S - T_EN_S) / PERIOD_S)


def load_trace():
    """Every graded edge of the long nominal run. A blank measure becomes NaN."""
    with TRACE.open() as fh:
        return [{"kind": e["kind"], **{f: float(e[f] or "nan")
                                       for f in ("command_off_s", "q_c", "dead_time_s")}}
                for e in csv.DictReader(fh)]


def settled_from(stop_s, periods=SETTLED_PERIODS):
    return stop_s - TAIL_S - periods * PERIOD_S


def settled_spread(edges, stop_s, periods=SETTLED_PERIODS):
    """{direction: (charge spread, gap spread)} over the last periods before a stop.

    A direction maps to None unless every period holds exactly one edge with a
    finite charge and gap. Python's min() and max() can skip a NaN. The scorer
    leaves out the charge, or writes a null time or gap, for an incomplete edge.
    """
    start, end = settled_from(stop_s, periods), stop_s - TAIL_S
    out = {}
    for kind in (BINDING, QUIET):
        last = [e for e in edges if e["kind"] == kind and finite(e["command_off_s"])
                and start <= e["command_off_s"] < end]
        slots = sorted(int((e["command_off_s"] - start) // PERIOD_S) for e in last)
        q, gap = [e.get("q_c") for e in last], [e.get("dead_time_s") for e in last]
        whole = slots == list(range(periods)) and all(map(finite, q + gap))
        out[kind] = (max(q) - min(q), max(gap) - min(gap)) if whole else None
    return out


def repeats(edges, stop_s, periods=SETTLED_PERIODS):
    """DR-0002's settled-repetition test for one run, both edge directions."""
    return all(s is not None and s[0] <= SETTLED_Q_C and s[1] <= SETTLED_GAP_S
               for s in settled_spread(edges, stop_s, periods).values())


def stop_index(stop_s):
    """Position of a stop time on the window ladder, or None if it is not on it."""
    return next((k for k, s in enumerate(STOP_LADDER_S) if math.isclose(stop_s, s, rel_tol=1e-9)),
                None)


def graded(edges, kind, field, pick):
    """The edge of one direction holding a run's extremum, or None if none is measured."""
    measured = [e for e in edges if e["kind"] == kind and finite(e["command_off_s"])
                and finite(e.get(field))]
    return pick(measured, key=lambda e: e[field], default=None)


def extend_reason(edges, stop_s, periods=SETTLED_PERIODS):
    """Why a run stopping at ``stop_s`` must be rerun longer, or None if it may be graded.

    Besides failing the repetition test, a run is extended when its whole-run
    charge maximum on the binding edge, or its shortest gap in either direction,
    falls inside the last periods, where a longer run could still exceed it.
    """
    if not repeats(edges, stop_s, periods):
        return "does not repeat"
    if stop_index(stop_s) == len(STOP_LADDER_S) - 1:
        return None
    start = settled_from(stop_s, periods)
    for kind, field, pick in ((BINDING, "q_c", max), (BINDING, "dead_time_s", min),
                              (QUIET, "dead_time_s", min)):
        edge = graded(edges, kind, field, pick)
        if edge is not None and edge["command_off_s"] >= start:
            return f"whole-run {field} of {kind} falls in the last {periods} periods"
    return None


def load(path):
    with gzip.open(path, "rt") as fh:
        return json.load(fh)


def measures(run):
    """(max charge either edge, min gap per direction) of one whole run, SI."""
    w = run["edges_whole_run"]
    return {
        "q": max(w[k]["q_max_c"] for k in (BINDING, QUIET)),
        "q_at": w[BINDING]["q_max_at_s"],
        "q_quiet": w[QUIET]["q_max_c"],
        "gap_lh": w[BINDING]["dead_min_s"],
        "gap_hl": w[QUIET]["dead_min_s"],
    }


def gap_minimum(run, kind):
    """(shortest whole-run gap, its time) for one direction, over both phases."""
    phases = [run["edges"][f"{kind}/{p}"] for p in PHASES]
    low = min(phases, key=lambda e: e["dead_min_s"])
    return low["dead_min_s"], low["dead_min_at"]["time_s"]


def incomplete(grid, revised, pilot):
    """Name every matched tuple, charge, gap or edge time DR-0002 relies on that is unusable.

    Comparing NaN with a limit is always false, so one would pass every check.
    """
    problems = [f"matched tuple {t} is missing" for t in sorted(TUPLES - set(grid))]
    problems += [f"{t} is not one of the {len(TUPLES)} matched tuples"
                 for t in sorted(set(grid) - TUPLES)]
    for stage, runs in (("matched", grid), ("revised-stage", revised)):
        for case, run in runs.items():
            for kind in (BINDING, QUIET):
                whole = run["edges_whole_run"][kind]
                fields = {f"whole-run {f}": whole.get(f)
                          for f in ("q_max_c", "q_max_at_s", "dead_min_s")}
                for phase in PHASES:
                    edge = run["edges"][f"{kind}/{phase}"]
                    fields.update({f"{phase} {f}": edge.get(f)
                                   for f in ("q_max_c", "q_max_time_s", "dead_min_s")})
                    fields[f"{phase} dead_min_at"] = (edge.get("dead_min_at") or {}).get("time_s")
                problems += [f"{stage} {case} has a measure that is not finite: {kind} {f}"
                             for f, value in fields.items() if not finite(value)]
    problems += [f"pilot {name} has a measure that is not finite: {f}"
                 for name, v in pilot.items() for f, value in v.items() if not finite(value)]
    return problems


def pilot_samples():
    """Per-sample whole-run measures from the retained pilot archive."""
    out = {}
    with tarfile.open(PILOT) as tar:
        for member in tar.getmembers():
            name = member.name
            if not (name.startswith("pilot/") and name.endswith(".json")):
                continue
            run = json.load(tar.extractfile(member))
            out[Path(name).stem] = measures(run)
    return out


def monotonic(grid, axis):
    """Count the triples in which binding-edge charge rises along one axis."""
    axes = {"temp": ("temp_c", [-40.0, 27.0, 125.0]),
            "vin": ("vin", [2.7, 3.0, 3.15]),
            "load": ("load_a", [0.0, 0.1, 0.25])}
    by = {(c["case"]["corner"], c["case"]["temp_c"], c["case"]["vin"],
           c["case"]["load_a"]): measures(c)["q"] for c in grid.values()}
    others = [a for a in axes if a != axis]
    rising = total = 0
    for corner in CORNERS:
        for v0 in axes[others[0]][1]:
            for v1 in axes[others[1]][1]:
                point = {others[0]: v0, others[1]: v1}
                seq = []
                for step in axes[axis][1]:
                    point[axis] = step
                    seq.append(by[(corner, point["temp"], point["vin"], point["load"])])
                total += 1
                rising += all(a <= b for a, b in zip(seq, seq[1:]))
    return rising, total


def price(runs, full_s, stop_s=STOP_S):
    """(instance-hours, Spot, on demand) for runs scaled from a full-length job time."""
    hours = runs * full_s * stop_s / B_STOP_S / 3600
    return hours, hours * SPOT_USD_H, hours * ONDEMAND_USD_H


def job_times():
    """Run time of each revised-stage rerun job, which every price is scaled from.

    Raises EvidenceError unless each rerun tuple has exactly one successful, timed job.
    """
    jobs, tuples = json.loads(RERUN_JOBS.read_text()), set(load(RERUN))
    counts = Counter(j.get("case") for j in jobs)
    problems = []
    if len(tuples) != TIMED_RERUNS:
        problems.append(f"expected {TIMED_RERUNS} rerun tuples, found {len(tuples)}")
    problems += [f"{t} has {counts[t]} jobs, expected one"
                 for t in sorted(tuples) if counts[t] != 1]
    problems += [f"job for {t}, which was not rerun" for t in counts if t not in tuples]
    for j in jobs:
        if j.get("state") != "done" or j.get("exit_code") != 0:
            problems.append(f"the job for {j.get('case')} did not succeed")
        if not finite(j.get("elapsed_s")) or j["elapsed_s"] <= 0:
            problems.append(f"the job for {j.get('case')} has no valid run time: "
                            f"{j.get('elapsed_s')}")
    if problems:
        raise EvidenceError("cannot price the campaign: " + "; ".join(problems))
    return [j["elapsed_s"] for j in jobs]


def cost():
    """Price every transient, including the matched calibration control."""
    elapsed = job_times()
    ratio = STOP_S / B_STOP_S
    samples = sum(SEEDS.values())
    controls = 1  # Matched truncation check, outside the seeded work list.
    runs = samples + controls
    rows = {}
    for label, full_s in (("mean job", statistics.mean(elapsed)),
                          ("worst job", max(elapsed))):
        rows[label] = (price(1, full_s)[0], *price(runs, full_s))
    untruncated_h = runs * max(elapsed) / 3600
    full_matrix_h = 27000 * statistics.mean(elapsed) / 3600
    return {"jobs": len(elapsed), "total_h": sum(elapsed) / 3600,
            "mean_s": statistics.mean(elapsed), "worst_s": max(elapsed),
            "ratio": ratio, "samples": samples, "controls": controls,
            "runs": runs, "rows": rows,
            "untruncated_h": untruncated_h, "full_matrix_h": full_matrix_h}


def repository_cost(reruns, full_s):
    """Price the campaign plus approved full-length reruns against one allowance."""
    return tuple(map(sum, zip(price(cost()["runs"], full_s), price(reruns, full_s, B_STOP_S))))


def report(grid, revised, pilot, trace, out):
    kept = list(BOUNDING) + list(SENSITIVITY)
    m = {k: measures(v) for k, v in grid.items()}

    print("## Sampled cases\n", file=out)
    print("| tuple | seeds | revised-stage baseline | matched q (pC) | "
          "gap LH (ns) | gap HL (ns) |", file=out)
    print("|---|---:|---|---:|---:|---:|", file=out)
    for t in kept:
        have = "yes" if t in revised else "**missing**"
        print(f"| `{t}` | {SEEDS[t]} | {have} | {m[t]['q'] * 1e12:.2f} | "
              f"{m[t]['gap_lh'] * 1e9:.4f} | {m[t]['gap_hl'] * 1e9:.4f} |", file=out)

    print("\n## Kept set against the 125 dropped tuples\n", file=out)
    drop = {k: v for k, v in m.items() if k not in kept}
    keep = {k: v for k, v in m.items() if k in kept}
    worst = lambda d, f, pick: pick(d.items(), key=lambda kv: f(kv[1]))
    print("| measure | worst kept | worst dropped | dropped tuple |", file=out)
    print("|---|---:|---:|---|", file=out)
    kq, dq = worst(keep, lambda v: v["q"], max), worst(drop, lambda v: v["q"], max)
    print(f"| charge, either edge (pC) | {kq[1]['q'] * 1e12:.2f} | "
          f"{dq[1]['q'] * 1e12:.2f} | `{dq[0]}` |", file=out)
    for field, label in (("gap_lh", "shortest LS-off -> HS-on gap (ns)"),
                         ("gap_hl", "shortest HS-off -> LS-on gap (ns)")):
        kg = worst(keep, lambda v: v[field], min)
        dg = worst(drop, lambda v: v[field], min)
        print(f"| {label} | {kg[1][field] * 1e9:.4f} | {dg[1][field] * 1e9:.4f} | "
              f"`{dg[0]}` |", file=out)

    print("\n## Ordering of the binding edge over the matched grid\n", file=out)
    for axis in ("temp", "vin", "load"):
        rising, total = monotonic(grid, axis)
        print(f"- charge rises with {axis} in {rising} of {total} triples", file=out)
    print(f"- quiet edge (`{QUIET}`) never exceeds "
          f"{max(v['q_quiet'] for v in m.values()) * 1e15:.2f} fC against a "
          f"{LIMIT_C * 1e12:.0f} pC bound", file=out)

    print("\n## Window\n", file=out)
    late = [k for k, v in m.items() if v["q_at"] >= SOFT_END_S]
    settled_at = {c["edges"][f"{BINDING}/after_soft_start"]["q_max_time_s"]
                  for c in grid.values()}
    print(f"- whole-run charge maximum of the binding edge lands at "
          f"{min(v['q_at'] for v in m.values()) * 1e6:.3f}-"
          f"{max(v['q_at'] for v in m.values()) * 1e6:.3f} us; "
          f"{len(late)} of {len(m)} tuples place it after soft start", file=out)
    print(f"- post-soft-start maximum lands at "
          f"{min(settled_at) * 1e6:.3f}-{max(settled_at) * 1e6:.3f} us, inside the "
          f"{STOP_S * 1e6:.3f} us window", file=out)
    if revised:
        print(f"- on the revised stage the {len(revised)} re-measured kept tuples place it at "
              f"{min(measures(r)['q_at'] for r in revised.values()) * 1e6:.3f}-"
              f"{max(measures(r)['q_at'] for r in revised.values()) * 1e6:.3f} us", file=out)
    for name, runs in (("matched grid, kept", {k: v for k, v in grid.items() if k in SEEDS}),
                       ("matched grid, dropped",
                        {k: v for k, v in grid.items() if k not in SEEDS}),
                       ("revised stage, kept", revised)):
        for kind in (BINDING, QUIET):
            at = [gap_minimum(r, kind)[1] for r in runs.values()]
            after = [x for x in at if x >= SOFT_END_S]
            print(f"- {name}: whole-run `{kind}` gap minimum at {min(at) * 1e6:.3f}-"
                  f"{max(at) * 1e6:.3f} us, {len(after)} of {len(at)} after soft start"
                  + (f" (from {min(after) * 1e6:.3f} us)" if after else ""), file=out)
    quiet_late = sum(c["edges_whole_run"][QUIET]["q_max_at_s"] >= STOP_S
                     for c in grid.values())
    diffs = [(c["edges"][f"{k}/soft_start"]["dead_min_s"],
              c["edges"][f"{k}/after_soft_start"]["dead_min_s"])
             for c in grid.values() for k in (BINDING, QUIET)]
    narrower = [(a, b) for a, b in diffs if b < a]
    print(f"- truncation moves the quiet edge's reported maximum in {quiet_late} of "
          f"{len(m)} tuples, all at or below "
          f"{max(v['q_quiet'] for v in m.values()) * 1e15:.2f} fC", file=out)
    print(f"- settled and soft-start gaps differ by at most "
          f"{max(abs(a - b) for a, b in diffs) * 1e12:.0f} ps; the settled gap is the "
          f"shorter one in {len(narrower)} of {len(diffs)} tuple/direction pairs, by at most "
          f"{max(a - b for a, b in narrower) * 1e12:.1f} ps and never below "
          f"{min(b for _, b in narrower) * 1e9:.2f} ns", file=out)
    print(f"- graded edges per sample: {graded_edges(STOP_S)} "
          f"({graded_edges(SOFT_END_S + TAIL_S) // 2} per direction through soft start plus "
          f"{(graded_edges(STOP_S) - graded_edges(SOFT_END_S + TAIL_S)) // 2} periods after it) "
          f"against {graded_edges(B_STOP_S)} at milestone B's stop", file=out)

    print("\n## Settled repetition in the nominal edge trace\n", file=out)
    print(f"Limits: {SETTLED_Q_C * 1e12:.0f} pC and {SETTLED_GAP_S * 1e12:.0f} ps over "
          f"{SETTLED_PERIODS} periods, both directions.\n", file=out)
    print("| Periods after soft start | Stop (us) | LS-off charge spread (pC) | "
          "LS-off gap spread (ps) | HS-off gap spread (ps) | Repeats |", file=out)
    print("|---|---:|---:|---:|---:|---|", file=out)
    for first, last in ((1, 20), (21, 40), (1, 40), (41, 80), (61, 100), (81, 120)):
        stop, periods = SOFT_END_S + last * PERIOD_S + TAIL_S, last - first + 1
        s = settled_spread(trace, stop, periods)
        print(f"| {first}–{last} | {stop * 1e6:.3f} | {s[BINDING][0] * 1e12:.2f} | "
              f"{s[BINDING][1] * 1e12:.2f} | {s[QUIET][1] * 1e12:.2f} | "
              f"{'yes' if repeats(trace, stop, periods) else 'no'} |", file=out)

    print("\n## Measured mismatch shift in the pilot\n", file=out)
    print("| sample | gap LH (ns) matched -> seed | shift (ps) | "
          "q (pC) matched -> seed | shift (pC) |", file=out)
    print("|---|---|---:|---|---:|", file=out)
    shifts = []
    for name, v in sorted(pilot.items()):
        tuple_id, _, seed = name.rpartition("-")
        base = m[tuple_id]
        for field in ("gap_lh", "gap_hl"):
            shifts.append(("gap", abs(v[field] - base[field]), name, field))
        shifts.append(("q", abs(v["q"] - base["q"]), name, "q"))
        print(f"| `{name}` | {base['gap_lh'] * 1e9:.4f} -> {v['gap_lh'] * 1e9:.4f} | "
              f"{(v['gap_lh'] - base['gap_lh']) * 1e12:+.1f} | "
              f"{base['q'] * 1e12:.4f} -> {v['q'] * 1e12:.4f} | "
              f"{(v['q'] - base['q']) * 1e12:+.3f} |", file=out)
    wg = max((s for s in shifts if s[0] == "gap"), key=lambda s: s[1])
    wq = max((s for s in shifts if s[0] == "q"), key=lambda s: s[1])
    print(f"\n- largest gap shift {wg[1] * 1e12:.1f} ps ({wg[2]}, {wg[3]})", file=out)
    print(f"- largest charge shift {wq[1] * 1e12:.2f} pC ({wq[2]})", file=out)

    print("\n## Cost\n", file=out)
    c = cost()
    print(f"Basis: {c['jobs']} revised-stage full-length jobs, {c['total_h']:.3f} "
          f"instance-hours, {c['mean_s']:.1f} s mean and {c['worst_s']:.0f} s worst. "
          f"Window ratio {c['ratio']:.4f}.\n", file=out)
    print("| basis | h/run | campaign h | Spot | on demand |", file=out)
    print("|---|---:|---:|---:|---:|", file=out)
    for label, (per, tot, spot, od) in c["rows"].items():
        print(f"| {label} | {per:.4f} | {tot:.1f} | ${spot:,.2f} | ${od:,.2f} |", file=out)

    calibration = len(SEEDS)  # Seed 1 on every sampled tuple.
    print("\n| Stage | Seeded samples | Matched controls | Runs | Instance-hours | "
          f"Spot at ${SPOT_USD_H:.2f}/h | On demand at ${ONDEMAND_USD_H:.3f}/h |", file=out)
    print("|---|---:|---:|---:|---:|---:|---:|", file=out)
    for stage, seeded, controls in (("Calibration", calibration, c["controls"]),
                                    ("Remainder", c["samples"] - calibration, 0),
                                    ("Total", c["samples"], c["controls"])):
        runs = seeded + controls
        hours = runs * c["rows"]["worst job"][0]
        print(f"| {stage} | {seeded} | {controls} | {runs} | {hours:.1f} | "
              f"${hours * SPOT_USD_H:.2f} | ${hours * ONDEMAND_USD_H:.2f} |", file=out)

    print("\n| Repository work counted by the spend gate | Instance-hours | Spot | On demand | "
          "On demand at mean time | Operator decision |", file=out)
    print("|---|---:|---:|---:|---:|---|", file=out)
    for work, reruns in (("Campaign alone", 0),
                         (f"Campaign and the {len(NO_BASELINE)} baselines it needs",
                          len(NO_BASELINE)),
                         (f"Campaign and all {APPROVED_RERUNS} approved reruns",
                          APPROVED_RERUNS)):
        hours, spot, on_demand = repository_cost(reruns, c["worst_s"])
        print(f"| {work} | {hours:.1f} | ${spot:.2f} | ${on_demand:.2f} | "
              f"${repository_cost(reruns, c['mean_s'])[2]:.2f} | "
              f"{'required' if on_demand > BUDGET_USD else 'not required'} |", file=out)

    print(f"\n- {c['runs']} runs without truncation would cost "
          f"{c['untruncated_h']:.1f} h (${c['untruncated_h'] * SPOT_USD_H:,.2f} / "
          f"${c['untruncated_h'] * ONDEMAND_USD_H:,.2f})", file=out)
    extra = 200 - SEEDS[BOUNDING[0]]
    hours, spot, on_demand = price(c["runs"] + extra, c["worst_s"])
    print(f"- extending one bounding case to 200 seeds: {c['runs'] + extra} runs, "
          f"{hours:.1f} h (${spot:,.2f} / ${on_demand:,.2f})", file=out)
    print(f"- the 27,000-sample matrix re-estimated on this stage: "
          f"{c['full_matrix_h']:,.0f} h (${c['full_matrix_h'] * SPOT_USD_H:,.0f} / "
          f"${c['full_matrix_h'] * ONDEMAND_USD_H:,.0f})", file=out)
    return c


def check(grid, revised, pilot, trace):
    """Fail if any claim DR-0002 rests on has moved."""
    problems = incomplete(grid, revised, pilot)
    if problems:
        return problems  # No comparison below means anything without the evidence.
    kept = list(BOUNDING) + list(SENSITIVITY)
    m = {k: measures(v) for k, v in grid.items()}
    keep = [v for k, v in m.items() if k in kept]
    drop = [v for k, v in m.items() if k not in kept]
    if max(v["q"] for v in keep) < max(v["q"] for v in drop):
        problems.append("a dropped tuple has more matched edge charge than every kept one")
    for field in ("gap_lh", "gap_hl"):
        if min(v[field] for v in keep) > min(v[field] for v in drop):
            problems.append(f"a dropped tuple has a shorter matched {field} than every kept one")

    for axis in ("temp", "vin", "load"):
        rising, total = monotonic(grid, axis)
        if rising != total:
            problems.append(f"binding-edge charge is not monotonic in {axis}: {rising}/{total}")
    if max(v["q_quiet"] for v in m.values()) > 0.01e-12:
        problems.append("the quiet edge now carries more than 10 fC somewhere")

    for k, v in m.items():
        if v["q_at"] >= SOFT_END_S:
            problems.append(f"{k} peaks after soft start at {v['q_at'] * 1e6:.3f} us")
    for c in grid.values():
        at = c["edges"][f"{BINDING}/after_soft_start"]["q_max_time_s"]
        if at >= STOP_S:
            problems.append(f"{c['case']['id']} settled peak at {at * 1e6:.3f} us "
                            "falls outside the window")
    for missing in sorted(set(SEEDS) - NO_BASELINE - set(revised)):
        problems.append(f"the revised-stage baseline of {missing} is missing")
    for missing in sorted(PILOT_SAMPLES - set(pilot)):
        problems.append(f"pilot sample {missing} is missing")
    for k, r in revised.items():
        at = measures(r)["q_at"]
        if at >= SOFT_END_S:
            problems.append(f"revised-stage {k} peaks after soft start at {at * 1e6:.3f} us")
    # A kept baseline must reach its shortest gap in soft start, as DR-0002 states.
    # A dropped one must reach it before the periods used to show repetition.
    for stage, runs in (("matched", grid), ("revised-stage", revised)):
        for k, r in runs.items():
            latest = SOFT_END_S if k in SEEDS else settled_from(STOP_S)
            for kind in (BINDING, QUIET):
                gap, at = gap_minimum(r, kind)
                if at >= latest:
                    problems.append(f"{stage} {k} has its shortest {kind} gap ({gap * 1e9:.4f} ns) "
                                    f"at {at * 1e6:.3f} us; extend the window or revise its basis")

    stop = STOP_S
    while stop <= B_STOP_S + PERIOD_S / 2:
        if not repeats(trace, stop):
            problems.append(f"the nominal trace does not repeat before {stop * 1e6:.3f} us")
            break
        stop += PERIOD_S
    for k, v in pilot.items():
        if v["q"] > LIMIT_C or k.rpartition("-")[0] not in m:
            problems.append(f"pilot sample {k} is over the bound or off-grid")

    c = cost()
    if c["samples"] != 375 or c["runs"] != 376:
        problems.append("expected 375 seeded samples and one matched control")
    worst = repository_cost(len(NO_BASELINE), c["worst_s"])[2]
    if worst > BUDGET_USD:
        problems.append(f"the campaign and its missing baselines cost ${worst:,.2f} on demand, "
                        f"over the ${BUDGET_USD:,.0f} repository allowance")
    if c["untruncated_h"] * ONDEMAND_USD_H <= BUDGET_USD:
        problems.append("the untruncated window now fits the allowance; the window "
                        "reduction needs a different justification")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--format", choices=("report", "list"), default="report",
                    help="'list' prints one '<tuple> <seeds>' line per sampled case")
    ap.add_argument("--check", action="store_true",
                    help="verify the claims of DR-0002 and exit 1 if one has moved")
    args = ap.parse_args(argv)

    if args.format == "list" and not args.check:
        for t in list(BOUNDING) + list(SENSITIVITY):
            print(f"{t} {SEEDS[t]}")
        return 0

    grid = load(GRID)
    revised = {**load(RERUN), **load(HOLDOFF)}
    revised = {k: v for k, v in revised.items() if k in SEEDS}
    pilot, trace = pilot_samples(), load_trace()
    problems = []
    try:
        problems += (check(grid, revised, pilot, trace) if args.check
                     else incomplete(grid, revised, pilot))
        c = cost()  # Refuses an invalid timing basis before anything is printed.
    except EvidenceError as e:
        problems.append(str(e))
    for p in problems:
        print(f"FAIL: {p}", file=sys.stderr)
    if problems:
        return 1
    if args.check:
        print(f"OK: {len(grid)} matched tuples, {len(SEEDS)} sampled cases, "
              f"{c['samples']} seeded samples + {c['controls']} matched control "
              f"= {c['runs']} runs, ${c['rows']['worst job'][3]:,.2f} on demand, or "
              f"${repository_cost(APPROVED_RERUNS, c['worst_s'])[2]:,.2f} with all "
              f"{APPROVED_RERUNS} approved reruns",
              file=sys.stderr if args.format == "list" else sys.stdout)
        if args.format == "list":
            for t in list(BOUNDING) + list(SENSITIVITY):
                print(f"{t} {SEEDS[t]}")
        return 0
    report(grid, revised, pilot, trace, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
