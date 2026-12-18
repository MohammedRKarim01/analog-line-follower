#!/usr/bin/env python3
"""
Generate the KiCad 7 schematic of the line-following robot from the canonical
circuit definition in design/circuit.py.

    python3 hardware/kicad/generate_kicad.py           # writes the KiCad project
    python3 hardware/kicad/generate_kicad.py --export  # ... and the PDF / SVG / PNG
    python3 hardware/kicad/verify_kicad.py             # exports + checks the netlist

Outputs (next to this script):
    LineFollower.kicad_sch   one A3 sheet, symbols embedded (opens stand-alone)
    LineFollower.kicad_pro   project file
    LineFollower.kicad_sym   project library: TCRT5000, TIP31C, VBAT/VL/VM
    sym-lib-table            points KiCad at the project library

Every reference designator, value and connection comes from circuit.py; this
file only decides *where* things are drawn.  The symbol-pin <-> canonical-pin
mapping is exposed as canonical_pin_map() so independent checkers can use it.
"""

import copy
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "design"))
sys.path.insert(0, HERE)

import circuit  # noqa: E402
from kicad_lib import (q, uq, dump, find, find_all, resolve, rename_symbol,  # noqa: E402
                       set_property, symbol_dir)

PROJECT = "LineFollower"
CUSTOM_LIB = "LineFollower"

# ---------------------------------------------------------------------------
# Part kind -> KiCad symbol, footprint and pin mapping
# ---------------------------------------------------------------------------
# (library file, symbol name) for each lib_id used in the sheet.
SOURCES = {
    "Device:R": ("Device", "R"),
    "Device:C": ("Device", "C"),
    "Device:C_Polarized": ("Device", "C_Polarized"),
    "Device:D": ("Device", "D"),
    "Device:R_Potentiometer": ("Device", "R_Potentiometer"),
    "Device:Battery": ("Device", "Battery"),
    "Switch:SW_SPST": ("Switch", "SW_SPST"),
    "Motor:Motor_DC": ("Motor", "Motor_DC"),
    "Amplifier_Operational:LM358": ("Amplifier_Operational", "LM358"),
    "Timer:NE555P": ("Timer", "NE555P"),
    "Transistor_BJT:PN2222A": ("Transistor_BJT", "PN2222A"),
    "power:GND": ("power", "GND"),
    "power:PWR_FLAG": ("power", "PWR_FLAG"),
}

# canonical pin name -> symbol pin number, per part kind
KIND_MAP = {
    "R": {"1": "1", "2": "2"},
    "C": {"1": "1", "2": "2"},
    "CPOL": {"+": "1", "-": "2"},
    "DIODE": {"K": "1", "A": "2"},
    "POT": {"1": "1", "W": "2", "3": "3"},
    "BATTERY": {"+": "1", "-": "2"},
    "MOTOR": {"+": "1", "-": "2"},
    "SWITCH": {"1": "1", "2": "2"},
    "LM358": {str(i): str(i) for i in range(1, 9)},
    "NE555": {str(i): str(i) for i in range(1, 9)},
}

HDR2 = "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical"
HDR4 = "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"
FOOTPRINT = {
    "R": "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal",
    "C": "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm",
    "CPOL": "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm",
    "POT": "Potentiometer_THT:Potentiometer_Alps_RK09K_Single_Vertical",
    "LM358": "Package_DIP:DIP-8_W7.62mm",
    "NE555": "Package_DIP:DIP-8_W7.62mm",
    "BATTERY": HDR2,      # off-board 4xAA holder, flying leads
    "SWITCH": HDR2,       # chassis rocker switch, flying leads
    "MOTOR": HDR2,        # TT gear motor, flying leads
    "TCRT5000": HDR4,     # sensor mounted under the chassis, wired to the board
}
DIODE_FP = {"1N4007": "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
            "1N4148": "Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal"}
NPN_FP = {"PN2222A": "Package_TO_SOT_THT:TO-92_Inline",
          "TIP31C": "Package_TO_SOT_THT:TO-220-3_Vertical"}
DATASHEET = {
    "LM358": "http://www.ti.com/lit/ds/symlink/lm358.pdf",
    "NE555": "http://www.ti.com/lit/ds/symlink/ne555.pdf",
    "PN2222A": "https://www.onsemi.com/pub/Collateral/PN2222-D.PDF",
    "TIP31C": "https://www.onsemi.com/pdf/datasheet/tip31a-d.pdf",
    "TCRT5000": "https://www.vishay.com/docs/83760/tcrt5000.pdf",
    "1N4007": "https://www.diodes.com/assets/Datasheets/ds28002.pdf",
    "1N4148": "https://www.vishay.com/docs/81857/1n4148.pdf",
}


def lib_id_for(p):
    k = p["kind"]
    if k == "NPN":
        return "Transistor_BJT:PN2222A" if p["value"] == "PN2222A" else CUSTOM_LIB + ":TIP31C"
    return {
        "R": "Device:R", "C": "Device:C", "CPOL": "Device:C_Polarized", "DIODE": "Device:D",
        "POT": "Device:R_Potentiometer", "BATTERY": "Device:Battery", "SWITCH": "Switch:SW_SPST",
        "MOTOR": "Motor:Motor_DC", "LM358": "Amplifier_Operational:LM358", "NE555": "Timer:NE555P",
        "TCRT5000": CUSTOM_LIB + ":TCRT5000",
    }[k]


