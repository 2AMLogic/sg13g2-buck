#!/usr/bin/env python3
"""Full-filter PVT/load grid of issue #3 milestone B: 135 tuples, one job each.

    grid.py list                          # the 135 case ids
    grid.py run ID OUTDIR [--keep-wave]   # deck, ngspice, score; drops the waveform
    grid.py score ID WAVE OUTDIR          # score an existing deterministic waveform
    grid.py run ID OUTDIR --mismatch-seed K  # one milestone C sample, in its own directory

``run`` is what one batch job executes (see README.md). The raw waveform is
about 3 GB per case, so it is scored where it is made: each case leaves
``OUTDIR/<id>.json``, the deck, the solver log and, at 250 mA, a short current
trace ``<id>.currents.csv.gz``.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import itertools
import json
import math
import os
import platform
import re
import resource
import subprocess
import sys
import tempfile
import time as clock
from functools import cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
sys.path.insert(0, str(SIM / "sizing-screen"))
sys.path.insert(0, str(SIM / "startup-checkpoint"))

import checkpoint  # noqa: E402  (also puts sim/ on the path)
import nominal_loss  # noqa: E402
import screen  # noqa: E402
from cases import BIAS_NOMINAL, CORNERS as PROCESS, LOADS, SELECTED, TEMPS, VINS  # noqa: E402
from harness import commutation, gate_stress, toolchain  # noqa: E402
from harness.corners import CORNERS, PvtPoint, mos_mismatch  # noqa: E402
from harness.pdk import Pdk, find_pdk  # noqa: E402
from harness.runner import compose_deck, ngspice_version  # noqa: E402

bench = screen.bench
STOP = bench.T_STOP                       # 305.045 us, the long nominal run
SETTLED = 205e-6                          # 200 periods: SETTLED .. END
HALF = 255e-6                             # 100 periods: HALF .. END
END = 305e-6
DUTY_NOMINAL = 0.4133                     # the long nominal run's open-loop command
#: Extra current vectors: VIN package, PGND package, board source and bias ports.
CURRENTS = ("i(lpv)", "i(lpg)", "i(vin)", "i(bdrv)", "i(bneg)", "i(bcas)", "i(vdd12)")
NODES = ("v(pvin)", "v(vout)", "v(src)", "v(vdrvs)", "v(vnegs)", "v(vcass)", "v(vdd12s)")
TRACE_PERIODS = 2                         # retained settled periods at rated load
TRACE_PEAK = (0.5e-6, 0.5e-6)             # around the largest inductor current


def tag(corner: str, temp: float, vin: float, load: float) -> str:
    t = f"m{-temp:.0f}" if temp < 0 else f"p{temp:.0f}"
    return f"{corner}_{t}_v{vin * 100:.0f}_i{load * 1000:.0f}"


GRID = {tag(*p): p for p in itertools.product(PROCESS, TEMPS, VINS, LOADS)}


def make_case(name: str) -> dict:
    corner, temp, vin, load = GRID[name]
    duty = (DUTY_NOMINAL if (corner, temp, vin, load) == ("tt", 27.0, 3.0, 0.1)
            else checkpoint.grid_duty(corner, temp, vin, load))
    return {"id": name, "corner": corner, "temp_c": temp, "vin": vin, "load_a": load,
            "duty": duty, "dt_hl_ns": 7.0, "dt_lh_ns": SELECTED["dt_lh_ns"],
            "soft_us": 120.0, "stop_s": STOP, "max_step_ns": 1.0, **BIAS_NOMINAL}


@cache
def selected_cases() -> dict:
    """B's completed results include the actual duty, timestep and retry options."""
    record = HERE / "results" / "20261231-155149-bfacaf3" / "cases.json.gz"
    with gzip.open(record, "rt") as handle:
        return {name: result["case"] for name, result in json.load(handle).items()}


