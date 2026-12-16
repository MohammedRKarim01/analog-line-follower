# KiCad schematic: Analog Line-Following Robot (Rev C, as built 2026-12-16)

![Schematic](LineFollower_schematic.png)

One A3 sheet, drawn in KiCad 7 format. The schematic is **generated** from the
canonical circuit in [`design/circuit.py`](../../design/circuit.py), and a
separate script checks it pin for pin against that file. Nothing in it is
drawn by hand, so the drawing cannot drift away from the design data.

| | |
|---|---|
| Parts | 52, with the same reference designators as the course report |
| Nets | 33, plus 1 intended no-connect (U3 pin 5, CV) |
| Pin connections | 125, all matched to `design/netlist.json` |
| Verification | **PASS**: 0 missing, 0 extra, 0 shorts, 0 splits (see [`netlist_check.txt`](netlist_check.txt)) |

## Opening it

* **KiCad 7, 8 or 9**: open `LineFollower.kicad_pro`, or open `LineFollower.kicad_sch` directly
  in the Schematic Editor. Every symbol is embedded in the sheet, so it opens
  with no library setup. KiCad 8/9 will ask to upgrade the file format when you save.
* The project library `LineFollower.kicad_sym` is registered by `sym-lib-table`
  (`${KIPRJMOD}`), so *Update symbols from library* works too.
* No KiCad installed? Use `LineFollower_schematic.pdf` (vector, with
  clickable symbol bookmarks), `LineFollower_schematic.svg` or the PNG preview.

## Files

| File | What it is |
|---|---|
| `LineFollower.kicad_pro` | KiCad project file |
| `LineFollower.kicad_sch` | The schematic: one A3 sheet with all symbols embedded |
| `LineFollower.kicad_sym` | Project symbols: `TCRT5000`, `TIP31C`, and the `VBAT` / `VL` / `VM` rail symbols |
| `sym-lib-table` | Registers the project library |
| `LineFollower.net` | Netlist exported by KiCad's own engine (`kicad-cli sch export netlist`) |
| `netlist_check.txt` | Verification report from `verify_kicad.py` |
| `LineFollower_schematic.pdf` / `.svg` / `.png` | Renderings (the PNG is 3000 px wide on white) |
| `generate_kicad.py` | Builds the project from `design/circuit.py`; `--export` also writes the PDF/SVG/PNG |
| `verify_kicad.py` | Exports the netlist and checks it, plus geometry and ERC-style checks |
| `schbuild.py`, `kicad_lib.py` | Small helpers: a KiCad 7 S-expression writer, library loader and symbol-transform maths |

## Regenerating and re-verifying

Requirements: Python 3 (standard library only), KiCad 7+ with `kicad-cli` and the
stock symbol libraries (`kicad-symbols`; set `KICAD_SYMBOL_DIR` if they are not
in a standard place), and `rsvg-convert` or `cairosvg` for the PNG.

```bash
python3 design/circuit.py                          # validate the design, refresh design/netlist.json
python3 hardware/kicad/generate_kicad.py --export  # rebuild .kicad_sch/.kicad_pro/.kicad_sym + PDF/SVG/PNG
python3 hardware/kicad/verify_kicad.py             # exit code 0 = every check passed
```

The generator is deterministic. UUIDs are derived from fixed names, so running
it again gives a byte-identical sheet and a clean `git diff`.
`generate_kicad.canonical_pin_map()` returns `{ref: {symbol_pin: canonical_pin}}`
so other checkers can read the KiCad netlist in `circuit.py` terms. Importing
the module does not regenerate anything.

## How the verification works

`verify_kicad.py` (full output in `netlist_check.txt`) runs three groups of checks:

1. **KiCad netlist vs design.** It runs `kicad-cli sch export netlist`, converts
   every KiCad pin number back to the canonical pin name, and compares the result
   with `design/netlist.json`: the parts list, values, footprints, every net as a
   set of (ref, pin), and the no-connects. Result: 52/52 parts, 33/33 nets
   identical, 0 missing, 0 extra, 0 shorts, 0 splits. All 14 nets that carry a
   label or power symbol have exactly the design net name.
2. **Independent connectivity.** It rebuilds the nets from the raw sheet
   geometry (wire end points, pin positions after symbol rotation, junctions,
   labels, power symbols) and checks that they match KiCad's netlist: 33 = 33.