def pin_number(ref, canonical):
    """Symbol pin number for a canonical (circuit.py) pin name."""
    p = circuit.PARTS[ref]
    if p["kind"] == "NPN":
        return circuit.PACKAGE_PINS[p["value"]][canonical]
    if p["kind"] == "TCRT5000":
        return circuit.PACKAGE_PINS["TCRT5000"][canonical]
    return KIND_MAP[p["kind"]][canonical]


def canonical_pin_map():
    """{ref: {symbol_pin_number: canonical_pin_name}} for every part in circuit.py."""
    out = {}
    for ref, p in circuit.PARTS.items():
        out[ref] = {pin_number(ref, c): c for c in circuit.KIND_PINS[p["kind"]]}
    return out


def footprint_for(p):
    if p["kind"] == "DIODE":
        return DIODE_FP[p["value"]]
    if p["kind"] == "NPN":
        return NPN_FP[p["value"]]
    return FOOTPRINT[p["kind"]]


def display_value(p):
    """Values are shown exactly as in circuit.py (bare numbers are ohms)."""
    return p["value"]


# ---------------------------------------------------------------------------
# Libraries
# ---------------------------------------------------------------------------
def build_custom_library():
    """TCRT5000, TIP31C and the VBAT / VL / VM rail symbols."""
    d = symbol_dir()
    syms = []

    t = resolve(os.path.join(d, "Sensor_Proximity.kicad_sym"), "CNY70")
    rename_symbol(t, "TCRT5000")
    set_property(t, "Value", "TCRT5000")
    set_property(t, "Footprint", HDR4)
    set_property(t, "Datasheet", DATASHEET["TCRT5000"])
    set_property(t, "ki_description",
                 "Reflective optical sensor, IR LED + phototransistor (Vishay TCRT5000)")
    set_property(t, "ki_fp_filters", "PinHeader*1x04* Vishay*TCRT5000*")
    renum = {"A": "3", "K": "4", "C": "1", "E": "2"}   # Vishay datasheet pinout
    for sub in find_all(t, "symbol"):
        for pin in find_all(sub, "pin"):
            name = uq(find(pin, "name")[1])
            find(pin, "number")[1] = q(renum[name])
    syms.append(t)

    tip = resolve(os.path.join(d, "Device.kicad_sym"), "Q_NPN_BCE")
    rename_symbol(tip, "TIP31C")
    set_property(tip, "Value", "TIP31C")
    set_property(tip, "Footprint", NPN_FP["TIP31C"])
    set_property(tip, "Datasheet", DATASHEET["TIP31C"])
    set_property(tip, "ki_description", "3 A, 100 V NPN power transistor, TO-220 (B C E)")
    set_property(tip, "ki_keywords", "NPN power transistor TO-220")
    syms.append(tip)

    for rail, desc in (("VBAT", "Battery rail, 4 x AA after the switch (about 6 V)"),
                       ("VL", "Logic rail, VBAT through D7 (peak-hold on C3)"),
                       ("VM", "Motor rail, VBAT through series speed diode D8")):
        s = resolve(os.path.join(d, "power.kicad_sym"), "VCC")
        rename_symbol(s, rail)
        set_property(s, "Value", rail)
        set_property(s, "ki_description", 'Power symbol creates a global label with name "%s": %s' % (rail, desc))
        for sub in find_all(s, "symbol"):
            for pin in find_all(sub, "pin"):
                find(pin, "name")[1] = q(rail)
        syms.append(s)
    return syms


def write_custom_library(syms, path):
    body = "\n".join("  " + dump(s, 1) for s in syms)
    with open(path, "w") as f:
        f.write("(kicad_symbol_lib (version 20220914) (generator kicad_symbol_editor)\n%s\n)\n" % body)


def load_symbols(sheet, custom):
    d = symbol_dir()
    lib_syms = {}
    for lib_id, (lib, name) in SOURCES.items():
        s = resolve(os.path.join(d, lib + ".kicad_sym"), name)
        lib_syms[lib_id] = s
    for s in custom:
        lib_syms[CUSTOM_LIB + ":" + uq(s[1])] = s
    for lib_id, s in lib_syms.items():
        e = copy.deepcopy(s)
        e[1] = q(lib_id)          # embedded copy: only the top-level name is prefixed
        sheet.lib_symbols[lib_id] = e
    return lib_syms


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------
class Layout:
    def __init__(self, sheet, lib_syms):
        self.sh = sheet
        self.lib = lib_syms
        self.placed = {}     # ref -> [Placed]

    # place a circuit.py part
    def part(self, ref, x, y, rot=0, unit=1, ref_at=None, val_at=None,
             ref_just="left", val_just="left", hide_value=False):
        p = circuit.PARTS[ref]
        lib_id = lib_id_for(p)
        ds = DATASHEET.get(p["value"], DATASHEET.get(p["kind"], "~"))
        s = self.sh.add(lib_id, self.lib[lib_id], ref, display_value(p), x, y, rot=rot, unit=unit,
                        ref_at=ref_at, val_at=val_at, ref_just=ref_just, val_just=val_just,
                        footprint=footprint_for(p), datasheet=ds, hide_value=hide_value,
                        extra={"Function": p["desc"]})
        self.placed.setdefault(ref, []).append(s)
        return s

    def pin(self, ref, canonical):
        num = pin_number(ref, canonical)
        for s in self.placed[ref]:
            if num in s.pins:
                return s.pins[num]
        raise KeyError((ref, canonical))

    def gnd(self, x, y):
        return self.sh.power("power:GND", self.lib["power:GND"], "GND", x, y, show=False,
                             val_at=(0, 3.81))

    def rail(self, name, x, y):
        lid = CUSTOM_LIB + ":" + name
        return self.sh.power(lid, self.lib[lid], name, x, y, val_at=(0, -3.81))

    def flag(self, x, y, rot=0):
        at = (0, -3.81) if rot == 0 else (0, 3.81)
        return self.sh.power("power:PWR_FLAG", self.lib["power:PWR_FLAG"], "PWR_FLAG", x, y,
                             rot=rot, val_at=at)

    def block(self, x1, y1, x2, y2, title, subtitle=None):
        self.sh.rect(x1, y1, x2, y2, dashed=True, width=0.254)
        self.sh.text(title, x1 + 2.54, y1 + 5.08, size=2.0, bold=True)
        if subtitle:
            self.sh.text(subtitle, x1 + 2.54, y1 + 8.89, size=1.27, italic=True)


