#!/usr/bin/env python3
"""
Design-review finding ECO-1: the motor rail VM has no capacitor to ground.

D8 isolates VM from VBAT, and C6/C7 sit ACROSS the motors, so when the 555
turns both TIP31Cs off at the same instant the whole motor loop (VM, MOT_L,
MOT_R) floats.  Only picofarads of junction capacitance hold it, and the
transistors' turn-off charge can kick it far above the battery.

This script reruns the as-built line-crossing deck (F_line_crossing_fresh)
three ways: as built, + 100 nF VM->GND, + 10 uF VM->GND, and records the
peak motor-rail and collector voltages and the motor speed (to show the fix
changes nothing functional).  Output: simulation/results/eco_vm_cap.json
"""
import json
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DECK = os.path.join(ROOT, "simulation", "decks", "F_line_crossing_fresh.cir")
LIB = os.path.join(ROOT, "simulation", "models") + os.sep
OUT = os.path.join(ROOT, "simulation", "results", "eco_vm_cap.json")

MEAS = """.control
run
meas tran vm_max max v(vm)
meas tran vm_max_run max v(vm) from=50m to=0.6
meas tran col_max max v(mot_l)
meas tran spd_l_300 find v(spd_l) at=0.3
meas tran spd_r_300 find v(spd_r) at=0.3
.endc
"""


def run(cap):
    src = open(DECK).read()
    src = src.replace("../models/", LIB)
    src = re.sub(r"(?ms)^\.control.*?^\.endc\n", "", src)
    if cap:
        src = re.sub(r"(?m)^(\.tran .*)$", "C_ECO1 vm 0 %s\n\\1" % cap, src)
    src = re.sub(r"(?m)^\.end\s*$", MEAS + ".end", src)
    with tempfile.NamedTemporaryFile("w", suffix=".cir", delete=False) as f:
        f.write(src)
    out = subprocess.run(["ngspice", "-b", f.name], capture_output=True, text=True).stdout
    os.unlink(f.name)
    res = {}
    for k in ("vm_max", "vm_max_run", "col_max", "spd_l_300", "spd_r_300"):
        m = re.search(r"^%s\s*=\s*([-+0-9.eE]+)" % k, out, re.M)
        res[k] = float(m.group(1)) if m else None
    return res


if __name__ == "__main__":
    cases = [("as_built", None), ("c100n", "100n"), ("c10u", "10u")]
    with ThreadPoolExecutor(3) as ex:
        outs = list(ex.map(lambda c: run(c[1]), cases))
    data = {name: o for (name, _), o in zip(cases, outs)}
    json.dump(data, open(OUT, "w"), indent=1)
    for k, v in data.items():
        print(k, v)
