"""Terminal-voltage and body-diode monitors on every SG13G2 MOS device.

BLOCK-SPECIFIC LAYER on the generic core. The waveform export follows the
approach of 2AMLogic/sg13g2-charge-pump's ``waveform.py``. The rules and what
they do not cover are recorded in ``spec/device-limits.md``.

At every accepted transient timestep, for every device:

- signed ``VGS``, ``VGD``, ``VDS``, ``VBS`` and drain-to-body ``VDB``
  (``VXY = V(X) - V(Y)``, netlist terminal names);
- the drain-body and source-body junction currents (positive = forward), with
  the forward-bias time, pulse count, charge and repetition rate.

Only ``VGS`` has a published rule (:data:`RULES`). Its status per device is
``pass`` (within the limit, normal polarity, at the rated temperature and gate
length), ``violation``, or ``unqualified``. Every other quantity is measured
and reported ``unqualified``: IHP publishes no rating, so it is never a pass.
A magnitude above the ``VGS`` limit is a violation in either polarity and at
any temperature or length (a rejection screen).

Junction currents are PSP103's ``ijs`` / ``ijd``. The model swaps its internal
drain and source when the type-normalised VDS is negative, so the pair is
mapped back to netlist terminals sample by sample. They are quasi-static diode
currents: no displacement charge, minority-carrier storage or substrate
injection is modelled.

A testbench whose circuit instantiates an SG13G2 MOSFET is checked
automatically -- there is no per-testbench device list that could leave one
out. Everything the check cannot see is refused rather than skipped, and a
refused point is a failed point:

- a MOSFET inside a ``.subckt`` (terminal nodes are not resolved through
  hierarchy), or instantiated other than as
  ``X<name> d g s b sg13_{hv,lv}_{n,p}mos``;
- ``analyses`` other than exactly one ``tran`` from t = 0 (``meas`` / ``let``
  may accompany it);
- the ``interp`` option, which would replace the solver's timesteps;
- waveforms that are missing, malformed, nonfinite or end before the planned
  stop time.

Samples are the solver's own accepted timesteps; an excursion narrower than
the step between two of them is not seen, so bound it with the ``tran``
statement's ``tmax``.
"""

from __future__ import annotations

import math
import re
from array import array
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

from .testbench import _logical_lines, directive_kind


@dataclass(frozen=True)
class Rule:
    """A published ``VGS`` rule and the conditions it is stated at."""

    rule_id: str
    limit_v: float
    temp_c: float
    min_l_m: float | None  # None: the source states no gate-length condition


#: IHP SG13G2 process specification Rev. 1.2, section headings 2.1, 2.2, 2.4, 2.5.
RULES: dict[str, Rule] = {
    "sg13_hv_nmos": Rule("IHP-PS1.2-2.4-VGS", 3.3, 27.0, 0.6e-6),
    "sg13_hv_pmos": Rule("IHP-PS1.2-2.5-VGS", 3.3, 27.0, 0.5e-6),
    "sg13_lv_nmos": Rule("IHP-PS1.2-2.1-VGS", 1.65, 125.0, None),
    "sg13_lv_pmos": Rule("IHP-PS1.2-2.2-VGS", 1.65, 125.0, None),
}

#: |VGS| magnitude screen in volts per device model. Equality is within rating.
LIMITS_V: dict[str, float] = {model: rule.limit_v for model, rule in RULES.items()}

#: Signed voltages reported per device, as (positive, negative) terminals.
QUANTITIES = {"VGS": ("g", "s"), "VGD": ("g", "d"), "VDS": ("d", "s"),
              "VBS": ("b", "s"), "VDB": ("d", "b")}

#: Opposite-polarity VGS smaller than this is solver noise, not an excursion.
NOISE_V = 1e-3

#: A junction counts as forward-biased above this. A reporting threshold for
#: pulse width and count, NOT a limit: peaks and total charge ignore it.
FORWARD_V = 0.3

GROUND = ("0", "gnd")

