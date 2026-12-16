# Pre-publication audit: All-Analog Line-Following Robot

Independent review of branch `audit` at commit `72199e2`, done 2026-12-16. Nothing except this file was changed. Reruns were done in a scratch copy: `design/circuit.py`, `analysis/calculations.py`, `generate_kicad.py`, `generate_ltspice.py`, `make_bom.py` and `render_docs.py` all reproduce the committed files byte for byte. `verify_kicad.py` passes all checks, `verify_ltspice.py` passes 50/50, `verify_all.py` passes 12/12, and `eco_vm_cap.py` reproduces its JSON exactly. Extra ngspice runs (listed below) took about 1 minute in total.

Severity scale: **Blocking** = a wrong fact or number, or something broken, that a reader would catch. **Should fix** = a reviewer or interviewer would challenge it. **Nice to have** = polish.

---

## Blocking

**B1. The "design-review finding" (92 V spike on VM) is a solver-accuracy artifact, not a circuit behaviour.**
Files: `README.md:30` ("Design review found a real issue… spikes to 92 V"), `docs/report/REPORT.md:185-195`, `REPORT.md:239` (conclusion item 1), `simulation/scripts/eco_vm_cap.py`, `simulation/results/eco_vm_cap.json`.
Evidence. I reran the as-built `F_line_crossing_fresh` deck (same netlist, same models) with only the accuracy settings changed:

| `.tran` max step / options | peak V(VM) | peak V(MOT_L) |
|---|---|---|
| 10 µs, reltol 1e-3 (repo default) | **92.1 V** at t = 21.5 ms | 92.9 V |
| 10 µs, reltol **1e-4** | 7.49 V | 7.92 V |
| 10 µs, trtol = 1 | 7.48 V | 7.91 V |
| **1 µs** | 7.49 V | 7.93 V |
| 2 µs | 15.4 V at 295.6 ms | 12.1 V |
| 2 µs, first 0.1 s only | 5.95 V | 6.47 V |

- The peak jumps around unpredictably as the timestep changes, which is the signature of a numerical artifact. It disappears once the tolerances are tight.
- In the 10 µs run, every >10 V event falls inside the first 78 ms, which is motor start-up from `uic`. After 0.1 s, VM never exceeds VBAT + 1.2 V. So "kicks VM to 92 V" on every both-off PWM edge is also wrong as stated.
- The "as built" ECO case still contains the 100 kΩ `RLK_*_SIM` leak resistors to ground, so "nothing ties VM to ground" does not describe the model that was simulated.
- The LTspice bench uses a 5 µs step and its verifier reports "VM well behaved".

Fix:
1. Change the deck options to `reltol=1e-4` (the run took 4 s), regenerate, and rerun `eco_vm_cap.py`.
2. Rewrite §5.6. The as-built VM rides up to about 7.5 V (about 1.3 V above VBAT) while both switches are off, because the motor loop is referenced only through D8 and junction capacitance. A VM bypass capacitor (10 µF electrolytic + 100 nF) is still good practice and pins VM.
3. Delete "92 V", "93 V" and "TIP31C is rated for 100 V" from the README and the report. Retitle the README bullet to something like "Design review: the motor rail has no bypass capacitor".
4. With the 100 nF capacitor added the model gives 6.7 V. That is *higher* than the tight-tolerance as-built value, so do not claim the capacitor "removes" a spike.

**B2. "Works down to about 4.4 V under load" comes from a code bug.** The last passing point is 4.17 V.
Files: `README.md:41`, `REPORT.md:23`. Source: `tools/render_docs.py:79` computes `D["last_pass_vbat_loaded"] = max(...)` over passing rows below fail + 0.5 V. That returns 4.369 V, which is the highest passing point. `simulation/results/results.json` → `last_pass_vbat_loaded` = **4.166 V** (EMF 4.61 V row of `battery_sweep.csv`, status PASS). The same key name now has two different values.
Fix: use `min(...)`, or read `R.last_pass_vbat_loaded`. Then pick one criterion and state it, because three are in use:
- deep saturation, VCE ≤ 0.15 V → 4.4 V (`change_cells_v`, battery-sweep figure title);
- the PASS criterion, VCE ≤ 0.5 V (figure panel (d)) → 4.17 V;
- first failure → 4.0 V loaded.
Report §5.2 currently says "first failure… about 4.0 V under load" while the summary says "works down to about 4.4 V".

