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
import math
from collections import Counter
from array import array
from collections.abc import Mapping, Sequence
from functools import cache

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


def _integral(t, x) -> float:
    return sum((a + b) * (stop - start) for a, b, start, stop in
               zip(x, x[1:], t, t[1:])) / 2


def _positive_span(a: float, b: float) -> tuple[float, float]:
    """The part of a linear step that is positive, in fractions of the step."""
    if a > 0:
        return 0.0, 1.0 if b >= 0 else a / (a - b)
    if b > 0:
        return a / (a - b), 1.0
    return 0.0, 0.0


def _overlap(t, hs, ls) -> float:
    total = 0.0
    for k in range(len(t) - 1):
        if (hs[k] <= 0 and hs[k + 1] <= 0) or (ls[k] <= 0 and ls[k + 1] <= 0):
            continue
        hlo, hhi = _positive_span(hs[k], hs[k + 1])
        llo, lhi = _positive_span(ls[k], ls[k + 1])
        total += (t[k + 1] - t[k]) * max(0.0, min(hhi, lhi) - max(hlo, llo))
    return total


def _overlap_incl_vgd(t, hs, ls, hs_gd, ls_gd) -> float:
    total = 0.0
    for k in range(len(t) - 1):
        # Each switch is on where either margin is positive. Intersect the
        # two sets and merge their spans before adding the duration.
        high = [_positive_span(x[k], x[k + 1]) for x in (hs, hs_gd)]
        low = [_positive_span(x[k], x[k + 1]) for x in (ls, ls_gd)]
        spans = sorted((max(hlo, llo), min(hhi, lhi))
                       for hlo, hhi in high for llo, lhi in low)
        end = 0.0
        for lo, hi in spans:
            if hi > max(lo, end):
                total += (t[k + 1] - t[k]) * (hi - max(lo, end))
                end = hi
    return total


def _channel_charge(t, hs, ls) -> float:
    total = 0.0
    for k in range(len(t) - 1):
        h0, h1 = hs[k], hs[k + 1]
        l0, l1 = ls[k], ls[k + 1]
        hlo, hhi = _positive_span(h0, h1)
        llo, lhi = _positive_span(l0, l1)
        lo, hi = max(hlo, llo), min(hhi, lhi)
        if hi <= lo:
            continue
        # The minimum changes slope where the two currents cross, even
        # when both endpoint minima are zero.
        at_lo = max(0.0, min(h0 + lo * (h1 - h0), l0 + lo * (l1 - l0)))
        at_hi = max(0.0, min(h0 + hi * (h1 - h0), l0 + hi * (l1 - l0)))
        d0, d1 = h0 - l0, h1 - l1
        cross = d0 / (d0 - d1) if d0 != d1 else lo
        if lo < cross < hi:
            peak = h0 + cross * (h1 - h0)
            area = (at_lo + peak) * (cross - lo) + (peak + at_hi) * (hi - cross)
        else:
            area = (at_lo + at_hi) * (hi - lo)
        total += (t[k + 1] - t[k]) * area / 2
    return total


def _crossings(t, x, level: float, rising: bool) -> list[float]:
    found = []
    for k in range(len(x) - 1):
        a, b = x[k] - level, x[k + 1] - level
        if (a <= 0 < b) if rising else (a > 0 >= b):
            found.append(t[k] + (t[k + 1] - t[k]) * a / (a - b))
    return found


def _command_edges(events):
    """Pair adjacent opposite-switch fall/rise events, with either ordering.

    An intervening command makes an earlier unmatched event incomplete.
    Falling commands sort before coincident rising commands.
    """
    pending = None
    for event in events:
        if pending is not None:
            _, rising, side = pending
            if rising != event[1] and side != event[2]:
                yield (event, pending) if rising else (pending, event)
                pending = None
                continue
            yield (None, pending) if rising else (pending, None)
        pending = event
    if pending is not None:
        yield (None, pending) if pending[1] else (pending, None)


def _edge_measurements(t, margins, gd_margins, currents, sw_low, sw_high, out, into):
    gone = _crossings(t, margins[out], 0.0, False)
    come = _crossings(t, margins[into], 0.0, True)
    dead = come[0] - gone[0] if gone and come else None
    return {
        "dead_time_s": dead,
        "overlap_s": _overlap(t, margins["hs"], margins["ls"]),
        "overlap_incl_vgd_s": _overlap_incl_vgd(
            t, margins["hs"], margins["ls"], gd_margins["hs"], gd_margins["ls"]),
        "q_c": _channel_charge(t, currents["hs_ch"], currents["ls_ch"]),
        "i_l_start_a": currents["l"][0], "i_l_stop_a": currents["l"][-1],
        **{f"q_{name}_c": _integral(t, series) for name, series in currents.items()},
        "peak_disp_a": max(currents["disp"], key=abs),
        "peak_hs_ch_a": max(currents["hs_ch"]),
        "peak_ls_ch_a": max(currents["ls_ch"]),
        "sw_min_v": min(sw_low),
        "sw_above_vin_max_v": max(sw_high),
    }


