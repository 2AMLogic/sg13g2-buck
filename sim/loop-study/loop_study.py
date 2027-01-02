#!/usr/bin/env python3
"""Averaged loop model, 144-case sweep and behavioral load step (issue #34).

    python3 sim/loop-study/loop_study.py sweep OUTDIR    # standard library only
    python3 sim/loop-study/loop_study.py step OUTDIR     # one ngspice run

The model, its assumptions and the conventions are described in README.md.
"""

import argparse
import cmath
import csv
import gzip
import hashlib
import itertools
import json
import math
import re
import subprocess
from dataclasses import asdict, dataclass, replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
GRID = HERE.parent / "pvt-grid" / "results"
# Latest stage revision first. A case missing from it falls back to the full grid.
GRID_RUNS = ("20261231-235400-f7ecd9b", "20261231-155149-bfacaf3")
TAU = 2 * math.pi

FSW = 2.0e6
L_UH, C_UF, ESR_MOHM = (3.76, 5.64), (8.0, 12.0), (5.0, 20.0)
VIN_V, VOUT_V, LOAD_MA = (2.70, 3.00, 3.15), (0.90, 1.20, 1.80), (50, 250)
STEP_A = 0.2

# Study design objectives. They are not specification rows.
PM_MIN_DEG, GM_MIN_DB, FC_MIN_HZ, FC_MAX_HZ = 50.0, 10.0, 58e3, 200e3


@dataclass(frozen=True)
class Candidate:
    """Type III network around an inverting amplifier. R1 is the upper divider."""
    r1: float = 200e3
    r2: float = 180e3
    r3: float = 4.0e3
    c1: float = 68e-12
    c2: float = 0.6e-12
    c3: float = 30e-12
    vref: float = 0.60
    ramp_v: float = 0.60       # ramp amplitude, independent of VIN and FSW
    valley_v: float = 0.30     # ramp valley (zero duty)
    ea_gain: float = 1000.0    # 60 dB at DC
    ea_gbw: float = 20e6       # single pole
    delay_s: float = 50e-9     # comparator, logic and gate driver

    def rb(self, vout):
        """Lower divider resistor for an output setting."""
        return self.r1 * self.vref / (vout - self.vref)

    def corners_hz(self):
        cs = self.c1 * self.c2 / (self.c1 + self.c2)
        return {"zero1": 1 / (TAU * self.r2 * self.c1),
                "zero2": 1 / (TAU * (self.r1 + self.r3) * self.c3),
                "pole1": 1 / (TAU * self.r3 * self.c3),
                "pole2": 1 / (TAU * self.r2 * cs),
                "integrator_unity": 1 / (TAU * self.r1 * (self.c1 + self.c2))}


@dataclass(frozen=True)
class Model:
    """Plant assumptions shared by every case of one sweep."""
    corner: str = "tt_p27"
    dcr: float = 0.120         # specification's hot maximum, and the grid fixture's value
    r_pkg: float = 0.030       # each of VIN, PGND and SW, as in the grid fixture
    resistive_load: bool = True


@dataclass(frozen=True)
class Case:
    l: float
    c: float
    esr: float
    vin: float
    vout: float
    iout: float


def all_cases():
    return [Case(l * 1e-6, c * 1e-6, e * 1e-3, vi, vo, i * 1e-3) for l, c, e, vi, vo, i in
            itertools.product(L_UH, C_UF, ESR_MOHM, VIN_V, VOUT_V, LOAD_MA)]


_grid = {}


def switch_resistance(vin, iout, corner="tt_p27"):
    """(R_HS, R_LS, provenance) of the grid case standing in for a study point.

    Source setting = study VIN, load = 250 mA at 250 mA and 100 mA (the lowest
    loaded grid point) at 50 mA, all VOUT settings from the 1.20 V grid.
    """
    key = f"{corner}_v{round(vin * 100)}_i{250 if iout > 0.175 else 100}"
    for run in GRID_RUNS:
        if run not in _grid:
            with gzip.open(GRID / run / "cases.json.gz") as f:
                _grid[run] = json.load(f)
        if key in _grid[run]:
            got = _grid[run][key]
            sw = got["settled"]["switches"]
            return sw["hs"]["ron_ohm"], sw["ls"]["ron_ohm"], {
                "case": key, "run": run, "stage_commit": got["source_commit"]}
    raise KeyError(key)


