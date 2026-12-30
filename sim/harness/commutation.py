"""Both-edge commutation measurements of a synchronous switch pair.

BLOCK-SPECIFIC LAYER. Implements the measurement rules of
``spec/target-spec.md`` ("Dead time and shoot-through") on the solver's own
accepted timesteps. A testbench asks for it with a ``commutation`` object in
``tb.json`` (:data:`SPEC_KEYS`); it needs the terminal-stress monitors, which
supply the junction currents.

Sign conventions (all currents in A, positive as named):

- ``i_hs_ch``: HS intrinsic channel current VIN -> SW (PSP ``sdint * ids``);
- ``i_ls_ch``: LS intrinsic channel current SW -> PGND (PSP ``sdint * ids``);
- ``i_l``: inductor current leaving SW towards the filter;
- ``j_hs_d`` / ``j_ls_d``: forward drain-junction current of the PMOS
  (drain -> well) and of the NMOS (body -> drain);
- ``i_csw``: current from SW into its routing capacitance;
- ``i_disp``: displacement current of both switches together (and anything
  else that is neither channel nor drain junction), from the SW node balance:
  ``i_disp = i_l + i_csw - (i_hs_ch - i_ls_ch - j_hs_d + j_ls_d)``, positive
  into SW. It is a remainder, not an independent measurement, so the balance
  is not a check of the solver; per-switch displacement is not separated (0 V
  drain ammeters made the transient fail to converge).

Per edge: ``q_c = integral of max(0, min(i_hs_ch, i_ls_ch))`` from before the
outgoing command changes until after the incoming switch has settled.
Overlap: both switches' local, polarity-normalised ``VGS`` above that
switch's own bias- and temperature-dependent ``vth`` (PSP operating-point
value) at the same instant.
"""

from __future__ import annotations

import bisect
import csv
from array import array
from collections.abc import Mapping, Sequence

#: ``tb.json`` ``commutation`` keys, all required.
SPEC_KEYS = (
    "high", "low",                    # MOS instance names
    "high_command", "low_command",    # logic command nodes (high = switch on)
    "command_ref", "command_threshold_v",
    "inductor_current", "cap_current",
    "switch_node", "input_node", "return_node",
    "settled_from_s",
    "window_before_s", "window_after_s",
)

#: Proposed limits the results are compared with (not ratified).
TARGET_OVERLAP_S = 0.0
TARGET_Q_C = 0.25e-9


class CommutationError(ValueError):
    """The measurement cannot be carried out."""


def _find(devices, name):
    for device in devices:
        if device.name == name.lower():
            return device
    raise CommutationError(f"no monitored MOSFET named {name!r}")


def _op(device, what: str) -> str:
    return f"@n.{device.name}.n{device.model}[{what}]"


def probes(spec: Mapping, devices) -> tuple[str, ...]:
    """Vectors to save and export beyond what the stress monitors need."""
    unknown, missing = sorted(set(spec) - set(SPEC_KEYS)), sorted(set(SPEC_KEYS) - set(spec))
    if unknown or missing:
        raise CommutationError(f"commutation spec: unknown keys {unknown}, missing {missing}")
    names = []
    for key in ("high", "low"):
        device = _find(devices, spec[key])
        names += [_op(device, "ids"), _op(device, "sdint"), _op(device, "vth")]
    names += [spec["inductor_current"], spec["cap_current"]]
    names += [f"v({spec[k]})" for k in (
        "high_command", "low_command", "command_ref",
        "switch_node", "input_node", "return_node")]
    return tuple(n.lower() for n in names)


def _interp(t, x, at):
    k = bisect.bisect_right(t, at)
    if k <= 0:
        return x[0]
    if k >= len(t):
        return x[-1]
    f = (at - t[k - 1]) / (t[k] - t[k - 1])
    return x[k - 1] + f * (x[k] - x[k - 1])


def _integral(t, x, lo: int, hi: int) -> float:
    return sum((x[k] + x[k + 1]) * (t[k + 1] - t[k]) for k in range(lo, hi)) / 2


