# Breadboard layout (as built, Rev C, 2026-12-16)

Where every part sits on the two 30-row solderless breadboards. Reference designators (R9, U2, ...) are the canonical ones from [`design/circuit.py`](../../design/circuit.py); the full list is in the [bill of materials](BOM.md).

![Breadboard map](../../media/figures/breadboard_map.png)

*Source: [`breadboard_map.svg`](../../media/figures/breadboard_map.svg). System context: [`block_diagram.svg`](../../media/figures/block_diagram.svg).*

## Conventions

- **View.** The robot's wide end (the front, with the breadboards) is toward you; row 1 is at the back by the switch, row 30 at the front.
- **Boards.** "Left board" and "right board" are the two fixed breadboards as labelled in the build notes. Left board: columns a-e sit next to its rails, f-j toward the centre. Right board: columns a-e toward the centre ("inner"), f-j next to its rails ("rail side").
- **Rails.** Left rails: red = VBAT, blue = GND. Right rails: red = VL (logic rail, behind D7), blue = GND.
- **Sides.** *Left* and *right* for channels, sensors and motors always mean the **robot's own** left and right (front forward). The block that serves each channel:

| Robot side | LM358 half | Pins (in / in / out) | Sensor | Sensor rows (right board) | Driver | Driver rows (left board) | Motor |
|---|---|---|---|---|---|---|---|
| LEFT | B (U2B) | 5 / 6 / 7 | U4 | 14-19 | FRONT | 20-28 | M1 |
| RIGHT | A (U2A) | 1 / 2 / 3 | U5 | 24-29 | BACK | 5-13 | M2 |

- A bare row/letter (for example "9a") is a hole on the board named in the same line.
- Front-driver rows were read from photographs and are good to about one row.

## Power (left board, row 1, and the rails)

| Item | Placement |
|---|---|
| BT1 battery red lead | Left red rail (VBAT) |
| SW1 (second wire) | Left blue rail (GND) |
| D7 1N4007 | Left red rail to left 1a, stripe at 1a |
| Orange jumper | Left 1e to right red rail (this is the VL rail, fed through D7) |
| Blue jumper (near row 30) | Joins left and right blue (GND) rails |
| C5 100 uF | Across the left rails (VBAT / GND) |
| C3 100 uF, C4 100 nF | Across the right rails (VL / GND) |

## Reference (right board, rail side, rows 3-7)

| Part | Placement |
|---|---|
| R9 10k | Right red rail (VL) to row 3 |
| RV1 B100K threshold pot | Legs in rows 3, 5, 7; wiper in row 5 |
| R10 2k | Row 7 to blue rail |
| C9 100 nF (104) | Row 5 to blue rail |
| VREF | About 1.5 V at row 5 |

## LM358 comparator U2 (right board, rows 9-12)

Straddles the groove, notch toward row 1. Inner = columns a-e, rail side = columns f-j.

| Pin | Row / side | Connection |
|---|---|---|
| 1 (out A) | 9, inner | Two 100k (R8 + R25) 9 -> 16 -> 11 inner; jumper to the back driver (right 9a to left 9a) |
| 2 (in-) | 10, inner | Jumper to row 5 (VREF) |
| 3 (in+ A) | 11, inner | From right sensor: R6 10k row 25 rail side to row 25 inner, then jumper row 25 inner to row 11 inner |
| 4 (GND) | 12, inner | Jumper to blue rail |
| 5 (in+ B) | 12, rail side | R5 10k from row 15 rail side (left sensor) |
| 6 (in- B) | 11, rail side | Jumper to row 5 (VREF) |
| 7 (out B) | 10, rail side | Two 100k (R7 + R22) 10 -> 16 -> 12 rail side; long orange wire to the front driver (right j10 to left a20) |
| 8 (VL) | 9, rail side | Jumper to red rail; C8 104 to blue rail |

## Sensor channels (right board, rail side)

Left sensor U4 uses rows 14-19, right sensor U5 uses rows 24-29. The TCRT5000s themselves sit on the green mini breadboard under the front lip, lens down, about 3 mm above the floor, and reach these rows through a harness.

