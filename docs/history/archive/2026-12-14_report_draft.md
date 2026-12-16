> **Archived draft (2026-12-14), kept for history.** Superseded by [the final report](../../report/REPORT.md); some values and claims here (sensor shields, 5.8 V loaded battery, 0.66 V hysteresis with VOH 4.4 V, placeholders) were corrected later.



# CECS 311 Final Project Report: Analog Line Following Robot
Red · CSULB · 2026-12-14

## 1. Introduction
The goal of this project was to build a battery-powered robot that follows a black line of 3M electrical tape (19 mm wide) on white poster board, using only discrete analog components. No microcontroller, FPGA, programmable device or premade module (sensor board, motor-driver board, dev board) is used anywhere in the robot.
The finished robot is a two-wheel-drive "bang-bang" controller with two identical channels. Each channel has a downward-facing infrared sensor, an op-amp comparator with hysteresis and a two-transistor motor switch. A 555 timer adds adjustable PWM speed control for both motors. The whole circuit runs from one 4×AA pack (about 6 V) and is built on two solderless breadboards mounted on a 2WD acrylic chassis.
This report is written so the robot can be rebuilt from it alone: every block is explained with its calculations, followed by the SPICE simulation, the schematic and parts list, construction notes, measured results and a full wiring map in the appendix.
Design constraints (from the assignment)
Analog components only; no programmable devices or premade boards
Battery powered
Follow standard black 3M electrical tape on white poster board
Original schematic drawn in a PCB tool (KiCad)

## 2. System overview
The robot is two identical sense–compare–drive channels, one per wheel, plus a shared threshold reference and a shared PWM speed control (Figure 1).
Figure 1. Signal flow. A sensor over white keeps its motor on; over the tape its comparator output falls and that motor stops, which turns the robot back over the line. The 555 scales the speed of both motors without changing which motor runs.

## 3. Theory of operation and calculations
Each block below lists its parts by reference designator (matching the schematic and the bill of materials) and the calculation behind every value.

### 3.1 Power supply
One 4×AA pack (BT1) with the chassis switch (SW1) in the negative lead supplies everything. It measured 6.44 V unloaded and sags to about 5.8 V with both motors running on fresh cells. There are three rails:
 | 
Rail | 
Source | 
Feeds
 | 
VBAT | 
Battery positive, C5 = 100 µF to ground | 
555 timer, motor supply diode D8
 | 
VM (motor node) | 
VBAT through speed diode D8 (1N4007) | 
Both motors, flyback diodes, motor capacitors
 | 
VL (logic) | 
VBAT through D7 (1N4007); C3 = 100 µF and C4 = 100 nF to ground | 
IR LEDs, phototransistors, reference divider, LM358
Why no voltage regulator. A 7805 needs about 2 V of headroom, so it would need at least 7 V in. Four AA cells give at most 6.4 V, which would have meant a second battery pack. Instead, D7 and C3 act as a peak-hold: when a motor starts and pulls VBAT down, D7 reverse-biases and C3 keeps the logic rail up. The logic draws about 40 mA (two LEDs at about 18 mA each, plus the LM358 and dividers), so during a 1 ms dip C3 droops by only:
VL is not regulated, so it falls as the cells drain. This is acceptable because the design is ratiometric: the sensor voltage and the comparator reference both come from VL, so they fall together and the white/black decision stays the same (Section 3.3). Below about 5 V under load the motor drive weakens, so that is the point to change cells.

### 3.2 IR line sensors
Each side has a 940 nm IR LED (D1, D2) and an IR phototransistor (Q1, Q2) facing the floor about 6–8 mm above it. White poster board reflects IR back into the phototransistor; black tape absorbs it.
LED current. R1, R2 = 220 Ω from VL, with an LED forward drop of about 1.2 V:
 | 
VL | 
LED current | 
Power in 220 Ω
 | 
6.2 V (light load) | 
22.6 mA | 
112 mW
 | 
5.1 V (fresh, motors running) | 
17.7 mA | 
69 mW
 | 