def _summary(chosen):
    measured = [edge for edge in chosen if "q_c" in edge]
    complete = [edge for edge in chosen if edge["gates_settled"]]
    worst_q = max(measured, key=lambda edge: edge["q_c"], default=None)
    overlap = max((edge["overlap_s"] for edge in measured), default=None)
    overlap_rev = max((edge["overlap_incl_vgd_s"] for edge in measured), default=None)
    dead = [edge["dead_time_s"] for edge in measured if edge["dead_time_s"] is not None]
    covered = bool(chosen) and len(complete) == len(chosen)

    def meets(value, limit):
        if value is not None and value > limit:
            return False
        return True if covered else None

    q = worst_q["q_c"] if worst_q is not None else None
    return {
        "edges": len(chosen),
        "worst_q_c": q,
        "worst_q_time_s": worst_q["command_off_s"] if worst_q is not None else None,
        "worst_overlap_s": overlap,
        "worst_overlap_incl_vgd_s": overlap_rev,
        "dead_time_min_s": min(dead, default=None),
        "dead_time_max_s": max(dead, default=None),
        "edges_without_dead_time": len(chosen) - len(dead),
        "edges_not_settled": len(chosen) - len(complete),
        "meets_overlap": meets(overlap, TARGET_OVERLAP_S),
        "meets_q": meets(q, TARGET_Q_C),
        "representative": complete[-1] if complete else None,
    }


