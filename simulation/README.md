# Simulation (ngspice)

Every deck here is generated from [`design/circuit.py`](../design/circuit.py) and [`design/parameters.py`](../design/parameters.py), so the simulated circuit is the as-built circuit, part for part. Models: [`models/robot_models.lib`](models/robot_models.lib) (shared with the LTspice files).

```bash
python3 simulation/scripts/run_all.py        # ~2.5 min on 2 cores; writes results/ and media/figures/sim_*
```

Every deck in `decks/` is self-contained and can also be run by hand: `ngspice decks/F_line_crossing_fresh.cir`. The raw traces (`results/raw/`, about 2 GB) are regenerated on each run and are not committed.

## Analyses

| ID | Deck(s) | Question it answers | Figure |
|---|---|---|---|
| A | `A_op_{fresh,half,weak,cal}` | Operating point at three battery states, plus a pack resistance fitted to the 5.3 V measurement | – |
| B | `B_hysteresis` | Where do the comparator trip points sit? | [hysteresis](../media/figures/sim_hysteresis.png) |
| C | `C_ctr_sweep_{fresh,weak}` | How reflective must white be, and how dark must the tape be? | [sensor CTR](../media/figures/sim_sensor_ctr.png) |
| D | `D_pwm_rx*`, `D_pwm_bypass` | 555 frequency and duty vs. speed-pot position | [PWM sweep](../media/figures/sim_pwm_sweep.png) |
| E | (from D) | Motor start-up, speed vs. duty, flyback clamp | [start-up](../media/figures/sim_motor_startup.png), [speed](../media/figures/sim_motor_speed_vs_duty.png), [flyback](../media/figures/sim_flyback_zoom.png) |
| F | `F_line_crossing_{fresh,weak}` | Full robot: left sensor crosses the tape for 100 ms | [fresh](../media/figures/sim_line_crossing_fresh.png), [weak](../media/figures/sim_line_crossing_weak.png) |
| G | `G_battery_00..12` | At what battery voltage does it stop working? | [battery sweep](../media/figures/sim_battery_sweep.png) |
| H | (from A) | Which pack resistance explains the measured 5.3 V? | – |
| I | `I_monte_carlo_nominal` | Spread from ±5 % resistors, VREF set error and transistor gain | [Monte Carlo](../media/figures/sim_monte_carlo.png) |

## Key results (fresh cells, EMF 6.44 V, speed pot at 60 % duty)

| Quantity | Value |
|---|---|
| VBAT / VL / VM, running average | 6.15 / 5.43 / 5.14 V |
| IR LED current | 19.1 mA |
| Sensor node over white / over tape | 5.29 V / 0.37 V |
| Trip points, unloaded sensor voltage (rise / fall) | 1.71 / 1.09 V (width 0.62 V) |
| Trip points, as read at the sensor node (row 15/25) | 1.57 / 1.36 V |
| Surface CTR needed: white ≥ / tape ≤ | 4.37 ‰ / 3.06 ‰ |
| PWM frequency / duty range | 125–145 Hz / 6–95 % |
| Motor current: start peak / running average | 0.58 A / 107 mA |
| TIP31C base current / VCE(sat) | 44.2 mA / 66 mV |
| Line crossing, comparator transitions (left / right) | fresh 2 / 0, weak 2 / 0 (expected 2 / 0) |
| Lowest VL during the run (fresh / weak) | 4.74 / 3.04 V (LM358 minimum 3 V) |
| Battery sweep | all checks pass to EMF 5.02 V (4.58 V loaded); first failure at EMF 4.81 V: NE555 below its rated 4.5 V supply (VBAT 4.37 V) |
| Monte Carlo (200 runs, reduced single-channel deck, ideal rails): rising / falling trip, worst TIP31C base current, worst start-up VCE | 1.60–1.84 V / 0.97–1.24 V / 40.2 mA (nominal 47.0) / 0.27 V |

29 of 31 hand-calculated quantities agree with simulation within 10 %; the rest are explained in [calc vs sim](../docs/design/calc_vs_sim.md).

## What is measured and what is assumed

| Input | Value | Status |
|---|---|---|
| Battery EMF (fresh) | 6.44 V | measured |
| Pack internal resistance | 1 Ω fresh → 3 Ω weak | estimate (fitted value to the 5.3 V reading: 4.7 Ω, see below) |
| LM358 output high | VL − 1.1 V | calibrated: 4.4 V measured with VL = 5.5 V, sensors running (pessimistic bracket VL − 1.78 V) |
| LM358 output low | 0.05 V | measured |
| TCRT5000 surface CTR, white / tape | 0.02 / 0.001 | **estimates**; the robot works, so the true values lie on the right side of the limits above |
| Motor model (7 Ω, 2 mH, 80 ms) | – | estimate |
| Transistors, diodes | generic SPICE models | datasheet-typical |

**On the 5.3 V reading.** With a 1 Ω pack the model predicts 6.15 V while running; reproducing the reported 5.3 V needs 4.7 Ω. Both are kept as bounding cases (`op_fresh_*` and `op_cal_*`). The motor model (7 Ω winding, 80 ms) is an estimate and may under-predict the real TT-motor current, which would explain the gap without an unusually resistive pack. Measuring VBAT, VL and motor current together (todo T04) resolves it.

**Simulation-only parts.** Besides the battery resistance and the surface sources, every full-robot deck adds `RLK_L_SIM` / `RLK_R_SIM` (100 kΩ, TIP31C collector to ground). When both switches are off, the motor loop is otherwise held only by junction capacitance; these resistors give the solver a DC path. Solver options: `method=gear reltol=1e-4`. A looser `reltol=1e-3` produced false start-up voltage spikes on the motor rail (see [`eco_vm_cap.py`](scripts/eco_vm_cap.py) and the audit).

The behavioural LM358 does not model the input common-mode limit. Over white, the + input sits at about 5.2 V, above the 3.9 V limit. TI specifies that the output phase stays correct while the other input (VREF) is in range, which it always is here.