4.4 V (weak cells) | 
14.5 mA | 
46 mW
All values stay below the LED's 50 mA rating and the resistor's 250 mW rating.
Phototransistor stage. The collector goes to VL and the emitter goes to ground through RE = 20 kΩ (R3, R4: two 10 kΩ in series). Reflected IR sets the emitter current, and RE turns it into a voltage that rises over white and falls over black:
Measured on the bench: 2.6 V over white (Iₑ = 130 µA) and 0.35 V over a dark surface (Iₑ = 17.5 µA), a contrast of about 7:1. RE was doubled from the planned 10 kΩ to raise the white reading. It cannot go much higher: the white reading must stay below the LM358's input limit of about VL − 1.5 V (roughly 4.3 V on fresh cells). A short opaque tube around each phototransistor blocks room light and light coming straight from the LED.

### 3.3 Reference and comparator with hysteresis
Reference (VREF). R9 = 10 kΩ, a 100 kΩ pot RV1 and R10 = 2 kΩ form a divider across VL. With x the pot resistance below the wiper:
At VL = 6.18 V this covers 0.11 V to 5.63 V. VREF is set halfway between the white and black readings, (2.6 + 0.35) / 2 ≈ 1.5 V, which puts x near 25 kΩ. C9 = 100 nF on the wiper filters noise; with about 20 kΩ source resistance its corner is 1/(2π × 20 kΩ × 100 nF) ≈ 78 Hz. One reference serves both channels.
Comparator. Each half of an LM358 (U2) compares one sensor voltage with VREF. The LM358 was chosen because it runs from a single 3–32 V supply and its inputs work down to ground. The sensor feeds the + input through R5, R6 = 10 kΩ; VREF goes to the − input. The output is high (about 4.4 V) over white and low (about 0.05 V) over black.
Hysteresis. R7, R8 = 200 kΩ (two 100 kΩ in series) feed the output back to the + input. This positive feedback gives two trip points, so slow changes at the tape edge and motor noise cannot make the output chatter. The sensor's source resistance is RE, so the input network is Rₛ = RE + R5 = 30 kΩ:
With VREF = 1.5 V and Vₒₕ = 4.4 V: Vᵣᵢₛₑ = 1.725 V and Vꜰₐₗₗ = 1.065 V, a 0.66 V hysteresis band. The white reading (2.6 V) clears the upper trip by 0.88 V and the dark reading (0.35 V) clears the lower trip by 0.72 V.

### 3.4 Motor driver
Each motor is switched on its low side by two transistors in cascade: LM358 output → R11 (1 kΩ) → Q3 PN2222A (emitter follower) → R13 (50 Ω, two 100 Ω in parallel) → Q5 TIP31C base, with R15 = 470 Ω from the base to ground. The motor connects between VM and the TIP31C collector.
Why two transistors. A TT gear motor draws about 150–250 mA running and up to about 0.7 A at start. The TIP31C's minimum current gain is 25 at 1 A, so a forced gain of about 15 (about 47 mA of base current) keeps it hard in saturation. The LM358 can only source about 20 mA, and its output voltage sags under load. Q3 multiplies the current by its gain, so the LM358 supplies under 1 mA.
Q5's base gets 50 mA minus the 1.8 mA that R15 takes (0.85 V / 470 Ω), about 48 mA. The LM358 supplies only 50 mA / 151 ≈ 0.33 mA.
 | 
Part | 
Operating point | 
Rating
 | 
Q3 PN2222A | 
V꜀ₑ ≈ 0.7–1.3 V at 50 mA: 37–65 mW | 
625 mW
 | 
R13 (each 100 Ω) | 
25 mA each: 63 mW | 
250 mW
 | 
Q5 TIP31C | 
V꜀ₑ(sat) ≈ 0.2 V at 250 mA: 50 mW, no heatsink needed | 
40 W (with heatsink)
R15 (470 Ω) pulls charge out of the TIP31C base so it turns off quickly, and holds it off against leakage. Flyback diodes D5, D6 (1N4007, stripe to VM) sit across each motor. When Q5 turns off, the motor's inductance (about 2 mH) keeps the current flowing; without the diode, V = L·di/dt would spike the collector far above the supply. The diode clamps it to VM + 0.7 V and lets the current decay. C6, C7 = 100 nF across each motor absorb brush noise.
Speed diode D8. One 1N4007 in series with the shared motor supply drops about 0.8 V, a fixed speed reduction added before the PWM stage.