def W(lay, *pts):
    lay.sh.wire(*pts)


# Field placement shorthands (offsets from the symbol origin, screen mm)
def right_of(dx=2.54, dy=1.27):
    return dict(ref_at=(dx, -dy), val_at=(dx, dy), ref_just="left", val_just="left")


def left_of(dx=2.54, dy=1.27):
    return dict(ref_at=(-dx, -dy), val_at=(-dx, dy), ref_just="right", val_just="right")


def below(dy1=3.175, dy2=5.08):
    return dict(ref_at=(0, dy1), val_at=(0, dy2), ref_just="center", val_just="center")


def above_below(dy=2.54):
    return dict(ref_at=(0, -dy), val_at=(0, dy), ref_just="center", val_just="center")


def above(dy1=5.08, dy2=3.175):
    return dict(ref_at=(0, -dy1), val_at=(0, -dy2), ref_just="center", val_just="center")


def power_block(L, X, Y):
    """BT1, SW1, C5, D7, C3, C4, D8, rail symbols and PWR_FLAGs."""
    rail_y = Y + 7.62
    gnd_y = Y + 30.48
    # battery and switch (vertical, on the left); SW1 is in the negative lead
    bx = X + 7.62
    L.part("BT1", bx, Y + 20.32, **right_of(3.81, 1.27))
    L.part("SW1", bx, Y + 35.56, rot=270, **right_of(3.81, 1.27))
    W(L, (bx, rail_y), L.pin("BT1", "+"))
    W(L, L.pin("BT1", "-"), L.pin("SW1", "1"))
    W(L, L.pin("SW1", "2"), (bx, Y + 48.26))
    L.gnd(bx, Y + 48.26)
    W(L, (bx, Y + 45.72), (bx + 7.62, Y + 45.72))      # GND power flag
    L.flag(bx + 7.62, Y + 45.72)
    # VBAT rail: C5 bulk, then D7 -> VL and D8 -> VM
    L.rail("VBAT", bx, rail_y)
    L.flag(X + 17.78, rail_y)
    cx5, bxr, dx = X + 27.94, X + 38.1, X + 48.26
    L.part("C5", cx5, rail_y + 8.89, **right_of(2.54, 1.27))
    L.part("D7", dx, rail_y, rot=180, **above())
    W(L, (bx, rail_y), (X + 17.78, rail_y), (cx5, rail_y), (bxr, rail_y), L.pin("D7", "A"))
    W(L, (cx5, rail_y), L.pin("C5", "+"))
    W(L, L.pin("C5", "-"), (cx5, gnd_y))
    L.gnd(cx5, gnd_y)
    # VL node
    c3x, c4x, flx, vlx = X + 60.96, X + 71.12, X + 81.28, X + 91.44
    L.part("C3", c3x, rail_y + 8.89, **right_of(2.54, 1.27))
    L.part("C4", c4x, rail_y + 8.89, **right_of(2.54, 1.27))
    W(L, L.pin("D7", "K"), (c3x, rail_y), (c4x, rail_y), (flx, rail_y), (vlx, rail_y))
    W(L, (c3x, rail_y), L.pin("C3", "+"))
    W(L, (c4x, rail_y), L.pin("C4", "1"))
    W(L, L.pin("C3", "-"), (c3x, gnd_y))
    W(L, L.pin("C4", "2"), (c4x, gnd_y))
    L.gnd(c3x, gnd_y)
    L.gnd(c4x, gnd_y)
    L.flag(flx, rail_y)
    L.rail("VL", vlx, rail_y)
    # D8 -> VM (series "speed" diode, still fitted)
    d8y = Y + 40.64
    L.part("D8", dx, d8y, rot=180, **above())
    W(L, (bxr, rail_y), (bxr, d8y), L.pin("D8", "A"))
    W(L, L.pin("D8", "K"), (flx, d8y), (vlx, d8y))
    L.flag(flx, d8y)
    L.rail("VM", vlx, d8y)
    L.sh.text("D7 isolates VL; C3 smooths motor and PWM dips.", X + 22.86, Y + 48.26, italic=True)
    L.sh.text("D8 drops ~0.7 V to slow the motors (speed diode).", X + 22.86, Y + 51.435, italic=True)