def analyze(spec: Mapping, devices, time: Sequence[float],
            series: Mapping[str, Sequence[float]]) -> dict:
    """``series`` holds node voltages by node name, probes and junction
    currents by vector name, all aligned with ``time``."""
    @cache
    def get(name):
        values = series.get(name.lower())
        if values is None or len(values) != len(time):
            raise CommutationError(f"no complete waveform for {name!r}")
        if not all(map(math.isfinite, values)):
            raise CommutationError(f"nonfinite waveform for {name!r}")
        return values

    def node(name):
        if name in ("0", "gnd"):
            return array("d", bytes(8 * len(time)))
        return get(name) if name.lower() in series else get(f"v({name})")

    def diff(a, b):
        return array("d", (p - q for p, q in zip(node(a), node(b))))

    if len(time) < 2:
        raise CommutationError("commutation needs at least two waveform samples")
    hs, ls = _find(devices, spec["high"]), _find(devices, spec["low"])
    ref = spec["command_ref"]
    command = {"hs": diff(spec["high_command"], ref), "ls": diff(spec["low_command"], ref)}

    drive, vth, margins, gd_margins, currents = {}, {}, {}, {}, {}
    for key, device in (("hs", hs), ("ls", ls)):
        sign = 1 if "nmos" in device.model else -1
        vgs = diff(device.gate, device.source)
        vgd = diff(device.gate, device.drain)
        drive[key] = array("d", (sign * v for v in vgs))
        vth[key] = get(_op(device, "vth"))
        margins[key] = array("d", (v - th for v, th in zip(drive[key], vth[key])))
        gd_margins[key] = array("d", (sign * v - th for v, th in zip(vgd, vth[key])))
        currents[f"{key}_ch"] = array("d", (s * i for s, i in zip(
            get(_op(device, "sdint")), get(_op(device, "ids")))))
        # PSP exchanges drain and source when the normalised VDS is negative.
        ijs, ijd = (get(v) for v in device.junction_vectors())
        vds = diff(device.drain, device.source)
        currents[f"{key}_junction"] = array("d", (s if sign * v < 0 else d
                                                   for v, s, d in zip(vds, ijs, ijd)))

    currents["l"] = get(spec["inductor_current"])
    currents["csw"] = get(spec["cap_current"])
    paths = zip(currents["l"], currents["csw"], currents["hs_ch"], currents["ls_ch"],
                currents["hs_junction"], currents["ls_junction"])
    currents["disp"] = array("d", (l + c - (h - w - jh + jl) for l, c, h, w, jh, jl in paths))
    sw_low = diff(spec["switch_node"], spec["return_node"])
    sw_high = diff(spec["switch_node"], spec["input_node"])

    level = float(spec["command_threshold_v"])
    events = sorted((when, rising, side) for side, values in command.items()
                    for rising in (False, True)
                    for when in _crossings(time, values, level, rising))
    if not events:
        raise CommutationError("no command crossings found")
    # With both commands initially low, the first rise enables switching
    # from idle and has no outgoing switch.
    initially_off = all(values[0] <= level for values in command.values())
    first_command = events[0][0] if initially_off else time[0]
    if initially_off and events[0][1]:
        events = events[1:]

    before, after = float(spec["window_before_s"]), float(spec["window_after_s"])
    settled_from = float(spec["settled_from_s"])
    falls = {side: [t for t, rising, s in events if not rising and s == side]
             for side in command}
    edges = []
    opposite = {"hs": "ls", "ls": "hs"}
    for fall, rise in _command_edges(events):
        off = fall[0] if fall is not None else None
        on = rise[0] if rise is not None else None
        out = fall[2] if fall is not None else opposite[rise[2]]
        into = opposite[out]
        anchor = off if off is not None else on
        edge = {"kind": f"{out}_off_{into}_on", "command_off_s": off, "command_on_s": on,
                "settled_window": anchor >= settled_from, "gates_settled": False}
        edges.append(edge)
        if off is None or on is None:
            edge["status"] = "missing_command_off" if off is None else "missing_command_on"
            continue

        start = min(off, on) - before
        stop = max(off, on) + after
        # Never take an on-drive reference from the next off state. For a
        # short pulse, cover the entire gap up to the next edge's pre-window.
        next_falls = falls[into]
        pos = bisect.bisect_right(next_falls, on)
        if pos < len(next_falls) and next_falls[pos] <= on + 2 * after:
            stop = max(stop, next_falls[pos] - before)
            reference = next_falls[pos]
        else:
            reference = on + 2 * after
        edge.update(start_s=start, stop_s=stop)
        if start < time[0] or max(stop, reference) > time[-1]:
            edge["status"] = "truncated_window"
            continue

        lo = bisect.bisect_right(time, start)
        hi = bisect.bisect_left(time, stop)

        def window(values):
            return (_interp(time, values, start), *values[lo:hi], _interp(time, values, stop))

        win_margins = {side: window(values) for side, values in margins.items()}
        edge.update(_edge_measurements(
            (start, *time[lo:hi], stop), win_margins,
            {side: window(values) for side, values in gd_margins.items()},
            {name: window(values) for name, values in currents.items()},
            window(sw_low), window(sw_high), out, into,
        ))
        # Compare with the peak drive still to come during this pulse. An
        # early sample in the rising ramp cannot stand in for the on state.
        remaining = drive[into][hi:bisect.bisect_left(time, reference)]
        on_drive = max(_interp(time, drive[into], reference), max(remaining, default=0.0))
        if edge["dead_time_s"] is None:
            edge["status"] = "missing_gate_crossing"
        elif (stop < reference and win_margins[out][-1] <= 0 < win_margins[into][-1]
              and _interp(time, drive[into], stop) >= 0.9 * on_drive):
            edge.update(status="complete", gates_settled=True)
        else:
            edge["status"] = "gates_not_settled"

    if not edges:
        raise CommutationError("no commutation edge found")

    # Hold-off is measured only when the trace includes time before enable.
    stop = bisect.bisect_left(time, first_command)
    holdoff = {}
    gates = {}
    start = bisect.bisect_left(time, settled_from)
    for key, device in (("hs", hs), ("ls", ls)):
        if stop:
            worst = max(range(stop), key=margins[key].__getitem__)
            holdoff[key] = {
                "device": device.name, "max_drive_v": max(drive[key][:stop]),
                "min_margin_v": -margins[key][worst], "time_s": time[worst],
            }
        gates[key] = {
            "device": device.name,
            "drive_min_v": min(drive[key][start:], default=None),
            "drive_max_v": max(drive[key][start:], default=None),
            "vth_min_v": min(vth[key]), "vth_max_v": max(vth[key]),
        }

    summary = {}
    for kind in ("hs_off_ls_on", "ls_off_hs_on"):
        chosen = [e for e in edges if e["kind"] == kind]
        summary[f"{kind}/all"] = _summary(chosen)
        summary[f"{kind}/settled"] = _summary([e for e in chosen if e["settled_window"]])
    return {
        "devices": {"high": hs.name, "low": ls.name},
        "settled_from_s": settled_from,
        "total_overlap_s": _overlap(time, margins["hs"], margins["ls"]),
        "holdoff": holdoff, "gates": gates, "summary": summary, "edges": edges,
    }


