"""
Canonical circuit definition: the single source of truth for the robot.

Every other artifact in this repository (KiCad schematic, LTspice schematics,
ngspice decks, bill of materials, report tables) is generated from or verified
against this file.  If the hardware changes, change it here first.

Revision C ("as built", 2026-12-16)
  * one 4xAA pack, no regulator (D7 isolates the logic rail)
  * TCRT5000 reflective sensors, about 3 mm above the floor, 20 kOhm load
  * LM358 comparators with hysteresis, one shared threshold (RV1)
  * PN2222A -> TIP31C low-side motor switches
  * NE555 astable PWM gating the PN2222A collectors (RV2 = speed)
  * series speed diode D8 still fitted

Pin conventions (pin "names" are what the generators map to symbols):
  R, C (non-polar)   : "1", "2"
  C polarised         : "+", "-"
  D (diode)           : "A", "K"
  NPN                 : "B", "C", "E"
  POT                 : "1" (end, CW), "W" (wiper), "3" (end, CCW)
  LM358 / NE555       : "1".."8" (DIP-8 pin numbers)
  TCRT5000            : "A", "K" (IR LED), "C", "E" (phototransistor)
  BATTERY, MOTOR      : "+", "-"
  SWITCH              : "1", "2"

Channel naming: "L"/"R" are the ROBOT'S OWN left and right, wide end
(breadboards) forward.  Left channel = LM358 half B (pins 5/6/7) = front
driver; right channel = LM358 half A (pins 1/2/3) = back driver.
"""

from collections import OrderedDict

# ---------------------------------------------------------------------------
# Parts
# ---------------------------------------------------------------------------
# ref: (kind, value, description, block)
PARTS = OrderedDict()


def part(ref, kind, value, desc, block):
    assert ref not in PARTS, ref
    PARTS[ref] = dict(ref=ref, kind=kind, value=value, desc=desc, block=block)


# Power
part("BT1", "BATTERY", "4xAA", "4 x AA alkaline holder (about 6 V)", "power")
part("SW1", "SWITCH", "SPST", "Chassis rocker switch, in the negative lead", "power")
part("C5", "CPOL", "100u", "VBAT bulk, 100 uF electrolytic", "power")
part("D7", "DIODE", "1N4007", "Logic-rail isolation / peak-hold diode", "power")
part("C3", "CPOL", "100u", "VL bulk, 100 uF electrolytic", "power")
part("C4", "C", "100n", "VL decoupling (104)", "power")
part("D8", "DIODE", "1N4007", "Series speed diode, motor supply (VBAT -> VM)", "power")

# Threshold reference (shared)
part("R9", "R", "10k", "Reference divider, top", "reference")
part("RV1", "POT", "100k", "Threshold pot B100K (VREF)", "reference")
part("R10", "R", "2k", "Reference divider, bottom", "reference")
part("C9", "C", "100n", "VREF filter (104)", "reference")

# Comparator IC
part("U2", "LM358", "LM358P", "Dual op-amp used as two comparators", "comparator")
part("C8", "C", "100n", "LM358 supply decoupling (104)", "comparator")

# 555 PWM speed control
part("U3", "NE555", "NE555P", "Astable PWM, gates the PN2222A collectors", "pwm")
part("R17", "R", "1k", "555 Ra (VBAT -> discharge)", "pwm")
part("RV2", "POT", "100k", "Speed pot B100K (duty cycle)", "pwm")
part("D9", "DIODE", "1N4148", "555 charge-steering diode", "pwm")
part("D10", "DIODE", "1N4148", "555 discharge-steering diode", "pwm")
part("C10", "C", "100n", "555 timing capacitor (104)", "pwm")
part("C11", "C", "100n", "555 supply decoupling (104)", "pwm")

