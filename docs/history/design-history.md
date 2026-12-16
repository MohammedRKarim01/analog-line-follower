# Design history and decisions

The design went through three revisions, each driven by something learned on the bench. Reference designators are stable across revisions, so removed parts leave gaps (no U1, C1, C2, D1–D4, Q1, Q2 or R18–R20), as is normal after engineering changes.

## Revision summary

| | Rev A (plan) | Rev B plan (2026-12-11) | Rev B as built (2026-12-12 … 14) | Rev C (2026-12-16) |
|---|---|---|---|---|
| Battery | 2 × 4×AA (≈12 V) | 1 × 4×AA (≈6.4 V) | 1 × 4×AA | same |
| Logic rail | L7805 → 5 V regulated | D7 1N4007 + 100 µF, unregulated | same | same |
| Sensors | IR LED + phototransistor | same | same, ~6–8 mm high; moved to a mini board on 12-14 | **TCRT5000 reflective, lens-down ~3 mm** |
| Sensor load RE | 10 kΩ | 10 kΩ | **20 kΩ** (2 × 10 kΩ) | same |
| LED resistor | 220 Ω | 270 Ω (220 + 47) | **220 Ω** | same |
| Hysteresis | 220 kΩ | 220 kΩ | **200 kΩ** (2 × 100 kΩ) | same |
| Threshold pot / bottom R | 10 kΩ / 3.3 kΩ | same | **10 kΩ / 2 kΩ**, pot → **B100K** on 12-14 | same |
| TIP31C base R | 47 Ω | 47 Ω | **50 Ω** (2 × 100 Ω ∥) | same |
| Speed control | none | none | **D8** series diode (12-13), **NE555 PWM** gating both drivers (12-14) | same |
| Debug LEDs | planned (D3/D4) | planned | not fitted | not fitted |

Rev C changed only the sensors (parts, mounting and height). Every other as-built value was already in place by 2026-12-14.

## Decisions and the reasoning behind them

**Drop the regulator (Rev A → B).** A 7805 needs its input about 2 V above its output, so 5 V logic needs at least 7 V in. Four alkaline AA cells give at most about 6.4 V, so keeping the regulator would have meant a second pack, and the chassis had room for only one. Rev B feeds the logic from the battery through D7, with C3 smoothing the rail. The rail is not regulated, but the design is **approximately ratiometric**: VREF is a fixed fraction of VL, and the LED current and the comparator's high level also fall with VL (each with a fixed offset). The thresholds and the signals therefore drop together as the cells drain. The tracking is not perfect, and the reflectance window narrows on weak cells. This was checked in simulation before any hardware was changed.

**Two transistors per motor.** A TT motor draws several hundred milliamps at start (about 0.6 A in the estimated motor model). The TIP31C needs tens of milliamps of base current to saturate at that current, far more than an LM358 output can source. The PN2222A emitter follower supplies that current, so the comparator itself delivers well under 1 mA.

**Hysteresis.** Positive feedback (200 kΩ) from each comparator output to its + input gives two trip points. The slow edge of the tape and the motor noise on the supply then can't make the output chatter.

**Speed control: diode first, then PWM.** A series 1N4007 (D8) in the motor supply drops about 0.7–0.8 V. It was a quick, fixed slow-down. The NE555 astable then gave adjustable speed. Its output feeds the PN2222A collectors, so when pin 3 is low neither TIP31C can turn on. The comparators still decide *which* motor runs, and the 555 decides *how hard*. Steering diodes around the B100K speed pot make the duty adjustable at an almost constant period. A potentiometer in series with a motor was rejected because it can't carry the current.

**Sensors: discrete pairs → TCRT5000 at 3 mm (the fix that made it work).** The discrete IR LED and phototransistor worked on the bench: 2.6 V over white vs 0.35 V over a dark surface at 7 mm. Once moved under the chassis, though, they lay flat with their lenses sideways, 6–8 mm above the floor, with no barrier between LED and detector, and the robot drove over the tape. The TCRT5000 puts the emitter and detector side by side behind an optical barrier and a daylight filter, with peak response at 2.5 mm. Mounted lens-down at about 3 mm, the robot followed a replica track end to end in the recorded run. Reflected IR falls off quickly with distance. A higher sensor also sees a wider spot and more ambient light, which blurs the tape edge. The TCRT5000 is a bare component, not a breakout module, so it meets the course rules.

**Values built from what was on hand.** 47 Ω → 2 × 100 Ω in parallel; 220 kΩ → 2 × 100 kΩ in series; 20 kΩ → 2 × 10 kΩ in series; 3.3 kΩ → 2 kΩ. Every calculation in this repository uses the as-built values.

## Known limitations

- **Bang-bang steering.** Each motor is fully on or off, so the robot weaves slightly about the line. Proportional control would be smoother and faster.
- **No lost-line memory.** If both sensors end up on the same side of the tape, both see white and the robot drives straight. An analog latch that remembers the last turn would fix this.
- **LM358 common-mode range.** Over white the saturated sensor (≈VL − 0.2 V) exceeds the LM358's specified input range (0 to VCC − 1.5 V). TI's LM358 datasheet (Input Common-Mode Range) states that the output phase stays correct as long as at least one input is inside the valid range, and TI's application note SLOA277 says the same for comparator use. Here the inverting input (VREF ≈ 1.5 V) is always in range, so the behaviour is within the datasheet's statement. A 10 kΩ load would bring the white level back inside the range with margin to spare.
- **No bypass capacitor on the motor rail.** VM rides above the battery while both motors are switched off. A 10 µF + 100 nF capacitor to ground is the first planned Rev D change (see the report's design-review section).
- **Breadboard construction.** Intermittent contacts caused most of the debugging time. A soldered perfboard would be the next step.