def mismatch_case(name: str, seed: int) -> dict:
    if type(seed) is not int or not 1 <= seed <= 200:
        raise ValueError("mismatch seed must be an integer from 1 through 200")
    return {**selected_cases()[name], "tuple_id": name, "id": f"{name}-s{seed:03}", "seed": seed}


def planned(case: dict, text: str, stop: float = STOP):
    tb = screen.load_testbench(screen.NOMINAL)
    analyses = [f"tran 1n {stop * 1e6:.4f}u 0 {case['max_step_ns']:g}n"]
    spec = {**json.loads((screen.NOMINAL / "tb.json").read_text())["commutation"],
            "settled_from_s": SETTLED, "command_threshold_v": case["vdd12"] / 2}
    # Later .options lines override the testbench's, so a retry states only what differs.
    tb.options = [*tb.options, *case.get("solver_options", ())]
    plan = gate_stress.plan(
        text, analyses, tb.options, "wave.raw",
        probes=lambda found: tuple(dict.fromkeys(
            (*commutation.probes(spec, found), *NODES, *CURRENTS))))
    if plan.problem:
        raise SystemExit(plan.problem)
    return tb, analyses, spec, plan


def compose_case(case: dict, text: str, path: Path, pdk: Pdk | None = None,
                 stop: float = STOP):
    """Write the deck of circuit ``text`` to ``path``; return what is needed to score it."""
    pdk = pdk or find_pdk()
    tb, analyses, spec, plan = planned(case, text, stop)
    tb.analyses, tb.measure = analyses, {}
    fragment = path.with_name(f"{case['id']}.fragment").resolve()
    fragment.write_text(text)
    tb.netlist, tb.netlist_bytes, tb.frozen_netlist = fragment, None, None
    corner = CORNERS[case["corner"]]
    if "seed" in case:
        corner = mos_mismatch(corner)
        tb.options = [*tb.options, f"seed={case['seed']}"]
    point = PvtPoint(corner, case["temp_c"], case["vin"])
    deck = compose_deck(tb, pdk, point, num_threads=1, extra_control=plan.export_lines,
                        pre_control=plan.save_lines)
    deck = screen.once(deck, f'.include "{fragment}"', text)
    fragment.unlink()
    path.write_text(deck)
    return spec, plan


def write_deck(case: dict, outdir: Path, pdk: Pdk | None = None) -> Path:
    """The full-length deck of the stage as designed, ``outdir/<id>.spice``."""
    path = outdir / f"{case['id']}.spice"
    compose_case(case, checkpoint.circuit(case), path, pdk)
    return path


def window(t, x, a: float, b: float) -> dict:
    """Time-weighted mean and rms, and the sampled extremes, over [a, b]."""
    mean = screen.mean(t, x, a, b)
    square = screen.mean(t, [v * v for v in x], a, b)
    chosen = [v for when, v in zip(t, x) if a <= when <= b]
    return {"avg": mean, "rms": math.sqrt(square), "min": min(chosen), "max": max(chosen)}


def channel_currents(s, devices) -> dict:
    """HS channel VIN to SW and LS channel SW to PGND, as in harness.commutation."""
    out = {}
    for d in devices:
        if d.name in ("xhs", "xls"):
            ids, sdint = (s[commutation._op(d, w)] for w in ("ids", "sdint"))
            out["i_hs_ch" if d.name == "xhs" else "i_ls_ch"] = [a * b for a, b in zip(ids, sdint)]
    return out


def trace(path: Path, t, s, devices, i_l) -> dict:
    """Full-resolution currents over the last settled periods and the start-up peak."""
    columns = {"i_l": i_l, **channel_currents(s, devices),
               "i_vin_pkg": s["i(lpv)"], "i_pgnd_pkg": s["i(lpg)"]}
    peak = t[max(range(len(t)), key=i_l.__getitem__)]
    spans = {"startup_peak": (peak - TRACE_PEAK[0], peak + TRACE_PEAK[1]),
             "settled": (END - TRACE_PERIODS * bench.PERIOD, END)}
    with gzip.open(path, "wt", compresslevel=9) as handle:
        handle.write(",".join(("window", "time_s", *columns)) + "\n")
        for label, (a, b) in spans.items():
            for k, when in enumerate(t):
                if a <= when <= b:
                    handle.write(f"{label},{when:.12g},"
                                 + ",".join(f"{v[k]:.4g}" for v in columns.values()) + "\n")
    return {"file": path.name, "windows_s": spans, "columns": list(columns)}


