# Design history and decisions

Three revisions, each driven by something learned on the bench. Reference designators are stable across revisions; removed parts leave gaps (no U1, C1, C2, R18–R20), as is normal after engineering changes.

## Revision summary

| | Rev A (plan) | Rev B (2026-12-11) | Rev C (as built, 2026-12-16) |
|---|---|---|---|
| Battery | 2 × 4×AA (≈12 V) | 1 × 4×AA (≈6.4 V) | 1 × 4×AA |
| Logic rail | L7805 → 5 V regulated | D7 1N4007 + 100 µF peak-hold, unregulated, ratiometric | same |
| Sensors | IR LED + phototransistor | same | **TCRT5000** reflective, ~3 mm |
| Sensor load RE | 10 kΩ | 10 kΩ | **20 kΩ** (2 × 10 kΩ) |
| LED resistor | 220 Ω | 270 Ω (220 + 47) | **220 Ω** |
| Hysteresis | 220 kΩ | 220 kΩ | **200 kΩ** (2 × 100 kΩ) |
| Threshold pot / bottom R | 10 kΩ / 3.3 kΩ | same | **B100K / 2 kΩ** |
| TIP31C base R | 47 Ω | 47 Ω | **50 Ω** (2 × 100 Ω ∥) |
| Speed control | none | none | **NE555 PWM** gating both drivers + series diode D8 |
| Debug LEDs | planned (D3/D4) | planned | not fitted |

## Decisions and the reasoning behind them

**Drop the regulator (Rev A → B).** A 7805 needs its input about 2 V above its output, so 5 V logic needs at least 7 V in. Four alkaline AA cells give at most about 6.4 V, so the regulator forced a second pack. The chassis had room for one. Rev B feeds the logic from the battery through D7 and holds it up with C3 during motor-start dips. The rail is not regulated, but the design is **ratiometric**: the LED current, the sensor voltage and VREF all come from the same rail, so they fall together as the cells drain and the white/black decision is preserved. This was checked in simulation before any hardware was changed.

**Two transistors per motor.** A TT motor needs up to about 1 A at start. The TIP31C (hFE ≥ 25 at 1 A) needs tens of milliamps of base current to saturate, far more than an LM358 output can source. The PN2222A emitter follower supplies that current, so the comparator only provides well under 1 mA.

**Hysteresis.** Positive feedback (200 kΩ) from each comparator output to its + input gives two trip points, so the slow edge of the tape and the motor noise on the supply can't make the output chatter.

**Speed control: diode first, then PWM.** A series 1N4007 (D8) in the motor supply drops about 0.7–0.8 V, a fixed slow-down that was quick to add. The NE555 astable then gave adjustable speed: its output feeds the PN2222A collectors, so when pin 3 is low neither TIP31C can turn on. The comparators still decide *which* motor runs; the 555 decides *how hard*. Steering diodes around the B100K speed pot make the duty adjustable at an almost constant period. A potentiometer in series with a motor was rejected, because it can't carry the current.

**Sensors: discrete pairs → TCRT5000 at 3 mm (the fix that made it work).** The discrete IR LED and phototransistor worked on the bench (2.6 V white vs 0.35 V dark at 7 mm), but once moved under the chassis they lay flat with their lenses sideways, 6–8 mm above the floor, with no barrier between LED and detector. The robot drove over the tape. The TCRT5000 puts the emitter and detector side by side behind an optical barrier and a daylight filter, with peak response at 2.5 mm. Mounted lens-down at about 3 mm it gives a strong white signal (the 20 kΩ load is driven close to saturation) and a low tape signal, and the robot tracked the line flawlessly. Reflected IR falls off quickly with distance, and a higher sensor also sees a wider spot and more ambient light, which blurs the tape edge. The TCRT5000 is a bare component, not a breakout module, so it meets the course rules.

**Values built from what was on hand.** 47 Ω → 2 × 100 Ω in parallel; 220 kΩ → 2 × 100 kΩ in series; 20 kΩ → 2 × 10 kΩ in series; 3.3 kΩ → 2 kΩ. Every calculation in this repository uses the as-built values.

## Known limitations (kept honest)

- **Bang-bang steering.** Each motor is fully on or off, so the robot weaves slightly about the line. Proportional control would be smoother and faster.
- **No lost-line memory.** If both sensors end up on the same side of the tape, both see white and the robot drives straight. An analog latch remembering the last turn would fix this.
- **LM358 common-mode range.** Over white the saturated sensor (≈VL − 0.2 V) exceeds the LM358's specified input range (0 to VCC − 1.5 V). TI's LM358 datasheet states that the output phase stays correct as long as at least one input is inside the valid range, and TI's application note SLOA277 says that in comparator use the other input may sit above the range. Here the inverting input (VREF ≈ 1.5 V) is always in range, so the behaviour is specified, not lucky. A 10 kΩ load would bring the white level back inside the range with margin to spare.
- **Breadboard construction.** Intermittent contacts caused most of the debugging time. A soldered perfboard would be the next step.