**B3. Simulated values are presented as results with no label.** Nothing electrical on Rev C has been measured.
Files: `README.md:34-42` ("Results at a glance"), `REPORT.md:15-23` (Summary table), `REPORT.md:88` ("The pot is set to VREF ≈ 1.5 V").
- Every row except "Track test" comes from simulation or hand calculation: trip points, CTR limits, PWM range, base current, VCE(sat), battery limit. Only "Run time" carries a label ("estimate").
- `data/todo_measurements.csv` T01–T06 are all open. No sensor, VREF, VL, PWM or VCE reading exists for the TCRT5000 build.
- The VREF "measured" value used in `calc_vs_sim.md:10` and `REPORT.md:165` is M05, taken on 2026-12-12 with the *old 10 k pot and the discrete sensors*. `parameters.py:48` itself says "not re-measured after the TCRT5000 swap".

Fix: add a Source column (measured / simulated / calculated / estimate) to both tables. Add one sentence to the README: "All Rev C electrical figures are simulated; bench verification is pending (see todo list)". Or better, take T01–T06 with the MS8233D before publishing. It is about 15 minutes of work and turns every headline number into a measured one.

**B4. Wrong date on the demo video.**
File: `media/photos/README.md:3`: "replica-track run recorded on **2026-12-14**".
Record: on 2026-12-14 the robot "did not stop over black tape" (`data/debug_log.csv` row 10). The TCRT5000 fix and the video are dated 2026-12-16 (`measurements.csv` M21, `project-log.md` 2026-12-16 row, `debug_log.csv` "Fixed 2026-12-16").
Fix: change it to 2026-12-16. As written, it implies the robot tracked with the discrete sensors.

**B5. Hard-coded "number consistency" claim is overstated: verification is partly tautological.**
Files: `README.md:26` ("checks… that every number in the report equals the simulation output"), `REPORT.md:183`.
- `docs/report/key_results.json` is written by `render_docs.py` from the same `results.json` that `verify_all.py` then compares it with. The check can only catch a stale render.
- It covers 51 `R.*` keys. It does not cover the 28 `C.*` keys, the derived `D.*` keys (which is why B2 slipped through), `E.*` (eco), or any hard-coded text: "1.5 Ah", "±50 mV", "25–60", "1 A at start", "35 mm".
- `verify_all.py:57-61` silently falls back to the committed `LineFollower.net` if `kicad-cli` is missing. It also reuses a stale `/tmp/_verify.net` from an earlier run if the export fails, because stderr is discarded and the file is not deleted first.

Fix: reword to "every simulation value pulled into the report is current with results.json". In `verify_all.py`, delete `/tmp/_verify.net` before exporting, and FAIL when `kicad-cli` is missing or returns non-zero. Add `git diff --exit-code` after regeneration in CI so stale committed outputs fail the build.

---

## Should fix

**S1. The LM358 VOH calibration pairs the wrong VL reading.**
`parameters.py:51` and `calculations.md:466-469` derive VOH = VL − 1.78 V from M13 (4.4 V) and M03 (VL 6.18 V, "light load, motors not wired"). But M13 is "comparator output – white", which needs the sensors running. M04, taken the same day, is "LM358 pin 8 (VL) = 5.5 V, both sensors running". The repo itself uses M04 as the sensors-running VL (`calculations.md:220`, `calc_vs_sim.md:39-40`).
With M04 the drop is about 1.1 V. That is not cosmetic, because VOH − 1.78 sets three things:
- the falling trip;
- the hysteresis width (0.15·VOH);
- all of the TIP31C base drive at low battery (`battery_sweep.csv`: I_B5 falls from 33 mA to 1.9 mA).