def operating_point(case, model=Model(), fsw=FSW):
    """DC duty, effective input and resistance, and inductor ripple."""
    hs, ls, source = switch_resistance(case.vin, case.iout, model.corner)
    rh, rl, rc = hs + model.r_pkg, ls + model.r_pkg, model.dcr + model.r_pkg
    ve = case.vin - case.iout * (rh - rl)
    duty = (case.vout + case.iout * (rl + rc)) / ve
    ripple = (case.vout + case.iout * (rl + rc)) * (1 - duty) / (case.l * fsw)
    return {"rh": rh, "rl": rl, "rc": rc, "ve": ve, "duty": duty,
            "req": rc + duty * rh + (1 - duty) * rl, "ripple_a": ripple,
            "i_min_a": case.iout - ripple / 2, "ron_hs": hs, "ron_ls": ls, **source}


def output_impedances(case, op, model, f):
    """Series branch and capacitor/load branch impedances at f."""
    s = 1j * TAU * f
    zc = case.esr + 1 / (s * case.c)
    load = case.iout / case.vout if model.resistive_load else 0.0
    return op["req"] + s * case.l, 1 / (1 / zc + load)


def duty_to_output(case, op, model, f):
    zs, zo = output_impedances(case, op, model, f)
    return op["ve"] * zo / (zs + zo)


def compensator(cand, vout, f):
    """-Vea/Vout, including the finite-gain amplifier and the lower divider."""
    s = 1j * TAU * f
    yi = 1 / cand.r1 + 1 / (cand.r3 + 1 / (s * cand.c3))
    yf = 1 / (cand.r2 + 1 / (s * cand.c1)) + s * cand.c2
    a = cand.ea_gain / (1 + 1j * f * cand.ea_gain / cand.ea_gbw)
    return yi / (yf + (yi + yf + 1 / cand.rb(vout)) / a)


def loop_gain(case, op, model, cand, f):
    return (compensator(cand, case.vout, f) * cmath.exp(-1j * TAU * f * cand.delay_s)
            / cand.ramp_v * duty_to_output(case, op, model, f))


def crossings(loop, f_min, f_max, per_decade=100):
    """Every unity-gain and -180 degree crossing of loop(f), phase unwrapped."""
    n = math.ceil(per_decade * math.log10(f_max / f_min))
    freqs = [f_min * (f_max / f_min) ** (k / n) for k in range(n + 1)]
    near = lambda value, ref: value + 360 * round((ref - value) / 360)
    gain_db = lambda t: 20 * math.log10(abs(t))
    degrees = lambda t: math.degrees(cmath.phase(t))

    def refine(lo, hi, ref, metric):
        below = metric(loop(lo), ref) < 0
        for _ in range(50):
            mid = math.sqrt(lo * hi)
            if (metric(loop(mid), ref) < 0) == below:
                lo = mid
            else:
                hi = mid
        t = loop(lo)
        return {"f_hz": lo, "gain_db": gain_db(t), "phase_deg": near(degrees(t), ref)}

    unity, inversion = [], []
    previous = loop(freqs[0])
    phase = degrees(previous)
    for lo, hi in zip(freqs, freqs[1:]):
        t = loop(hi)
        new = near(degrees(t), phase)
        if (gain_db(previous) < 0) != (gain_db(t) < 0):
            unity.append(refine(lo, hi, phase, lambda t, ref: gain_db(t)))
        if (phase < -180) != (new < -180):
            inversion.append(refine(lo, hi, phase, lambda t, ref: near(degrees(t), ref) + 180))
        previous, phase = t, new
    return {"unity": unity, "inversion": inversion,
            "end": {"f_hz": freqs[-1], "gain_db": gain_db(previous), "phase_deg": phase}}


def margins(loop, f_min=10.0, f_max=FSW / 2):
    """Crossover, phase margin and gain margin. Conventions are in README.md."""
    found = crossings(loop, f_min, f_max)
    unity, inversion = found["unity"], found["inversion"]
    out = {"unity_crossings": len(unity), "inversions": len(inversion),
           "fc_hz": None, "pm_deg": None, "gm_db": None, "gm_kind": "", "low_gm_db": None,
           "f180_hz": None}
    if not unity:
        return out
    out["fc_hz"] = unity[-1]["f_hz"]
    out["pm_deg"] = min(180 + x["phase_deg"] for x in unity)
    above = [-x["gain_db"] for x in inversion if x["f_hz"] > out["fc_hz"]]
    below = [x["gain_db"] for x in inversion if x["f_hz"] <= out["fc_hz"]]
    out["f180_hz"] = next((x["f_hz"] for x in inversion if x["f_hz"] > out["fc_hz"]), None)
    out["gm_db"] = min(above) if above else -found["end"]["gain_db"]
    out["gm_kind"] = "crossing" if above else "bound at FSW/2"
    out["low_gm_db"] = min(below) if below else None
    return out