def reference_block(L, X, Y):
    x = X + 12.7
    L.rail("VL", x, Y + 5.08)
    L.part("R9", x, Y + 11.43, **left_of(2.54, 1.27))
    L.part("RV1", x, Y + 21.59, **left_of(3.81, 1.27))
    L.part("R10", x, Y + 31.75, **left_of(2.54, 1.27))
    W(L, (x, Y + 5.08), L.pin("R9", "1"))
    W(L, L.pin("R9", "2"), L.pin("RV1", "1"))
    W(L, L.pin("RV1", "3"), L.pin("R10", "1"))
    W(L, L.pin("R10", "2"), (x, Y + 40.64))
    L.gnd(x, Y + 40.64)
    wx, wy = L.pin("RV1", "W")
    cx = X + 27.94
    L.part("C9", cx, wy + 6.35, **right_of(2.54, 1.27))
    W(L, (wx, wy), (cx, wy), (X + 38.1, wy))
    W(L, (cx, wy), L.pin("C9", "1"))
    W(L, L.pin("C9", "2"), (cx, Y + 40.64))
    L.gnd(cx, Y + 40.64)
    L.sh.glabel("VREF", X + 38.1, wy, angle=0, shape="output")


def lm358_power_block(L, X, Y):
    top, uy, bot = Y + 5.08, Y + 15.24, Y + 26.67
    cx, ux = X + 20.32, X + 40.64
    L.part("U2", ux, uy, unit=3, ref_at=(1.27, -1.27), val_at=(1.27, 1.27))
    v8 = L.pin("U2", "8")
    v4 = L.pin("U2", "4")
    L.rail("VL", cx, top)
    W(L, (cx, top), (v8[0], top), v8)
    L.part("C8", cx, uy, **left_of(2.54, 1.27))
    W(L, (cx, top), L.pin("C8", "1"))
    W(L, L.pin("C8", "2"), (cx, bot), (v4[0], bot), v4)
    L.gnd(cx, bot)
    L.sh.text("One LM358 serves both channels:", X + 50.8, Y + 13.97, italic=True)
    L.sh.text("U2A = right, U2B = left (blocks 4, 5).", X + 50.8, Y + 17.145, italic=True)
    L.sh.text("C8 sits right at pins 8 / 4.", X + 50.8, Y + 20.32, italic=True)


def pwm_block(L, X, Y):
    """NE555 astable; X, Y = position of U3's origin."""
    ux, uy = X, Y
    L.part("U3", ux, uy, ref_at=(-10.16, -8.89 - 1.27), val_at=(2.54, -8.89 - 1.27))
    rail = uy - 22.86
    # VBAT rail with C11
    c11x = ux - 17.78
    L.rail("VBAT", c11x, rail)
    L.part("C11", c11x, rail + 3.81, **left_of(2.54, 1.27))
    W(L, L.pin("C11", "2"), (c11x, rail + 7.62 + 1.27))
    L.gnd(c11x, rail + 7.62 + 1.27)
    r17x = ux + 27.94
    W(L, (c11x, rail), (ux, rail), (r17x, rail))
    W(L, (c11x, rail), L.pin("C11", "1"))
    W(L, (ux, rail), L.pin("U3", "8"))
    L.gnd(*L.pin("U3", "1"))
    # reset to VBAT with its own rail symbol
    rx, ry = L.pin("U3", "4")
    W(L, (rx, ry), (rx - 5.08, ry))
    L.rail("VBAT", rx - 5.08, ry)
    # control voltage: no connect (as built)
    L.sh.nc(*L.pin("U3", "5"))
    # output -> PWM
    ox, oy = L.pin("U3", "3")
    W(L, (ox, oy), (ox + 2.54, oy))
    L.sh.glabel("PWM", ox + 2.54, oy, angle=0, shape="output")
    # discharge network
    L.part("R17", r17x, uy - 7.62, **right_of(2.54, 1.27))
    W(L, (r17x, rail), L.pin("R17", "1"))
    dx, dy = L.pin("U3", "7")
    W(L, L.pin("R17", "2"), (r17x, dy))
    L.part("RV2", r17x + 12.7, dy, rot=180, **right_of(2.54, 1.27))
    W(L, (dx, dy), (r17x, dy), L.pin("RV2", "W"))
    L.sh.label("DIS", dx + 2.54, dy)
    p3 = L.pin("RV2", "3")
    p1 = L.pin("RV2", "1")
    dxx = p3[0] + 10.16
    L.part("D10", dxx, dy - 7.62, rot=0, **above())
    L.part("D9", dxx, dy + 7.62, rot=180, **below())
    W(L, p3, (p3[0], dy - 7.62), L.pin("D10", "K"))
    W(L, p1, (p1[0], dy + 7.62), L.pin("D9", "A"))
    tx = L.pin("D10", "A")[0] + 3.81
    bus = uy + 17.78
    W(L, L.pin("D10", "A"), (tx, dy - 7.62), (tx, dy + 7.62), (tx, bus))
    W(L, L.pin("D9", "K"), (tx, dy + 7.62))
    L.part("C10", tx, bus + 6.35, **right_of(2.54, 1.27))
    W(L, (tx, bus), L.pin("C10", "1"))
    W(L, L.pin("C10", "2"), (tx, bus + 12.7))
    L.gnd(tx, bus + 12.7)
    # threshold (6) and trigger (2) back to the timing capacitor
    t6 = L.pin("U3", "6")
    W(L, t6, (t6[0] + 5.08, t6[1]), (t6[0] + 5.08, bus))
    t2 = L.pin("U3", "2")
    lx = t2[0] - 10.16
    W(L, t2, (lx, t2[1]), (lx, bus), (t6[0] + 5.08, bus), (tx, bus))
    L.sh.label("THR", t6[0] + 7.62, bus)
    L.sh.text("RV2 wiper trades charge time (via D9) for discharge", lx, bus + 6.35, italic=True)
    L.sh.text("time (via D10): duty changes, frequency stays ~constant.", lx, bus + 9.525, italic=True)