So the "change cells below 4.6 V" rule and the 4.4/4.17 V limits rest on this one choice.
Fix: justify the choice explicitly, or recalibrate to 1.1 V (or bracket it at 1.1–1.8 V) and rerun. Best: measure VOH and VL at the same moment (add it to the todo list).

**S2. The measured 5.3 V loaded VBAT is explained away rather than modelled.**
Files: `REPORT.md:172`, `calc_vs_sim.md:7,38`, `simulation/README.md:57`, `calculations.md:480`.
- The claim "most likely caught the motor start-up surge" is speculation. The simulated start-up dip lasts tens of ms, while an MS8233D shows a slow averaged reading ("fresh AA cells, motors running").
- The record also disagrees with itself: the archived 2026-12-14 draft says "sags to about 5.8 V with both motors running" (`docs/history/archive/2026-12-14_report_draft.md:24`), while M18 says 5.3 V "(as reported)".
- The more plausible cause is that the estimated motor model (7 Ω, 114 mA no-load at 5 V) under-predicts real TT-motor current. Wiring and switch resistance add to it.

Fix: present 1 Ω and 4.9 Ω as two bounding cases. Say the motor model is unvalidated, and resolve it with T04.

**S3. NE555 is simulated below its rated supply.**
The bipolar NE555 is specified for VCC 4.5–16 V. The battery sweep counts as PASS points where VBAT in the on-phase is about 4.15 V (`op_weak_vbat_on`) and the loaded average is 4.17 V (EMF 4.61 V). The weak line-crossing run dips to VBAT 3.36 V (`line_weak_vbat_min`). The behavioural 555 model works at any VCC.
Fix: add "VBAT(on-phase) ≥ 4.5 V" as a failure criterion in analysis G, or note the limitation. The change-cells rule may move up slightly.

**S4. The "ratiometric" claim is overstated.**
Files: `REPORT.md:67`, `design-history.md:10,22`, battery-sweep figure panel (b) "Sensing margins barely move".
- LED current = (VL − 1.2 V)/220 Ω and VOH = VL − 1.78 V both carry fixed offsets. Only VREF is truly proportional to VL.
- The simulated CTR limits drift: tape max goes from 0.0032 (fresh) to 0.0045 (weak), +40 %.
- The PWM-ripple-inclusive CTR dead band collapses from 0.0032–0.0044 (ratio 1.37) to 0.0045–0.0047 (ratio 1.06) on weak cells (`sim_sensor_ctr.png` panel b, `results.json` `ctr_*_weak`).

Fix: say "approximately ratiometric (VREF tracks VL; LED drive and VOH do not)". State that the effective hysteresis shrinks sharply on weak cells, and that the line-crossing test uses a 5 ms edge, so it does not probe slow-edge chatter.

**S5. Contradictory statements on the LM358 common-mode issue.**
- `calculations.md:288`: "this is outside the guaranteed region".
- `design-history.md:38`: "the behaviour is specified, not lucky".
- `REPORT.md:104` and `simulation/README.md:59`: TI guarantees correct phase.

I checked the sources:
- TI LM358 datasheet §7.3.3: "At least one input must be in the valid input common-mode range for the output to be the correct phase."
- TI SLOA277 §2.2: "when used as a comparator, only one input needs to be within the common mode range."

So the report's position is supported.
Fix: align `calculations.md:288` with the datasheet wording, cite the datasheet section, and drop "not lucky". Also note that the behavioural model does not model the common-mode limit (already said in `simulation/README.md:59`; add it to the report).