def verdict(m, i_min_a):
    """(outcome, reason) of one case against the study objectives."""
    if m["fc_hz"] is None:
        return "unresolved", "no unity-gain crossing below FSW/2"
    bad = []
    if m["unity_crossings"] > 1:
        bad.append(f"{m['unity_crossings']} unity-gain crossings")
    if m["pm_deg"] < PM_MIN_DEG:
        bad.append("phase margin")
    if m["gm_db"] < GM_MIN_DB or (m["low_gm_db"] is not None and m["low_gm_db"] < GM_MIN_DB):
        bad.append("gain margin")
    if not FC_MIN_HZ <= m["fc_hz"] <= FC_MAX_HZ:
        bad.append("crossover range")
    mode = ("forced PWM with reverse current, not PFM" if i_min_a <= 0 else
            "continuous positive current")
    return ("fail" if bad else "pass"), "; ".join(bad + [mode])


def step_extremes(case, op, model, cand, t_end=20e-6, points=160):
    """Linear response to +STEP_A of load: peak output dip and EA excursion (V).

    s(t) = H(0) + (2/pi) * integral of Im H(jw) cos(wt) / w dw, for a stable H.
    """
    n = 480
    lo, hi = 100.0, 10e6
    ratio = (hi / lo) ** (1 / n)
    terms = []
    for k in range(n + 1):
        f = lo * ratio ** k
        zs, zo = output_impedances(case, op, model, f)
        closed = -zs * zo / (zs + zo) / (1 + loop_gain(case, op, model, cand, f))
        weight = math.log(ratio) * (0.5 if k in (0, n) else 1.0) * 2 / math.pi
        terms.append((TAU * f, weight * closed.imag,
                      weight * (-compensator(cand, case.vout, f) * closed).imag))
    dc = loop_gain(case, op, model, cand, 1e-3).real
    zs, zo = output_impedances(case, op, model, 1e-3)
    z0 = -(zs * zo / (zs + zo)).real / (1 + dc)
    ea0 = -compensator(cand, case.vout, 1e-3).real * z0
    vout, ea = [], []
    for k in range(1, points + 1):
        t = t_end * k / points
        cosines = [math.cos(w * t) for w, _, _ in terms]
        vout.append(z0 + sum(c * x[1] for c, x in zip(cosines, terms)))
        ea.append(ea0 + sum(c * x[2] for c, x in zip(cosines, terms)))
    return {"vout_dip_v": -STEP_A * min(vout), "ea_rise_v": STEP_A * max(ea),
            "ea_fall_v": STEP_A * min(0.0, min(ea))}


def evaluate(case, model=Model(), cand=Candidate(), transient=False):
    op = operating_point(case, model)
    m = margins(lambda f: loop_gain(case, op, model, cand, f))
    outcome, reason = verdict(m, op["i_min_a"])
    row = {"l_uh": case.l * 1e6, "c_uf": case.c * 1e6, "esr_mohm": case.esr * 1e3,
           "vin_v": case.vin, "vout_v": case.vout, "load_ma": case.iout * 1e3,
           "ron_case": op["case"], "ron_run": op["run"], "stage_commit": op["stage_commit"],
           "ron_hs_ohm": op["ron_hs"], "ron_ls_ohm": op["ron_ls"], "duty": op["duty"],
           "req_ohm": op["req"], "ripple_ma": op["ripple_a"] * 1e3,
           "i_min_ma": op["i_min_a"] * 1e3,
           "i_min_1p7mhz_ma": operating_point(case, model, 1.7e6)["i_min_a"] * 1e3,
           **m, "ea_dc_v": cand.valley_v + cand.ramp_v * op["duty"],
           "outcome": outcome, "reason": reason}
    if transient:
        x = step_extremes(case, op, model, cand)
        row["step_dev_mv"] = x["vout_dip_v"] * 1e3
        # 50 mA cases step up by 200 mA, 250 mA cases step down by 200 mA.
        sign = 1 if case.iout < STEP_A else -1
        ends = sorted((sign * x["ea_rise_v"], sign * x["ea_fall_v"]))
        row["ea_min_v"], row["ea_max_v"] = (row["ea_dc_v"] + min(0, ends[0]),
                                            row["ea_dc_v"] + max(0, ends[1]))
    return row