def extras(case: dict, t, s, devices) -> dict:
    """Settled powers, currents and pin voltages over the 200-period window."""
    i_l = s["i(vmil)"]
    vout = s["v(vout)"]
    load_ohm = 1.2 / case["load_a"] if case["load_a"] else 1e6
    pgnd = s["v(pgnd)"]
    vin = s["v(vin)"]

    def power(plus, minus, current):
        minus = minus if minus is not None else [0.0] * len(t)
        return [-(p - m) * i for p, m, i in zip(plus, minus, s[current])]

    ports = {"vin": power(s["v(src)"], None, "i(vin)"),
             "vdrv": power(s["v(vdrvs)"], pgnd, "i(bdrv)"),
             "vneg": power(vin, s["v(vnegs)"], "i(bneg)"),
             "vcas": power(vin, s["v(vcass)"], "i(bcas)"),
             "vdd12": power(s["v(vdd12s)"], pgnd, "i(vdd12)")}
    powers = {k: screen.mean(t, v, SETTLED, END) for k, v in ports.items()}
    pout = screen.mean(t, [v * v / load_ohm for v in vout], SETTLED, END)

    lo = max(0, next(k for k, x in enumerate(t) if x >= SETTLED) - 1)
    part = {name: values[lo:] for name, values in s.items()}
    tw = t[lo:]
    switches, p_dead_il = screen.switch_losses(
        tw, part, devices, SETTLED, END, hs_drive_v=case["vneg"], ls_drive_v=case["vdrv"])
    p_channel, p_off = nominal_loss.channel_power(tw, part, devices, SETTLED, END)
    currents = {"inductor": i_l, "vin_package": s["i(lpv)"], "pgnd_package": s["i(lpg)"],
                **channel_currents(s, devices)}
    stats = {k: window(t, v, SETTLED, END) for k, v in currents.items()}
    irms = stats["inductor"]["rms"]
    loss = sum(powers.values()) - pout
    fully_on = sum(x["p_cond_w"] for x in switches.values())
    pins = s["v(pvin)"]
    pin = window(t, pins, SETTLED, END)
    means = {k: screen.mean(t, vout, a, END) for k, a in (("200p", SETTLED), ("100p", HALF))}
    return {
        "settled_s": [SETTLED, END],
        "vout_mean_v": means["200p"], "vout_mean_100p_v": means["100p"],
        "vout_doubling_delta_v": abs(means["200p"] - means["100p"]),
        "vout_settled_v": [f(v for x, v in zip(t, vout) if SETTLED <= x <= END)
                           for f in (min, max)],
        "load_a": means["200p"] / load_ohm,
        "vin_pins_settled_v": {"min": pin["min"], "mean": pin["avg"], "max": pin["max"]},
        "power_w": {"ports": powers, "input": sum(powers.values()), "load": pout,
                    "loss": loss, "channel": p_channel,
                    "channel_hs_on": switches["hs"]["p_cond_w"],
                    "channel_ls_on": switches["ls"]["p_cond_w"],
                    "channel_both_off": p_off,
                    "channel_other": p_channel - fully_on - p_off,
                    "dead_from_inductor": p_dead_il,
                    "inductor_dcr": screen.DCR * irms ** 2, "sw_package": 0.030 * irms ** 2,
                    "residual": loss - p_channel - (screen.DCR + 0.030) * irms ** 2},
        "efficiency": pout / sum(powers.values()),
        "switches": {k: {n: x[n] for n in ("on_fraction", "ron_ohm", "gate_charge_c")}
                     for k, x in switches.items()},
        "currents_a": stats,
        "current_peaks_whole_run_a": {k: max(v, key=abs) for k, v in currents.items()},
    }


