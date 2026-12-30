# sg13g2-buck

A synchronous buck DC-DC converter on the [IHP SG13G2](https://github.com/IHP-GmbH/IHP-Open-PDK) open PDK,
designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow — xschem + ngspice, with layout, DRC, and LVS through klayout-tools.

It steps a 2.7 V–3.3 V on-chip high-voltage supply down to a regulated 1.2 V low-voltage core rail using integrated high-side and low-side CMOS power switches, dead-time gate drive, and PWM/PFM feedback control with an off-chip inductor and output capacitor.

## Status

```
Area (measured, post-layout): not yet measured
Design stage: spec
```

<!-- The two fields above are correct as they stand for a repo where nothing is
     built yet, so there is nothing to fill in here — only to keep current. They
     are a fixed-location summary a chip-level integrator reads without parsing
     the prose below, so the keys, their spelling, and their order do not change.

     Area (measured, post-layout): the as-built area of a DRC-clean,
     LVS-matched layout, as a number with units (e.g. 1.059 mm²), taken from
     this repo's own committed measurement. Never a target, a plan, or an
     estimate — the ratified bound is the AREA row of the target-specification
     table below. Until a layout exists, the literal "not yet measured".

     Design stage: exactly one token, from this ladder, in order —
     spec | schematic-sim | layout-DRC-LVS-clean | extracted-verified | silicon
     — describing what this repo has produced and recorded evidence for, never
     what it is aiming at. One token; not a range, not a hedge, not prose. -->

**Just opened, specification phase.** Nothing is designed yet, nothing has been
taped out, and nothing has been measured.

**What does not exist yet:** no schematic, no converter testbench or simulation, no layout. `sim/` holds only a [model smoke bench](sim/README.md) showing that the SG13G2 HV/LV MOS and MiM models run through `sim/harness/`, with a gate-to-source stress check.

**Not being built yet, and what it waits on:**

- **Upper input voltage and gate-drive swing.** The sibling blocks ([`gf180-buck`](https://github.com/2AMLogic/gf180-buck) and [`sky130-buck`](https://github.com/2AMLogic/sky130-buck)) use 5 V power FETs across 3.0–5.5 V, whereas IHP SG13G2 stops at 3.3 V gate-to-source on `sg13_hv_nmos` / `sg13_hv_pmos` (3.3 V + 10 % = 3.63 V already exceeds the 3.3 V gate rating). Issue #1 settles the rated `VIN` ceiling and clamped gate-drive topology.
- **Reference and error amplifier.** Feedback and comparators reuse [`sg13g2-bandgap`](https://github.com/2AMLogic/sg13g2-bandgap), [`sg13g2-opamp`](https://github.com/2AMLogic/sg13g2-opamp), and [`sg13g2-comparator`](https://github.com/2AMLogic/sg13g2-comparator) once loop compensation is sized.
- **Power-stage layout and electromigration signoff.** Waits for a switching power stage that passes transient terminal-stress and shoot-through checks.

## Built agent-native

Every specification, decision record, testbench, and line of documentation in
this repo is produced by AI agents working from a ratified spec and an
append-only evidence trail — not human-authored work that agents merely
assisted with. Verification is the product: every claim traces to a recorded
result. Where the agents hit friction with the open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction gets
filed as a public issue against the tool itself, so the fix benefits everyone
using IHP SG13G2, not just this repo.

## Target specification (DRAFT — engineering to ratify, see issue #1)

| Parameter | Target | Stretch |
|---|---|---|
| Input supply (`VIN`) | OPEN. Draft bracket 2.7 V – 3.3 V (−40 °C to 125 °C); `3.3 V + 10 %` exceeds `sg13_hv` 3.3 V `VGS` limit unless gate swing is clamped | — |
| Regulated output (`VOUT`) | 1.20 V ± 3 % across line, load and temperature (divider-adjustable 0.9 V – 1.8 V) | ± 2 % with trimmed reference |
| Continuous load current (`IOUT`) | 0 – 250 mA (PFM pulse-skipping at light load, voltage-mode PWM in CCM) | 500 mA |
| Switching frequency (`FSW`) | 2.0 MHz ± 15 % over PVT with one-time room-temperature trim | 4.0 MHz ± 15 % |
| Peak conversion efficiency | OPEN. Sibling target ≥ 86 % at 100 mA including bond-wire and extracted power-metal loss (re-derive at 3.0 V → 1.2 V) | ≥ 90 % |
| CCM output ripple (`VRIP`) | ≤ 20 mVpp at 1.2 V with external L/C filter across rated corners | ≤ 15 mVpp |
| Dead time and shoot-through | Zero gate overlap across PVT; direct shoot-through charge ≤ 0.25 nC per switching edge | — |
| Device terminal SOA | `|VGS| ≤ 3.3 V` (`sg13_hv`, L ≥ 0.6 µm NMOS / 0.5 µm PMOS) and `|VGS| ≤ 1.65 V` (`sg13_lv`) at every transient instant including SW ringing | — |
| Quiescent / shutdown current | OPEN. Sibling values ≤ 60 µA no-load PFM, ≤ 1 µA shutdown at 27 °C | ≤ 25 µA PFM |
| Macro area (incl. power switches) | OPEN. Sibling target ≤ 0.65 mm²; re-derive from `TopMetal2` EM limits and `RON` budget | ≤ 0.40 mm² |

Issue #1 takes this target spec through review. A separate EE reviewer and a
separate market reviewer, neither the author of the PR or of the design, read
centrally pinned instructions and record their reviews against the PR's current
head; once every review that applies approves that head, the PR merges without
prior operator sign-off (the operator holds a 24-hour post-merge veto, and
nothing posts `2am/ratification` here). The review instructions are not stored
in this repo, and a new push to the PR starts the reviews over.

## Repo layout

```
design/        schematics (xschem)
layout/        physical verification (DRC/LVS) + its tooling; artifact locations set by the adopted flow
measurements/  silicon characterization (empty until tape-out)
sim/           analog testbenches + PVT corner results
spec/          ratified spec + decision records
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