def sweep(model=Model(), cand=Candidate(), transient=False):
    return [evaluate(c, model, cand, transient) for c in all_cases()]


def extremes(rows):
    """Limiting case of each metric, identified by its conditions."""
    name = lambda r: (f"{r['l_uh']:g} uH / {r['c_uf']:g} uF / {r['esr_mohm']:g} mOhm / "
                      f"{r['vin_v']:.2f} V / {r['vout_v']:.2f} V / {r['load_ma']:.0f} mA")
    have = [r for r in rows if r["fc_hz"] is not None]
    pick = {"pm_deg": min, "gm_db": min, "fc_min": min, "fc_max": max, "i_min_ma": min}
    out = {}
    for key, choose in pick.items():
        field = "fc_hz" if key.startswith("fc") else key
        r = choose(have, key=lambda r: r[field])
        out[key] = {"value": r[field], "case": name(r)}
    out["fail"] = sum(r["outcome"] == "fail" for r in rows)
    out["unresolved"] = sum(r["outcome"] == "unresolved" for r in rows)
    return out


def variants(cand=Candidate()):
    """Sensitivity runs of the whole matrix, one change each."""
    base = Model()
    scaled = lambda k: replace(cand, c1=cand.c1 * k, c2=cand.c2 * k, c3=cand.c3 * k)
    return {
        "base": (base, cand),
        "FF -40 C switches, DCR 60 mOhm": (replace(base, corner="ff_m40", dcr=0.060), cand),
        "SS 125 C switches": (replace(base, corner="ss_p125"), cand),
        "constant-current load": (replace(base, resistive_load=False), cand),
        "delay 100 ns": (base, replace(cand, delay_s=100e-9)),
        "all network C +20%": (base, scaled(1.2)),
        "all network C -20%": (base, scaled(0.8)),
        "stacked fast: FF -40 C, DCR 60 mOhm, C +20%, delay 100 ns": (
            replace(base, corner="ff_m40", dcr=0.060), replace(scaled(1.2), delay_s=100e-9)),
        "stacked slow: FF -40 C, DCR 60 mOhm, C -20%, delay 100 ns": (
            replace(base, corner="ff_m40", dcr=0.060), replace(scaled(0.8), delay_s=100e-9)),
    }


def minimum_gbw(cand=Candidate()):
    """Lowest amplifier GBW (to 0.1 MHz) at which all 144 cases meet the objectives."""
    ok = lambda mhz: all(r["outcome"] == "pass" for r in
                         sweep(cand=replace(cand, ea_gbw=mhz * 1e6)))
    lo, hi = 1.0, cand.ea_gbw / 1e6
    if not ok(hi):
        return None
    while hi - lo > 0.1:
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if ok(mid) else (mid, hi)
    return hi * 1e6


def type_ii_bound(rows, cand=Candidate()):
    """Highest phase margin any type II network could give at each case's crossover.

    Its phase is at most 0 degrees (-90 from the integrator, +90 from its one zero).
    """
    out = []
    for case, r in zip(all_cases(), rows):
        f = r["fc_hz"]
        plant = duty_to_output(case, operating_point(case), Model(), f)
        out.append(180 + math.degrees(cmath.phase(plant)) - 360 * f * cand.delay_s)
    return {"min_deg": min(out), "max_deg": max(out),
            "below_objective": sum(x < PM_MIN_DEG for x in out)}


def ea_ripple(rows, cand=Candidate()):
    """Largest amplifier output ripple at FSW over the matrix, from the ideal filter (Vpp).

    The in-phase sum of ESR and capacitive ripple is an upper estimate.
    """
    return max(r["ripple_ma"] * 1e-3 * (c.esr + 1 / (8 * FSW * c.c))
               * abs(compensator(cand, c.vout, FSW)) for c, r in zip(all_cases(), rows))