| Function | LEFT sensor (U4) | RIGHT sensor (U5) |
|---|---|---|
| Collector to VL: jumper from red rail | row 14 | row 24 |
| Phototransistor emitter (sense node) | row 15 | row 25 |
| Load, 2 x 10k to blue rail (R3 + R21 / R4 + R24 = 20 k) | 15 -> 17 -> rail | 25 -> 27 -> rail |
| LED current limit, 220 ohm from red rail (R1 / R2) | to row 18 | to row 28 |
| LED anode | row 18 | row 28 |
| LED cathode, jumper to blue rail | row 19 | row 29 |
| Comparator input resistor (R5 / R6, 10k) | row 15 rail side to LM358 pin 5 | row 25 rail side, then inner, to pin 3 |

## Back driver, RIGHT channel (left board, rows 5-13, from LM358 pin 1)

| Part | Placement |
|---|---|
| Jumper | Right board 9a to left 9a (LM358 pin 1 out) |
| R12 1k | 9b to 6b |
| Q4 PN2222A | C 5c, B 6c, E 7c |
| Grey jumper | Collector 5a to NE555 pin 3 (left g20, see below) |
| R14 + R26 100 ohm (parallel) | 7a to 11a and 7b to 11b |
| Q6 TIP31C (face toward the left rails) | B 11c, C 12c, E 13c |
| R16 470 | 11d to blue rail |
| Jumper | 13a to blue rail (emitter to GND) |
| M2 | One wire to row 12 (collector), other wire to row 16 (motor supply) |
| D6 1N4007 | Plain end to collector row 12, stripe end to row 16/17 |
| C7 100 nF (104) | Collector row 12 to row 17 |

## Front driver, LEFT channel (left board, rows 20-28, from LM358 pin 7)

Rows read from photographs, +/- 1.

| Part | Placement |
|---|---|
| Long orange wire | Right j10 to left a20 (LM358 pin 7 out) |
| R11 1k | b20 to b22 |
| Q3 PN2222A | C c21, B c22, E c23 |
| Grey jumper | Collector a21 to NE555 pin 3 (left f20) |
| R13 + R23 100 ohm (parallel) | a23 to a26 and b23 to b26 |
| Q5 TIP31C | B c26, C c27, E c28 |
| R15 470 | d26 to blue rail |
| Yellow jumper | a28 to blue rail (emitter to GND) |
| M1 | One wire to row 27 (collector), other wire to row 16 (motor supply) |
| D5 1N4007 | Plain end to collector row 27, stripe end to row 16/17 |
| C6 100 nF (104) | Collector row 27 to row 17 |

## Motor node (left board, rows 16-17)

| Part | Placement |
|---|---|
| D8 1N4007 (speed diode) | Left red rail (plain end) to row 16 (stripe end); row 16 is the VM rail |
| Jumper | Row 16 to row 17 |
| M1, M2 supply wires | Both in row 16 |
| Motor other wires | Each in its own TIP31C collector row (M2 row 12, M1 row 27) |
| D5, D6 flyback | From collector row (plain end) to row 16 / 17 (stripe end) |
| C6, C7 104 | Collector row to row 17 |

## NE555 U3 (straddles the seam, rows 18-21)

Notch at row 18. Left legs are in left board column j, right legs in right board column a.

| Pin | Hole | Connection |
|---|---|---|
| 1 (GND) | left j18 | GND; row 18 also takes both 104s (C10, C11) |
| 2 (TRIG) | left j19 | Jumper to pin 6; C10 104 to row 18 |
| 3 (OUT) | left j20 | To both PN2222A collector jumpers (Q4 at 5a, Q3 at a21) |
| 4 (RESET) | left j21 | VBAT |
| 5 (CTRL) | right a21 | Empty (not connected) |
| 6 (THR) | right a20 | Jumper from pin 2; D9 stripe end; D10 plain end |
| 7 (DIS) | right a19 | R17 1k to VBAT; jumper to RV2 wiper |
| 8 (VCC) | right a18 | Jumper to VBAT; C11 104 to left row 18 |

RV2 B100K speed pot sits on the left board, centre half (columns f–j), at about rows 24-26 (legs hidden under the knob; exact rows not recorded). Its ends go to the D9 plain end and the D10 stripe end; the wiper goes to pin 7.

Note that the 555 runs from VBAT while the comparators run from VL. Its output swings 0 to 4.6 V (measured 2026-12-14, see [`data/measurements.csv`](../../data/measurements.csv)).

## Cross-checks

- Part count on the boards: 52 electrical parts including BT1, SW1, M1, M2 and the two sensors; see [BOM](BOM.md).
- The step-by-step build and test order is in [bring-up and calibration](bring-up-and-calibration.md).