_MOS_TOKEN = re.compile(r"sg13(?:g2)?_\w*mos\w*")
_NODE = re.compile(r"\w+")
_NUMBER = re.compile(r"([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)(meg|[tgkmunpfa])?")
_SCALE = {None: 1.0, "t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3,
          "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15, "a": 1e-18}
#: Commands that may accompany the ``tran``: neither can run another transient.
_PASSIVE = ("meas", "measure", "let")


class StressError(ValueError):
    """The stress check cannot be carried out."""


@dataclass(frozen=True)
class Device:
    name: str
    model: str
    drain: str
    gate: str
    source: str
    bulk: str
    #: Total gate width, gate length and multiplier; None when the card does
    #: not give a plain number (the geometry condition is then unverified).
    w_m: float | None = None
    l_m: float | None = None
    mult: float | None = 1.0
    #: A ``trise`` on the card moves the device off the point's temperature.
    trise: bool = False

    @property
    def limit_v(self) -> float:
        return LIMITS_V[self.model]

    def junction_vectors(self) -> tuple[str, str]:
        """ngspice names of PSP's (ijs, ijd) for this wrapper instance."""
        base = f"@n.{self.name}.n{self.model}"
        return f"{base}[ijs]", f"{base}[ijd]"


def _number(text: str) -> float | None:
    match = _NUMBER.fullmatch(text.strip("'{}").lower())
    return float(match[1]) * _SCALE[match[2]] if match else None


def devices(circuit: str) -> list[Device]:
    """Every SG13G2 MOSFET the circuit text instantiates."""
    found: list[Device] = []
    depth = 0
    for _, card in _logical_lines(circuit):
        tokens = card.lower().split()
        if not tokens:
            continue
        kind = directive_kind(tokens[0])
        if kind == ".subckt":
            depth += 1
        elif kind == ".ends":
            depth -= 1
        if not any(_MOS_TOKEN.fullmatch(t) for t in tokens):
            continue
        if (depth or not tokens[0].startswith("x") or len(tokens) < 6
                or tokens[5] not in RULES):
            raise StressError(
                f"cannot check MOS card {card!r}: only a top-level "
                f"'X<name> d g s b <model>' with model in {', '.join(RULES)} is supported")
        nodes = tokens[1:5]
        if not all(_NODE.fullmatch(n) for n in nodes):
            raise StressError(f"cannot save the terminal nodes of {card!r}")
        params = dict(re.findall(r"(\w+)\s*=\s*('[^']*'|\{[^}]*\}|\S+)",
                                 " ".join(tokens[6:])))
        found.append(Device(
            tokens[0], tokens[5], *nodes,
            w_m=_number(params.get("w", "")), l_m=_number(params.get("l", "")),
            mult=_number(params.get("m", "1")), trise="trise" in params))
    return found


def _time(text: str) -> float:
    value = _number(text)
    if value is None:
        raise StressError(f"cannot read {text!r} as a time")
    return value


def stop_time(analyses: Sequence[str], options: Sequence[str] = (), circuit: str = "") -> float:
    """The planned stop time of the one transient the deck runs."""
    cards = [c for _, c in _logical_lines(circuit) if c.lower().startswith(".opt")]
    if any(re.search(r"\binterp\b", text, re.IGNORECASE) for text in [*analyses, *options, *cards]):
        raise StressError("the 'interp' option would replace the solver's timesteps")
    trans = []
    for command in (c.strip() for a in analyses for c in re.split(r"[;\n]", a)):
        word = command.split()[0].lower() if command else ""
        if word == "tran":
            trans.append(command)
        elif word and word not in _PASSIVE:
            raise StressError(f"analysis {command!r}: only one 'tran' (plus meas/let) can be checked")
    if len(trans) != 1:
        raise StressError(f"exactly one 'tran' analysis is required to check stress, got {len(trans)}")
    args = [w for w in trans[0].split()[1:] if w.lower() != "uic"]
    if len(args) < 2 or (len(args) > 2 and _time(args[2]) != 0):
        raise StressError(f"{trans[0]!r}: need 'tran tstep tstop [0 [tmax]]'")
    return _time(args[1])


def _extremes(time: Sequence[float], values: Sequence[float]) -> dict:
    low, high = min(values), max(values)
    return {"min_v": low, "min_time_s": time[values.index(low)],
            "max_v": high, "max_time_s": time[values.index(high)]}


def _judge_vgs(device: Device, extremes: Mapping[str, float], temp_c: float | None) -> dict:
    """Status of the one quantity that has a published rule."""
    rule = RULES[device.model]
    sign = 1 if "nmos" in device.model else -1
    result = {"rule": rule.rule_id, "limit_v": rule.limit_v}
    low, high = extremes["min_v"], extremes["max_v"]
    if max(abs(low), abs(high)) > rule.limit_v:
        return {**result, "status": "violation"}
    reasons = []
    if (-low if sign > 0 else high) > NOISE_V:
        reasons.append("opposite-polarity VGS has no rating")
    if temp_c is None or device.trise or abs(temp_c - rule.temp_c) > 1e-6:
        reasons.append(f"rated at {rule.temp_c:g} C only")
    if rule.min_l_m is not None:
        if device.l_m is None:
            reasons.append("gate length not readable from the netlist")
        elif device.l_m < rule.min_l_m * (1 - 1e-9):
            reasons.append(f"rated for L >= {rule.min_l_m * 1e6:g} um only")
    if reasons:
        return {**result, "status": "unqualified", "reason": "; ".join(reasons)}
    return {**result, "status": "pass"}


def _junction(time: Sequence[float], bias: Sequence[float], current: Sequence[float]) -> dict:
    """Forward conduction of one junction; ``bias`` is anode minus cathode."""
    peak = max(current)
    peak_bias = max(bias)
    forward = [max(i, 0.0) for i in current]
    steps = [(forward[k] + forward[k + 1]) / 2 * (time[k + 1] - time[k])
             for k in range(len(time) - 1)]
    pulses: list[dict] = []
    start = None
    if peak_bias > FORWARD_V:
        for k, volts in enumerate(chain(bias, (-math.inf,))):
            if volts > FORWARD_V and start is None:
                start = k
            elif volts <= FORWARD_V and start is not None:
                # Edges are resolved to the neighbouring samples (upper bound).
                first, last = max(start - 1, 0), min(k, len(time) - 1)
                pulses.append({"start_s": time[first], "width_s": time[last] - time[first],
                               "charge_c": sum(steps[first:last])})
                start = None
    span = pulses[-1]["start_s"] - pulses[0]["start_s"] if len(pulses) > 1 else 0.0
    return {
        "status": "unqualified",
        "peak_forward_v": peak_bias,
        "peak_a": max(peak, 0.0), "peak_time_s": time[current.index(peak)],
        "charge_c": sum(steps),
        "pulses": len(pulses),
        "max_width_s": max((p["width_s"] for p in pulses), default=0.0),
        "forward_time_s": sum(p["width_s"] for p in pulses),
        "max_pulse_charge_c": max((p["charge_c"] for p in pulses), default=0.0),
        "repetition_hz": (len(pulses) - 1) / span if span else None,
    }


def check(found: Sequence[Device], time: Sequence[float],
          voltages: Mapping[str, Sequence[float]],
          currents: Mapping[str, Sequence[float]] | None = None,
          temp_c: float | None = None) -> list[dict]:
    """Every monitor on every sample. ``voltages`` holds one series per
    non-ground node and ``currents`` one per :meth:`Device.junction_vectors`
    name, aligned with ``time``. Without ``currents`` the junctions are
    reported as not measured; without ``temp_c`` no temperature condition is
    met."""
    if not time:
        raise StressError("no samples")

    def series(device, source, name, what):
        values = source.get(name)
        if values is None or len(values) != len(time):
            raise StressError(f"{device.name}: no complete waveform for {what} {name!r}")
        if not all(map(math.isfinite, values)):
            raise StressError(f"{device.name}: nonfinite {what} {name!r}")
        return values

    results = []
    for device in found:
        v = {}
        for key, node in zip("dgsb", (device.drain, device.gate, device.source, device.bulk)):
            v[key] = [0.0] * len(time) if node in GROUND else series(device, voltages, node, "node")
        signed = {name: [a - b for a, b in zip(v[p], v[n])]
                  for name, (p, n) in QUANTITIES.items()}
        quantities = {name: {**_extremes(time, values), "status": "unqualified"}
                      for name, values in signed.items()}
        vgs = quantities["VGS"]
        vgs.update(_judge_vgs(device, vgs, temp_c))
        peak, peak_time = max((abs(vgs["min_v"]), -vgs["min_time_s"]),
                              (abs(vgs["max_v"]), -vgs["max_time_s"]))
        violation = vgs["status"] == "violation"
        result = {
            "device": device.name, "model": device.model,
            "w_m": device.w_m, "l_m": device.l_m, "mult": device.mult, "temp_c": temp_c,
            "limit_v": device.limit_v, "peak_v": peak, "time_s": -peak_time,
            "violation": violation,
            "rule": RULES[device.model].rule_id,
            "quantities": quantities,
        }
        if currents is not None:
            ijs, ijd = (series(device, currents, n, "junction current")
                        for n in device.junction_vectors())
            sign = 1 if "nmos" in device.model else -1
            swapped = [sign * x < 0 for x in signed["VDS"]]  # model's D/S are exchanged
            drain = [s if swap else d for s, d, swap in zip(ijs, ijd, swapped)]
            source = [d if swap else s for s, d, swap in zip(ijs, ijd, swapped)]
            result["junctions"] = {
                "drain": _junction(time, [-sign * x for x in signed["VDB"]], drain),
                "source": _junction(time, [sign * x for x in signed["VBS"]], source),
            }
            width = device.w_m * device.mult if device.w_m and device.mult else None
            for junction in result["junctions"].values():
                junction["peak_a_per_um_width"] = (
                    junction["peak_a"] / (width * 1e6) if width else None)
        results.append(result)
    return results


def _read_binary(handle, names: Sequence[str]) -> list[array]:
    """Read ngspice's real transient raw file, in native doubles, one row per step."""
    header = {}
    for line in handle:
        if line.strip() == b"Variables:":
            break
        key, value = line.decode("ascii").strip().split(":", 1)
        header[key] = value.strip()
    width = len(names) + 1
    points = int(header["No. Points"])
    if (header["Plotname"] != "Transient Analysis" or header["Flags"] != "real"
            or int(header["No. Variables"]) != width or points <= 0):
        raise ValueError("unexpected binary waveform dimensions or type")
    for index, name in enumerate(("time", *names)):
        number, vector, _ = handle.readline().decode("ascii").lower().split()
        # ngspice labels internal PSP vectors as currents or voltages.
        if name.startswith("@") and vector.startswith(("i(@", "v(@")) and vector.endswith(")"):
            vector = vector[2:-1]
        elif name != "time" and not name.startswith(("v(", "i(")):
            name = f"v({name})"
        if int(number) != index or vector != name:
            raise ValueError(f"unexpected vector {vector!r} at column {index}, expected {name!r}")
    if handle.readline().strip() != b"Binary:":
        raise ValueError("missing binary data")
    columns = [array("d") for _ in range(width)]
    for offset in range(0, points, 8192):
        rows = array("d")
        rows.fromfile(handle, min(8192, points - offset) * width)
        for index, column in enumerate(columns):
            column.extend(rows[index::width])
    if handle.read(1):
        raise ValueError("extra binary waveform data")
    return columns


def _read_wrdata(handle, names: Sequence[str]) -> list[array]:
    """Read (scale, value) pairs, checking every scale against the time column."""
    columns = [array("d") for _ in range(len(names) + 1)]
    for line in handle:
        if not line.strip():
            continue
        row = line.split()
        if len(row) != 2 * len(columns):
            raise ValueError("wrong column count")
        scales = {row[1], *row[0::2]}
        if len(scales) != 1 and len({float(scale) for scale in scales}) != 1:
            raise ValueError("inconsistent time scales")
        for column, value in zip(columns, row[1::2]):
            column.append(float(value))
    return columns


def read_wave(path: Path, names: Sequence[str]) -> tuple[array, dict[str, array]]:
    """Read packed columns from binary ``write`` or text ``wrdata`` output."""
    try:
        with path.open("rb") as handle:
            if handle.peek(6).startswith(b"Title:"):
                columns = _read_binary(handle, names)
            else:
                columns = _read_wrdata(handle, names)
    except (OSError, ValueError, KeyError, EOFError) as exc:
        raise StressError(f"cannot read waveform {path.name}: {exc}") from exc
    if not columns[0] or not all(map(math.isfinite, columns[0])):
        raise StressError(f"waveform {path.name} has missing or nonfinite time samples")
    if any(a >= b for a, b in zip(columns[0], columns[0][1:])):
        raise StressError(f"waveform {path.name} has non-increasing time samples")
    return columns[0], dict(zip(names, columns[1:]))


@dataclass(frozen=True)
class Plan:
    """What one deck must save, decided before it is composed."""

    devices: tuple[Device, ...] = ()
    nodes: tuple[str, ...] = ()
    export_lines: tuple[str, ...] = ()
    stop_time_s: float = 0.0
    problem: str = ""
    #: Control lines that must run before the analysis.
    save_lines: tuple[str, ...] = ()
    #: Extra exported vectors, for a consumer of the same waveform
    #: (:mod:`commutation`).
    probes: tuple[str, ...] = ()

    @property
    def applicable(self) -> bool:
        return bool(self.devices or self.problem)

    @property
    def current_names(self) -> tuple[str, ...]:
        return tuple(n for d in self.devices for n in d.junction_vectors())

    def score(self, wave: Path, temp_c: float | None = None,
              analyze=None, key: str = "") -> dict:
        """``analyze(time, series)``, when given, reads the same samples and
        its result lands under ``key``."""
        if self.problem:
            raise StressError(self.problem)
        time, series = read_wave(wave, (*self.nodes, *self.current_names, *self.probes))
        if time[-1] < self.stop_time_s * (1 - 1e-6):
            raise StressError(f"waveform ends at {time[-1]:g} s, before the "
                              f"planned {self.stop_time_s:g} s")
        for name in self.probes:
            if not all(map(math.isfinite, series[name])):
                raise StressError(f"{wave.name}: nonfinite probe {name!r}")
        report = {"samples": len(time), "duration_s": time[-1],
                  "devices": check(self.devices, time, series, series, temp_c)}
        if analyze is not None:
            report[key] = analyze(time, series)
        return report


def plan(circuit: str, analyses: Sequence[str], options: Sequence[str], wave_name: str,
         probes=None) -> Plan:
    """Plan the check; ``wave_name`` is a bare file name (``wrdata`` cannot
    quote a path) that ngspice writes into its working directory."""
    try:
        found = tuple(devices(circuit))
        if not found:
            return Plan()
        stop = stop_time(analyses, options, circuit)
    except StressError as exc:
        return Plan(problem=str(exc))
    nodes = tuple(sorted(
        {n for d in found for n in (d.drain, d.gate, d.source, d.bulk)} - set(GROUND)))
    currents = [n for d in found for n in d.junction_vectors()]
    try:
        extra = tuple(probes(found)) if probes is not None else ()
    except ValueError as exc:
        return Plan(problem=str(exc))
    vectors = " ".join(["time", *(f"v({n})" for n in nodes), *currents, *extra])
    # One 'save' per device keeps the lines short; 'all' keeps the node
    # voltages and branch currents the measurements use.
    save = ("save all", *(f"save {' '.join(d.junction_vectors())}" for d in found),
            *(f"save {v}" for v in extra if v.startswith("@")))
    # A switching run exports hundreds of millions of values. Keep the solver's
    # doubles and a single time scale instead of formatting each pair as text.
    export = ("setplot tran1", f"wrdata {wave_name} {vectors}")
    if extra:
        export = ("setplot tran1", "set filetype=binary", f"write {wave_name} {vectors}")
    return Plan(found, nodes, export, stop,
                save_lines=save, probes=extra)