**S6. C3 hold-up is overstated.**
`REPORT.md:66` says "When the motors start and VBAT dips, D7 blocks and C3 holds VL up". The KiCad sheet note (`LineFollower.kicad_sch:1999`, "D7 + C3 hold VL up while the motors start") and the LTspice note (`LineFollower_full.asc:589`) say the same.
The repo's own calculation says C3 holds 0.5 V for **1.2 ms**, shorter than the 4.7 ms PWM on-phase and far shorter than the motor start (τm ≈ 80 ms). It also says "VL follows VBAT − VF through each on-phase" (`calculations.md:426`). The sim shows 0.55 V p-p VL ripple and a 4.53 V start-up minimum.
Fix: "C3 smooths brush spikes and PWM edges; it does not bridge the PWM on-phase or the start-up surge."

**S7. The Monte Carlo is described more broadly than it is.**
`REPORT.md:153-155`, `README.md:27` ("9 ngspice analyses on the full robot"). `I_monte_carlo_nominal.cir` is a *reduced, left-channel-only deck with ideal DC rails* (VL, PWM and VM are fixed sources, and VREF is a fixed source ±50 mV). It has no PWM ripple and no CTR or TCRT5000 spread. TCRT5000 IC spread is 0.5–2.1 mA (×4), which dominates real uncertainty and is not sampled.
Also:
- `REPORT.md:155` "Hysteresis never narrower than 0.50 V", but `mc_width_min` = 0.496 V.
- `REPORT.md:112` says the TIP31C is "driven hard into saturation", while the MC shows start-up VCE up to **0.99 V** for β near 25 (`mc_vce_stall_max`, figure panel d). This is not mentioned in the report.
- 0 failures in 200 runs bounds the failure rate at about 1.5 % (95 %). It does not show that failures are impossible.

Fix: state the deck scope, quote 0.496 V, mention the 0.99 V start-up VCE, and drop "on the full robot" for B, C and I.

**S8. Rev B/Rev C history table contradicts the record.**
`design-history.md:7-18` shows Rev B (2026-12-11) with RE 10 kΩ, hysteresis 220 kΩ, pot 10 k / **3.3 kΩ**, base R 47 Ω, no 555. It bolds 20 kΩ, 200 kΩ, B100K/2 kΩ, 50 Ω and the NE555 as Rev C changes. But:
- the 2026-12-14 draft already lists RE 20 k, R7/R8 200 k, R10 2 k, B100K, 50 Ω and the 555;
- M06 (2026-12-12) is "10k pot + 10k / **2k** divider", and its 0.50–3.08 V range only fits 2 k (with 3.3 k, 0.50 V would imply VL = 3.5 V);
- D8 went in on 12-13 and the 555 on 12-14 (`project-log.md`).

Fix: relabel the column "Rev B plan (12-11)" and add "Rev B as built (12-12…14)". Rev C is then only the TCRT5000 swap (sensor parts, LED wiring, height).

**S9. The bring-up VREF rule contradicts the documented set point.**
`bring-up-and-calibration.md:91-96` says set VREF = (V_white + V_tape)/2. With the TCRT5000 that is about (5.2 + 0.37)/2 ≈ **2.8 V**, not the 1.5 V used in every calculation, simulation, figure and in `parameters.py`.
Also `:102` expects a comparator high of "about 4.4 V". At the running VL of 5.44 V the model predicts 3.6 V.
Fix: either keep 1.5 V and say why (the geometric midpoint suits a log-like CTR range better), or measure T01–T03 and redo all thresholds at the real set point.

**S10. "Track test" overclaims and the test surface is not the specified one.**
- The demo surface is "black tape on a grey table" (`media/photos/README.md:3`; the filmstrip shows a grey wood-grain table). The report's requirement and all CTR estimates assume white poster board (`REPORT.md:31`). Say so in the report.
- "Flawlessly" (`REPORT.md:25`, `design-history.md:30`, `project-log.md:14`, `calculations.md:276`) and "meets every requirement… follows the line reliably" (`REPORT.md:235`) rest on one 16.7 s run on a replica track. Replace with "completed the replica track in the recorded run".
- The official course was not run.

