#!/usr/bin/env python3
"""Tables of one sizing-screen record from its retained scored results.

    report.py RESULTSDIR            # writes cases.csv and prints the tables

``RESULTSDIR`` holds ``width|dead|grid2.json.gz`` (``screen.py score`` output).
"""

from __future__ import annotations

import csv
import gzip
import json
import sys
from pathlib import Path

from cases import BIAS_NOMINAL, SELECTED, key

KINDS = ("hs_off_ls_on", "ls_off_hs_on")
MODELS = ("sg13_hv_nmos", "sg13_hv_pmos", "sg13_lv_nmos", "sg13_lv_pmos")


def load(path: Path) -> list[dict]:
    with gzip.open(path, "rt") as handle:
        return json.load(handle)


def model_of(results: list[dict]) -> dict:
    """Instance name -> model, from the design netlist."""
    design = Path(__file__).resolve().parents[2] / "design" / "buck_stage.spice"
    found = {}
    for line in design.read_text().splitlines():
        tokens = line.lower().split()
        if len(tokens) > 5 and tokens[5] in MODELS:
            found[tokens[0]] = tokens[5]
    return found


def table(head: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def ok(results):
    return [r for r in results if "failed" not in r]


def mw(value):
    return f"{value * 1e3:.2f}"


def rcond(r):
    hs, ls = r["switches"]["hs"]["ron_ohm"], r["switches"]["ls"]["ron_ohm"]
    return None if hs is None or ls is None else 0.4 * hs + 0.6 * ls


def worst_edge(r, field, pick=max):
    values = [e[field] for e in r["edges"].values() if e and e[field] is not None]
    return pick(values) if values else None


def violations(r):
    return sum(x["status"] == "violation" for x in r["stress"].values())


def name_of(case):
    return (f"{case['corner']}/{case['temp_c']:g} C/{case['vin']:.2f} V/"
            f"{case['load_a'] * 1e3:g} mA")


def width_table(results):
    rows, by = [], {r["case"]["id"]: r for r in results}
    for hs in sorted({r["case"]["w_hs_um"] for r in results}):
        for ls in sorted({r["case"]["w_ls_um"] for r in results}):
            row = [hs, ls]
            for tag in ("tt100", "tt250", "ss250"):
                r = by[f"w_{hs}_{ls}_{tag}"]
                row.append("no convergence" if "failed" in r else mw(r["p_loss_stage_w"]))
            r = by[f"w_{hs}_{ls}_ss250"]
            if "failed" in r:
                row += ["-", "-", "-"]
            else:
                row += [f"{r['switches']['hs']['ron_ohm']:.3f} / {r['switches']['ls']['ron_ohm']:.3f}",
                        f"{rcond(r):.3f}", f"{r['stress']['xhs']['VDS'][0]:.2f}"]
            rows.append(row)
    return table(["W HS (um)", "W LS (um)", "loss tt 100 mA (mW)", "loss tt 250 mA",
                  "loss ss/125/2.70 250 mA", "RON HS / LS at ss (ohm)",
                  "0.4 R_HS + 0.6 R_LS", "HS VDS min at ss (V)"], rows)


def dead_table(results):
    groups = {}
    for r in results:
        groups.setdefault((r["case"]["dt_hl_ns"], r["case"]["dt_lh_ns"]), []).append(r)
    rows = []
    for pair, group in sorted(groups.items()):
        good = ok(group)
        loss = {r["case"]["id"].rsplit("_", 1)[1]: r["p_loss_stage_w"] for r in good}
        dead = {k: min(r["edges"][k]["dead_min_s"] for r in good
                       if r["edges"][k] and r["edges"][k]["dead_min_s"] is not None)
                for k in KINDS}
        rows.append([
            f"{pair[0]:g}", f"{pair[1]:g}", len(group) - len(good),
            f"{dead[KINDS[0]] * 1e9:.2f} / {dead[KINDS[1]] * 1e9:.2f}",
            f"{max(r['edges_all']['worst_overlap_s'] for r in good) * 1e12:.0f}",
            f"{max(r['edges_all']['worst_q_c'] for r in good) * 1e9:.4f}",
            mw(loss["tt100"]), mw(loss["ss250"]),
        ])
    return table(["HS-off to LS-on cmd (ns)", "LS-off to HS-on cmd (ns)", "failed cases",
                  "min realized dead time HS-off / LS-off (ns)", "worst overlap (ps)",
                  "worst charge (nC)", "loss tt 100 mA (mW)", "loss ss 250 mA"], rows)


def extremes(results, quantity, models, sign):
    """Worst signed (sign=-1 min, +1 max) value of one terminal quantity."""
    best = None
    for r in ok(results):
        for device, entry in r["stress"].items():
            if models[device] is None:
                continue
            low, t_low, high, t_high = entry[quantity]
            value, when = (low, t_low) if sign < 0 else (high, t_high)
            if best is None or sign * value > sign * best[0]:
                best = (value, when, device, r["case"])
    return best


def stress_tables(results, models):
    out, rows = [], []
    for model in MODELS:
        chosen = {d: (m if m == model else None) for d, m in models.items()}
        peak = max(((e["peak_vgs_v"], e["peak_time_s"], d, r["case"], e["limit_v"])
                    for r in ok(results) for d, e in r["stress"].items() if chosen[d]),
                   key=lambda item: item[0])
        value, when, device, case, limit = peak
        statuses = [e["status"] for r in ok(results) for d, e in r["stress"].items() if chosen[d]]
        rows.append([model, f"{value:.3f}", f"{limit:.2f}", f"{limit - value:.3f}", device,
                     name_of(case), case["id"], f"{when * 1e9:.2f}",
                     " / ".join(f"{statuses.count(s)} {s}"
                                for s in ("pass", "unqualified", "violation"))])
    out.append(table(["model", "peak abs VGS (V)", "screen (V)", "margin (V)", "device", "case",
                      "case id", "time (ns)", "device-cases by VGS status"], rows))
    rows = []
    for model in MODELS:
        chosen = {d: (m if m == model else None) for d, m in models.items()}
        for quantity in ("VGD", "VDS", "VBS", "VDB"):
            for sign in (-1, 1):
                value, when, device, case = extremes(results, quantity, chosen, sign)
                rows.append([model, quantity, "min" if sign < 0 else "max", f"{value:.3f}",
                             device, case["id"], f"{when * 1e9:.2f}", "none: unqualified"])
    out.append(table(["model", "quantity", "side", "value (V)", "device", "case id",
                      "time (ns)", "rating / margin"], rows))
    rows = []
    for side in ("drain", "source"):
        for model in MODELS:
            peak = max(((e[f"j_{side}"], d, r["case"]) for r in ok(results)
                        for d, e in r["stress"].items() if models[d] == model),
                       key=lambda item: item[0][0])
            (amps, when, width, charge), device, case = peak
            rows.append([model, side, f"{amps * 1e3:.3f}", f"{width * 1e9:.3f}",
                         f"{charge * 1e12:.3f}", device, case["id"], f"{when * 1e9:.2f}"])
    out.append(table(["model", "junction", "peak (mA)", "longest pulse at that device (ns)",
                      "largest pulse charge (pC)", "device", "case id", "time (ns)"], rows))
    return out


def edge_table(results):
    rows = []
    for kind in KINDS:
        for field, unit, scale in (("q_c", "nC", 1e9), ("overlap_s", "ps", 1e12),
                                   ("overlap_incl_vgd_s", "ps", 1e12)):
            r = max((r for r in ok(results) if r["edges"][kind]), key=lambda r: r["edges"][kind][field])
            value = r["edges"][kind][field] * scale
            limit = {"q_c": "0.25", "overlap_s": "0", "overlap_incl_vgd_s": "(not a criterion)"}[field]
            rows.append([kind, field, f"{value:.4f} {unit}", limit, "xhs/xls", r["case"]["id"],
                         f"{r['edges'][kind]['q_time_s'] * 1e9:.1f}" if field == "q_c" else "-"])
    return table(["edge", "quantity", "worst", "proposed limit", "devices", "case id",
                  "time of that edge (ns)"], rows)


def load_table(results):
    rows = []
    for load_a in sorted({r["case"]["load_a"] for r in results}):
        chosen = [r for r in ok(results) if r["case"]["load_a"] == load_a]
        total = sum(r["case"]["load_a"] == load_a for r in results)

        def span(fn, fmt):
            values = [v for v in map(fn, chosen) if v is not None]
            return f"{min(values):{fmt}} to {max(values):{fmt}}" if values else "-"

        rows.append([
            f"{load_a * 1e3:g}", f"{len(chosen)}/{total}",
            span(lambda r: r["case"]["duty"], ".4f"),
            span(lambda r: r["vout_equiv_v"], ".4f"),
            span(lambda r: r["p_loss_stage_w"] * 1e3, ".2f"),
            span(lambda r: r["p_cond_w"] * 1e3, ".2f"),
            span(lambda r: r["p_dead_w"] * 1e3, ".2f"),
            span(lambda r: r["p_switching_other_w"] * 1e3, ".2f"),
            span(lambda r: r["p_bias_w"] * 1e3, ".2f"),
            span(lambda r: r["switches"]["hs"]["ron_ohm"], ".3f"),
            span(lambda r: r["switches"]["ls"]["ron_ohm"], ".3f"),
            span(lambda r: r["switches"]["hs"]["gate_charge_c"] * 1e12, ".0f"),
            span(lambda r: r["switches"]["ls"]["gate_charge_c"] * 1e12, ".0f"),
        ])
    return table(["load (mA)", "cases scored", "duty", "VOUT equivalent (V)", "stage loss (mW)",
                  "conduction (mW)", "dead-time reverse (mW)", "switching and remainder (mW)",
                  "bias rails (mW)", "RON HS (ohm)", "RON LS (ohm)", "Qg HS (pC)", "Qg LS (pC)"], rows)


def write_csv(results, path):
    with open(path, "w", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow([
            "id", "corner", "temp_c", "vin_v", "load_a", "duty", *BIAS_NOMINAL, "status",
            "vout_equiv_v", "vin_pins_min_v", "vin_pins_max_v", "p_in_w", "p_out_sw_w",
            "p_bias_w", "p_loss_stage_w", "p_cond_w", "p_dead_w", "p_switching_other_w",
            "efficiency", "p_in_half_difference_w", "ron_hs_ohm", "ron_ls_ohm", "qg_hs_c",
            "qg_ls_c", "worst_q_c", "worst_overlap_s", "vgs_violations", "deck_sha256"])
        for r in results:
            c = r["case"]
            head = [c["id"], c["corner"], c["temp_c"], c["vin"], c["load_a"], c["duty"],
                    *(c[k] for k in BIAS_NOMINAL)]
            if "failed" in r:
                writer.writerow(head + [f"failed: {r['failed']}"] + [""] * 20 + [r["deck_sha256"]])
                continue
            writer.writerow(head + [
                "scored", r["vout_equiv_v"], *r["vin_pins_v"], r["p_in_w"], r["p_out_sw_w"],
                r["p_bias_w"], r["p_loss_stage_w"], r["p_cond_w"], r["p_dead_w"],
                r["p_switching_other_w"], r["efficiency"], r["p_in_half_difference_w"],
                r["switches"]["hs"]["ron_ohm"], r["switches"]["ls"]["ron_ohm"],
                r["switches"]["hs"]["gate_charge_c"], r["switches"]["ls"]["gate_charge_c"],
                r["edges_all"]["worst_q_c"], r["edges_all"]["worst_overlap_s"], violations(r),
                r["deck_sha256"]])


def main(folder: Path) -> None:
    width, dead, grid = (load(folder / f"{n}.json.gz") for n in ("width", "dead", "grid2"))
    nominal = [r for r in grid if r["case"]["id"].startswith("g_")]
    bias = [r for r in grid if r["case"]["id"].startswith("bias_")]
    models = model_of(grid)
    write_csv(grid, folder / "cases.csv")

    print("## Width sweep\n")
    print(width_table(width))
    print("## Dead-time sweep\n")
    print(f"At W = {SELECTED['w_hs_um']} / {SELECTED['w_ls_um']} um, seven cases per pair.\n")
    print(dead_table(dead))
    print(f"## Grid: {len(ok(nominal))} of {len(nominal)} PVT/load cases scored\n")
    for r in nominal:
        if "failed" in r:
            print(f"- FAILED `{r['case']['id']}`: {r['failed']}")
    print(load_table(nominal))
    count = sum(violations(r) for r in ok(nominal))
    print(f"`|VGS|` screen violations: {count}.\n")
    print("### Edges\n")
    print(edge_table(nominal))
    over = [r for r in ok(nominal) if r["edges_all"]["worst_overlap_s"] > 0
            or r["edges_all"]["worst_q_c"] > 0.25e-9]
    print(f"Cases with any gate overlap or an edge above 0.25 nC: {len(over)}.\n")
    print("### Stress\n")
    print("\n".join(stress_tables(nominal, models)))
    ref = next(r for r in nominal if key(r["case"]) == ("tt", 27.0, 3.0, 0.1))
    print("### Reference point: TT, 27 C, 3.00 V, 1.20 V, 100 mA\n")
    total = ref["p_loss_stage_w"] + ref["p_dcr_w"]
    print(table(["quantity", "value", "proposed allocation"], [
        ["switch conduction (mW)", mw(ref["p_cond_w"]), "4"],
        ["0.4 R_HS + 0.6 R_LS (ohm)", f"{rcond(ref):.3f}", "<= 0.40"],
        ["dead-time reverse conduction (mW)", mw(ref["p_dead_w"]), "-"],
        ["switching and remainder (mW)", mw(ref["p_switching_other_w"]), "-"],
        ["bias rails, at rail voltage (mW)", mw(ref["p_bias_w"]), "-"],
        ["bias rails, if each is an LDO from VIN (mW)",
         mw(sum(abs(b["i_a"]) for b in ref["bias"].values()) * ref["case"]["vin"]), "-"],
        ["inductor DCR, calculated (mW)", mw(ref["p_dcr_w"]), "-"],
        ["total of the above (mW)", mw(total), "19.53 at 86 %, 13.33 at 90 %"],
        ["power ratio (no core loss, ESR or layout)", f"{ref['efficiency'] * 100:.2f} %",
         ">= 86 %"],
    ]))
    worst_r = max((r for r in ok(nominal) if rcond(r) is not None), key=rcond)
    print(f"Largest 0.4 R_HS + 0.6 R_LS on the grid: {rcond(worst_r):.3f} ohm "
          f"(`{worst_r['case']['id']}`).\n")
    heavy = [r["case"]["id"] for r in nominal if r["case"]["load_a"] == 0.25]
    print(f"250 mA case identifiers for milestone D: `g_<corner>_<temp>_<vin>_250`, "
          f"{len(heavy)} cases, stimulus and duty in `cases.csv`.\n")

    print(f"## Bias extremes: {len(ok(bias))} of {len(bias)} cases scored\n")
    base = {key(r["case"]): r for r in ok(nominal)}
    rows = []
    for tag in sorted({r["case"]["id"].split("_")[1] for r in bias}):
        group = [r for r in ok(bias) if r["case"]["id"].split("_")[1] == tag]
        ref = base[key(group[0]["case"])]

        def span(fn, scale, fmt):
            values = [fn(r) * scale for r in group]
            return f"{fn(ref) * scale:{fmt}} ({min(values):{fmt}} to {max(values):{fmt}})"

        rows.append([
            tag, len(group), span(lambda r: r["p_loss_stage_w"], 1e3, ".2f"),
            span(lambda r: r["vout_equiv_v"], 1, ".4f"),
            span(lambda r: r["edges_all"]["worst_q_c"], 1e9, ".4f"),
            f"{max(r['edges_all']['worst_overlap_s'] for r in group) * 1e12:.0f}",
            f"{max(e['peak_vgs_v'] for r in group for d, e in r['stress'].items() if models[d].startswith('sg13_hv')):.3f}",
            sum(violations(r) for r in group)])
    print("Each cell: nominal-bias value (range over the 16 extremes).\n")
    print(table(["point", "cases", "stage loss (mW)", "VOUT equivalent (V)", "worst charge (nC)",
                 "worst overlap (ps)", "largest HV abs VGS (V)", "VGS violations"], rows))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
