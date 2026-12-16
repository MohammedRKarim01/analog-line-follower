# Build, bring-up and calibration procedure

For this exact build (Rev C, as built 2026-12-16): all-analog line follower, TCRT5000 sensors, LM358 comparators, PN2222A + TIP31C drivers, NE555 PWM. Part references (R9, U2, ...) are the canonical ones in [`design/circuit.py`](../../design/circuit.py); where each part goes is in [breadboard-layout.md](breadboard-layout.md) and [`breadboard_map.png`](../../media/figures/breadboard_map.png). The parts list is in [BOM.md](BOM.md).

Tools: Crenova MS8233D multimeter (voltage, resistance, diode test), a small screwdriver for the pots, a white sheet of paper and a strip of the black tape used on the track.

**Rules for the whole procedure**

1. Power off (SW1 open) whenever you move a wire or a part.
2. Bring the circuit up in stages. Do not connect the next stage until the current one reads correctly.
3. Sides are the robot's own. LEFT channel = LM358 half B = sensor U4 (rows 14-19) = front driver (left board rows 20-28) = motor M1. RIGHT channel = LM358 half A = sensor U5 (rows 24-29) = back driver (left board rows 5-13) = motor M2.
4. Record every reading in [`data/measurements.csv`](../../data/measurements.csv) (a to-do list of readings is in [`data/todo_measurements.csv`](../../data/todo_measurements.csv)).

## Pin-outs (verify before inserting)

### LM358 (U2), DIP-8, notch toward row 1

| Pin | Function | Pin | Function |
|---|---|---|---|
| 1 | OUT A (right channel) | 8 | V+ (VL) |
| 2 | IN- A (VREF) | 7 | OUT B (left channel) |
| 3 | IN+ A (right sensor) | 6 | IN- B (VREF) |
| 4 | GND | 5 | IN+ B (left sensor) |

### NE555 (U3), DIP-8, notch at row 18

| Pin | Function | Pin | Function |
|---|---|---|---|
| 1 | GND | 8 | VCC (VBAT) |
| 2 | TRIG (tied to pin 6) | 7 | DISCHARGE (R17 to VBAT, RV2 wiper) |
| 3 | OUT (to both PN2222A collectors) | 6 | THRESHOLD |
| 4 | RESET (VBAT) | 5 | CONTROL (left open) |

### Transistors

| Part | Package | Pin order | Notes |
|---|---|---|---|
| TIP31C (Q5, Q6) | TO-220 | Looking at the printed face with the legs down: B, C, E left to right | The metal tab is the collector. Mounted with the face toward the left rails. |
| PN2222A (Q3, Q4) | TO-92 | E, B, C (pins 1, 2, 3) | Confirm with the diode test below before soldering or inserting. |

**Diode test for a transistor** (meter in diode mode, red probe on the first lead): base-to-emitter and base-to-collector should each read about 0.6-0.8 V with the red probe on the base (NPN), and open in the other direction; collector-to-emitter reads open both ways. The lead that reads a junction to both others is the base; the emitter is the one with the slightly higher junction drop.

### TCRT5000 (U4, U5), bare part

Four legs: IR LED anode and cathode, phototransistor collector and emitter. Identify them with the diode test before wiring:

- The two LED legs read about **1.1 V** forward (red probe on the anode) and open the other way. The LED side is the pair that conducts.
- The phototransistor legs do not conduct in diode mode in the dark.
- Mapping in this build: LED anode to the 220 ohm resistor (rows 18 / 28), LED cathode to GND (rows 19 / 29), collector to VL (rows 14 / 24), emitter to the 20 k load and comparator input (rows 15 / 25).
- On the earlier discrete phototransistors the short leg was the collector; do not assume the same for the TCRT5000, test it. The datasheet package order is in `PACKAGE_PINS` in [`design/circuit.py`](../../design/circuit.py).

## Stage 1: power only

No ICs, no transistors, no motors, no sensors in place.

1. Fit BT1, SW1, D7, C5, C3, C4, the orange jumper (left 1e to right red rail) and the blue GND jumper near row 30. Check the polarity of C5 and C3 (stripe = negative).
2. Resistance check before power: red rail to blue rail on each board should not read a short (a capacitor charging is fine; a steady near-0 ohm is not).
3. Switch on. Expected:

| Point | Expected |
|---|---|
| Battery open circuit | about 6.44 V (fresh cells, measured 2026-12-12) |
| Left rails (VBAT) | the same as the battery |
| Right red rail (VL), light load | about 6.18 V, which is VBAT minus the D7 drop |
| Switch off | 0 V everywhere |