def write_csv(report: Mapping, path) -> None:
    """Every edge of the record, one row each, in SI units."""
    columns = (
        "kind", "command_off_s", "command_on_s", "start_s", "stop_s",
        "settled_window", "gates_settled", "dead_time_s", "overlap_s", "overlap_incl_vgd_s",
        "q_c", "i_l_start_a", "i_l_stop_a", "q_hs_ch_c", "q_ls_ch_c", "q_l_c",
        "q_hs_junction_c", "q_ls_junction_c", "q_disp_c", "q_csw_c", "peak_disp_a",
        "peak_hs_ch_a", "peak_ls_ch_a", "sw_min_v", "sw_above_vin_max_v", "status",
    )
    with open(path, "w", newline="") as handle:
        writer = csv.DictWriter(handle, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(report["edges"])


def markdown(report: Mapping) -> list[str]:
    """Record section for one point."""
    out = [f"- switch pair: HS `{report['devices']['high']}`, LS `{report['devices']['low']}`; "
           f"settled window from {report['settled_from_s'] * 1e6:g} us",
           f"- total gate-overlap time over the whole record: "
           f"{report['total_overlap_s'] * 1e12:.3g} ps"]
    def fmt(value, scale=1.0, pattern=".3g"):
        return "n/a" if value is None else format(value * scale, pattern)

    def verdict(value):
        if value is None:
            return "unscored"
        return "meets" if value else "MISSES"

    for key in ("hs", "ls"):
        h, g = report["holdoff"].get(key), report["gates"][key]
        holdoff = (f"before the first command max on-drive {h['max_drive_v']:.3g} V "
                   f"(smallest margin to vth {h['min_margin_v']:.3g} V)" if h else
                   "hold-off unscored")
        out.append(
            f"- {key.upper()} `{g['device']}`, {holdoff}. Settled source-referenced "
            f"on-drive {fmt(g['drive_min_v'])}..{fmt(g['drive_max_v'])} V "
            f"(sign-normalised), vth {g['vth_min_v']:.3g}..{g['vth_max_v']:.3g} V")
    out += ["",
            "| Edge / phase | edges | worst Q (nC) | at (us) | ≤0.25 nC | worst overlap (ps) "
            "| zero overlap | overlap incl. VGD (ps) | dead time (ns) | incomplete |",
            "|---|---:|---:|---:|---|---:|---|---:|---|---:|"]
    for name, s in report["summary"].items():
        dead = ("n/a" if s["dead_time_min_s"] is None else
                f"{s['dead_time_min_s'] * 1e9:.2f}..{s['dead_time_max_s'] * 1e9:.2f}")
        out.append(
            f"| {name} | {s['edges']} | {fmt(s['worst_q_c'], 1e9, '.4g')} "
            f"| {fmt(s['worst_q_time_s'], 1e6, '.3f')} | {verdict(s['meets_q'])} "
            f"| {fmt(s['worst_overlap_s'], 1e12)} | {verdict(s['meets_overlap'])} "
            f"| {fmt(s['worst_overlap_incl_vgd_s'], 1e12)} | {dead} | {s['edges_not_settled']} |")
    incomplete = [edge for edge in report["edges"] if not edge["gates_settled"]]
    if incomplete:
        counts = Counter(edge["status"] for edge in incomplete)
        out += ["", "Incomplete transitions by status (" + ", ".join(
            f"`{status}` {count}" for status, count in sorted(counts.items())) + ")."]
    out += ["", "Currents into the SW node, integrated over the window of the last settled "
            "edge of each kind (pC; signs in `sim/harness/commutation.py`). "
            "`disp` is the remainder of the node balance "
            "`inductor + C_SW = HS channel - LS channel - HS junction + LS junction + disp`:", "",
            "| Edge | window (ns) | HS channel | LS channel | HS junction | LS junction "
            "| inductor | C_SW | disp (both) | peak disp (A) |",
            "|---|---:|" + "---:|" * 8]
    for name, s in report["summary"].items():
        e = s["representative"]
        if not name.endswith("/settled") or e is None:
            continue
        cells = [e[k] * 1e12 for k in (
            "q_hs_ch_c", "q_ls_ch_c", "q_hs_junction_c", "q_ls_junction_c",
            "q_l_c", "q_csw_c", "q_disp_c")]
        out.append(f"| {e['kind']} @ {e['command_off_s'] * 1e6:.3f} us "
                   f"| {(e['stop_s'] - e['start_s']) * 1e9:.1f} | "
                   + " | ".join(f"{c:.4g}" for c in cells) + f" | {e['peak_disp_a']:.3g} |")
    return out