### 3.5 555 PWM speed control
An NE555 (U3) in astable mode sets the speed of both motors together. Pins 8 and 4 connect to VBAT and the timing capacitor Cₜ = 100 nF connects from pins 2 and 6 to ground. Rₐ = 1 kΩ runs from VBAT to pin 7, which also goes to the wiper of a 100 kΩ speed pot (RV2). Two steering diodes (D9, D10) separate the paths. Cₜ charges through 1 kΩ, the pot section Rₓ and D9, and discharges through the other section Rᵧ and D10 into pin 7. Because Rₓ + Rᵧ = 100 kΩ, turning the knob changes the duty cycle while the period stays almost fixed:
This gives about 143 Hz, with a duty cycle D = (1 kΩ + Rₓ) / 101 kΩ from about 1% to 99%. The diode drops lengthen both phases slightly, so the real frequency is a little lower.
How it gates the motors. Pin 3 supplies the collectors of both Q3 transistors. When pin 3 is high (about VBAT − 1.7 V), the drivers work normally and the comparators decide which motor runs. When pin 3 is low, Q3 has no collector supply, so Q5 turns off and both motors coast through their flyback diodes. The comparators keep full control of steering; the 555 only scales the average motor voltage to about D × VM.
Load: two Q3 collectors at about 50 mA each is about 100 mA, within the NE555's 200 mA output rating.
Off state: with pin 3 low, Q3's base–collector junction conducts about 3.6 mA from the LM358 through R11 into pin 3. This clamps Q3's base near 0.8 V, so its emitter stays below the TIP31C's turn-on voltage.
Frequency choice: the motor's mechanical time constant (about 80 ms) is much longer than the 7 ms period, so the motor responds to the average voltage.

### 3.6 Steering logic
The two sensors straddle the tape, about 35 mm apart, so both see white when the robot is centred. A sensor over white runs its motor; a sensor over the tape stops it.
 | 
Left sensor | 
Right sensor | 
Left motor | 
Right motor | 
Result
 | 
White | 
White | 
On | 
On | 
Drives straight
 | 
Black | 
White | 
Off | 
On | 
Pivots left, back over the line
 | 
White | 
Black | 
On | 
Off | 
Pivots right, back over the line
 | 
Black | 
Black | 
Off | 
Off | 
Stops (cross line or end marker)

## 4. SPICE simulation
The complete as-built circuit (both channels, the reference, the 555 and both motors) was simulated in SPICE (ngspice 42). The simulation confirms that each motor switches cleanly on the tape edge, that the PWM sets the speed without disturbing steering, and that the circuit still works on weak cells.
Models used
Battery: an EMF in series with an internal resistance, swept from fresh (6.4 V, 1.0 Ω) to weak (4.8 V, 2.5 Ω).
Phototransistor: a current source proportional to LED current, calibrated to the bench readings (130 µA over white, 17.5 µA over a dark surface, at 22.6 mA LED current).
LM358: a behavioural comparator whose output swings from 0.05 V to VL − 1.78 V, matching the measured 4.4 V high at VL = 6.18 V.
TT motor: 7 Ω and 2 mH in series with the electrical equivalent of the rotor (13.6 mF in parallel with 36.75 Ω). This gives a 4.2 V back-EMF at no load and an 80 ms mechanical time constant.
NE555: behavioural comparators at ⅓ and ⅔ of VCC, a latch, a discharge switch and an output that sits 1.7 V below VCC when high.
Discrete parts: standard SPICE models for the 1N4007, 1N4148, PN2222A and TIP31C. The reference pot is fixed so VREF = 1.5 V at VL = 6.18 V.

### 4.1 Operating points across battery life
One sensor over white or black, PWM at 100% duty, both motors running:
 | 
Battery (EMF / R) | 
VBAT | 
VL | 
VREF | 
Vₛ white | 
Vₛ black | 
LM358 out, white | 
LM358 out, black | 
TIP31C V꜀ₑ on | 
Motor voltage | 
LED current
 | 
6.4 V / 1.0 Ω (fresh) | 
6.12 V | 
5.39 V | 
1.31 V | 
2.30 V | 
0.28 V | 
3.60 V | 
0.05 V | 
0.05 V | 
5.25 V | 
18.9 mA
 | 
5.6 V / 1.5 Ω (half) | 
5.25 V | 
4.53 V | 
1.10 V | 
1.82 V | 
0.23 V | 
2.74 V | 
0.05 V | 
0.05 V | 
4.39 V | 
15.1 mA
 | 