def _time_above_zero(t, x, lo: int, hi: int) -> float:
    """Duration for which the piecewise-linear ``x`` is positive."""
    total = 0.0
    for k in range(lo, hi):
        a, b, dt = x[k], x[k + 1], t[k + 1] - t[k]
        if a > 0 and b > 0:
            total += dt
        elif a > 0 or b > 0:
            total += dt * max(a, b) / abs(a - b)
    return total


def _crossings(t, x, level: float, rising: bool) -> list[float]:
    found = []
    for k in range(len(x) - 1):
        a, b = x[k] - level, x[k + 1] - level
        if (a <= 0 < b) if rising else (a > 0 >= b):
            found.append(t[k] + (t[k + 1] - t[k]) * a / (a - b))
    return found


def analyze(spec: Mapping, devices, time: Sequence[float],
            series: Mapping[str, Sequence[float]]) -> dict:
    """``series`` holds node voltages by node name, probes and junction
    currents by vector name, all aligned with ``time``."""
    def get(name):
        values = series.get(name.lower())
        if values is None or len(values) != len(time):
            raise CommutationError(f"no complete waveform for {name!r}")
        return values

    def node(name):
        if name in ("0", "gnd"):
            return array("d", bytes(8 * len(time)))
        return get(name) if name.lower() in series else get(f"v({name})")

    def diff(a, b):
        return array("d", (p - q for p, q in zip(node(a), node(b))))

    n = len(time)
    hs, ls = _find(devices, spec["high"]), _find(devices, spec["low"])
    ref = spec["command_ref"]
    command = {"hs": diff(spec["high_command"], ref), "ls": diff(spec["low_command"], ref)}

    drive, vth, channel, junction = {}, {}, {}, {}
    drive_rev = {}
    for key, device in (("hs", hs), ("ls", ls)):
        sign = 1 if "nmos" in device.model else -1
        vgs = diff(device.gate, device.source)
        vgd = diff(device.gate, device.drain)
        drive[key] = array("d", (sign * v for v in vgs))
        drive_rev[key] = array("d", (max(sign * a, sign * b)
                                     for a, b in zip(vgs, vgd)))
        vth[key] = get(_op(device, "vth"))
        channel[key] = array("d", (s * i for s, i in zip(get(_op(device, "sdint")),
                                                         get(_op(device, "ids")))))
        # PSP exchanges drain and source when the normalised VDS is negative.
        ijs, ijd = (get(v) for v in device.junction_vectors())
        vds = diff(device.drain, device.source)
        junction[key] = array("d", (s if sign * v < 0 else d
                                    for v, s, d in zip(vds, ijs, ijd)))

    i_l, i_csw = get(spec["inductor_current"]), get(spec["cap_current"])
    disp = array("d", (l + c - (h - w - jh + jl) for l, c, h, w, jh, jl in zip(
        i_l, i_csw, channel["hs"], channel["ls"], junction["hs"], junction["ls"])))
    cross = array("d", (max(0.0, min(a, b)) for a, b in zip(channel["hs"], channel["ls"])))
    margin = array("d", (min(a - ta, b - tb) for a, ta, b, tb in zip(
        drive["hs"], vth["hs"], drive["ls"], vth["ls"])))
    margin_rev = array("d", (min(a - ta, b - tb) for a, ta, b, tb in zip(
        drive_rev["hs"], vth["hs"], drive_rev["ls"], vth["ls"])))
    sw_low = diff(spec["switch_node"], spec["return_node"])
    sw_high = diff(spec["switch_node"], spec["input_node"])

    level = float(spec["command_threshold_v"])
    rises = {k: _crossings(time, command[k], level, True) for k in command}
    falls = {k: _crossings(time, command[k], level, False) for k in command}
    if not all(rises.values()):
        raise CommutationError("a command never switches on")
    first_command = min(rises["hs"][0], rises["ls"][0])
    before, after = float(spec["window_before_s"]), float(spec["window_after_s"])
    settled_from = float(spec["settled_from_s"])

    edges = []
    for out, into, kind in (("hs", "ls", "hs_off_ls_on"), ("ls", "hs", "ls_off_hs_on")):
        for off in falls[out]:
            k = bisect.bisect_right(rises[into], off)
            if k >= len(rises[into]):
                continue  # the run ends before the opposite switch turns on
            on = rises[into][k]
            if on + after > time[-1]:
                continue
            lo = max(bisect.bisect_left(time, off - before) - 1, 0)
            hi = min(bisect.bisect_left(time, on + after), n - 1)
            end = hi
            settled_gates = (drive[out][end] < vth[out][end]
                             and drive[into][end] >= 0.9 * _interp(
                                 time, drive[into], on + 2 * after))
            # Realized dead time: outgoing drive falls through its vth, then
            # incoming drive rises through its vth.
            gone = next((i for i in range(lo, hi + 1) if drive[out][i] < vth[out][i]), None)
            come = next((i for i in range(lo, hi + 1) if drive[into][i] >= vth[into][i]), None)
            dead = None
            if gone and come:
                def at(i, key):
                    a = drive[key][i - 1] - vth[key][i - 1]
                    b = drive[key][i] - vth[key][i]
                    return time[i] if a == b else time[i - 1] + (time[i] - time[i - 1]) * a / (a - b)
                dead = at(come, into) - at(gone, out)
            window = range(lo, hi + 1)
            edges.append({
                "kind": kind, "command_off_s": off, "command_on_s": on,
                "start_s": time[lo], "stop_s": time[hi],
                "settled_window": off >= settled_from,
                "gates_settled": bool(settled_gates),
                "dead_time_s": dead,
                "overlap_s": _time_above_zero(time, margin, lo, hi),
                "overlap_incl_vgd_s": _time_above_zero(time, margin_rev, lo, hi),
                "q_c": _integral(time, cross, lo, hi),
                "i_l_start_a": i_l[lo], "i_l_stop_a": i_l[hi],
                "q_hs_ch_c": _integral(time, channel["hs"], lo, hi),
                "q_ls_ch_c": _integral(time, channel["ls"], lo, hi),
                "q_l_c": _integral(time, i_l, lo, hi),
                "q_hs_junction_c": _integral(time, junction["hs"], lo, hi),
                "q_ls_junction_c": _integral(time, junction["ls"], lo, hi),
                "q_disp_c": _integral(time, disp, lo, hi),
                "q_csw_c": _integral(time, i_csw, lo, hi),
                "peak_disp_a": max((disp[i] for i in window), key=abs),
                "peak_hs_ch_a": max(channel["hs"][i] for i in window),
                "peak_ls_ch_a": max(channel["ls"][i] for i in window),
                "sw_min_v": min(sw_low[i] for i in window),
                "sw_above_vin_max_v": max(sw_high[i] for i in window),
            })
    edges.sort(key=lambda e: e["command_off_s"])
    if not edges:
        raise CommutationError("no commutation edge found")

    # Hold-off: before the first command, neither switch may be on.
    stop = bisect.bisect_left(time, first_command)
    holdoff = {}
    for key, device in (("hs", hs), ("ls", ls)):
        worst = min(range(stop), key=lambda i: vth[key][i] - drive[key][i])
        holdoff[key] = {
            "device": device.name, "max_drive_v": max(drive[key][:stop]),
            "min_margin_v": vth[key][worst] - drive[key][worst], "time_s": time[worst],
        }

    start = bisect.bisect_left(time, settled_from)
    gates = {key: {"device": d.name,
                   "drive_min_v": min(drive[key][start:]),
                   "drive_max_v": max(drive[key][start:]),
                   "vth_min_v": min(vth[key]), "vth_max_v": max(vth[key])}
             for key, d in (("hs", hs), ("ls", ls))}

    summary = {}
    for kind in ("hs_off_ls_on", "ls_off_hs_on"):
        for phase, chosen in (("all", [e for e in edges if e["kind"] == kind]),
                              ("settled", [e for e in edges if e["kind"] == kind
                                           and e["settled_window"]])):
            if not chosen:
                raise CommutationError(f"no {kind} edge in the {phase} record")
            worst_q = max(chosen, key=lambda e: e["q_c"])
            dead = [e["dead_time_s"] for e in chosen if e["dead_time_s"] is not None]
            summary[f"{kind}/{phase}"] = {
                "edges": len(chosen),
                "worst_q_c": worst_q["q_c"], "worst_q_time_s": worst_q["command_off_s"],
                "worst_overlap_s": max(e["overlap_s"] for e in chosen),
                "worst_overlap_incl_vgd_s": max(e["overlap_incl_vgd_s"] for e in chosen),
                "dead_time_min_s": min(dead, default=None),
                "dead_time_max_s": max(dead, default=None),
                "edges_without_dead_time": len(chosen) - len(dead),
                "edges_not_settled": sum(not e["gates_settled"] for e in chosen),
                "meets_overlap": all(e["overlap_s"] <= TARGET_OVERLAP_S for e in chosen),
                "meets_q": worst_q["q_c"] <= TARGET_Q_C,
                "representative": chosen[-1],
            }
    return {
        "devices": {"high": hs.name, "low": ls.name},
        "settled_from_s": settled_from,
        "total_overlap_s": _time_above_zero(time, margin, 0, n - 1),
        "holdoff": holdoff, "gates": gates, "summary": summary, "edges": edges,
    }