**S11. Deadline and dates are not addressed.**
`project-log.md:49` (2026-12-12): "With the deadline a day away". Rev C, the working robot and the report are all dated 2026-12-16 (`REPORT.md:5`, title "CECS 311 Final Project… technical report").
Fix: say which version was submitted and graded (presumably the 12-13/12-14 state), and that Rev C and this repository are post-submission work. A professor or interviewer will notice the dates.

**S12. LTspice files were never opened in LTspice.**
`hardware/ltspice/README.md:53` says this openly. Yet the README badge, `REPORT.md:39` ("LTspice models") and the requirement table present them as LTspice deliverables. `REPORT.md:126` compares against "0.4106 ms read from the LTspice model", but M19 came from the student's own 2026-12-15 schematic of the discrete build, not these generated files.
Fix: open `LineFollower_full.asc` and the four benches in LTspice once, run them, and note the version. Reword the M19 sentence.

**S13. TCRT5000 called "modules".** `hardware/kicad/README.md:127`: "replaced by the TCRT5000 **modules** U4 and U5". The course forbids premade modules, and the rest of the repo stresses "bare component". Fix: "bare TCRT5000 sensors".

**S14. Report PDF/MD cross-references are wrong and links break.**
- `REPORT.md:37-41`: "§3.1" (Battery) should be §4.1, "§3" should be §4, "§5–6" (construction, photos, testing) should be §7–8. In the PDF, Circuit design is §4, Construction §7 and Testing §8. In the GitHub Markdown, headings are unnumbered, so "§" refers to nothing.
- The PDF keeps repo-relative links (schematic, BOM, `hardware/ltspice`, `calculations.md`, `design-history.md`, `todo_measurements.csv`). These are dead when the PDF is downloaded or attached to an application.

Fix: use section names, and use absolute GitHub URLs in the PDF build.

**S15. Report PDF layout** (`docs/report/Line_Following_Robot_Report.pdf`, 13 pages, letter):
- The summary table splits across pages 1–2, leaving an orphaned "Result" header.
- The KiCad sheet (Fig. 9, p. 11) is shrunk from A3 to text width and is unreadable. Put it on a landscape page or link the PDF.
- Fixed `H` float placement leaves large blank areas on pp. 9–12, and the schematic-verification table splits pp. 9/10.

Fix: `\floatplacement{figure}{htbp}` and a landscape page for the schematic.

**S16. Figure annotations disagree with the text, or overlap.**
- `sim_line_crossing_fresh.png` (a): "trip band at the node **1.38–1.55 V**". The report, `simulation/README.md:33` and `sim_hysteresis.png` say 1.39–1.57 V. The figure uses the F-deck average VREF (about 1.48 V), not 1.50 V (`run_all.py:773-778`). Either use the canonical values or label it "at the simulated average VREF".
- `sim_line_crossing_fresh.png` (c): the title says "robot pivots back onto the line", but no kinematics are simulated.
- `sim_battery_sweep.png` (a): the "fails < 4.41 V EMF" label overprints the panel title. The dashed fail line sits at about 4.5 V, not 4.41 V. The legend in (b) overlaps the CTR_tape,max markers.
- `sim_sensor_ctr.png`: "margins: white ×4.6, tape ×3.2" overprints "white est. 0.02"; the "white if / tape if" labels cross the curves.
- `sim_hysteresis.png` (b): "rise 1.570 V" and "(feedback current through R5)" overprint each other and the trace.
- `sim_flyback_zoom.png`:
  - (b) is titled "decays with τe = L/R ≈ 0.29 ms", but the plotted current falls *linearly* to zero in about 75 µs (L·di/dt = −(E + VF)), so the title is wrong.
  - (a) shows VM itself ringing to about 7.8 V, above the annotated "clamp peak 6.41 V".
  - The label "VM + 0.77 V" differs from the 0.81 V in results.json.