3. **ERC-style structural checks.** `kicad-cli` 7 has no `erc` command, so the
   script checks these itself:
   * every pin is wired; the only no-connect flag is on U3 pin 5
   * no dangling wire ends
   * no T-joins without a dot
   * junction dots at every 3-way (or more) node and nowhere else
   * no wire crossings
   * no wire passes through a symbol body
   * everything sits on the 1.27 mm (50 mil) grid
   * no duplicate references; U2 has its units A, B and C
   * every power net has a driver or PWR_FLAG
   * no output-to-output conflicts
   * an estimated text-collision check (text on text, text on wires, text on symbols)

   All pass. For a second opinion, run *Inspect → Electrical Rules Checker* in
   the KiCad GUI. The PWR_FLAGs on VBAT, VL, VM and GND are there so that ERC
   comes out clean.

A mutation test is the quickest way to see that the checks are not vacuous:
move any wire end by one grid step and the verifier fails with the broken net
named.

## Sheet layout

The signal flows left to right. Each functional block sits in a dashed frame
with real wires inside it. The blocks connect through global rails
(`VBAT`, `VL`, `VM`, `GND`) and global labels (`VREF`, `PWM`).

| # | Block | Parts |
|---|---|---|
| 1 | Power | BT1 (4xAA), SW1 (in the negative lead), C5, D7 (logic-rail isolation) → VL with C3, C4; D8 (series speed diode) → VM |
| 2 | Threshold reference | R9, RV1, R10, C9 → `VREF` (shared by both comparators) |
| 3 | PWM speed control | U3 NE555P astable, R17, RV2 (duty), D9, D10 (steering), C10 (timing), C11 → `PWM` |
| 4 | Left channel | U4 TCRT5000, R1, R3+R21, R5, R7+R22, U2B (pins 5/6/7), R11, Q3 PN2222A, R13‖R23, R15, Q5 TIP31C, M1, D5, C6 |
| 5 | Right channel | U5 TCRT5000, R2, R4+R24, R6, R8+R25, U2A (pins 1/2/3), R12, Q4 PN2222A, R14‖R26, R16, Q6 TIP31C, M2, D6, C7 |
| 6 | LM358 supply | U2C (power unit, pins 8/4), C8 |

The sheet also carries a short *How it works* note, the truth table
(white board → comparator high → motor ON, tape → comparator low → motor OFF,
with Q3/Q4 collectors fed by the 555 output so the drive is PWM-gated), the
design equations (computed from the component values in `circuit.py` only, with
no measured data), designator notes and a reading key. The probe points used
in testing are labelled nets: `SENS_L/R`, `OUT_L/R`, `MOT_L/R`, `VREF`, `PWM`,
`THR` and `DIS`.

## Designator notes

* **R21–R26** were added during the build to make values that were not in the kit:
  R3+R21 and R4+R24 = 2 × 10k in series = **20k** sensor load; R7+R22 and
  R8+R25 = 2 × 100k in series = **200k** hysteresis; R13‖R23 and R14‖R26 =
  2 × 100 Ω in parallel = **50 Ω** TIP31C base resistor.
* **U1, C1, C2 are absent.** The 7805 regulator stage was removed in Rev B:
  4 × AA cannot give a 7805 its ~2 V of headroom. D7 + C3 now hold up the logic rail.
* **D1, D2, Q1, Q2 are absent.** The discrete IR LEDs and phototransistors were
  replaced by the bare TCRT5000 sensors U4 and U5.
* **D3, D4** (debug LEDs) were never fitted.
* Left and right are the **robot's own** sides, with the breadboard end forward.
  Left = U2B = front driver; right = U2A = back driver.

## Symbols, pins and footprints

* Stock KiCad symbols: `Device:R/C/C_Polarized/D/R_Potentiometer/Battery`,
  `Switch:SW_SPST`, `Motor:Motor_DC`, `Amplifier_Operational:LM358` (3 units),
  `Timer:NE555P`, `Transistor_BJT:PN2222A` (TO-92, E-B-C = 1-2-3), `power:GND`,
  `power:PWR_FLAG`.
* Project symbols (no stock equivalent in KiCad 7):
  * `LineFollower:TCRT5000`: Vishay pinout C=1, E=2, A=3, K=4. The drawing is taken from the stock CNY70.
  * `LineFollower:TIP31C`: TO-220, B-C-E = 1-2-3.
  * `VBAT`, `VL`, `VM`: power symbols, so the rails are named nets.
* Pin-number mapping (canonical → symbol): diode A→2, K→1; polarised cap
  +→1, −→2; pot ends 1/3, wiper→2; battery/motor +→1, −→2; NPN and TCRT5000
  per `PACKAGE_PINS` in `circuit.py`.
* Footprints are THT parts that match the build:
  * axial resistors, ceramic disc and radial electrolytic capacitors
  * DO-41 / DO-35 diodes
  * DIP-8, TO-92, TO-220
  * Alps RK09K pots
  * pin headers for the off-board items (battery holder, switch, motors, TCRT5000 sensors)

  The robot is built on breadboards, so the footprints only matter if someone
  later lays out a PCB from this schematic.