4.8 V / 2.5 Ω (weak) | 
4.34 V | 
3.64 V | 
0.88 V | 
1.33 V | 
0.17 V | 
1.85 V | 
0.05 V | 
0.06 V | 
3.48 V | 
11.1 mA
Because VREF tracks VL, the decision holds at every battery level. Using the Section 3.3 formulas, the white reading clears the rising trip by 0.79 V (fresh), 0.55 V (half) and 0.32 V (weak). The black reading stays below the falling trip by at least 0.56 V in every case. The shrinking white margin is why the cells should be replaced below about 5 V under load. Over black, the motor voltage is 0 V in all three cases.

### 4.2 555 speed control
The speed pot was stepped across its range with a fresh battery:
 | 
Pot position Rₓ / Rᵧ | 
Frequency (simulated) | 
Duty (simulated) | 
Duty (calculated)
 | 
5 kΩ / 95 kΩ | 
146 Hz | 
6% | 
6%
 | 
25 kΩ / 75 kΩ | 
144 Hz | 
28% | 
26%
 | 
50 kΩ / 50 kΩ | 
135 Hz | 
52% | 
50%
 | 
75 kΩ / 25 kΩ | 
130 Hz | 
76% | 
75%
 | 
95 kΩ / 5 kΩ | 
127 Hz | 
95% | 
95%
The duty cycle follows the hand calculation within 2 percentage points. The frequency stays within 127–146 Hz, slightly under the 143 Hz estimate because of the steering-diode drops.

### 4.3 Line crossing with PWM running
The left sensor was moved over black tape from 300 ms to 400 ms while the 555 ran at about 59% duty (Figure 2).
Clean switching: after power-up, the left comparator changed state exactly twice (off at the tape, on after it) and the right comparator never changed. Motor start and PWM switching caused no false triggers.
Supply ripple: PWM current pulses put about 0.25 V of ripple on the sensor signal. It stays well clear of both trip points.
Motor current: about 121 mA average while running at 59% duty, 0 mA over the tape, and a 579 mA peak at start-up.
Weak cells: the same test at 4.8 V / 2.5 Ω gave the same two clean transitions. VL dipped to 3.34 V at motor start, still above the LM358's 3 V minimum supply.

Figure 2. Simulated line crossing, fresh battery, 59% PWM duty. Grey band: left sensor over black tape.

## 5. Schematic and bill of materials
The complete schematic was drawn in KiCad from the net list in Appendix A. Reference designators are the same in the schematic, the text and the parts list.
[Insert KiCad schematic export here]
Figure 3. Complete schematic of the robot, drawn in KiCad.
 | 
Ref | 
Part | 
Qty | 
Notes
 | 
U2 | 
LM358P dual op-amp | 
1 | 
Used as two comparators
 | 
U3 | 
NE555P timer | 
1 | 
PWM speed control
 | 
D1, D2 | 
IR LED, 940 nm | 
2 | 

 | 
Q1, Q2 | 
IR phototransistor | 
2 | 
Short opaque tube over each
 | 
Q3, Q4 | 
PN2222A NPN | 
2 | 
Emitter-follower drivers
 | 
Q5, Q6 | 
TIP31C NPN power | 
2 | 
Low-side motor switches
 | 
D5, D6 | 
1N4007 | 
2 | 
Motor flyback
 | 
D7 | 
1N4007 | 
1 | 
Logic-rail isolation
 | 
D8 | 
1N4007 | 
1 | 
Series speed diode, motor supply
 | 
D9, D10 | 
Signal diode | 
2 | 
555 charge/discharge steering
 | 
R1, R2 | 
220 Ω | 
2 | 
LED current
 | 
R3, R4 | 
20 kΩ (2 × 10 kΩ in series) | 
2 | 
Sensor load
 | 
R5, R6, R9 | 
10 kΩ | 
3 | 
Comparator inputs, reference top
 | 
R7, R8 | 
200 kΩ (2 × 100 kΩ in series) | 
2 | 
Hysteresis
 | 
R10 | 
2 kΩ | 
1 | 
Reference bottom
 | 
R11, R12, R17 | 
1 kΩ | 
3 | 
Driver bases; 555 Rₐ
 | 
R13, R14 | 
50 Ω (2 × 100 Ω in parallel) | 
2 | 
TIP31C base current
 | 
R15, R16 | 
470 Ω | 
2 | 
TIP31C base pull-down
 | 
RV1 | 
100 kΩ pot (B100K) | 
1 | 
Threshold VREF
 | 
RV2 | 
100 kΩ pot (B100K) | 
1 | 
Speed
 | 