def write_csv(report: Mapping, path) -> None:
    """Every edge of the record, one row each, in SI units."""
    keys = list(report["edges"][0])
    with open(path, "w", newline="") as handle:
        writer = csv.DictWriter(handle, keys, lineterminator="\n")
        writer.writeheader()
        writer.writerows(report["edges"])


def markdown(report: Mapping) -> list[str]:
    """Record section for one point."""
    out = [f"- switch pair: HS `{report['devices']['high']}`, LS `{report['devices']['low']}`; "
           f"settled window from {report['settled_from_s'] * 1e6:g} us",
           f"- total gate-overlap time over the whole record: "
           f"{report['total_overlap_s'] * 1e12:.3g} ps"]
    for key in ("hs", "ls"):
        h, g = report["holdoff"][key], report["gates"][key]
        out.append(
            f"- {key.upper()} `{g['device']}`: before the first command max on-drive "
            f"{h['max_drive_v']:.3g} V (smallest margin to vth {h['min_margin_v']:.3g} V); "
            f"settled source-referenced on-drive {g['drive_min_v']:.3g}..{g['drive_max_v']:.3g} V "
            f"(sign-normalised); vth {g['vth_min_v']:.3g}..{g['vth_max_v']:.3g} V")
    out += ["",
            "| Edge / phase | edges | worst Q (nC) | at (us) | ≤0.25 nC | worst overlap (ps) "
            "| zero overlap | overlap incl. VGD (ps) | dead time (ns) | not settled |",
            "|---|---:|---:|---:|---|---:|---|---:|---|---:|"]
    for name, s in report["summary"].items():
        dead = ("n/a" if s["dead_time_min_s"] is None else
                f"{s['dead_time_min_s'] * 1e9:.2f}..{s['dead_time_max_s'] * 1e9:.2f}")
        out.append(
            f"| {name} | {s['edges']} | {s['worst_q_c'] * 1e9:.4g} "
            f"| {s['worst_q_time_s'] * 1e6:.3f} | {'meets' if s['meets_q'] else 'MISSES'} "
            f"| {s['worst_overlap_s'] * 1e12:.3g} | {'meets' if s['meets_overlap'] else 'MISSES'} "
            f"| {s['worst_overlap_incl_vgd_s'] * 1e12:.3g} | {dead} | {s['edges_not_settled']} |")
    out += ["", "Currents into the SW node, integrated over the window of the last settled "
            "edge of each kind (pC; signs in `sim/harness/commutation.py`). "
            "`disp` is the remainder of the node balance "
            "`inductor + C_SW = HS channel - LS channel - HS junction + LS junction + disp`:", "",
            "| Edge | window (ns) | HS channel | LS channel | HS junction | LS junction "
            "| inductor | C_SW | disp (both) | peak disp (A) |",
            "|---|---:|" + "---:|" * 8]
    for name, s in report["summary"].items():
        if not name.endswith("/settled"):
            continue
        e = s["representative"]
        cells = [e[k] * 1e12 for k in (
            "q_hs_ch_c", "q_ls_ch_c", "q_hs_junction_c", "q_ls_junction_c",
            "q_l_c", "q_csw_c", "q_disp_c")]
        out.append(f"| {e['kind']} @ {e['command_off_s'] * 1e6:.3f} us "
                   f"| {(e['stop_s'] - e['start_s']) * 1e9:.1f} | "
                   + " | ".join(f"{c:.4g}" for c in cells) + f" | {e['peak_disp_a']:.3g} |")
    return out