# Per-channel parts.  (L ref, R ref, kind, value, desc)
CHANNEL_PARTS = [
    ("U4", "U5", "TCRT5000", "TCRT5000", "Reflective IR sensor (LED + phototransistor)"),
    ("R1", "R2", "R", "220", "IR LED current limit"),
    ("R3", "R4", "R", "10k", "Sensor load RE, first half (2 x 10k = 20k)"),
    ("R21", "R24", "R", "10k", "Sensor load RE, second half"),
    ("R5", "R6", "R", "10k", "Comparator input resistor"),
    ("R7", "R8", "R", "100k", "Hysteresis, first half (2 x 100k = 200k)"),
    ("R22", "R25", "R", "100k", "Hysteresis, second half"),
    ("R11", "R12", "R", "1k", "PN2222A base resistor"),
    ("Q3", "Q4", "NPN", "PN2222A", "Driver, emitter follower"),
    ("R13", "R14", "R", "100", "TIP31C base resistor (100 || 100 = 50)"),
    ("R23", "R26", "R", "100", "TIP31C base resistor, parallel half"),
    ("R15", "R16", "R", "470", "TIP31C base pull-down"),
    ("Q5", "Q6", "NPN", "TIP31C", "Low-side motor switch"),
    ("D5", "D6", "DIODE", "1N4007", "Motor flyback diode"),
    ("C6", "C7", "C", "100n", "Motor brush-noise capacitor (104)"),
    ("M1", "M2", "MOTOR", "TT gear motor", "Drive motor"),
]
for l, r, kind, val, desc in CHANNEL_PARTS:
    part(l, kind, val, desc + " - left channel", "left")
    part(r, kind, val, desc + " - right channel", "right")

# ---------------------------------------------------------------------------
# Nets   name -> list of (ref, pin)
# ---------------------------------------------------------------------------
NETS = OrderedDict()


def net(name, *pins):
    assert name not in NETS, name
    NETS[name] = list(pins)


net("GND",
    ("SW1", "2"), ("C5", "-"), ("C3", "-"), ("C4", "2"), ("R10", "2"), ("C9", "2"),
    ("U2", "4"), ("C8", "2"), ("U3", "1"), ("C10", "2"), ("C11", "2"),
    ("U4", "K"), ("U5", "K"), ("R21", "2"), ("R24", "2"),
    ("R15", "2"), ("R16", "2"), ("Q5", "E"), ("Q6", "E"))
net("BATN", ("BT1", "-"), ("SW1", "1"))
net("VBAT",
    ("BT1", "+"), ("C5", "+"), ("D7", "A"), ("D8", "A"),
    ("U3", "8"), ("U3", "4"), ("C11", "1"), ("R17", "1"))
net("VM",
    ("D8", "K"), ("M1", "+"), ("M2", "+"), ("D5", "K"), ("D6", "K"), ("C6", "2"), ("C7", "2"))
net("VL",
    ("D7", "K"), ("C3", "+"), ("C4", "1"), ("U2", "8"), ("C8", "1"), ("R9", "1"),
    ("R1", "1"), ("R2", "1"), ("U4", "C"), ("U5", "C"))
net("VREF_TOP", ("R9", "2"), ("RV1", "1"))
net("VREF", ("RV1", "W"), ("C9", "1"), ("U2", "2"), ("U2", "6"))
net("VREF_BOT", ("RV1", "3"), ("R10", "1"))
net("PWM", ("U3", "3"), ("Q3", "C"), ("Q4", "C"))
net("THR", ("U3", "2"), ("U3", "6"), ("C10", "1"), ("D9", "K"), ("D10", "A"))
net("DIS", ("U3", "7"), ("R17", "2"), ("RV2", "W"))
net("SPD_A", ("RV2", "1"), ("D9", "A"))
net("SPD_B", ("RV2", "3"), ("D10", "K"))

