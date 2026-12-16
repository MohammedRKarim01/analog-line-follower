#!/usr/bin/env python3
"""
Design-review study ECO-1: the motor rail VM has no bypass capacitor to ground.

D8 isolates VM from VBAT, and C6/C7 sit ACROSS the motors, so when the 555
turns both TIP31Cs off at the same instant the motor loop (VM, MOT_L, MOT_R)
is referenced to the rest of the circuit only through D8 (reverse-biased),
D5/D6 and junction capacitance.  VM then rides above VBAT during the off-phase.

Simulation-only elements in the deck.  netlist_gen.robot_deck adds two 100 kohm
resistors RLK_L_SIM / RLK_R_SIM from each TIP31C collector (MOT_L, MOT_R) to
GND.  They stand in for the transistor's off-state leakage (~60 uA, negligible
next to the ~0.25 A motor current) and exist only so that the floating motor
loop has a DC operating point during the off-phase; without them SPICE parks
the loop at an arbitrary level.  So "as built" below is NOT a perfectly
floating rail: the leak resistors give it a weak (100 kohm) path to ground.

This script reruns the as-built line-crossing deck (decks/F_line_crossing_fresh.cir,
written by run_all.py) in five cases:

  as_built        deck as generated (default options, reltol = 1e-4)
  as_built_loose  as built, but with the OLD solver options
                  (reltol = 1e-3, abstol = 1e-10, vntol = 1e-5).  This reproduces
                  the ~90 V VM spike reported earlier: it is a solver-accuracy
                  artifact during the motor start-up from `uic`, not circuit
                  behaviour (it disappears at reltol = 1e-4 and at a 1 us step).
  c100n           + 100 nF VM -> GND
  c10u            + 10 uF VM -> GND
  c10u_100n       + 10 uF || 100 nF VM -> GND

and records, per case:
  vm_max            peak V(VM) over the whole run (includes motor start-up)
  vm_max_run        peak V(VM) from 50 ms (kept for older report templates)
  vm_max_late       peak V(VM) after 100 ms (steady running + line crossing)
  vm_over_vbat_late peak V(VM) - V(VBAT) after 100 ms
  col_max           peak V(MOT_L) (TIP31C collector) over the whole run
  col_max_late      peak V(MOT_L) after 100 ms
  spd_l_300/spd_r_300  wheel speed (back-EMF) at 300 ms
  spd_l_avg/spd_r_avg  wheel speed averaged over 200-300 ms
  runtime_s         ngspice wall time

Output: simulation/results/eco_vm_cap.json
Run run_all.py first (it writes the deck).
"""
import json
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DECK = os.path.join(ROOT, "simulation", "decks", "F_line_crossing_fresh.cir")
LIB = os.path.join(ROOT, "simulation", "models") + os.sep
OUT = os.path.join(ROOT, "simulation", "results", "eco_vm_cap.json")

LOOSE_OPTIONS = ".options method=gear reltol=1e-3 abstol=1e-10 vntol=1e-5 itl4=50"

MEAS = """.control
run
let vmvb = v(vm) - v(vbat)
meas tran vm_max max v(vm)
meas tran vm_max_run max v(vm) from=50m to=0.6
meas tran vm_max_late max v(vm) from=0.1 to=0.6
meas tran vm_over_vbat_late max vmvb from=0.1 to=0.6
meas tran col_max max v(mot_l)
meas tran col_max_late max v(mot_l) from=0.1 to=0.6
meas tran spd_l_300 find v(spd_l) at=0.3
meas tran spd_r_300 find v(spd_r) at=0.3
meas tran spd_l_avg avg v(spd_l) from=0.2 to=0.3
meas tran spd_r_avg avg v(spd_r) from=0.2 to=0.3
.endc
"""
KEYS = ("vm_max", "vm_max_run", "vm_max_late", "vm_over_vbat_late", "col_max", "col_max_late",
        "spd_l_300", "spd_r_300", "spd_l_avg", "spd_r_avg")

CASES = [
    ("as_built", dict(caps=[], loose=False, desc="as built, deck options (reltol 1e-4)")),
    ("as_built_loose", dict(caps=[], loose=True, desc="as built, old options (reltol 1e-3): solver artifact")),
    ("c100n", dict(caps=["100n"], loose=False, desc="+100 nF VM-GND")),
    ("c10u", dict(caps=["10u"], loose=False, desc="+10 uF VM-GND")),
    ("c10u_100n", dict(caps=["10u", "100n"], loose=False, desc="+10 uF || 100 nF VM-GND")),
]


def run(spec):
    src = open(DECK).read()
    src = src.replace("../models/", LIB)
    src = re.sub(r"(?ms)^\.control.*?^\.endc\n", "", src)
    if spec["loose"]:
        src, n = re.subn(r"(?m)^\.options .*$", LOOSE_OPTIONS, src)
        assert n == 1, "options line not found"
    caps = "".join("C_ECO1_%d vm 0 %s\n" % (i, c) for i, c in enumerate(spec["caps"]))
    if caps:
        src = re.sub(r"(?m)^(\.tran .*)$", lambda m: caps + m.group(1), src)
    src = re.sub(r"(?m)^\.end\s*$", MEAS + ".end", src)
    with tempfile.NamedTemporaryFile("w", suffix=".cir", delete=False) as f:
        f.write(src)
    t0 = time.time()
    out = subprocess.run(["ngspice", "-b", f.name], capture_output=True, text=True).stdout
    os.unlink(f.name)
    res = {"desc": spec["desc"], "options": "loose" if spec["loose"] else "deck"}
    for k in KEYS:
        m = re.search(r"^%s\s*=\s*([-+0-9.eE]+)" % k, out, re.M)
        res[k] = float("%.6g" % float(m.group(1))) if m else None
    res["runtime_s"] = round(time.time() - t0, 1)
    return res


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as ex:
        outs = list(ex.map(lambda c: run(c[1]), CASES))
    data = {name: o for (name, _), o in zip(CASES, outs)}
    json.dump(data, open(OUT, "w"), indent=1)
    print("%-15s %8s %8s %8s %8s %8s %8s %7s %7s" % ("case", "vm_max", "vm>100m", "vm-vbat", "col_max",
                                                     "col>100m", "spd_l", "spd_r", "t(s)"))
    for k, v in data.items():
        print("%-15s %8.3f %8.3f %8.3f %8.3f %8.3f %8.3f %7.3f %7.1f" % (
            k, v["vm_max"], v["vm_max_late"], v["vm_over_vbat_late"], v["col_max"], v["col_max_late"],
            v["spd_l_avg"], v["spd_r_avg"], v["runtime_s"]))
