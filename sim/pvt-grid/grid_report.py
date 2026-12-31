#!/usr/bin/env python3
"""Reconcile the 135 grid results and write the tables of the grid record.

    grid_report.py pack RESULTS RUNDIR [RETRYDIR]   # **/<id>.json -> cases.json.gz, traces
    grid_report.py convergence RESULTS RUNDIR...    # finer-step repeats against cases.json.gz
    grid_report.py merge RESULTS BASE OPTIONS... RUNDIR  # BASE plus option retries of its failures
    grid_report.py compare BASE NEW        # per-tuple changes between two result sets
    grid_report.py tables RESULTS          # markdown: coverage, VIN, stress, edges, loss
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import grid  # noqa: E402

VIN_MIN, VIN_MAX = 2.70, 3.15
SETTLE_LIMIT = 0.36e-3


def found_in(rundir: Path, name: str) -> list[Path]:
    """The distinct result files of one case below a run directory."""
    return sorted({f.read_bytes(): f for f in rundir.rglob(f"{name}.json")}.values())


def pack(results: Path, rundir: Path, retrydir: Path | None = None) -> None:
    """One result per tuple. A retry never hides the first outcome, which is
    kept under ``first_attempt``."""
    results.mkdir(parents=True, exist_ok=True)
    cases = {}
    for name in grid.GRID:
        first = found_in(rundir, name)
        retry = found_in(retrydir, name) if retrydir else []
        if len(first) > 1 or len(retry) > 1:
            raise SystemExit(f"{name}: conflicting results {first + retry}")
        if not first:
            continue
        chosen = first[0]
        result = json.loads(chosen.read_text())
        if retry:
            if "failed" not in result:
                raise SystemExit(f"{name}: retried although the first attempt completed")
            attempt, chosen = result, retry[0]
            result = json.loads(chosen.read_text())
            result["first_attempt"] = {k: attempt.get(k) for k in (
                "failed", "aborted_at_s", "deck_sha256", "source_commit")}
            result["first_attempt"]["max_step_ns"] = attempt["case"]["max_step_ns"]
        cases[name] = result
        for extra in chosen.parent.glob(f"{name}.currents.csv.gz"):
            (results / "currents").mkdir(exist_ok=True)
            shutil.copy(extra, results / "currents" / extra.name)
    with gzip.open(results / "cases.json.gz", "wt", compresslevel=9) as handle:
        json.dump(cases, handle, separators=(",", ":"))
    print(f"{len(cases)} of {len(grid.GRID)} cases packed")


def merge(results: Path, base: Path, option: str | list[str], rundir: Path) -> None:
    """Replace failures at the exact ordered solver options, retaining the full
    previous outcome and all retry batches, including controls."""
    options = [option] if isinstance(option, str) else option
    if not options:
        raise ValueError("at least one solver option is required")
    if base.resolve() in results.resolve().parents:
        raise ValueError("choose a merge destination outside the base evidence directory")
    cases = load(base)
    retries = []
    archive = base / "retries.json.gz"
    if archive.exists():
        with gzip.open(archive, "rt") as handle:
            retries = json.load(handle)

    # A selected retry appears in both archives. Keep its existing trace path,
    # including any earlier failed attempt that produced a partial trace.
    traces = {}
    for run in [*cases.values(), *retries]:
        while run:
            if "trace" in run:
                path = trace_file(run)
                traces[path] = base / "currents" / path
            run = run.get("previous_attempt")

    runs = {f: json.loads(f.read_text()) for f in sorted(rundir.rglob("*.json"))
            if f.stem in grid.GRID}
    selected = set()
    for name, old in cases.items():
        if "failed" not in old:
            continue
        chosen = [f for f, r in runs.items() if r["case"]["id"] == name
                  and r["case"].get("solver_options") == options]
        if len(chosen) != 1:
            raise SystemExit(f"{name}: {len(chosen)} retries at {' '.join(options)}")
        path, = chosen
        selected.add(path)
        # Keep the flat solver settings alongside the full case for readers
        # of the original attempt summary.
        cases[name] = {**runs[path], "previous_attempt": {
            **old, "max_step_ns": old["case"]["max_step_ns"],
            "solver_options": old["case"].get("solver_options", [])}}

    for index, (f, run) in enumerate(runs.items(), start=len(retries)):
        if "trace" in run:
            path = trace_file(run)
            # Keep the canonical name when available. Controls and repeated
            # attempts can have the same filename as an inherited trace.
            dest = path if f in selected and path not in traces else Path("retries") / str(index) / path
            if dest in traces:
                raise ValueError(f"conflicting trace destination: {dest}")
            traces[dest] = f.parent / path
            run["trace"]["file"] = dest.as_posix()
        retries.append(run)

    results.mkdir(parents=True, exist_ok=False)
    try:
        for path, source in traces.items():
            target = results / "currents" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        for filename, data in (("retries.json.gz", retries), ("cases.json.gz", cases)):
            pending = results / (filename + ".tmp")
            with gzip.open(pending, "wt", compresslevel=9) as handle:
                json.dump(data, handle, separators=(",", ":"))
            pending.replace(results / filename)
    except BaseException:
        # Only this invocation owns the freshly reserved directory.
        shutil.rmtree(results)
        raise


def trace_file(result: dict) -> Path:
    path = Path(result["trace"]["file"])
    if path.is_absolute() or ".." in path.parts or not path.name:
        raise ValueError(f"expected a relative trace filename, got {path}")
    return path


def measures(r: dict) -> dict:
    """The quantities the timestep comparison is judged on."""
    edges, stress = r["edges_whole_run"], r["stress"]
    junction = stress["xls"]["junctions"]["drain"]
    return {
        "samples": r["samples"],
        "HS VDS min (V)": stress["xhs"]["VDS"][0],
        "LS VDS (SW-PGND) min (V)": stress["xls"]["VDS"][0],
        "max abs VGS (V)": max(d["peak_vgs_v"] for d in stress.values()),
        "worst charge (pC)": max(e["q_max_c"] for e in edges.values()) * 1e12,
        "HS-off gap (ns)": edges["hs_off_ls_on"]["dead_min_s"] * 1e9,
        "LS-off gap (ns)": edges["ls_off_hs_on"]["dead_min_s"] * 1e9,
        "overlap (ps)": max(e["overlap_max_s"] for e in edges.values()) * 1e12,
        "pin VIN max (V)": r["settled"]["vin_pins_settled_v"]["max"],
        "LS diode peak (mA)": junction["peak_a"] * 1e3,
        "LS diode longest pulse (ns)": junction["max_width_s"] * 1e9,
        "LS diode pulse charge (pC)": junction["max_pulse_charge_c"] * 1e12,
    }


def convergence(results: Path, *rundirs: Path) -> None:
    """Pack finer-step repeats of grid cases and compare them with the 1 ns run."""
    base = load(results)
    repeats = {}
    for f in sorted(p for d in rundirs for p in d.rglob("*.json") if p.stem in grid.GRID):
        r = json.loads(f.read_text())
        repeats.setdefault(f.stem, {})[f"{r['case']['max_step_ns']:g}"] = r
    with gzip.open(results / "convergence.json.gz", "wt", compresslevel=9) as handle:
        json.dump(repeats, handle, separators=(",", ":"))
    for name, steps in repeats.items():
        runs = {f"{base[name]['case']['max_step_ns']:g}": base[name], **steps}
        order = sorted(runs, key=float, reverse=True)
        values = {k: measures(runs[k]) for k in order if "failed" not in runs[k]}
        print(f"`{name}`" + "".join(f"; {k} ns: {state(runs[k])}" for k in order
                                    if "failed" in runs[k]))
        print()
        print("\n".join(table(["quantity", *(f"{k} ns" for k in values)], [
            (q, *(f"{v[q]:.6g}" for v in values.values()))
            for q in next(iter(values.values()))])))


def load(results: Path) -> dict:
    with gzip.open(results / "cases.json.gz", "rt") as handle:
        return json.load(handle)


def label(name: str) -> str:
    corner, temp, vin, amps = grid.GRID[name]
    return f"{corner} / {temp:g} °C / {vin:.2f} V / {amps * 1000:g} mA"


def state(r: dict) -> str:
    if "aborted_at_s" in r:
        return f"non-convergence at {r['aborted_at_s'] * 1e6:.3f} us"
    if "failed" in r:
        return r["failed"]
    return "ran"


def row(cells) -> str:
    return "| " + " | ".join(str(c) for c in cells) + " |"


def table(head, rows) -> list[str]:
    return [row(head), "|" + "---|" * len(head), *map(row, rows), ""]


def compare(base: Path, new: Path) -> list[str]:
    """Change of every ``measures`` quantity, tuple by tuple, over the tuples
    scored in both sets. A tuple scored in only one of them is named."""
    old, cur = load(base), load(new)

    def scored(cases):
        return {n for n, r in cases.items() if "settled" in r and "failed" not in r}

    both = [n for n in grid.GRID if n in scored(old) and n in scored(cur)]
    out = [f"{len(both)} of {len(grid.GRID)} tuples are scored in both sets.", ""]
    for label_, names in (("base", scored(old) - scored(cur)), ("new", scored(cur) - scored(old))):
        if names:
            out += [f"Scored only in {label_}: " + ", ".join(f"`{n}`" for n in sorted(names)) + ".",
                    ""]
    if not both:
        return out
    differ = [n for n in both
              if old[n]["case"].get("solver_options") != cur[n]["case"].get("solver_options")
              or old[n]["case"]["max_step_ns"] != cur[n]["case"]["max_step_ns"]]
    if differ:
        out += ["Solver settings differ in: " + ", ".join(f"`{n}`" for n in differ) + ".", ""]

    def values(r):
        s = r["settled"]
        return {**measures(r), "VOUT mean (V)": s["vout_mean_v"],
                "pin VIN min (V)": s["vin_pins_settled_v"]["min"],
                "loss (mW)": s["power_w"]["loss"] * 1e3}

    pairs = {n: (values(old[n]), values(cur[n])) for n in both}
    rows = []
    for q in pairs[both[0]][0]:
        if q == "samples":
            continue
        delta = {n: b[q] - a[q] for n, (a, b) in pairs.items()}
        worst = max(delta, key=lambda n: abs(delta[n]))
        a, b = pairs[worst]
        rows.append((q, f"{min(delta.values()):+.4g}", f"{max(delta.values()):+.4g}",
                     f"`{worst}`", f"{a[q]:.6g}", f"{b[q]:.6g}"))
    return out + table(["quantity", "lowest change", "highest change",
                        "largest change in", "base", "new"], rows)


def holdoff_section(good: dict) -> list[str]:
    """Both switches before the first PWM command. A tuple without the
    measurement is reported as unrecorded, never as held off."""
    margins = {n: {side: r["holdoff"][side]["min_margin_v"] for side in ("hs", "ls")}
               for n, r in good.items() if set(r.get("holdoff", ())) >= {"hs", "ls"}}
    out = ["## Start-up hold-off", "",
           f"Recorded in {len(margins)} of {len(good)} completed tuples."]
    if margins:
        failed = [n for n, m in margins.items() if min(m.values()) < 0]
        out[-1] += (f" Tuples with a switch over threshold before the first command: "
                    f"{len(failed)}"
                    + (" (" + ", ".join(f"`{n}`" for n in failed) + ")" if failed else "") + ".")
        out.append("")
        rows = []
        for side in ("hs", "ls"):
            worst = min(margins, key=lambda n: margins[n][side])
            rows.append((side.upper(), f"{margins[worst][side]:+.4f}", f"`{worst}`"))
        return out + table(["switch", "smallest margin to threshold (V)", "case"], rows)
    return out + [""]


def tables(results: Path) -> list[str]:
    cases = load(results)
    good = {n: r for n, r in cases.items() if "settled" in r and "failed" not in r}
    failed = {n: r for n, r in cases.items() if n not in good}
    missing = [n for n in grid.GRID if n not in cases]
    out = ["## Coverage", "",
           f"{len(grid.GRID)} tuples: {len(good)} completed and scored, {len(failed)} failed, "
           f"{len(missing)} without a result.", ""]
    if failed:
        out += table(["tuple", "outcome"], [(label(n), state(r)) for n, r in failed.items()])
    if missing:
        out += ["Without a result: " + ", ".join(f"`{n}`" for n in missing), ""]
    if not good:
        return out

    pins, rows = {}, []
    for n, r in good.items():
        s = r["settled"]
        p = s["vin_pins_settled_v"]
        pins[n] = (p["min"] - VIN_MIN, VIN_MAX - p["max"])
    low = [n for n, m in pins.items() if m[0] < 0]
    high = [n for n, m in pins.items() if m[1] < 0]
    unsettled = [n for n, r in good.items()
                 if r["settled"]["vout_doubling_delta_v"] >= SETTLE_LIMIT]
    vout = [r["settled"]["vout_mean_v"] for r in good.values()]
    out += holdoff_section(good)
    out += ["## Delivered VIN, load and settling", "",
            f"Settled package VIN is below {VIN_MIN:.2f} V in {len(low)} tuples and above "
            f"{VIN_MAX:.2f} V in {len(high)}. {len(set(low) | set(high))} tuples are out of the "
            f"envelope and {len(good) - len(set(low) | set(high))} are inside it. "
            f"Mean VOUT spans {min(vout):.4f} to {max(vout):.4f} V. "
            f"{len(unsettled)} tuples miss the 0.36 mV doubled-window check"
            + (": " + ", ".join(f"`{n}`" for n in unsettled) if unsettled else "") + ".", ""]
    groups = []
    for vin in grid.VINS:
        for amps in grid.LOADS:
            sel = [n for n in good if grid.GRID[n][2:] == (vin, amps)]
            if not sel:
                continue
            s = [good[n]["settled"] for n in sel]
            mins = [x["vin_pins_settled_v"]["min"] for x in s]
            means = [x["vin_pins_settled_v"]["mean"] for x in s]
            maxs = [x["vin_pins_settled_v"]["max"] for x in s]
            groups.append((f"{vin:.2f}", f"{amps * 1000:g}", len(sel),
                           f"{min(mins):.4f}", f"{min(means):.4f}..{max(means):.4f}",
                           f"{max(maxs):.4f}", f"{(min(mins) - VIN_MIN) * 1e3:+.0f}",
                           f"{(VIN_MAX - max(maxs)) * 1e3:+.0f}"))
    out += table(["source (V)", "load (mA)", "tuples", "lowest pin min (V)", "pin mean (V)",
                  "highest pin max (V)", "worst lower margin (mV)", "worst upper margin (mV)"],
                 groups)
    out += ["### Every tuple", ""]
    for n, r in good.items():
        s = r["settled"]
        p = s["vin_pins_settled_v"]
        rows.append((n, f"{p['min']:.4f}", f"{p['mean']:.4f}", f"{p['max']:.4f}",
                     f"{pins[n][0] * 1e3:+.0f}", f"{pins[n][1] * 1e3:+.0f}",
                     f"{(p['mean'] - r['case']['vin']) * 1e3:+.1f}",
                     f"{s['vout_mean_v']:.4f}", f"{s['load_a'] * 1e3:.1f}",
                     f"{s['vout_doubling_delta_v'] * 1e3:.3f}"))
    out += table(["case", "pin min (V)", "mean (V)", "max (V)", "lower margin (mV)",
                  "upper margin (mV)", "mean − target (mV)", "VOUT (V)", "load (mA)",
                  "doubling Δ (mV)"], rows)

    # Stress: worst value of each quantity per device polarity/voltage class.
    out += ["## Terminal stress, power-up through 305 us", ""]
    worst: dict = {}
    vgs_fail = []
    for n, r in good.items():
        for device, d in r["stress"].items():
            if d["status"] == "violation":
                vgs_fail.append((n, device, d["peak_vgs_v"]))
            kind = d["model"]
            margin = d["limit_v"] - d["peak_vgs_v"]
            key = (kind, "|VGS|")
            if key not in worst or margin < worst[key][0]:
                worst[key] = (margin, d["peak_vgs_v"], device, n, d["time_s"])
            for q in ("VGD", "VDS", "VBS"):
                lo, t_lo, hi, t_hi = d[q]
                for sign, value, when in (("min", lo, t_lo), ("max", hi, t_hi)):
                    key = (kind, f"{q} {sign}")
                    score = value if sign == "min" else -value
                    if key not in worst or score < worst[key][0]:
                        worst[key] = (score, value, device, n, when)
    out += [f"VGS magnitude screen violations: {len(vgs_fail)}. No other quantity has a "
            "published rating, so every VGD, VDS, VBS and junction row is **unqualified**.", ""]
    out += table(["model", "quantity", "value (V)", "margin to VGS screen (V)", "device",
                  "case", "time (us)", "status"],
                 [(k[0], k[1], f"{v[1]:.4f}", f"{v[0]:.3f}" if k[1] == "|VGS|" else "no rating",
                   f"`{v[2]}`", v[3], f"{v[4] * 1e6:.3f}",
                   "screen only" if k[1] == "|VGS|" else "unqualified")
                  for k, v in sorted(worst.items())])
    junction: dict = {}
    for n, r in good.items():
        for device, d in r["stress"].items():
            for end, j in d["junctions"].items():
                for field, when in (("peak_forward_v", None), ("peak_a", "peak_time_s"),
                                    ("max_width_s", None), ("max_pulse_charge_c", None)):
                    key = (d["model"], field)
                    if key not in junction or j[field] > junction[key][0]:
                        junction[key] = (j[field], device, end, n, j[when] if when else None)
    scale = {"peak_forward_v": (1, "V"), "peak_a": (1e3, "mA"), "max_width_s": (1e9, "ns"),
             "max_pulse_charge_c": (1e12, "pC")}
    out += ["Junctions (all unqualified):", ""]
    out += table(["model", "quantity", "value", "device", "junction", "case", "time (us)"],
                 [(k[0], k[1], f"{v[0] * scale[k[1]][0]:.4g} {scale[k[1]][1]}", f"`{v[1]}`",
                   v[2], v[3], "-" if v[4] is None else f"{v[4] * 1e6:.3f}")
                  for k, v in sorted(junction.items())])
    sw = {}
    for n, r in good.items():
        for dev, q, pick in (("xls", "VDS", 0), ("xhs", "VDS", 0)):
            value, when = r["stress"][dev][q][pick], r["stress"][dev][q][pick + 1]
            if dev not in sw or value < sw[dev][0]:
                sw[dev] = (value, n, when)
    out += [f"SW relative to die PGND (LS VDS) reaches {sw['xls'][0]:.4f} V in `{sw['xls'][1]}` "
            f"at {sw['xls'][2] * 1e6:.3f} us. HS VDS reaches {sw['xhs'][0]:.4f} V in "
            f"`{sw['xhs'][1]}` at {sw['xhs'][2] * 1e6:.3f} us.", ""]

    out += ["## Both commutations", ""]
    edge_rows, total, bad_q, bad_o = [], 0, [], []
    for kind in ("hs_off_ls_on", "ls_off_hs_on"):
        e = {n: r["edges_whole_run"][kind] for n, r in good.items()}
        total += sum(x["edges"] for x in e.values())
        q = max(e, key=lambda n: e[n]["q_max_c"])
        d = min((n for n in e if e[n]["dead_min_s"] is not None), key=lambda n: e[n]["dead_min_s"])
        o = max(e, key=lambda n: e[n]["overlap_max_s"])
        bad_q += [n for n in e if e[n]["q_max_c"] > 0.25e-9]
        bad_o += [n for n in e if e[n]["overlap_max_s"] > 0]
        edge_rows.append((kind, f"{e[q]['q_max_c'] * 1e12:.2f} pC, {q} @ "
                          f"{e[q]['q_max_at_s'] * 1e6:.3f} us",
                          f"{(250 - e[q]['q_max_c'] * 1e12):.1f} pC",
                          f"{e[d]['dead_min_s'] * 1e9:.3f} ns, {d}",
                          f"{e[o]['overlap_max_s'] * 1e12:.3g} ps",
                          f"{max(x['overlap_incl_vgd_max_s'] for x in e.values()) * 1e12:.0f} ps",
                          sum(x["not_settled"] for x in e.values())))
    out += [f"{total} edges. Tuples over 0.25 nC: {len(set(bad_q))}"
            + (" (" + ", ".join(sorted(set(bad_q))) + ")" if bad_q else "")
            + f". Tuples with local VGS overlap: {len(set(bad_o))}"
            + (" (" + ", ".join(sorted(set(bad_o))) + ")" if bad_o else "") + ".", ""]
    out += table(["edge", "worst charge", "margin to 250 pC", "shortest gap", "worst overlap",
                  "overlap incl. VGD", "incomplete"], edge_rows)

    out += ["## Loss, on-resistance and gate charge, 205–305 us", "",
            "Powers in mW. `drive` is the four bias ports.", ""]
    rows = []
    for n, r in good.items():
        s = r["settled"]
        p, sw_ = s["power_w"], s["switches"]
        ports = p["ports"]
        drive = p["input"] - ports["vin"]
        rows.append((n, f"{p['input'] * 1e3:.3f}", f"{p['load'] * 1e3:.3f}",
                     f"{p['loss'] * 1e3:.3f}", f"{drive * 1e3:.3f}",
                     f"{(p['channel_hs_on'] + p['channel_ls_on']) * 1e3:.3f}",
                     f"{p['channel_both_off'] * 1e3:.3f}", f"{p['channel_other'] * 1e3:.3f}",
                     f"{(p['inductor_dcr'] + p['sw_package']) * 1e3:.3f}",
                     f"{p['residual'] * 1e3:.3f}", f"{s['efficiency'] * 100:.2f}",
                     f"{sw_['hs']['ron_ohm']:.4f}" if sw_["hs"]["ron_ohm"] else "-",
                     f"{sw_['ls']['ron_ohm']:.4f}" if sw_["ls"]["ron_ohm"] else "-",
                     f"{sw_['hs']['gate_charge_c'] * 1e12:.1f}",
                     f"{sw_['ls']['gate_charge_c'] * 1e12:.1f}"))
    out += table(["case", "input", "load", "loss", "drive", "on-channel", "both-off",
                  "other channel", "DCR+SW pkg", "residual", "efficiency (%)", "Ron HS (Ω)",
                  "Ron LS (Ω)", "Qg HS (pC)", "Qg LS (pC)"], rows)

    out += ["## Rated-load currents, 205–305 us (A: average / RMS / peak magnitude)", ""]
    rows = []
    for n, r in good.items():
        if r["case"]["load_a"] != 0.25:
            continue
        c = r["settled"]["currents_a"]

        def amps(key):
            x = c[key]
            return f"{x['avg']:.4f} / {x['rms']:.4f} / {max(abs(x['min']), abs(x['max'])):.4f}"

        rows.append((n, amps("inductor"), amps("vin_package"), amps("pgnd_package"),
                     amps("i_hs_ch"), amps("i_ls_ch"),
                     f"{r['settled']['current_peaks_whole_run_a']['inductor']:.4f}"))
    out += table(["case", "inductor / SW", "VIN package", "PGND package", "HS channel",
                  "LS channel", "inductor peak, whole run"], rows)
    return out


def main() -> None:
    command, *args = sys.argv[1:]
    if command == "pack":
        pack(*map(Path, args))
    elif command == "merge":
        parser = argparse.ArgumentParser(prog="grid_report.py merge")
        parser.add_argument("results", type=Path)
        parser.add_argument("base", type=Path)
        parser.add_argument("options", nargs="*", metavar="KEY=VALUE")
        parser.add_argument("rundir", type=Path)
        parser.add_argument("--option", action="append", metavar="KEY=VALUE")
        batch = parser.parse_intermixed_args(args)
        if bool(batch.options) == bool(batch.option):
            parser.error("supply solver options as positional values or repeated --option flags")
        merge(batch.results, batch.base, batch.option or batch.options, batch.rundir)
    elif command == "compare":
        print("\n".join(compare(*map(Path, args))))
    elif command == "convergence":
        convergence(*map(Path, args))
    else:
        print("\n".join(tables(Path(args[0]))))


if __name__ == "__main__":
    main()