def stress_of(report: dict) -> dict:
    return {r["device"]: {"model": r["model"], "status": r["quantities"]["VGS"]["status"],
                          "limit_v": r["limit_v"], "peak_vgs_v": r["peak_v"],
                          "time_s": r["time_s"], "junctions": r["junctions"],
                          **{q: [x["min_v"], x["min_time_s"], x["max_v"], x["max_time_s"]]
                             for q, x in r["quantities"].items()}}
            for r in report["devices"]}


def score_case(case: dict, wave: Path, outdir: Path, out: dict) -> None:
    text = checkpoint.circuit(case)
    _, _, spec, plan = planned(case, text)
    held = {}

    def analyze(time, series):
        com = commutation.analyze(spec, plan.devices, time, series)
        startup = checkpoint.measure(case, time, series, com)
        startup["vin_pins"].pop("late", None)
        startup.pop("vout_late_v")
        held.update(startup)
        held["settled"] = extras(case, time, series, plan.devices)
        if case["load_a"] == 0.25:
            held["trace"] = trace(outdir / f"{case['id']}.currents.csv.gz", time, series,
                                  plan.devices, series["i(vmil)"])
        worst = {}
        for kind in ("hs_off_ls_on", "ls_off_hs_on"):
            chosen = [e for e in com["edges"] if e["kind"] == kind and "q_c" in e]
            q = max(chosen, key=lambda e: e["q_c"])
            overlap = max(chosen, key=lambda e: e["overlap_s"])
            worst[kind] = {
                "edges": len(chosen), "q_max_c": q["q_c"], "q_max_at_s": q["command_off_s"],
                "overlap_max_s": overlap["overlap_s"], "overlap_max_at_s": overlap["command_off_s"],
                "overlap_incl_vgd_max_s": max(e["overlap_incl_vgd_s"] for e in chosen),
                "dead_min_s": min((e["dead_time_s"] for e in chosen
                                   if e["dead_time_s"] is not None), default=None),
                "not_settled": sum(not e["gates_settled"] for e in chosen)}
        held["edges_whole_run"] = worst
        held["holdoff"] = com["holdoff"]
        return com

    report = plan.score(wave, case["temp_c"], analyze, "commutation")
    out.update(held, samples=report["samples"], duration_s=report["duration_s"],
               total_overlap_s=report["commutation"]["total_overlap_s"],
               stress=stress_of(report))