**S17. Monte Carlo base current compared against the wrong nominal.** `README.md:40` puts "TIP31C base 33 mA" (full-robot sim) next to "worst Monte-Carlo base drive 31 mA". The MC's own nominal is 36.0 mA (`mc_q5_ib_nominal`, figure panel c), so the real spread is 36 → 31 mA (−14 %), not 33 → 31. Quote the MC nominal.

**S18. Run time is inconsistent with the cell-change rule.** 4.95 h assumes 1.5 Ah to end of life (`calculations.md:453-456`). The repo's own rule retires the pack at 4.6 V loaded, about 1.15 V per cell under ~0.3 A, which leaves noticeably less usable alkaline capacity. Either state the cutoff behind 1.5 Ah or lower the estimate.

**S19. Motor start current is inconsistent.** `design-history.md:24`: "up to about 1 A at start". `REPORT.md:108`: 0.58 A (sim). `calculations.md`: 0.61 A. Archive draft: 0.7 A. All come from the *estimated* 7 Ω winding. Use one number and label it as an estimate.

**S20. Simulation-only leak resistors are undocumented in the report.** Every full-robot ngspice deck adds `RLK_L_SIM`/`RLK_R_SIM` (100 kΩ collector to GND), and without them "VM parks… up to ~9 V" (deck comment). Neither the report nor `simulation/README.md` mentions them; `results.json` `op_*_vm_avg` says "see README" but nothing is there. The LTspice README table of simulation-only parts (`hardware/ltspice/README.md:44-49`) omits `Rleak_Q5/Q6`, although the sheet shows them. Document them in all three places.

**S21. No photos of the hardware.** Every image of the robot is a 320 × 568 frame from a phone video. `media/photos/README.md:16-24` is an open "To add (owner)" checklist (top view, underside sensors, board close-ups). The assignment asks for photos, and a hiring manager wants to see the build. Take 3–4 sharp photos (top, underside with sensors, each breadboard) and remove the checklist from the public README.

**S22. Personal email in git history.** Every commit's author is a personal Gmail address, which becomes public on push. Before publishing, set `user.email` to the GitHub noreply address and rewrite authorship. This is a good moment to squash: history also contains committed `__pycache__/*.pyc` (removed later in "Untrack bytecode").

**S23. CI badge is static.** `README.md:7` is a hard-coded green "verification – make verify" shields badge that links to a committed file. It stays green even if CI fails. Replace it with the real Actions badge (`…/actions/workflows/verify.yml/badge.svg`) after the first green run.

---

## Nice to have

- **N1.** `media/track_run.gif` is 5.47 MB, the only file over 5 MB. Re-encode it (gifsicle `-O3 --lossy`, fewer frames) to under 2 MB, or use an MP4 in the README via a GitHub user-attachment.
- **N2.** `hardware/kicad/LineFollower.net:904` contains an absolute build path (`/home/claude/wt/kicad/...`), and the regenerated file differs only by date and path. Strip or normalise both, or `.gitignore` the .net and rely on `kicad-cli` in CI.
- **N3.** `Makefile`:
  - `clean` is declared `.PHONY` but has no recipe ("Nothing to be done").
  - The `kicad` target runs `generate_kicad.py` without `--export`, so the PDF/SVG/PNG are never refreshed by `make all`.
  - `make_breadboard_map.py` is not called anywhere.
  - `requirements.txt` lists `scipy` (not imported anywhere) and omits `cairosvg` (used by three tools; CI installs it ad hoc).
  - The README "Reproduce" step omits `librsvg2-bin`/cairosvg, which the KiCad PNG export needs.