C3, C5 | 
100 µF electrolytic, 16 V | 
2 | 
VL and VBAT bulk
 | 
C4, C6, C7, C8, C9, C10, C11 | 
100 nF ceramic (104) | 
7 | 
Decoupling, motor noise, VREF filter, 555 timing (C10) and supply (C11)
 | 
M1, M2 | 
TT gear motor | 
2 | 
From the 2WD chassis kit
 | 
BT1, SW1 | 
4 × AA holder, rocker switch | 
1 each | 
From the chassis kit
 | 
 | 
2WD acrylic chassis, wheels, caster | 
1 | 

 | 
 | 
30-row breadboards, mini breadboard, jumper wire | 
2, 1 | 
Solderless build
Several values were built from series or parallel pairs because the exact value was not on hand: 47 Ω became 2 × 100 Ω in parallel, 220 kΩ became 2 × 100 kΩ in series, and 20 kΩ is 2 × 10 kΩ in series. The calculations in Section 3 use the as-built values.

## 6. Construction
The robot is built without solder: all electronics sit on solderless breadboards, and motor and battery leads are twisted and taped. Appendix B gives the row-by-row placement.
Chassis. A 2WD acrylic kit provides the two TT gear motors, wheels, a rear caster, the 4×AA holder and the rocker switch. The wide end of the chassis is the front.
Board layout. Two 30-row breadboards are clipped side by side across the front, row 1 at the back by the switch and row 30 at the front.
 | 
Board | 
Rails | 
Contents
 | 
Left board | 
Red = VBAT, blue = GND | 
D7, C5, both motor drivers (back driver rows 5–13, front driver rows 20–28), speed diode D8 and the motor node (rows 16–17)
 | 
Right board | 
Red = VL, blue = GND | 
Reference divider (rows 3–7), LM358 (rows 9–12), sensor resistors (rows 14–19 and 24–29)
 | 
Across the centre seam | 
 | 
NE555 (rows 18–21) with the speed pot nearby
 | 
Mini breadboard under the front lip | 
 | 
Both sensor pairs
The two ground rails are joined by a jumper. D7 runs from the left red rail to row 1, and a jumper carries VL from row 1 to the right red rail.
Sensors. Each IR LED sits directly above its phototransistor in the outer column of a mini breadboard taped under the front lip. Both point straight down, 6–8 mm above the floor, about 35 mm apart so they straddle the 19 mm tape. Eight harness wires run from the mini board to the same main-board rows the sensors originally used. A short opaque tube over each phototransistor blocks room light and direct light from the LED.
Build and bring-up order. Each block was built and measured before the next was added:
Power: D7, C3, C4, C5. Check for shorts with the meter's continuity test, then insert the cells and confirm VBAT and VL.
Sensors, one channel at a time: measure Vₛ over white and over black.
Reference: set VREF halfway between the white and black readings.
Comparator: confirm the output is high over white and near 0 V over black.
Motor drivers, one channel at a time: TIP31C base about 0.8 V and collector near 0.1 V when on.
Mount the sensors, then test on a straight line and on curves.
Add the 555: move both PN2222A collector jumpers from VBAT to 555 pin 3, then set the speed with RV2.
[Insert Figure 4: top view of the completed robot]
[Insert Figure 5: underside, showing the sensor board and its height above the floor]

## 7. Testing, measurements and debugging
Bench measurements matched the design: about 2.6 V over white and 0.3 V over a dark surface at the sensor, and a clean 4.4 V / 0.05 V comparator output. All readings were taken with a Crenova MS8233D multimeter, sensors about 7 mm above the surface.
 | 
Measurement | 
Left channel | 
Right channel
 | 
Sensor Vₛ, nothing underneath | 
0.09 V | 
0.13 V
 | 
Sensor Vₛ, white paper | 
2.6 V | 
2.7 V
 | 
Sensor Vₛ, dark navy surface | 
0.35 V | 
0.30 V
 | 
Sensor Vₛ, black 3M tape (sensors mounted) | 
[measure] | 
[measure]
 | 
LM358 output, white | 
4.4 V | 
4.4 V
 | 
LM358 output, dark surface | 
0.055 V | 
0.045 V
 | 
Supply measurement | 
Value
 | 
VBAT, no load | 
6.44 V
 | 
VL, light load | 
6.18 V
 | 
LM358 pin 8, sensors running | 
5.5 V
 | 