def grid_check(model=Model()):
    """Model against the transistor grid at its own loads (1.20 V, 4.7 uH, 2.0 MHz)."""
    rows = []
    for vin, load in itertools.product(VIN_V, (0.1, 0.25)):
        op = operating_point(Case(4.7e-6, 10e-6, 0.010, vin, 1.2, load), model)
        got = _grid[op["run"]][op["case"]]
        s, duty = got["settled"], got["case"]["duty"]
        i = s["load_a"]
        pins = s["vin_pins_settled_v"]["mean"]
        v = duty * pins - i * (op["rc"] + duty * op["rh"] + (1 - duty) * op["rl"])
        ripple = (v + i * (op["rl"] + op["rc"])) * (1 - duty) / (4.7e-6 * FSW)
        il = s["currents_a"]["inductor"]
        rows.append({"case": op["case"], "run": op["run"], "duty": duty,
                     "vout_grid_v": s["vout_mean_v"], "vout_model_v": v,
                     "ripple_grid_ma": (il["max"] - il["min"]) * 1e3,
                     "ripple_model_ma": ripple * 1e3})
    return rows


# --- behavioral switching and averaged time-domain comparison -----------------

STEP_CASE = Case(4.7e-6, 10e-6, 0.010, 3.00, 1.20, 0.25)
I_LOW, I_HIGH = 0.050, 0.250
EDGE_S = 100e-9
SETTLE_S, HALF_S = 150e-6, 100e-6      # start-up settling, time between load edges
PHASES = (0.0, 0.25, 0.5, 0.75)        # load edge position in the switching period
BAND_V = 0.006                         # 0.5 % of VOUT around the final mean
MAX_STEP_NS = 0.5


def converter(tag, switching, cand, case, op, rload, ctrl=None):
    """One converter as ngspice cards. Only the modulator card differs by model."""
    ctrl = ctrl or f"ea{tag}"
    t = tag
    if switching:
        # The output is 1 while the amplifier is above the trailing-edge ramp.
        modulator = (f"Bm{t} c{t} 0 V = 0.5*(1+tanh((V({ctrl})-V(ramp))/0.5m))")
    else:
        modulator = (f"Bm{t} c{t} 0 V = "
                     f"min(max((V({ctrl})-{cand.valley_v:g})/{cand.ramp_v:g},0),1)")
    gm = 1e-3
    ea0 = cand.valley_v + cand.ramp_v * op["duty"]
    return f"""* {'switching' if switching else 'averaged'} converter
{modulator}
T{t} c{t} 0 g{t} 0 Z0=1k TD={cand.delay_s:g}
Rt{t} g{t} 0 1k
Bsw{t} sw{t} 0 V = V(g{t})*({case.vin:g}-{op['rh']:.6g}*I(Vl{t}))-(1-V(g{t}))*{op['rl']:.6g}*I(Vl{t})
Vl{t} sw{t} l1{t} 0
L{t} l1{t} l2{t} {case.l:g} IC={I_LOW:g}
Rl{t} l2{t} out{t} {op['rc']:g}
Resr{t} out{t} co{t} {case.esr:g}
Co{t} co{t} 0 {case.c:g} IC={case.vout:g}
Rload{t} out{t} 0 {rload:g}
R1{t} out{t} fb{t} {cand.r1:g}
C3{t} out{t} z{t} {cand.c3:g} IC={case.vout - cand.vref:g}
R3{t} z{t} fb{t} {cand.r3:g}
Rb{t} fb{t} 0 {cand.rb(case.vout):g}
R2{t} fb{t} p{t} {cand.r2:g}
C1{t} p{t} ea{t} {cand.c1:g} IC={cand.vref - ea0:g}
C2{t} fb{t} ea{t} {cand.c2:g} IC={cand.vref - ea0:g}
Gx{t} 0 x{t} ref fb{t} {gm:g}
Rx{t} x{t} 0 {cand.ea_gain / gm:g}
Cx{t} x{t} 0 {gm / (TAU * cand.ea_gbw):.6g} IC={ea0:g}
Ee{t} ea{t} 0 x{t} 0 1
"""


def load_edges():
    """(start time, sign) of every load edge: up and down at each clock phase."""
    out = []
    for k, phase in enumerate(PHASES):
        start = SETTLE_S + 2 * k * HALF_S + phase / FSW
        out += [(start, 1), (start + HALF_S, -1)]
    return out