- **N4.** The link checker in `verify_all.py:192` ignores `#anchors` and skips `docs/history/archive`. The anchors are currently correct (`#how-it-works`, `#design-review-finding-motor-rail-capacitor`, the calculations TOC), but they are not checked.
- **N5.** `VERIFICATION.md` cuts the LTspice detail off mid-phrase ("sim delta "); widen the 90-char slice at `verify_all.py:125`.
- **N6.** Wording:
  - `REPORT.md:92`: "**Measured** on the sensor node" means "referred to"; these are calculated.
  - `REPORT.md:224`: "Front motor ran nonstop (≈5 h)" reads as if the motor ran for 5 h; write "(≈5 h to find)".
  - `REPORT.md:235`: "comparator design was right from the start". RE, hysteresis R and the pot all changed, and a VREF reset fixed a failure.
  - `README.md:5`: "no code". The robot has no firmware, but the repo is mostly Python; say "no firmware".
- **N7.** `calc_vs_sim.md` rows "VREF" and "Comparator output low" are inputs, not predictions: hand = sim = measured by construction. Mark them "input (not an independent check)". Also, `simulation/README.md:43` says "agree within a few percent", but two rows are 31–32 % apart.
- **N8.** PWM range: "6–95 %" (README, report) is the 5–95 kΩ sweep. The KiCad sheet equation says "≈ 1 % … 100 %". Say "over Rx = 5–95 k".
- **N9.** `measurements.csv` M19 is an LTspice cursor reading and M20 is "ruler / estimate". Move M19 to a separate sim-reference file or tag the rows. `sensor_spacing` (35 mm) is a "design" value that was never measured on Rev C.
- **N10.** `design-history.md:3` lists designator gaps as "U1, C1, C2, R18–R20". `REPORT.md:203` and the KiCad sheet correctly add D1–D4, Q1, Q2.
- **N11.** `docs/history/archive/2026-12-14_report_draft.md` contains superseded or contradicted claims: "opaque tube around each phototransistor", 5.8 V loaded, 0.66 V hysteresis with VOH 4.4 V, and "[Insert KiCad schematic export here]". Add a one-line banner: "Superseded draft, kept for history; known errors corrected in REPORT.md".
- **N12.** `breadboard-layout.md:135`: RV2 is placed at "about rows 24-26" on the left board. Row 26 a–e is the Q5 base node, so state which half (f–j) the pot sits in.
- **N13.** LTspice full-sheet "How it works" note: "sens falls below VREF (~1.45 V)" should be 1.50 V. "~0.18 V of hysteresis" is the node-referred width while the report headlines 0.52 V (unloaded); say which. The sim4 note says the clamp is "~1 V above VM", the report says 0.8 V.
- **N14.** `bring-up-and-calibration.md:159` states "light leaked from LED to detector" as fact; `debug_log.csv` says it "could leak".
- **N15.** The worst-case cell-change derivation (`render_docs.py:68`) uses the fresh-cell on-phase current (177 mA) at depleted cells, where the motor current is about 118 mA. That is conservative; say so.
- **N16.** For a resume, decide whether "Red" (README footer, LICENSE, report author) should be your full name. The 1.0 s filmstrip frame shows a bystander's hand and clothing; crop it if that matters.
- **N17.** Root clutter: `README.template.md` and the other `*.template.md` files sit next to their outputs. Consider a `templates/` folder.

---

## Verified OK

- **Netlist.** `circuit.py` is complete: 52 parts, 33 nets, 125 pins, 1 no-connect (U3.5).
- **KiCad.**
  - The `kicad-cli 7.0.11` netlist equals the canonical one pin for pin.
  - Geometry-derived nets equal KiCad's.
  - All structural checks pass.
  - Pinouts on the sheet match `PACKAGE_PINS`: TCRT5000 C1 E2 A3 K4, PN2222A E-B-C, TIP31C B-C-E.
  - The RV2/D9/D10 orientation matches.
  - The generators are deterministic: the KiCad, LTspice, BOM and rendered docs regenerate byte-identical.
- **LTspice.** `verify_ltspice.py` passes 50/50, with the extracted-vs-reference simulation delta at 0.003 %. The model library is byte-identical to the master.
- **Channel mapping**, consistent everywhere I looked (circuit.py, KiCad sheet, LTspice sheet, block diagram, BOM, breadboard layout, bring-up, debug log):
  - left = U2B pins 5/6/7 = U4 = front driver (rows 20–28) = Q3/Q5 = M1;
  - right = U2A pins 1/2/3 = U5 = back driver (rows 5–13) = Q4/Q6 = M2.