def channel_block(L, side, X, Y):
    """One sensor -> comparator -> driver -> motor channel.  side = "L" or "R"."""
    c = circuit.CH[side]
    unit = 2 if side == "L" else 1          # U2B = left (5/6/7), U2A = right (3/2/1)
    inp, out = c["inp"], c["out"]
    inn = {"5": "6", "3": "2"}[inp]
    s = "_" + side
    vy = Y + 2.54                           # VL / VM rail height
    gy = Y + 55.88                          # common ground line
    # --- sensor --------------------------------------------------------
    r1x = X + 7.62
    L.rail("VL", r1x, vy)
    L.part(c["rled"], r1x, vy + 10.16, **left_of(2.54, 1.27))
    L.part(c["sens"], X + 25.4, vy + 20.32, ref_at=(0, -6.35), val_at=(0, 6.35),
           ref_just="center", val_just="center")
    a, k, col, e = (L.pin(c["sens"], n) for n in "AKCE")
    W(L, (r1x, vy), L.pin(c["rled"], "1"))
    W(L, L.pin(c["rled"], "2"), (r1x, a[1]), a)
    W(L, k, (k[0] - 2.54, k[1]), (k[0] - 2.54, gy))
    L.gnd(k[0] - 2.54, gy)
    W(L, col, (col[0] + 2.54, col[1]), (col[0] + 2.54, vy), (r1x, vy))
    # --- sensor load (2 x 10k) and comparator input resistor -------------
    sx = X + 48.26
    W(L, e, (sx, e[1]))
    L.sh.label("SENS" + s, e[0] + 1.27, e[1])
    L.part(c["re1"], sx, e[1] + 7.62, **right_of(2.54, 1.27))
    L.part(c["re2"], sx, e[1] + 17.78, **right_of(2.54, 1.27))
    W(L, (sx, e[1]), L.pin(c["re1"], "1"))
    W(L, L.pin(c["re1"], "2"), L.pin(c["re2"], "1"))
    W(L, L.pin(c["re2"], "2"), (sx, gy))
    L.gnd(sx, gy)
    L.part(c["rin"], X + 66.04, e[1], rot=90, **above_below(2.54))
    W(L, (sx, e[1]), L.pin(c["rin"], "1"))
    # --- comparator with hysteresis --------------------------------------
    ox, oy = X + 96.52, e[1] + 2.54         # + input lands on the sensor row
    L.part("U2", ox, oy, unit=unit, ref_at=(0, -6.35), val_at=(0, 6.35), ref_just="center",
           val_just="center")
    pin_p, pin_n, pin_o = L.pin("U2", inp), L.pin("U2", inn), L.pin("U2", out)
    nx = pin_p[0] - 5.08
    W(L, L.pin(c["rin"], "2"), (nx, e[1]), pin_p)
    hy = Y + 10.16
    L.part(c["rh1"], ox - 6.35, hy, rot=90, **above_below(2.54))
    L.part(c["rh2"], ox + 8.89, hy, rot=90, **above_below(2.54))
    outx = pin_o[0] + 7.62
    W(L, (nx, e[1]), (nx, hy), L.pin(c["rh1"], "1"))
    W(L, L.pin(c["rh1"], "2"), L.pin(c["rh2"], "1"))
    W(L, L.pin(c["rh2"], "2"), (outx, hy), (outx, pin_o[1]))
    W(L, pin_o, (outx, pin_o[1]))
    vx = pin_n[0] - 2.54
    W(L, pin_n, (vx, pin_n[1]), (vx, pin_n[1] + 5.08), (vx - 2.54, pin_n[1] + 5.08))
    L.sh.glabel("VREF", vx - 2.54, pin_n[1] + 5.08, angle=180, shape="input")
    # --- driver: PN2222A emitter follower -> TIP31C low-side switch -------
    rbx = outx + 12.7
    L.part(c["rb"], rbx, pin_o[1], rot=90, **above_below(2.54))
    L.sh.label("OUT" + s, outx + 1.27, pin_o[1])
    W(L, (outx, pin_o[1]), L.pin(c["rb"], "1"))
    L.part(c["qd"], rbx + 17.78, pin_o[1], **right_of(5.08, 1.27))
    W(L, L.pin(c["rb"], "2"), L.pin(c["qd"], "B"))
    qc, qe = L.pin(c["qd"], "C"), L.pin(c["qd"], "E")
    W(L, qc, (qc[0], hy), (qc[0] + 2.54, hy))
    L.sh.glabel("PWM", qc[0] + 2.54, hy, angle=0, shape="input")
    e3y1, e3y2 = qe[1] + 5.08, qe[1] + 12.7
    rbe_x = qe[0] + 12.7
    L.part(c["rbe1"], rbe_x, e3y1, rot=90, **above_below(2.54))
    L.part(c["rbe2"], rbe_x, e3y2, rot=90, **above_below(2.54))
    W(L, qe, (qe[0], e3y1), L.pin(c["rbe1"], "1"))
    W(L, (qe[0], e3y1), (qe[0], e3y2), L.pin(c["rbe2"], "1"))
    b5x = rbe_x + 8.89
    W(L, L.pin(c["rbe1"], "2"), (b5x, e3y1))
    W(L, L.pin(c["rbe2"], "2"), (b5x, e3y2), (b5x, e3y1))
    L.part(c["rpd"], b5x, gy - 3.81, **right_of(2.54, 1.27))
    W(L, (b5x, e3y2), L.pin(c["rpd"], "1"))
    L.gnd(b5x, gy)
    L.part(c["qp"], b5x + 20.32, e3y1, **right_of(5.08, 1.27))
    W(L, (b5x, e3y1), L.pin(c["qp"], "B"))
    pe, pc = L.pin(c["qp"], "E"), L.pin(c["qp"], "C")
    W(L, pe, (pe[0], gy))
    L.gnd(pe[0], gy)
    # --- motor with flyback diode and noise capacitor ---------------------
    my = pc[1] - 5.08                       # MOT rail
    cy = vy + 12.7                          # centre line of the three parallel parts
    cmx, dfx, motx = pc[0] + 12.7, pc[0] + 27.94, pc[0] + 43.18
    L.part(c["cm"], cmx, cy, rot=180, **left_of(2.54, 1.27))
    L.part(c["dfb"], dfx, cy, rot=270, **left_of(2.54, 1.27))
    L.part(c["mot"], motx, cy - 1.27, **right_of(5.08, 1.27))
    L.rail("VM", cmx, vy)
    W(L, (cmx, vy), (dfx, vy), (motx, vy))
    W(L, (cmx, vy), L.pin(c["cm"], "2"))
    W(L, (dfx, vy), L.pin(c["dfb"], "K"))
    W(L, (motx, vy), L.pin(c["mot"], "+"))
    W(L, pc, (pc[0], my), (cmx, my), (dfx, my), (motx, my))
    W(L, L.pin(c["cm"], "1"), (cmx, my))
    W(L, L.pin(c["dfb"], "A"), (dfx, my))
    W(L, L.pin(c["mot"], "-"), (motx, my))
    L.sh.label("MOT" + s, pc[0] + 1.27, my)


