# Response to the pre-publication audit (2026-12-16)

The independent audit is in [AUDIT_2026-12-16.md](AUDIT_2026-12-16.md). This file lists what was done about each finding.

| Finding | Status | What changed |
|---|---|---|
| **B1** 92 V motor-rail spike was a solver artifact | Fixed | All decks now run at `reltol = 1e-4`, including the LTspice full sheet. The design-review section was rewritten: VM rides about 1.3 V above VBAT; 10 µF + 100 nF pins it. The artifact is shown as a lesson, with the loose-tolerance case kept in [`eco_vm_cap.py`](../simulation/scripts/eco_vm_cap.py). |
| **B2** battery limit came from a `max()` bug | Fixed | `render_docs.py` reads `last_pass_vbat_loaded` from the results. The cell-change rule takes the stricter of the typical-part limit and the worst-case-gain limit, and every criterion is named. |
| **B3** simulated values were presented as results | Fixed | Source column in the summary table, an "evidence status" note in the README and report, the VREF set point labelled "last measured before the sensor swap", and T07 added to the to-measure list. **Bench readings T01–T07 are still open (owner).** |
| **B4** wrong video date | Fixed | 2026-12-16. |
| **B5** verification claims and fallback | Fixed | The KiCad check fails if `kicad-cli` is missing or the export fails, and the temp file is unique per run. The published-number check now covers calculation values as well as simulation values. The wording was narrowed to "current with the result files". |
| S1 LM358 VOH paired with the wrong VL | Fixed | VOH = VL − 1.1 V (M13 with M04). 1.78 V is kept as a pessimistic bracket; T07 settles it. Everything was re-simulated. |
| S2 5.3 V reading explained away | Fixed | 1 Ω and the fitted value are presented as bounding cases; the motor model is labelled unvalidated; T04 resolves it. |
| S3 NE555 below its rated supply | Fixed | Added as a battery-sweep criterion. It is now the binding limit. |
| S4 "ratiometric" overstated | Fixed | Now "approximately ratiometric", and the narrowing of the weak-cell window is stated. |
| S5 contradictory common-mode wording | Fixed | Aligned to the TI datasheet and SLOA277; the model limitation is stated. |
| S6 C3 hold-up overstated | Fixed | Report, KiCad note and LTspice note. |
| S7 Monte Carlo scope | Fixed | Deck scope, width minimum, start-up VCE and the 95 % bound are stated. |
| S8 history table vs record | Fixed | Split into "Rev B plan" and "Rev B as built". Rev C is only the sensor change. |
| S9 VREF rule vs set point | Fixed | Bring-up guide explains the 1.5 V choice; expected comparator-high level corrected. |
| S10 "flawlessly", test surface | Fixed | "Completed the replica track in the recorded run"; grey-table surface stated. |
| S11 deadline vs dates | Fixed | Timeline note in the report: deadline 12-13; Rev C and the repository came after. |
| S12 LTspice never opened in LTspice | Open (owner) | Stated in the report and the LTspice README. M19 wording corrected. |
| S13 "modules" | Fixed | KiCad README. |
| S14 § references, PDF links | Fixed | Section names instead of numbers. A PDF Lua filter turns repo links into GitHub links (set `REPO_URL`) or shows the repo path. |
| S15 PDF layout | Fixed | Schematic on its own landscape page; `htbp` float placement. |
| S16 figure annotations | Fixed | All `sim_*` figures redrawn and checked. |
| S17 MC nominal comparison | Fixed | README quotes the MC nominal. |
| S18 run time vs cutoff | Fixed | Given as a 1.0–1.5 Ah range. |
| S19 start current | Fixed | Labelled "model estimate", and design history aligned. |
| S20 simulation-only leak resistors | Fixed | Documented in the report, simulation README and LTspice README. |
| S21 no hardware photos | Open (owner) | See [media/photos/README.md](../media/photos/README.md). |
| S22 personal email in git history | Open (owner) | Rewrite authorship before pushing; see [PUBLISHING.md](../docs/PUBLISHING.md). |
| S23 static badge | Fixed | Removed; a commented-out live Actions badge is ready to enable after the first push. |
| N1 GIF size | Fixed | 2.0 MB. |
| N2 absolute path in `.net` | Fixed | Normalised to `${KIPRJMOD}`. |
| N3 Makefile and requirements | Fixed | |
| N5, N6, N8–N14 | Fixed | |
| N7 inputs marked as inputs | Fixed | |
| N4, N15–N17 | Partly | N15 no longer applies (the NE555 limit binds); N16 and N17 are left to the owner. |