4. If VL is missing: check D7 orientation (stripe at left 1a) and the orange jumper.

## Stage 2: threshold reference

1. Fit R9 10k, RV1, R10 2k and C9 as in the layout. Power on.
2. Turn RV1 end to end and watch row 5: it must sweep smoothly. If it does not move, check that the pot legs are in rows 3, 5, 7 and the wiper is the middle leg (row 5).
3. Leave RV1 near the middle for now. VREF is set properly in stage 4.

## Stage 3: one sensor channel at a time

Do the LEFT channel (U4, rows 14-19) first, then repeat for the RIGHT channel (U5, rows 24-29, same pattern). Keep the other channel unplugged.

1. Power off. Fit the 220 ohm LED resistor (R1 / R2), the 20 k load (R3 + R21 / R4 + R24, two 10 k in series to GND), the VL jumper to row 14 / 24 and the LED GND jumper to row 19 / 29. Do not yet fit the comparator input resistor.
2. Confirm the load: resistance from row 15 (25) to GND with power off reads about 20 k. If it reads about 10 k, one of the two series resistors is missing or bridged.
3. Plug in the TCRT5000 (pin ID by diode test, above). Hold it lens-down about 3 mm over a sheet of white paper. Power on and measure the **sense node** (row 15 or 25):
   - over **white**: a high reading, write it down (call it V_white);
   - over **black tape**: a low reading (V_tape);
   - lifted off with nothing under it: near 0 V.
4. The two readings must be clearly different. If the sensor reads near 0 V over white, suspect reversed phototransistor legs (this happened on 2026-12-12). If it does not drop over tape, suspect the sensor being too high or its lens not facing down (2026-12-14).

Record V_white and V_tape for each side: they are the numbers the threshold is set from.

## Stage 4: set VREF and check the comparators