def notes(L, X, Y):
    sh = L.sh
    sh.text("HOW IT WORKS", X, Y, size=2.0, bold=True)
    lines = [
        "Each TCRT5000 shines IR at the floor. White board reflects it, so the phototransistor",
        "conducts and SENS rises toward VL; black tape absorbs it, so SENS falls toward 0 V.",
        "U2 compares SENS with the shared threshold VREF (RV1). R5 with R7+R22 (left) and R6 with",
        "R8+R25 (right) add positive feedback (hysteresis), so the output cannot chatter at the edge.",
        "U2 drives Q3/Q4 (PN2222A emitter followers), which switch Q5/Q6 (TIP31C, low side).",
        "Q3/Q4 collectors are fed by the 555 output (net PWM), so motor drive is gated at the",
        "555 duty cycle set by RV2 (speed). D5/D6 clamp motor kick-back; C6/C7 suppress brush noise.",
    ]
    for i, l in enumerate(lines):
        sh.text(l, X, Y + 5.08 + i * 2.54)
    ty = Y + 5.08 + len(lines) * 2.54 + 3.81
    sh.text("TRUTH TABLE (each side)", X, ty, size=1.5, bold=True)
    cols = [0, 22.86, 48.26, 78.74, 116.84, 147.32]
    hdr = ["Sensor over", "SENS vs VREF", "U2 output", "Q3 / Q5  (Q4 / Q6)", "Motor"]
    rows = [["WHITE board", "above", "HIGH (≈ VL − 1.1 V)", "on, gated by PWM", "ON"],
            ["black TAPE", "below", "LOW (≈ 0.05 V)", "off", "OFF"]]
    top = ty + 1.27
    rh = 3.81
    for r in range(len(rows) + 2):
        sh.line(X, top + r * rh, X + cols[-1], top + r * rh, width=0.3 if r in (0, 1, 3) else 0.15)
    for cx in cols:
        sh.line(X + cx, top, X + cx, top + rh * (len(rows) + 1), width=0.15)
    for i, h in enumerate(hdr):
        sh.text(h, X + cols[i] + 1.27, top + rh - 1.016, bold=True)
    for r, row in enumerate(rows, 1):
        for i, v in enumerate(row):
            sh.text(v, X + cols[i] + 1.27, top + (r + 1) * rh - 1.016, bold=(i == 4))
    sh.text("The side whose sensor sees the tape stops, so the robot pivots back over the line.",
            X, top + rh * 3 + 4.445, italic=True)


