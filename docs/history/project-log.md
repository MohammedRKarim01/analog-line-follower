# Project log

A dated record of how the robot went from the assignment brief to a working Rev C build. Entries are reconstructed from the build notes, measurement logs and design documents kept during the project. Times are US Pacific.

| Date | Milestone |
|---|---|
| 2026-10-26 | Assignment received (CECS 311 final project: all-analog line follower, battery powered, no programmable parts or premade boards; report with calculations, LTspice models and an original KiCad schematic). First design study: proportional steering with op-amp error amplifier, triangle-wave PWM and MOSFET drivers. |
| 2026-12-07 | Parts list fixed: 2WD acrylic chassis kit (TT motors, caster, 4×AA holder, switch), LM358P, TIP31C, IR LED + phototransistor pairs, L7805, existing electronics kit (resistors, capacitors, PN2222A, breadboards), Crenova MS8233D multimeter. |
| 2026-12-11 | **Rev B adopted.** The Rev A plan (8×AA, 7805 regulator for a 5 V logic rail) was replaced by one 4×AA pack: the 7805 needs about 2 V of headroom, and space on the chassis was limited. A 1N4007 (D7) and 100 µF (C3) now isolate the logic rail. Before committing, the 4×AA version was simulated in ngspice from fresh to weak cells, with motor start and a line crossing in 10 battery/transistor-gain cases: no false triggers. Schematic wiring was machine-checked (97 pins, 25 nets). |
| 2026-12-12 | **Bring-up, block by block.** With the deadline a day away, the simpler bang-bang Rev B was kept rather than switching to the proportional design, because every part of it could be built, explained and debugged in time. Power rails, both sensor channels, the reference and both comparators were built and measured (data/measurements.csv M01–M16): sensors 2.6–2.7 V over white vs 0.30–0.35 V over a dark surface, comparator 4.4 V / 0.05 V. Part substitutions recorded (see design-history.md). Faults found and fixed: reversed phototransistor legs, a 10k in the wrong LM358 row, a motor lead one row off, and a front-driver fault that took about 5 hours (a 470 Ω leg and a flyback-diode leg swapped between rails). Both motor channels then worked from their sensors. |
| 2026-12-13 | Speed diode D8 added (motor node on left-board rows 16/17). Side naming fixed in a channel map. **Swap test**: the left motor ran correctly from either driver and the right motor was inconsistent on both, which isolated the fault to the right motor and its leads, not the circuit. |
| 2026-12-14 | **NE555 PWM speed control** added across the board seam; pin 3 measured 0–4.6 V, then both PN2222A collector jumpers moved from VBAT to pin 3. Threshold pot changed from 10k to B100K (VREF reset to ≈1.5 V). Sensors moved to a mini breadboard under the front lip with an 8-wire harness. As-built breadboard layout recorded from 13 photos. Report draft and an as-built ngspice line-crossing simulation written. Problem: robot did not stop over the tape; the discrete sensor pairs were lying flat with lenses sideways and sat 6–8 mm high. Reflective TCRT5000 parts (bare parts, allowed by the rules) chosen as replacement. |
| 2026-12-15 | Five LTspice simulations and a wired whole-robot LTspice schematic produced; KiCad schematic of the discrete-sensor build verified by KiCad's netlister (54 parts, 33 nets). |
| 2026-12-16 | **Rev C works.** TCRT5000s fitted lens-down about 3 mm above the floor, 20 kΩ loads kept: the robot followed a replica track end to end in the recorded run. Demo video recorded on a replica track (S-bend and two sharp curves). This repository built: one canonical netlist (52 parts, 33 nets) generating/verifying the KiCad and LTspice schematics, the simulation decks, the BOM and the report. An independent pre-publication audit ([verification/AUDIT_2026-12-16.md](../../verification/AUDIT_2026-12-16.md)) found a solver-tolerance artifact, a battery-limit bug and a mis-paired LM358 calibration; all were fixed before release. |

## What changed between the 2026-12-15 schematics and Rev C

| Item | 2026-12-15 | Rev C (this repo) |
|---|---|---|
| Sensors | discrete IR LED (D1/D2) + phototransistor (Q1/Q2) | TCRT5000 reflective sensor (U4/U5) |
| Part count | 54 | 52 (two 2-part sensors became two 1-part sensors) |
| Nets | 33 | 33 |
| Sensor height | 6–8 mm | about 3 mm |

## Still to measure

`data/todo_measurements.csv` lists the readings that would turn the remaining model estimates into measured values (TCRT5000 white/tape voltages at 3 mm, final VREF, VBAT/VL under load, 555 frequency/duty at the running setting, TIP31C saturation voltage). The Crenova MS8233D has Hz and duty-cycle modes, so all of these can be taken without an oscilloscope.