1. Choose the threshold. The design value is **VREF ≈ 1.5 V**: with the TCRT5000 saturating over white (≈ VL − 0.2 V) and reading a few tenths of a volt over tape, 1.5 V sits near the geometric midpoint of the two reflectances and leaves margin on both sides (see the report's threshold section). If your tape reading is unusually high, keep VREF at least 0.5 V above it; if your white reading is unusually low, keep VREF at least 0.5 V below it. VREF is shared by both channels.
2. Power on, put a meter on row 5 and turn RV1 until row 5 reads that value. Record it, together with the white and tape readings, in `data/measurements.csv` (todo T01–T03).
3. Power off. Fit U2 (notch toward row 1; check pins against the table above), C8, the input resistors R5 / R6 (10k), the hysteresis pairs R7 + R22 / R8 + R25 (two 100k in series each) and the VREF jumpers (pins 2 and 6 to row 5).
4. Power on. With the **drivers still not fitted**, measure the comparator output (pin 7 for the left channel, pin 1 for the right):

| Sensor over | Expected output |
|---|---|
| White | High, about VL − 1.1 V (4.4 V measured with VL = 5.5 V on 2026-12-12) |
| Black tape | Low, about 0.05 V (measured 0.045 to 0.055 V) |

5. The output must flip cleanly, without hovering in between, when you slide the tape under the sensor. The 200 k hysteresis resistors provide a small dead band.
6. If an output does not follow its sensor: trace pin by pin. On 2026-12-12 a 10 k input resistor sat in the wrong LM358 pin row.

## Stage 5: one driver at a time (wheels off the ground)

Lift the robot or remove the wheels from the table so the motors can run freely. Leave the NE555 out of the circuit for now: with the 555 unplugged the PN2222A collectors are tied to nothing, so first test the drivers with a temporary jumper from VBAT to the PN2222A collector row (back driver collector row 5, front driver collector row 21). Remove that jumper in stage 6.

Start with the **BACK driver (RIGHT channel)** and repeat for the FRONT driver (LEFT channel).

1. Fit R12 (1k), Q4 (PN2222A), the 100 ohm parallel pair R14 + R26, Q6 (TIP31C), R16 (470) pull-down, the emitter GND jumper (row 13), motor M2 (collector row 12 and row 16), D6 and C7. Check D6 stripe toward row 16 / 17 and the motor wire in the **collector row** (a motor wire one row off was a real fault on 2026-12-12).
2. Fit the D8 speed diode (left red rail to row 16, stripe at row 16), the row 16 to row 17 jumper, and the temporary VBAT-to-collector jumper.
3. Put the sensor over white (comparator high). The motor must run. Measure on the TIP31C when it is ON:
   - base (row 11): about **0.8 V**;
   - collector (row 12): about **0.1 V**.
4. Put the sensor over black tape (comparator low): the motor must stop, the TIP31C base falls to about 0 V, the collector rises to the motor-rail voltage.
5. Mid-way problems:
   - Motor runs all the time and ignores its sensor: check the 470 ohm pull-down and the flyback diode are on the right rails (this took about 5 hours to find on 2026-12-12).
   - Motor never runs: check the motor wire is in the collector row and the TIP31C pin order.
6. Repeat for the FRONT driver (LEFT channel): R11, Q3, R13 + R23, Q5, R15, emitter jumper at a28, M1 (collector row 27, supply row 16), D5, C6.

## Stage 6: connect the NE555 and set speed

1. Remove the temporary jumpers. Fit U3 across the seam (left legs in left column j, right legs in right column a; notch at row 18), R17 (1k), D9 and D10 (1N4148, orientation as in the layout), C10 and C11, RV2, and the grey jumpers from each PN2222A collector to pin 3.
2. Before connecting the grey jumpers, check pin 3 with the meter: it should swing between 0 and about 4.6 V (measured 2026-12-14) and the average reading should change as RV2 is turned.
3. Connect the grey jumpers. With both sensors over white and the wheels off the ground, both motors should run, and turning RV2 should vary their speed.
4. Both motors must stop over tape regardless of the speed setting: the comparators decide **which** motor runs, the 555 decides **how hard**.

## Stage 7: mount the sensors and test on the floor

1. Mount the green mini breadboard under the front lip with both TCRT5000s **lens down, about 3 mm above the floor**. Lens facing sideways, or a 6-8 mm height, caused the failure on 2026-12-14 (the robot did not stop over tape); the 3 mm TCRT5000 setup fixed it.
2. Check the sense nodes (row 15 and row 25) over white and over tape again at this height and, if they changed from stage 3, re-set VREF as in stage 4.
3. Test on the floor in this order:
   1. a **straight** piece of tape;
   2. a **gentle curve**;
   3. a **sharp curve** and an S-bend (the demo run, [`track_run.mp4`](../../media/video/track_run.mp4), used a replica track, not the official course);
   4. again with **partly used cells**.
4. Change the cells when VBAT under load falls below 4.6 V (the NE555 supply limit; see the battery-life simulation in the report).
5. Keep the right wheel clear of the 100 uF capacitor: a rubbing capacitor made the right wheel run only when the left one did (2026-12-14).

## Troubleshooting table

From [`data/debug_log.csv`](../../data/debug_log.csv).

| Symptom | How it was isolated | Root cause | Fix |
|---|---|---|---|
| Sensor reads near 0 V over white | Measured the emitter node over white and black | Phototransistor legs reversed (on those parts the short leg was the collector) | Short leg to VL, long leg to the load |
| Comparator output does not follow its sensor | Traced pin by pin with the meter | A 10k input resistor in the wrong LM358 pin row | Move it to the correct row |
| Motor does not run | Continuity from the motor lead to the TIP31C collector row | Motor wire one row off | Move it to the collector row |
| Unexpected readings on one channel | Continuity and resistance checks | Two leads touching | Separate them |
| Front (left) motor runs continuously and ignores its sensor | Photo review of the driver rows and rail checks | 470 ohm leg and flyback diode leg swapped between GND and + rails | Move both legs to the correct rails |
| Motors seem dead after fitting the speed diode | Forced-test sequence: sensor nodes, then driver nodes | Sensors were not seeing a white surface (not a wiring fault) | Test over white |
| One motor runs inconsistently | Swap test: each driver on each motor | Fault in that motor or its leads (not the circuit) | Fix or replace the motor / leads |
| Robot runs straight over black after the threshold pot was changed to B100K | Measured row 5 | VREF no longer at its set point | Reset VREF to about 1.5 V |
| Right wheel only runs while the left runs | Annotated photo review | Probably the 100 uF capacitor rubbing the right tyre | Reposition it |
| Robot does not stop over tape after the sensors moved to the mini board | Row 5 / 15 / 25 measurements and photo review | Discrete LED and phototransistor lay flat, lenses sideways, 6-8 mm high; LED light could leak to the detector | Use TCRT5000 sensors, lens down, about 3 mm above the floor |