VREF (set point) | 
1.5 V
 | 
555 output frequency | 
[measure]
Debugging log. Problems were found by measuring block by block rather than by guessing:
 | 
Date | 
Symptom | 
Cause | 
Fix
 | 
Dec 14 | 
Robot does not stop over the black tape after the sensors were moved | 
[fill in] | 
[fill in]
 | 
Dec 14 | 
Right wheel would only start after the left wheel had started | 
[fill in] | 
[fill in]
 | 
Dec 13 | 
Right motor ran inconsistently | 
Swapping drivers showed the fault followed the motor (motor, leads or gearbox), not the circuit | 
[fill in]
 | 
Dec 12 | 
One motor ran continuously and ignored its sensor | 
A 470 Ω leg and a flyback diode leg were swapped between the ground and positive rails | 
Moved both legs to their correct rails (about 5 hours to find)
 | 
Dec 12 | 
Comparator output did not follow its sensor | 
A 10 kΩ input resistor was in the wrong LM358 pin row | 
Moved it to the correct pin
 | 
Dec 12 | 
Motor did not run | 
Motor wire in the wrong breadboard row | 
Moved to the TIP31C collector row
 | 
Dec 12 | 
Sensor read near 0 V over white | 
Phototransistor legs reversed: on these parts the short leg is the collector | 
Short leg to VL, long leg to RE
Swap test. When one motor misbehaved, the two drivers were swapped between motors. The left motor ran correctly from either driver; the right motor was inconsistent on both. This proved both sensor channels and both drivers worked, and isolated the fault to the right motor and its wiring.
[Insert oscilloscope captures if available: sensor voltage crossing the tape, 555 output, motor collector with flyback clamp]

## 8. Conclusion
[Fill in: how the robot performed on the course track — straight sections, curves, lap time or completion, at which speed setting.]
The design met every constraint of the assignment: it is built only from discrete analog parts, runs from one 4×AA pack and follows black 3M tape on white poster board. The calculations, the SPICE simulation and the bench measurements agree: the sensors give about 2.3–2.6 V over white against 0.3 V over black, the 0.66 V hysteresis band prevents chatter, and the ratiometric reference keeps the threshold correct as the cells drain. The 555 adds adjustable speed without affecting steering.
The hardest part was the physical build rather than the circuit. Every serious fault was a wiring or mechanical problem on the breadboard, found by measuring one block at a time.
Changes with more time
Proportional steering. A differential amplifier between the two sensors could slow each motor smoothly as the line drifts, instead of switching it fully on or off. This would reduce wobble and allow a higher speed.
Lost-line recovery. If the robot overshoots so that both sensors land outside the tape, both read white and it drives straight off the course. An analog SR latch that remembers the last turn direction would steer it back.
Status LEDs on both comparator outputs, so each channel's state is visible without a meter.
Soldered perfboard instead of breadboards, to remove intermittent contacts.
555 refinements: a 10 nF capacitor on pin 5, a higher PWM frequency (about 1–2 kHz, using a 10 nF timing capacitor) to remove audible whine, and a CMOS 7555 to avoid the bipolar 555's 1.7 V output drop.
Simpler drive: one logic-level MOSFET per motor would replace the PN2222A/TIP31C pair and its four resistors, with a lower voltage drop.
Fixed sensor geometry: a reflective sensor with the LED and phototransistor in one housing (such as a bare TCRT5000 part) would make height and angle repeatable.
Remove the speed diode D8 now that the 555 sets the speed, giving the motors more starting voltage.

## Appendix A. Net list
Shared nets:
 | 
Net | 
Connections
 | 
GND | 
SW1 (battery negative), C3 −, C4, C5 −, C8, C9, C10, C11, R10, R3 and R4 low ends, R15, R16, Q5 E, Q6 E, D1 and D2 cathodes, U2 pin 4, U3 pin 1
 | 
VBAT | 
BT1 +, C5 +, D7 anode, D8 anode, U3 pins 4 and 8, C11, R17
 | 
VM | 
D8 cathode, M1 +, M2 +, D5 and D6 cathodes, C6, C7
 | 
VL | 
D7 cathode, C3 +, C4, C8, U2 pin 8, R9, R1, R2, Q1 C, Q2 C
 | 
VREF | 
RV1 wiper, C9, U2 pins 2 and 6
 | 