def payload_sha256(wave: Path) -> str:
    """SHA-256 of the binary samples, after the header that carries the date."""
    digest = hashlib.sha256()
    with wave.open("rb") as handle:
        for line in handle:
            if line.strip() == b"Binary:":
                break
        for block in iter(lambda: handle.read(1 << 24), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    for name in ("run", "score"):
        p = sub.add_parser(name)
        p.add_argument("id", choices=GRID, metavar="TUPLE")
        if name == "score":
            p.add_argument("wave", type=Path)
        else:
            p.add_argument("--mismatch-seed", type=int, metavar="1..200",
                           help="run one milestone C sample in a fresh seed-specific directory")
        p.add_argument("outdir", type=Path)
        p.add_argument("--keep-wave", action="store_true")
        p.add_argument("--max-step-ns", type=float,
                       help="retries of a failed start use a finer step")
        p.add_argument("--option", action="append", default=[], metavar="KEY=VALUE",
                       help="extra .options for a tuple that does not converge; recorded in the case")
        p.add_argument("--ngspice-timeout-s", type=int, default=3000)
    args = parser.parse_args()
    if args.command == "list":
        print("\n".join(GRID))
        return 0

    outdir = args.outdir.resolve()
    seed = getattr(args, "mismatch_seed", None)
    if seed is None:
        case = make_case(args.id)
        if args.max_step_ns is not None:
            case["max_step_ns"] = args.max_step_ns
        if args.option:
            case["solver_options"] = args.option
        outdir.mkdir(parents=True, exist_ok=True)
    else:
        if not 1 <= seed <= 200 or args.option or args.max_step_ns is not None:
            parser.error("use seeds 1..200 with the selected grid solver settings")
        case = mismatch_case(args.id, seed)
        outdir = outdir / case["id"]
        outdir.mkdir(parents=True, exist_ok=False)
    name = case["id"]
    pdk = find_pdk()
    deck = write_deck(case, outdir)
    out = {"case": case, "deck_sha256": hashlib.sha256(deck.read_bytes()).hexdigest(),
           "source_commit": os.environ.get("RS_SOURCE_COMMIT", ""),
           "pdk_version": pdk.version,
           "osdi_sha256": {n: hashlib.sha256((pdk.path / n).read_bytes()).hexdigest()
                           for n in pdk.osdi_rel},
           "ngspice": ngspice_version(),
           "instance": os.environ.get("EDA_INSTANCE_TYPE", platform.node())}
    if seed is not None:
        drifts = toolchain.check(pdk.version, out["ngspice"], platform.python_version())
        if drifts:
            raise SystemExit("\n".join(map(str, drifts)))
        if not out["source_commit"]:
            out["source_commit"] = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=SIM, text=True).strip()
        out["device_order"] = [d.name for d in gate_stress.devices(deck.read_text())]
        out["sections"] = list(mos_mismatch(CORNERS[case["corner"]]).sections)
    began = clock.monotonic()
    wave = getattr(args, "wave", None)
    scratch = None
    if args.command == "run":
        work = outdir.parent / f"work-{name}"
        if seed is not None:
            work = outdir
            if not args.keep_wave:
                # A Spot partial-output snapshot must not upload the multi-GB raw file.
                scratch = tempfile.TemporaryDirectory(prefix=f"work-{name}-", dir=outdir.parent.parent)
                work = Path(scratch.name)
        work.mkdir(parents=True, exist_ok=True)
        wave = work / "wave.raw"
        log = outdir / f"{name}.log"
        try:
            with log.open("wb") as handle:
                code = subprocess.run(["ngspice", "-b", str(deck)], cwd=work, stdout=handle,
                                      stderr=subprocess.STDOUT,
                                      timeout=args.ngspice_timeout_s).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        out["ngspice_exit"], out["ngspice_s"] = code, round(clock.monotonic() - began, 1)
        out["ngspice_peak_rss_kb"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        text = log.read_bytes()
        aborted = re.search(rb"Timestep too small; time = ([^,]+),", text)
        if aborted:
            out["aborted_at_s"] = float(aborted.group(1))
        if len(text) > 200_000:  # keep both ends of a runaway log
            log.write_bytes(text[:100_000] + b"\n...\n" + text[-100_000:])
    try:
        out["wave_payload_sha256"] = payload_sha256(wave)
        out["wave_bytes"] = wave.stat().st_size
        score_case(case, wave, outdir, out)
    except (gate_stress.StressError, commutation.CommutationError, OSError, ValueError,
            MemoryError) as exc:
        out["failed"] = f"{type(exc).__name__}: {exc}"
    out["total_s"] = round(clock.monotonic() - began, 1)
    out["scorer_peak_rss_kb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    result = outdir / f"{name}.json"
    target = result.with_suffix(".json.tmp") if seed is not None else result
    target.write_text(json.dumps(out, indent=1) + "\n")
    if seed is not None:
        target.replace(result)
    if scratch is not None:
        scratch.cleanup()
    elif args.command == "run" and not args.keep_wave:
        wave.unlink(missing_ok=True)
    print(name, out.get("failed", "ok"), out["total_s"], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
