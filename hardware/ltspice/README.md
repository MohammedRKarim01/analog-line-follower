# LTspice schematics

Fully wired LTspice versions of the as-built robot (Rev C), generated from [`design/circuit.py`](../../design/circuit.py) by `generate_ltspice.py`. Every real part keeps its reference designator, so the LTspice, KiCad and ngspice versions can be compared part for part.

![Whole-robot LTspice schematic (preview rendered from the .asc)](LineFollower_full_preview.png)

## Files

| File | What it is |
|---|---|
| `LineFollower_full.asc` | **The whole robot** in one wired schematic: power, threshold, 555 PWM, both channels. The left sensor crosses the tape from 300 to 400 ms. |
| `sim1_power_reference.asc` | Operating point (`.op`): VBAT, VL, VREF, LED current |
| `sim2_sensor_comparator.asc` | Hysteresis: a slow triangle on the sensor node through the real R5 and R7+R22 network |
| `sim3_555_pwm.asc` | 555 frequency and duty, `.step` over the speed-pot position Rx = 5k…95k |
| `sim4_motor_driver.asc` | One channel: comparator step → PN2222A → TIP31C → motor, with PWM |
| `robot_models.lib` | Shared models, byte-identical to [`simulation/models/robot_models.lib`](../../simulation/models/robot_models.lib) |
| `NE555_BEH.asy`, `TCRT5000_BEH.asy`, `TT_MOTOR.asy` | Custom symbols for the behavioural subcircuits (LM358 halves use LTspice's built-in `opamp2`) |
| `*_preview.png` | Pictures of each schematic, drawn from the parsed `.asc`, for readers without LTspice |
| `generate_ltspice.py`, `ltspice_asc.py`, `render_asc.py` | Generator, independent `.asc` reader, preview renderer |
| `verify_ltspice.py` → [`VERIFY.md`](VERIFY.md) | Verification (below) |

## Running it

1. Keep all files in **one folder**, because the `.asc` files find `robot_models.lib` and the `.asy` symbols by relative path.
2. *File → Open* `LineFollower_full.asc`, then **Run**.
3. A new plot window is empty by design: LTspice never adds traces by itself. Click a wire, or use *Plot Settings → Add Trace*. Useful nodes:

| Node | Shows |
|---|---|
| `sensL`, `sensR` | Sensor voltages: about 5.2 V over white, about 0.36 V over tape |
| `outL`, `outR` | Comparator outputs: high (≈ VL − 1.1 V) means motor on, 0.05 V means off |
| `PWM` | 555 output, about 130 Hz at 60 % duty |
| `spdL`, `spdR` | Motor back-EMF, proportional to wheel speed |
| `VBAT`, `VL`, `VM` | Battery, logic rail, motor rail |

4. *View → SPICE Error Log* shows the `.meas` results. The expected values are listed in [`VERIFY.md`](VERIFY.md).

**Changing settings:** edit the `.param` line. `RV1bot` is the threshold pot below the wiper (28k gives VREF ≈ 1.5 V), and `Rx` is the speed pot on the D9 side (59k gives ≈ 60 % duty).

### Simulation-only parts

These exist only to make the circuit simulate. They are labelled "SIMULATION ONLY" on the sheet.

| Part | Represents |
|---|---|
| `Vemf` + `Rbat` (1 Ω) | BT1: the 4×AA pack's EMF and internal resistance |
| `SW1` as a 0 V source | the switch, closed; click it to plot total battery current |
| `Vsurf_L`, `Vsurf_R` | the floor under each sensor. The voltage is the surface reflectance (CTR): 0.02 = white, 0.001 = tape |
| `RV1a/RV1b`, `RV2a/RV2b` | each potentiometer as two resistors meeting at the wiper |
| `Rleak_Q5`, `Rleak_Q6` (100 kΩ) | TIP31C collector leakage to ground. When both switches are off, the motor loop is otherwise held only by junction capacitance; this gives the solver a DC path |

## Verification

LTspice itself was not available in the build environment, so each file was checked another way:

1. **Structure.** An independent reader parses each `.asc` (symbol pins with rotation and mirroring, wires, T-junctions, labels). It confirms there are no dangling wires, no unconnected pins (except 555 pin 5, open as built) and no accidental shorts.
2. **Topology.** The whole-robot schematic contains all 52 real parts and 33 nets of `design/netlist.json`, pin for pin.
3. **Behaviour.** The netlist extracted from the `.asc` was simulated in ngspice and compared with a deck written straight from `design/circuit.py`. Every compared quantity agrees within 0.003 %. Both channels behave correctly: the left comparator switches exactly twice (tape on, tape off) and the right one never does.

Re-run with `python3 verify_ltspice.py` (about 10 s). The last line of its output is the summary.