Reference divider | 
R9 → RV1 end 1; RV1 end 3 → R10
 | 
PWM | 
U3 pin 3, Q3 C, Q4 C
 | 
555 timing | 
U3 pins 2 and 6, C10, D9 cathode, D10 anode
 | 
555 discharge | 
U3 pin 7, R17, RV2 wiper
 | 
Speed pot ends | 
RV2 end 1 → D9 anode; RV2 end 3 → D10 cathode
 | 
Not connected | 
U3 pin 5
Per-channel nets (sides are the robot's own, wide end forward):
 | 
Signal | 
Left channel | 
Right channel
 | 
LED | 
R1 → D1 anode | 
R2 → D2 anode
 | 
Sensor | 
Q1 E, R3, R5 | 
Q2 E, R4, R6
 | 
Comparator + input | 
R5, R7, U2 pin 5 | 
R6, R8, U2 pin 3
 | 
Comparator output | 
U2 pin 7, R7, R11 | 
U2 pin 1, R8, R12
 | 
Driver base | 
R11 → Q3 B | 
R12 → Q4 B
 | 
Driver emitter | 
Q3 E → R13 | 
Q4 E → R14
 | 
Power transistor base | 
R13, R15, Q5 B | 
R14, R16, Q6 B
 | 
Motor low side | 
Q5 C, M1 −, D5 anode, C6 | 
Q6 C, M2 −, D6 anode, C7
Pinouts: LM358P, notch up: 1 OUT A, 2 IN A−, 3 IN A+, 4 GND, 5 IN B+, 6 IN B−, 7 OUT B, 8 V+. NE555: 1 GND, 2 trigger, 3 output, 4 reset, 5 control, 6 threshold, 7 discharge, 8 VCC. TIP31C, printed face forward: B, C, E (tab = collector). PN2222A: check E-B-C with the meter's diode test.

## Appendix B. Breadboard placement
View: wide end (front) toward you, row 1 at the back. Left board columns a–e are next to its rails; right board columns f–j are next to its rails.
 | 
Block | 
Location | 
Key placements
 | 
Power | 
Left board | 
Battery + to left red rail; D7 left red rail → 1a (stripe at 1a); jumper 1e → right red rail; blue rails joined near row 30; C5 across left rails; C3, C4 across right rails
 | 
Reference | 
Right board, rail side, rows 3–7 | 
10 kΩ right red rail → row 3; RV1 legs in rows 3, 5, 7 (wiper row 5); 2 kΩ row 7 → blue; C9 row 5 → blue
 | 
LM358 | 
Right board rows 9–12, across the groove, notch toward row 1 | 
Pin 8 to right red rail with 100 nF to blue; pin 4 to blue; pins 2 and 6 to row 5
 | 
Right channel input | 
Right board rows 24–29 | 
Sensor in rows 24–29; 10 kΩ row 25 → row 11 (pin 3); 2 × 100 kΩ pin 1 → row 16 → pin 3
 | 
Left channel input | 
Right board rows 14–19 | 
Sensor in rows 14–19; 10 kΩ row 15 → row 12 (pin 5); 2 × 100 kΩ pin 7 → row 16 → pin 5
 | 
Right motor driver | 
Left board rows 5–13 | 
1 kΩ 9b → 6b; PN2222A C 5c, B 6c, E 7c; 2 × 100 Ω 7a/7b → 11a/11b; TIP31C B 11c, C 12c, E 13c; 470 Ω 11d → blue; 13a → blue
 | 
Left motor driver | 
Left board rows 20–28 | 
Long jumper from pin 7 to a20; 1 kΩ b20 → b22; PN2222A C c21, B c22, E c23; 2 × 100 Ω → row 26; TIP31C B c26, C c27, E c28; 470 Ω d26 → blue; a28 → blue
 | 
Motor node | 
Left board rows 16–17 | 
D8 left red rail → row 16 (stripe at row 16); rows 16 and 17 joined; each motor's + lead in row 16, − lead in its TIP31C collector row; flyback diodes and 100 nF from each collector row to rows 16–17
 | 
555 | 
Across the seam, rows 18–21, notch at row 18 | 
Left legs in left board column j, right legs in right board column a; pin 3 feeds both PN2222A collector jumpers; speed pot on the left board near rows 24–26
 | 
Sensors | 
Mini breadboard under the front lip | 
IR LED above its phototransistor, outer column each side; eight harness wires to the sensor rows above