def step_deck(max_step_ns=MAX_STEP_NS, cand=Candidate()):
    op = operating_point(STEP_CASE)
    rload = STEP_CASE.vout / I_LOW
    high = I_HIGH - I_LOW
    points = ["0 0"]
    for start, sign in load_edges():
        a, b = (0, high) if sign > 0 else (high, 0)
        points += [f"{start:.9g} {a:g}", f"{start + EDGE_S:.9g} {b:g}"]
    stop = load_edges()[-1][0] + HALF_S
    period = 1 / FSW
    return f"""Behavioral buck: switching (s) and averaged (a) converters, same load step
Vref ref 0 {cand.vref:g}
Vramp ramp 0 PULSE({cand.valley_v:g} {cand.valley_v + cand.ramp_v:g} 0 {period - 1e-9:g} 0.5n 0.5n {period:g})
{converter('s', True, cand, STEP_CASE, op, rload)}{converter('a', False, cand, STEP_CASE, op, rload)}Is outs 0 PWL({' '.join(points)})
Ia outa 0 PWL({' '.join(points)})
.options reltol=1e-5 abstol=1e-10 vntol=1e-7
.control
set wr_singlescale
tran {max_step_ns:g}n {stop:.9g} 0 {max_step_ns:g}n uic
wrdata step.txt v(outs) v(outa) v(eas) v(eaa) i(vls) i(vla)
quit
.endc
.end
"""


def ac_deck(cand=Candidate()):
    op = operating_point(STEP_CASE)
    cards = converter("a", False, cand, STEP_CASE, op, STEP_CASE.vout / STEP_CASE.iout, "ctl")
    return f"""Averaged converter, loop opened at the modulator input for AC only
Vref ref 0 {cand.vref:g}
{cards}Lbreak eaa ctl 1e9
Cbreak ctl inj 1e9
Vinj inj 0 DC 0 AC 1
.nodeset v(eaa)=0.56 v(ctl)=0.56 v(outa)=1.2
.control
set wr_singlescale
ac dec 50 100 1meg
let t = -v(eaa)/v(ctl)
wrdata ac.txt t
quit
.endc
.end
"""


def run_ngspice(deck, work, name):
    work.mkdir(parents=True, exist_ok=True)
    (work / f"{name}.txt").unlink(missing_ok=True)
    (work / f"{name}.cir").write_text(deck)
    done = subprocess.run(["ngspice", "-b", f"{name}.cir"], cwd=work, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1800)
    (work / f"{name}.log").write_text(done.stdout)
    if not (work / f"{name}.txt").is_file():
        raise RuntimeError(f"ngspice wrote no {name}.txt (exit {done.returncode}):\n"
                           + done.stdout[-2000:])
    with open(work / f"{name}.txt") as f:
        return [[float(x) for x in line.split()] for line in f if line.strip()]


def boxcar(times, values, grid, width=1 / FSW):
    """Mean of a piecewise-linear trace over one switching period centred on grid."""
    area = [0.0]
    for k in range(1, len(times)):
        area.append(area[-1] + (times[k] - times[k - 1]) * (values[k] + values[k - 1]) / 2)

    def integral(points):
        out, k = [], 0
        for t in points:
            while k < len(times) - 2 and times[k + 1] < t:
                k += 1
            h = t - times[k]
            slope = (values[k + 1] - values[k]) / (times[k + 1] - times[k])
            out.append(area[k] + h * (values[k] + slope * h / 2))
        return out
    upper = integral([t + width / 2 for t in grid])
    lower = integral([t - width / 2 for t in grid])
    return [(u - v) / width for u, v in zip(upper, lower)]


def response(grid, smooth, start, sign, band=BAND_V):
    """Peak deviation (V, positive against the load edge) and recovery time (s)."""
    last = start + HALF_S - 1 / FSW
    window = [(t, v) for t, v in zip(grid, smooth) if start <= t <= last]
    tail = [v for t, v in window if t > last - 20 / FSW]
    final = sum(tail) / len(tail)
    peak_t, peak = max(window, key=lambda x: -sign * (x[1] - final))
    outside = [t for t, v in window if abs(v - final) > band]
    recovery = outside[-1] - start if outside else 0.0
    return {"final_v": final, "peak_v": -sign * (peak - final), "peak_at_s": peak_t - start,
            "recovery_s": recovery}


