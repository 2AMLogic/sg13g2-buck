# sg13g2-buck — agent instructions

Open-source canary block: a synchronous buck DC-DC converter on the IHP SG13G2 PDK,
designed and verified by AI agents — an **analog** block.

- **PDK**: IHP SG13G2 (open PDK).
  Schematics in xschem, simulation in ngspice.
  Layout, DRC, and LVS go through klayout-tools (`klt`).
- **Friction protocol (the canary's job)**: every time klayout-tools is
  awkward, missing a capability, or wrong for what you need, file an issue at
  `2AMLogic/klayout-tools` describing the tool gap generically — that tracker is
  scoped to the tool, so keep design-specific detail (spec values, this repo's
  content) out of it and describe the gap, not the design.
- **Verification is the product**: no claim without a testbench. Recorded
  results are append-only evidence; a result is not superseded by deletion, it
  is superseded by a later record that says why.
- Spec changes go through `spec/` with a decision record. Agents do not relax
  the ratified spec to make a result pass.
- **Ratification is a merged PR, and the status line merges with it.**
  Open the record's PR with `Status: proposed`. When ready, set
  `Status: RATIFIED` or mark only the ratified rows for a partial ratification.
  Push the status change in the ratifying PR before requesting any review.
  Every ratifying record needs both an EE key and a market key, including a
  process record (no spec row or bound). The reviewers must be distinct,
  and neither may have authored the PR or the design. They follow
  centrally pinned instructions and record their reviews against that head.
  The market reviewer scores any change to a spec row or bound, or any change
  whose classification is unclear. If everything the record adds or changes is
  out of market scope, they may instead answer `not-applicable`, listing each
  item and why; that clears the market key only beside an EE approval that
  does not say `relax-after-fail`.
  Merge once `loom-daemon ratification-lane status <PR>` prints `GATE: PASS`
  for the current head. The operator does not sign off first (operator ruling
  of 2026-12-03; `2AMLogic/loom#16708`) and can veto for 24 hours after the
  merge. Do not wait for `2am/ratification`: that status was removed on
  2026-12-25 and nothing posts it here. If you push again, both keys must be
  renewed on the new head. Keep reviewer files out of this repo.

- **Never copy a 5 V buck stage onto 3.3 V high-voltage FETs.** IHP SG13G2 has no 5 V MOSFET: `sg13_hv_nmos` and `sg13_hv_pmos` carry a 3.3 V maximum gate-to-source rating at 27 °C, and `sg13_lv_nmos` / `sg13_lv_pmos` carry 1.65 V at 125 °C. Every switching simulation — startup, CCM, PFM, load step, short-circuit current limit, and inductive `SW` undershoot/overshoot — must check instantaneous `VGS`, `VGD`, `VDS`, and body-diode forward bias on every transistor.

## Harness bootstrap

Extend the generic core already in `sim/harness/`; do not copy a sibling's harness whole. Two siblings supply the missing halves (issue #2):

- `2AMLogic/sg13g2-ldo` and `2AMLogic/sg13g2-charge-pump` for the process: compiling and loading IHP SG13G2 Verilog-A `.osdi` models, corner section names, and HV/LV terminal-voltage stress checking.
- `2AMLogic/sky130-buck` and `2AMLogic/gf180-buck` for the block: averaged loop stability benches, CCM/PFM ripple fixtures, dead-time shoot-through integration, and power-metal `RON`/EM checks.

<!-- BEGIN LOOM ORCHESTRATION -->
This repository uses [Loom](https://github.com/2AMLogic/loom) for AI-powered development orchestration — see the Loom repository for the full guide (roles, labels, worktrees, configuration). When installed, Loom also writes a locally-substituted copy of that guide to `.loom/CLAUDE.md`.

Work is coordinated through `loom:` labels on issues and pull requests, and the same roles run either under `loom-daemon` or by hand in an attended session — daemon mode is optional. Create the labels once with `.loom/scripts/sync-labels.sh` (an install ships `.github/labels.yml` but does not create the labels on the forge). A pull request ready for review carries `loom:review-requested`; Judge reviews it and applies `loom:pr` (approved) or `loom:changes-requested`; Doctor fixes a `loom:changes-requested` pull request and returns it to `loom:review-requested`. Only a `loom:pr` pull request gets merged, and always via this repo's merge script (`.loom/scripts/merge-pr.sh`) — never a raw forge merge command such as `gh pr merge`. Full state machine: `.loom/docs/label-state-machine.md`.
<!-- END LOOM ORCHESTRATION -->

<!-- BEGIN REPO-SKILLS -->
This repository has [Repo Skills](https://github.com/2AMLogic/repo) v0.31.18 installed —
general repository hygiene and environment commands invoked as `/repo:<command>`. Run
`/repo:help` for the command list, or see `.claude/skills/repo/SKILL.md` for the full
guide. Hygiene commands apply safe, reversible fixes by default and report each
change; run with `--ask` to review first, and `--prune` to allow irreversible
removals. Managed by `install.sh` — edit outside the markers only.
<!-- END REPO-SKILLS -->