- **Signal polarity and steering logic.** Emitter-follower phototransistor: white → node high → + input > VREF → output high → motor on. With the sensors straddling the tape, the sensor that reaches the tape stops its own wheel and the robot pivots toward the tape, which is correct. "Tape/tape → both off" is correctly listed as a limitation.
- **Hand calculations re-derived:**
  - I_F = (5.44 − 1.2)/220 = 19.3 mA.
  - VREF range = 5.44 × 2/112 to 5.44 × 102/112 = 0.097–4.95 V; x = 28.9 k for 1.50 V; R_th 22.4 k, f_c 71 Hz.
  - Node-referred trips with k = 0.05: 1.5725 / 1.392 V.
  - Unloaded trips with Rs = 30 k (k' = 0.15): 1.7175 / 1.1765 V, width 0.541 V.
  - TIP31C I_B = (2.766 − 0.85)/50 − 0.85/470 = 36.5 mA; with β3 = 75 it is 31.5 mA. Forced β is 4.8 running and 16.8 at start.
  - 555 ideal: tH 4.158 ms, tL 2.841 ms, 142.9 Hz, D 59.4 %.
  - Run time 1.5/0.303 = 4.95 h.
  - Historical VL check from M06: 5.5 / 5.65 V.
- **Report and README numbers** against results.json, calculations.json and eco_vm_cap.json. Apart from B2, S16 and S17, every number I checked matches: summary table, §4, PWM table, §5.1–5.4, eco table, the simulation README key-results table, the BOM quantities (sum 52, 20 lines) and calc_vs_sim "29 of 31".
- **LM358 common-mode claim** is supported by TI: the LM358 datasheet §7.3.3 and SLOA277 §2.2.
- **Datasheet facts:** TCRT5000 peak distance 2.5 mm and IC 1 mA typ (0.5–2.1) at IF 10 mA / 12 mm; TIP31C hFE ≥ 25 at 1 A and VCEO 100 V; PN2222A 625 mW; LM358 Vcc ≥ 3 V.
- **Line-crossing results do not depend on the timestep.** At 2 µs: t_off 304.51 ms, t_on 400.88 ms, VL_min 4.756 V, the same as at 10 µs.
- **Repo hygiene:**
  - No secrets or tokens; no personal email in tracked files (see S22 for git metadata).
  - EXIF is clean (Lavc only), and the MP4 has no GPS or location tags.
  - `.gitignore` covers raw traces, bytecode and KiCad backups; `run_all` removes `.mc_tmp`.
  - MIT LICENSE is present.
  - The CI workflow should run on ubuntu-24.04: `kicad` 7.0.11 and `ngspice` 42 are in noble, and the Python deps install.
  - README relative links, `<img>` paths and both report anchors resolve.

---

## Verdict

The engineering record is unusually honest, and most of the documentation is solid. Provenance tags, a debug log with real failures, an explicit to-measure list, deterministic generators and a KiCad netlist cross-check all hold up under rerun, and nearly every number I checked traces back to its source. Three things must not go public as they stand:

1. **The headline "design-review finding" (B1) is a solver artifact.** It is the first claim a sharp reviewer would rerun, and with tighter tolerances the 92 V disappears.
2. **The README and summary tables present simulated values as results (B3), and one of them is wrong because of a code bug (B2).** The working Rev C robot has zero electrical measurements.
3. **The calibration choices behind the battery rule (S1, S2) are debatable, and a few dates and claims contradict the project's own log (B4, S8, S11).**

Fix B1–B5, take the six T01–T06 readings, and add real photos. The repository then becomes a strong, defensible portfolio piece. Expect an interviewer to probe the tooling, so be ready to explain every generator and verifier in your own words.