def compare_step(rows):
    """Score every load edge in both models with one method."""
    columns = list(zip(*rows))
    times = columns[0]
    dt = 20e-9
    grid = [k * dt for k in range(int(SETTLE_S / dt) - 500, int((times[-1] - 1 / FSW) / dt))]
    smooth = {m: boxcar(times, columns[c], grid) for m, c in (("switching", 1), ("averaged", 2))}
    edges = []
    for (start, sign), phase in zip(load_edges(), [p for p in PHASES for _ in (0, 1)]):
        entry = {"edge": "50 to 250 mA" if sign > 0 else "250 to 50 mA", "phase": phase}
        for m in smooth:
            entry[m] = response(grid, smooth[m], start, sign)
        raw = [r[1] for r in rows if start <= r[0] <= start + HALF_S - 1 / FSW]
        final = entry["switching"]["final_v"]
        entry["switching"]["raw_peak_v"] = max(-sign * (v - final) for v in raw)
        tail = [r for r in rows if start + HALF_S - 11 / FSW <= r[0] <= start + HALF_S - 1 / FSW]
        pp = lambda c: max(r[c] for r in tail) - min(r[c] for r in tail)
        entry["ripple"] = {"vout_vpp": pp(1), "ea_vpp": pp(3), "il_app": pp(5),
                           "il_min_a": min(r[5] for r in tail)}
        entry["peak_difference_v"] = entry["switching"]["peak_v"] - entry["averaged"]["peak_v"]
        entry["recovery_difference_s"] = (entry["switching"]["recovery_s"]
                                          - entry["averaged"]["recovery_s"])
        edges.append(entry)
    live = [r for r in rows if r[0] >= SETTLE_S]
    swing = {m: {"min_v": min(r[c] for r in live), "max_v": max(r[c] for r in live)}
             for m, c in (("switching", 3), ("averaged", 4))}
    slew = max(abs(b[3] - a[3]) / (b[0] - a[0]) for a, b in zip(live, live[1:])
               if b[0] - a[0] > 1e-10)
    return {"edges": edges, "ea_swing": swing, "ea_slew_v_per_s": slew}, grid, smooth


def compare_ac(rows, cand=Candidate()):
    """Python loop gain against the ngspice AC solution of the averaged converter."""
    op = operating_point(STEP_CASE)
    ours = lambda f: loop_gain(STEP_CASE, op, Model(), cand, f)
    ratio = [(f, complex(re_, im) / ours(f)) for f, re_, im in rows]
    return {"points": len(rows), "f_hz": [rows[0][0], rows[-1][0]],
            "max_gain_error_db": max(abs(20 * math.log10(abs(r))) for _, r in ratio),
            "max_phase_error_deg": max(abs(math.degrees(cmath.phase(r))) for _, r in ratio),
            "margins": margins(ours)}


# --- output -------------------------------------------------------------------

def write_json(path, value):
    path.write_text(json.dumps(value, indent=1) + "\n")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def case_table(rows):
    lines = ["| L (µH) | C (µF) | ESR (mΩ) | VIN (V) | VOUT (V) | load (mA) | duty | IL min (mA) "
             "| fc (kHz) | PM (°) | GM (dB) | outcome |", "|---" * 12 + "|"]
    for r in rows:
        number = lambda key, scale=1: "-" if r[key] is None else f"{r[key] * scale:.1f}"
        gm = ("≥ " if r["gm_kind"].startswith("bound") else "") + number("gm_db")
        lines.append(
            f"| {r['l_uh']:.2f} | {r['c_uf']:.0f} | {r['esr_mohm']:.0f} | {r['vin_v']:.2f} "
            f"| {r['vout_v']:.2f} | {r['load_ma']:.0f} | {r['duty']:.3f} | {r['i_min_ma']:.1f} "
            f"| {number('fc_hz', 1e-3)} | {number('pm_deg')} | {gm} | {r['outcome']}: {r['reason']} |")
    return lines