def design_equations(L, X, Y):
    """Formulas only use component values from circuit.py (no measured data)."""
    sh = L.sh
    P = circuit.PARTS

    def ohms(ref):
        v = P[ref]["value"]
        mult = {"k": 1e3, "M": 1e6}
        return float(v[:-1]) * mult[v[-1]] if v[-1] in mult else float(v)

    re = ohms("R3") + ohms("R21")
    rh = ohms("R7") + ohms("R22")
    k = ohms("R5") / rh
    rb5 = 1 / (1 / ohms("R13") + 1 / ohms("R23"))
    rtot = ohms("R9") + ohms("RV1") + ohms("R10")
    lo, hi = ohms("R10") / rtot, (ohms("R10") + ohms("RV1")) / rtot
    ct = 100e-9 if P["C10"]["value"] == "100n" else None
    f = 1.44 / ((ohms("R17") + ohms("RV2")) * ct)
    dmin = ohms("R17") / (ohms("R17") + ohms("RV2"))
    sh.text("DESIGN EQUATIONS  (component values only)", X, Y, size=2.0, bold=True)
    lines = [
        "Sensor load:   R_{E} = R3 + R21 = %.0f kΩ;   IR LED:  I_{F} = (VL − V_{F}) / R1,  R1 = %s Ω"
        % (re / 1e3, P["R1"]["value"]),
        "Threshold:   VREF = VL · (R10 + x·RV1) / (R9 + RV1 + R10),  x = 0…1   →   %.3f·VL … %.3f·VL"
        % (lo, hi),
        "Hysteresis:   k = R5 / (R7 + R22) = %.0fk / %.0fk = %.2f" % (ohms("R5") / 1e3, rh / 1e3, k),
        "      SENS trips HIGH at VREF·(1 + k) − k·V_{OL},  LOW at VREF·(1 + k) − k·V_{OH};  width = k·(V_{OH} − V_{OL})",
        "Motor switch:   R_{base} = R13 ‖ R23 = %.0f Ω,  pull-down R15 = %s Ω;   I_{B}(Q5) = (V_{E}(Q3) − V_{BE}) / R_{base} − V_{BE} / R15"
        % (rb5, P["R15"]["value"]),
        "555 PWM:   t_{H} = 0.693·(R17 + R_{a})·C10,   t_{L} = 0.693·R_{b}·C10,   R_{a} + R_{b} = RV2 (split by the wiper)",
        "      f ≈ 1.44 / ((R17 + RV2)·C10) ≈ %.0f Hz (ideal diodes);   duty = (R17 + R_{a}) / (R17 + RV2) ≈ %.0f %% … 100 %%"
        % (f, dmin * 100),
    ]
    for i, l in enumerate(lines):
        sh.text(l, X, Y + 5.08 + i * 2.54)


def designator_notes(L, X, Y):
    sh = L.sh
    sh.text("DESIGNATOR NOTES", X, Y, size=2.0, bold=True)
    lines = [
        "R21–R26 were added during the build to make values not in the kit:",
        "   R3+R21, R4+R24   = 2 × 10k in series   = 20k sensor load",
        "   R7+R22, R8+R25   = 2 × 100k in series  = 200k hysteresis",
        "   R13‖R23, R14‖R26 = 2 × 100 Ω in parallel = 50 Ω base resistor",
        "Not fitted (numbers kept so the history stays traceable):",
        "   U1, C1, C2  –  7805 regulator stage, removed in Rev B",
        "   D1, D2, Q1, Q2  –  discrete IR LEDs / phototransistors,",
        "                      replaced by TCRT5000 U4, U5",
        "   D3, D4  –  debug LEDs, never fitted",
        "Left / right are the robot's own sides (breadboard end forward).",
        "Left = U2B (pins 5/6/7), right = U2A (pins 1/2/3).",
        "U3 pin 5 (CV) is left open, as built.",
        "Labelled nets (SENS, OUT, MOT, VREF, PWM, THR, DIS) are the probe points.",
    ]
    for i, l in enumerate(lines):
        sh.text(l, X, Y + 5.08 + i * 2.54)


def sheet_key(L, X, Y):
    sh = L.sh
    sh.text("HOW TO READ THIS SHEET", X, Y, size=1.5, bold=True)
    lines = [
        "VBAT / VL / VM / GND arrows are global rails, joined by name.",
        "Flag labels (VREF, PWM) carry signals between blocks.",
        "Dot = connection. No wires cross anywhere on this sheet.",
        "Red pin numbers are package pins; PWR_FLAG is an ERC marker.",
    ]
    for i, l in enumerate(lines):
        sh.text(l, X, Y + 3.81 + i * 2.54)


TITLE = dict(
    title="Analog Line-Following Robot",
    date="2026-12-16",
    rev="C (as built)",
    company="CSULB - CECS 311",
    comments=[
        "Author: Mohammed R Karim",
        "TCRT5000 sensors ~3 mm above floor; sides are the robot's own (breadboard end forward)",
        "Paired: R3+R21 = 20k, R7+R22 = 200k, R13||R23 = 50 ohm (same for right channel)",
        "Generated from design/circuit.py by hardware/kicad/generate_kicad.py",
    ],
)


def build():
    from schbuild import Sheet
    sh = Sheet(PROJECT)
    custom = build_custom_library()
    lib_syms = load_symbols(sh, custom)
    L = Layout(sh, lib_syms)

    # ---- blocks (A3 landscape: 420 x 297 mm), signal flow left -> right ----
    L.block(15.24, 15.24, 116.84, 83.82, "1  POWER", "4 x AA, no regulator: D7 isolates the logic rail")
    power_block(L, 17.78, 27.94)

    L.block(15.24, 88.9, 116.84, 147.32, "2  THRESHOLD REFERENCE", "one VREF shared by both comparators")
    reference_block(L, 20.32, 101.6)
    sh.text("RV1 sets the trip point VREF", 63.5, 133.35, italic=True)
    sh.text("(set ~1.5 V; range ~0.02 to 0.91 x VL)", 63.5, 136.525, italic=True)

    L.block(15.24, 152.4, 116.84, 231.14, "3  PWM SPEED CONTROL", "NE555 astable; RV2 sets the duty cycle (speed)")
    pwm_block(L, 48.26, 193.04)

    L.block(15.24, 236.22, 116.84, 280.67, "6  LM358 SUPPLY", "U2 power unit with local decoupling")
    lm358_power_block(L, 17.78, 247.65)

    L.block(124.46, 15.24, 406.4, 91.44, "4  LEFT CHANNEL",
            "U4 sensor → U2B comparator → Q3 driver → Q5 switch → M1 (left motor)")
    channel_block(L, "L", 142.24, 27.94)

    L.block(124.46, 96.52, 406.4, 172.72, "5  RIGHT CHANNEL",
            "U5 sensor → U2A comparator → Q4 driver → Q6 switch → M2 (right motor)")
    channel_block(L, "R", 142.24, 109.22)

    sh.rect(124.46, 177.8, 284.48, 236.22, dashed=True, width=0.254)
    notes(L, 129.54, 185.42)
    sh.rect(124.46, 241.3, 284.48, 280.67, dashed=True, width=0.254)
    design_equations(L, 129.54, 248.92)
    sh.rect(289.56, 177.8, 406.4, 226.06, dashed=True, width=0.254)
    designator_notes(L, 294.64, 185.42)
    sh.rect(289.56, 229.87, 406.4, 250.19, dashed=True, width=0.254)
    sheet_key(L, 294.64, 235.585)
    return sh