# Per-channel nets.  The LM358 pins differ per side.
CH = {
    "L": dict(sens="U4", rled="R1", re1="R3", re2="R21", rin="R5", rh1="R7", rh2="R22",
              rb="R11", qd="Q3", rbe1="R13", rbe2="R23", rpd="R15", qp="Q5",
              dfb="D5", cm="C6", mot="M1", inp="5", out="7"),
    "R": dict(sens="U5", rled="R2", re1="R4", re2="R24", rin="R6", rh1="R8", rh2="R25",
              rb="R12", qd="Q4", rbe1="R14", rbe2="R26", rpd="R16", qp="Q6",
              dfb="D6", cm="C7", mot="M2", inp="3", out="1"),
}
for s, c in CH.items():
    net("LED_" + s, (c["rled"], "2"), (c["sens"], "A"))
    net("SENS_" + s, (c["sens"], "E"), (c["re1"], "1"), (c["rin"], "1"))
    net("RE_MID_" + s, (c["re1"], "2"), (c["re2"], "1"))
    net("INP_" + s, (c["rin"], "2"), (c["rh1"], "1"), ("U2", c["inp"]))
    net("HYS_MID_" + s, (c["rh1"], "2"), (c["rh2"], "1"))
    net("OUT_" + s, ("U2", c["out"]), (c["rh2"], "2"), (c["rb"], "1"))
    net("B3_" + s, (c["rb"], "2"), (c["qd"], "B"))
    net("E3_" + s, (c["qd"], "E"), (c["rbe1"], "1"), (c["rbe2"], "1"))
    net("B5_" + s, (c["rbe1"], "2"), (c["rbe2"], "2"), (c["rpd"], "1"), (c["qp"], "B"))
    net("MOT_" + s, (c["qp"], "C"), (c["mot"], "-"), (c["dfb"], "A"), (c["cm"], "1"))

NO_CONNECT = [("U3", "5")]  # 555 control voltage pin left open (as built)

# Expected pin sets per kind (used for completeness checks)
KIND_PINS = {
    "R": ["1", "2"], "C": ["1", "2"], "CPOL": ["+", "-"], "DIODE": ["A", "K"],
    "NPN": ["B", "C", "E"], "POT": ["1", "W", "3"], "LM358": [str(i) for i in range(1, 9)],
    "NE555": [str(i) for i in range(1, 9)], "TCRT5000": ["A", "K", "C", "E"],
    "BATTERY": ["+", "-"], "MOTOR": ["+", "-"], "SWITCH": ["1", "2"],
}

# Physical pin numbers (DIP / package) for generators that need numbers.
# NPN: TIP31C TO-220 = B C E (1 2 3); PN2222A TO-92 = E B C (1 2 3).
PACKAGE_PINS = {
    "PN2222A": {"E": "1", "B": "2", "C": "3"},
    "TIP31C": {"B": "1", "C": "2", "E": "3"},
    "TCRT5000": {"C": "1", "E": "2", "A": "3", "K": "4"},  # Vishay datasheet order
}


def pin_to_net():
    m = {}
    for n, pins in NETS.items():
        for p in pins:
            assert p not in m, ("pin on two nets", p, m.get(p), n)
            m[p] = n
    return m


def check():
    """Every pin of every part is on exactly one net (or declared NC)."""
    m = pin_to_net()
    problems = []
    for ref, p in PARTS.items():
        for pin in KIND_PINS[p["kind"]]:
            if (ref, pin) not in m and (ref, pin) not in NO_CONNECT:
                problems.append("unconnected %s.%s" % (ref, pin))
    for (ref, pin) in m:
        if ref not in PARTS:
            problems.append("net references unknown part %s" % ref)
        elif pin not in KIND_PINS[PARTS[ref]["kind"]]:
            problems.append("bad pin %s.%s" % (ref, pin))
    for n, pins in NETS.items():
        if len(pins) < 2:
            problems.append("single-pin net %s" % n)
    return problems


if __name__ == "__main__":
    import json, csv, os, sys
    probs = check()
    if probs:
        print("\n".join(probs)); sys.exit(1)
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "netlist.json"), "w") as f:
        json.dump({"revision": "C (as built, 2026-12-16)",
                   "parts": list(PARTS.values()),
                   "nets": {k: [list(p) for p in v] for k, v in NETS.items()},
                   "no_connect": [list(p) for p in NO_CONNECT]}, f, indent=1)
    with open(os.path.join(here, "netlist.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["net", "ref", "pin"])
        for n, pins in NETS.items():
            for r, p in pins:
                w.writerow([n, r, p])
    print("OK: %d parts, %d nets, %d pin connections" % (
        len(PARTS), len(NETS), sum(len(v) for v in NETS.values())))
