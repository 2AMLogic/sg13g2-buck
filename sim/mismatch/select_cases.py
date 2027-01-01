#!/usr/bin/env python3
"""Derive and check the sampled dead-time mismatch case list of DR-0002.

This script reads committed evidence without running simulations.
`--check` verifies the selection, window and spend constraints.
"""

import argparse
import gzip
import json
import statistics
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent

# Milestone B's 135 matched tuples (pre-Rkhq) and the revised-stage evidence.
GRID = SIM / "pvt-grid/results/20261231-155149-bfacaf3/cases.json.gz"
RERUN = SIM / "pvt-grid/results/20261231-235400-f7ecd9b/cases.json.gz"
RERUN_JOBS = SIM / "pvt-grid/results/20261231-235400-f7ecd9b/attempts.json"
HOLDOFF = SIM / "holdoff/results/20261231-205500-918a4f0/full.json.gz"
PILOT = SIM / "mismatch/results/20261231-190932-a8475d5/pilot.tar.gz"

# DR-0002 decision constants.
STOP_S = 133.045e-6          # proposed per-sample stop time
B_STOP_S = 305.045e-6        # milestone B's stop time
T_EN_S = 3e-6                # first command pulse; graded periods start here
SOFT_S = 120e-6              # commanded soft start, so it ends at T_EN + SOFT_S
SOFT_END_S = T_EN_S + SOFT_S
PERIOD_S = 0.5e-6
TAIL_S = 45e-9               # lets the last commutation settle before the stop
LIMIT_C = 0.25e-9            # proposed per-edge charge bound
BOUNDING = ("ff_p125_v315_i250", "ss_p125_v315_i250", "fs_p125_v315_i250",
            "sf_p125_v315_i250", "tt_p125_v315_i250")
SENSITIVITY = ("ff_m40_v315_i250", "ss_m40_v315_i250", "ff_p125_v315_i0",
               "sf_p27_v300_i0", "tt_p27_v300_i100")
SEEDS = {**{t: 50 for t in BOUNDING}, **{t: 25 for t in SENSITIVITY}}
SPOT_USD_H = 0.30            # assumed Spot planning rate
ONDEMAND_USD_H = 0.714       # pinned c7i.4xlarge us-east-1 reference
BUDGET_USD = 100.0           # standing per-repository allowance
CORNERS = ("tt", "ff", "ss", "fs", "sf")
BINDING = "ls_off_hs_on"     # the only edge direction with material charge
QUIET = "hs_off_ls_on"


def graded_edges(stop_s):
    """Edges the scorer grades for a stop time, as report.py counts them."""
    return 2 * round((stop_s - TAIL_S - T_EN_S) / PERIOD_S)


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


def cost():
    """Price every transient, including the matched calibration control."""
    elapsed = [j["elapsed_s"] for j in json.loads(RERUN_JOBS.read_text())]
    ratio = STOP_S / B_STOP_S
    samples = sum(SEEDS.values())
    controls = 1  # Matched truncation check, outside the seeded work list.
    runs = samples + controls
    rows = {}
    for label, full_s in (("mean job", statistics.mean(elapsed)),
                          ("worst job", max(elapsed))):
        per_h = full_s * ratio / 3600
        hours = runs * per_h
        rows[label] = (per_h, hours, hours * SPOT_USD_H, hours * ONDEMAND_USD_H)
    untruncated_h = runs * max(elapsed) / 3600
    full_matrix_h = 27000 * statistics.mean(elapsed) / 3600
    return {"jobs": len(elapsed), "total_h": sum(elapsed) / 3600,
            "mean_s": statistics.mean(elapsed), "worst_s": max(elapsed),
            "ratio": ratio, "samples": samples, "controls": controls,
            "runs": runs, "rows": rows,
            "untruncated_h": untruncated_h, "full_matrix_h": full_matrix_h}


def report(grid, revised, pilot, out):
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
          f"{(graded_edges(STOP_S) - graded_edges(SOFT_END_S + TAIL_S)) // 2} settled periods) "
          f"against {graded_edges(B_STOP_S)} at milestone B's stop", file=out)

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

    calibration = 2 * len(BOUNDING)  # Seeds 1 and 2 on each bounding tuple.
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

    print(f"\n- {c['runs']} runs without truncation would cost "
          f"{c['untruncated_h']:.1f} h (${c['untruncated_h'] * SPOT_USD_H:,.2f} / "
          f"${c['untruncated_h'] * ONDEMAND_USD_H:,.2f})", file=out)
    print(f"- the 27,000-sample matrix re-estimated on this stage: "
          f"{c['full_matrix_h']:,.0f} h (${c['full_matrix_h'] * SPOT_USD_H:,.0f} / "
          f"${c['full_matrix_h'] * ONDEMAND_USD_H:,.0f})", file=out)
    return c


def check(grid, revised, pilot):
    """Fail if any claim DR-0002 rests on has moved."""
    kept = list(BOUNDING) + list(SENSITIVITY)
    problems = []
    m = {k: measures(v) for k, v in grid.items()}
    if len(m) != 135:
        problems.append(f"expected 135 matched tuples, found {len(m)}")
    for t in kept:
        if t not in m:
            problems.append(f"sampled tuple {t} is not in the matched grid")

    keep = [v for k, v in m.items() if k in kept]
    drop = [v for k, v in m.items() if k not in kept]
    if len(drop) != 125:
        problems.append(f"expected 125 dropped tuples, found {len(drop)}")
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
    for k, r in revised.items():
        at = measures(r)["q_at"]
        if at >= STOP_S:
            problems.append(f"revised-stage {k} peaks at {at * 1e6:.3f} us, outside the window")
    for k, v in pilot.items():
        if v["q"] > LIMIT_C or k.rpartition("-")[0] not in m:
            problems.append(f"pilot sample {k} is over the bound or off-grid")

    c = cost()
    if c["samples"] != 375 or c["runs"] != 376:
        problems.append("expected 375 seeded samples and one matched control")
    worst = c["rows"]["worst job"][3]
    if worst > BUDGET_USD:
        problems.append(f"campaign costs ${worst:,.2f} on demand, over the "
                        f"${BUDGET_USD:,.0f} allowance")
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
    pilot = pilot_samples()
    if args.check:
        problems = check(grid, revised, pilot)
        for p in problems:
            print(f"FAIL: {p}", file=sys.stderr)
        if problems:
            return 1
        c = cost()
        print(f"OK: {len(grid)} matched tuples, {len(SEEDS)} sampled cases, "
              f"{c['samples']} seeded samples + {c['controls']} matched control "
              f"= {c['runs']} runs, ${c['rows']['worst job'][3]:,.2f} on demand")
        if args.format == "list":
            for t in list(BOUNDING) + list(SENSITIVITY):
                print(f"{t} {SEEDS[t]}")
        return 0
    report(grid, revised, pilot, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