def write_sweep(out):
    out.mkdir(parents=True)
    cand = Candidate()
    rows = sweep(transient=True)
    with open(out / "cases.csv", "w", newline="") as f:
        table = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        table.writeheader()
        table.writerows({k: f"{v:.6g}" if isinstance(v, float) else v for k, v in r.items()}
                        for r in rows)
    sensitivity = {}
    for name, (model, c) in variants(cand).items():
        got = sweep(model, c, transient=True)
        sensitivity[name] = {**extremes(got), "ea_min_v": min(r["ea_min_v"] for r in got),
                             "ea_max_v": max(r["ea_max_v"] for r in got)}
    summary = {
        "candidate": asdict(cand), "corners_hz": cand.corners_hz(), "model": asdict(Model()),
        "fsw_hz": FSW, "objectives": {"pm_min_deg": PM_MIN_DEG, "gm_min_db": GM_MIN_DB,
                                      "fc_hz": [FC_MIN_HZ, FC_MAX_HZ]},
        "grid_sha256": {run: sha256(GRID / run / "cases.json.gz") for run in GRID_RUNS},
        "cases": len(rows), "sensitivity": sensitivity,
        "minimum_gbw_hz": minimum_gbw(cand),
        "type_ii_pm_bound": type_ii_bound(rows), "ea_ripple_max_vpp": ea_ripple(rows),
        "compensator_gain_at_fsw": abs(compensator(cand, 1.2, FSW)),
        "f180_max_hz": max(r["f180_hz"] or math.inf for r in rows),
        "reverse_current_cases": {"2.0 MHz": sum(r["i_min_ma"] <= 0 for r in rows),
                                  "1.7 MHz": sum(r["i_min_1p7mhz_ma"] <= 0 for r in rows)}, "grid_check": grid_check()}
    write_json(out / "summary.json", summary)
    lines = ["# 144-case sweep", "", *case_table(rows), "", "## Sensitivity", "",
             "| change | PM min (°) | GM min (dB) | fc (kHz) | EA range with the load step (V) | fail |",
             "|---|---|---|---|---|---|"]
    for name, x in sensitivity.items():
        lines.append(f"| {name} | {x['pm_deg']['value']:.1f} | {x['gm_db']['value']:.1f} "
                     f"| {x['fc_min']['value'] / 1e3:.0f}-{x['fc_max']['value'] / 1e3:.0f} "
                     f"| {x['ea_min_v']:.3f}-{x['ea_max_v']:.3f} | {x['fail']} |")
    lines += ["", "## Model against the transistor grid", "",
              "| grid case | run | VOUT grid (V) | VOUT model (V) | ripple grid (mA) | ripple model (mA) |",
              "|---|---|---|---|---|---|"]
    lines += [f"| `{g['case']}` | {g['run']} | {g['vout_grid_v']:.4f} | {g['vout_model_v']:.4f} "
              f"| {g['ripple_grid_ma']:.1f} | {g['ripple_model_ma']:.1f} |" for g in summary["grid_check"]]
    (out / "table.md").write_text("\n".join(lines) + "\n")
    return summary


def write_step(out, max_step_ns=MAX_STEP_NS):
    out.mkdir(parents=True)
    work = HERE / "_build" / f"step-{max_step_ns:g}ns"
    decks = {"step": step_deck(max_step_ns), "ac": ac_deck()}
    raw = {name: run_ngspice(deck, work, name) for name, deck in decks.items()}
    result, grid, smooth = compare_step(raw["step"])
    version = re.search(r"ngspice-\S+", subprocess.run(
        ["ngspice", "--version"], text=True, capture_output=True).stdout)
    result.update(ac=compare_ac(raw["ac"]), max_step_ns=max_step_ns, band_v=BAND_V,
                  ngspice=version.group(0) if version else None, samples=len(raw["step"]),
                  linear_prediction=step_extremes(STEP_CASE, operating_point(STEP_CASE),
                                                  Model(), Candidate()))
    write_json(out / "step.json", result)
    for name, deck in decks.items():
        (out / f"{name}.cir").write_text(deck)
    # Period-averaged traces around the first rising and falling edges.
    with open(out / "traces.csv", "w", newline="") as f:
        table = csv.writer(f, lineterminator="\n")
        table.writerow(["edge", "t_after_edge_us", "switching_v", "averaged_v"])
        for start, sign in load_edges()[:2]:
            for t, s, a in list(zip(grid, smooth["switching"], smooth["averaged"]))[::10]:
                if -2e-6 <= t - start <= 60e-6:
                    table.writerow(["up" if sign > 0 else "down", f"{(t - start) * 1e6:.2f}",
                                    f"{s:.6f}", f"{a:.6f}"])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("sweep", "step"):
        p = sub.add_parser(name)
        p.add_argument("out", type=Path, help="fresh output directory")
        if name == "step":
            p.add_argument("--max-step-ns", type=float, default=MAX_STEP_NS)
    args = parser.parse_args(argv)
    if args.command == "sweep":
        print(json.dumps(write_sweep(args.out)["sensitivity"]["base"], indent=1))
    else:
        for e in write_step(args.out, args.max_step_ns)["edges"]:
            print(e["edge"], e["phase"], *(f"{m}: {e[m]['peak_v'] * 1e3:.2f} mV "
                  f"{e[m]['recovery_s'] * 1e6:.2f} us" for m in ("switching", "averaged")))


if __name__ == "__main__":
    main()