def write_project():
    pro = {
        "board": {"design_settings": {}},
        "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "meta": {"filename": PROJECT + ".kicad_pro", "version": 1},
        "net_settings": {"classes": [{"name": "Default", "bus_width": 12, "clearance": 0.2,
                                      "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
                                      "diff_pair_width": 0.2, "line_style": 0, "microvia_diameter": 0.3,
                                      "microvia_drill": 0.1, "pcb_color": "rgba(0, 0, 0, 0.000)",
                                      "schematic_color": "rgba(0, 0, 0, 0.000)", "track_width": 0.25,
                                      "via_diameter": 0.8, "via_drill": 0.4, "wire_width": 6}],
                         "meta": {"version": 3}},
        "schematic": {"drawing": {"default_line_thickness": 6.0, "default_text_size": 50.0,
                                  "field_names": [{"name": "Function", "visible": False}],
                                  "intersheets_ref_show": False, "junction_size_choice": 3,
                                  "label_size_ratio": 0.375, "pin_symbol_size": 25.0,
                                  "text_offset_ratio": 0.15},
                      "legacy_lib_dir": "", "legacy_lib_list": [],
                      "meta": {"version": 1},
                      "net_format_name": "", "page_layout_descr_file": "",
                      "plot_directory": "", "spice_adjust_passive_values": False,
                      "spice_external_command": "spice \"%I\"", "subpart_first_id": 65,
                      "subpart_id_separator": 0},
        "sheets": [[None, ""]],
        "text_variables": {},
    }
    return pro


def main():
    sh = build()
    text = sh.render(TITLE, sorted(sh.lib_symbols))
    with open(os.path.join(HERE, PROJECT + ".kicad_sch"), "w") as f:
        f.write(text)
    write_custom_library(build_custom_library(), os.path.join(HERE, PROJECT + ".kicad_sym"))
    with open(os.path.join(HERE, "sym-lib-table"), "w") as f:
        f.write('(sym_lib_table\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s.kicad_sym")'
                '(options "")(descr "Project symbols: TCRT5000, TIP31C, VBAT/VL/VM rails"))\n)\n'
                % (CUSTOM_LIB, CUSTOM_LIB))
    pro = write_project()
    pro["sheets"] = [[sh.root_uuid, ""]]
    with open(os.path.join(HERE, PROJECT + ".kicad_pro"), "w") as f:
        json.dump(pro, f, indent=2)
        f.write("\n")
    n_parts = len({s.ref for s in sh.symbols if not s.ref.startswith("#")})
    print("wrote %s.kicad_sch: %d parts, %d symbol units, %d wires, %d junctions"
          % (PROJECT, n_parts, len(sh.symbols), len(sh.wires), len(sh.junction_points())))
    return sh


def export():
    """PDF, SVG and PNG renderings with kicad-cli (plus rsvg-convert or cairosvg for the PNG)."""
    exe = shutil.which("kicad-cli")
    if not exe:
        raise SystemExit("kicad-cli not found: cannot export")
    sch = os.path.join(HERE, PROJECT + ".kicad_sch")
    pdf = os.path.join(HERE, PROJECT + "_schematic.pdf")
    svg = os.path.join(HERE, PROJECT + "_schematic.svg")
    png = os.path.join(HERE, PROJECT + "_schematic.png")
    subprocess.run([exe, "sch", "export", "pdf", "-n", "-o", pdf, sch], check=True,
                   stdout=subprocess.DEVNULL)
    tmp = os.path.join(HERE, ".svg_export")
    os.makedirs(tmp, exist_ok=True)
    subprocess.run([exe, "sch", "export", "svg", "-n", "-o", tmp, sch], check=True,
                   stdout=subprocess.DEVNULL)
    with open(os.path.join(tmp, PROJECT + ".svg")) as f:
        text = f.read()
    shutil.rmtree(tmp)
    # white page behind the drawing so the SVG reads well on dark GitHub themes too
    i = text.index(">", text.index("<svg")) + 1
    text = text[:i] + '\n<rect x="0" y="0" width="100%" height="100%" fill="#ffffff"/>' + text[i:]
    with open(svg, "w") as f:
        f.write(text)
    if shutil.which("rsvg-convert"):
        subprocess.run(["rsvg-convert", "-b", "white", "-w", "3000", svg, "-o", png], check=True)
    else:
        import cairosvg
        cairosvg.svg2png(url=svg, write_to=png, output_width=3000, background_color="white")
    print("exported %s, %s, %s" % tuple(os.path.basename(x) for x in (pdf, svg, png)))


if __name__ == "__main__":
    main()
    if "--export" in sys.argv:
        export()
