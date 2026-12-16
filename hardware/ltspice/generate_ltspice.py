#!/usr/bin/env python3
"""
generate_ltspice.py - build the LTspice schematics of the line-following robot
(Rev C, as built 2026-12-16) from the single source of truth.

    design/circuit.py     parts, reference designators, values, nets
    design/parameters.py  battery EMF / internal resistance, surface CTRs, pot settings

Outputs (all in this folder, which must stay self-contained):

    LineFollower_full.asc        the whole robot, one stitched schematic
    sim1_power_reference.asc     .op   : VBAT, VL, VREF, IR LED current
    sim2_sensor_comparator.asc   .tran : comparator hysteresis loop
    sim3_555_pwm.asc             .tran + .step : 555 frequency and duty vs pot
    sim4_motor_driver.asc        .tran : one motor channel, PWM 59 %
    NE555_BEH.asy, TCRT5000_BEH.asy, TT_MOTOR.asy   custom symbols

Rules used for every schematic
  * Real parts carry their exact reference designator as InstName.  Halves of
    one package get a suffix: U2A/U2B (LM358 halves A and B), RV1a/RV1b and
    RV2a/RV2b (the two sides of each potentiometer, joined at the wiper).
  * Inside a functional block every connection is a real WIRE.  FLAG net labels
    are used only for the shared rails VBAT, VL, VM, VREF, PWM and ground (0).
    A few extra FLAGs (sensL, outL, spdL, ...) only NAME a net that is already
    wired, so the nodes can be probed and used in .meas; each such name is
    placed exactly once and never joins two pieces of wire.
  * Simulation-only elements have names that cannot be confused with real
    parts (Vemf, Rbat, Vsurf_L, Vsurf_R, Vbat_sim, ...).

LTspice geometry (verified against the LTspice symbol library):
  symbol transform R<k>: rotate the pin offset k/90 times with (x,y)->(-y,x),
  then M<k> additionally negates x.  Pin offsets of the built-in symbols are
  in BUILTIN below.

Run:  python3 generate_ltspice.py      (no arguments; overwrites the outputs)
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "design"))

import circuit as CIR          # noqa: E402
import parameters as PAR       # noqa: E402

G = 16  # LTspice grid

# ---------------------------------------------------------------------------
# Symbols
# ---------------------------------------------------------------------------
# Built-in LTspice symbols: pin name -> offset, in SpiceOrder.
BUILTIN = {
    "res":            [("A", 16, 16), ("B", 16, 96)],
    "cap":            [("A", 16, 0), ("B", 16, 64)],
    "polcap":         [("A", 16, 0), ("B", 16, 64)],
    "diode":          [("+", 16, 0), ("-", 16, 64)],
    "npn":            [("C", 64, 0), ("B", 0, 48), ("E", 64, 96)],
    "voltage":        [("+", 0, 16), ("-", 0, 96)],
    "Opamps\\\\opamp2": [("In+", -32, 80), ("In-", -32, 48), ("V+", 0, 32), ("V-", 0, 96), ("OUT", 32, 64)],
}

# Custom symbols written by this script: (pin name, x, y, label justification)
CUSTOM = {
    "NE555_BEH": dict(
        pins=[("gnd", 80, 224, "BOTTOM"), ("trig", -32, 144, "LEFT"), ("out", 192, 96, "RIGHT"),
              ("reset", 48, -32, "TOP"), ("ctrl", 128, 224, "BOTTOM"), ("thr", -32, 96, "LEFT"),
              ("dis", -32, 48, "LEFT"), ("vcc", 112, -32, "TOP")],
        labels=["GND", "TRIG", "OUT", "RST", "CV", "THR", "DIS", "VCC"],
        desc="NE555 timer, behavioural model NE555_BEH (robot_models.lib). Pins in DIP order."),
    "TCRT5000_BEH": dict(
        pins=[("a", 32, 0, "NONE"), ("k", 32, 128, "NONE"), ("c", 96, 0, "NONE"),
              ("e", 96, 128, "NONE"), ("refl", -32, 64, "NONE")],
        labels=["A", "K", "C", "E", "refl"],
        desc="TCRT5000 reflective IR sensor, behavioural model TCRT5000_BEH. refl = surface CTR (V = A/A)."),
    "TT_MOTOR": dict(
        pins=[("p", 0, 0, "NONE"), ("n", 0, 128, "NONE"), ("spd", 64, 64, "NONE")],
        labels=["+", "-", "spd"],
        desc="TT gear motor electrical twin TT_MOTOR. spd = back-EMF (V), proportional to wheel speed."),
}


def pins_of(sym):
    if sym in BUILTIN:
        return [(n, x, y) for n, x, y in BUILTIN[sym]]
    return [(n, x, y) for n, x, y, _ in CUSTOM[sym]["pins"]]


def tf(rot, x, y):
    """LTspice symbol transform of a local offset (rot like 'R90', 'M0')."""
    k = (int(rot[1:]) // 90) % 4
    for _ in range(k):
        x, y = -y, x
    if rot[0] == "M":
        x = -x
    return x, y


def tf_inv(rot, x, y):
    k = (int(rot[1:]) // 90) % 4
    if rot[0] == "M":
        x = -x
    for _ in range((4 - k) % 4):
        x, y = -y, x
    return x, y


SCREEN_DIR = {"Left": (1, 0), "Right": (-1, 0), "Top": (0, 1), "Bottom": (0, -1), "Center": (0, 0)}
H_JUST = {(1, 0): "Left", (-1, 0): "Right", (0, 1): "Top", (0, -1): "Bottom", (0, 0): "Center"}
V_JUST = {(0, -1): "VLeft", (0, 1): "VRight", (1, 0): "VTop", (-1, 0): "VBottom", (0, 0): "VCenter"}


def window_for(rot, dx, dy, just):
    """Screen-space label placement (offset from the symbol origin, horizontal
    text, justification) -> LTspice WINDOW local coordinates + justification."""
    lx, ly = tf_inv(rot, dx, dy)
    ddx, ddy = tf_inv(rot, *SCREEN_DIR[just])
    k = (int(rot[1:]) // 90) % 4
    j = (V_JUST if k % 2 else H_JUST)[(ddx, ddy)]
    return lx, ly, j


# ---------------------------------------------------------------------------
# Schematic builder
# ---------------------------------------------------------------------------
class Part:
    def __init__(self, sym, name, origin, rot):
        self.sym, self.name, self.origin, self.rot = sym, name, origin, rot

    def pin(self, pname):
        for n, x, y in pins_of(self.sym):
            if n == pname:
                dx, dy = tf(self.rot, x, y)
                return (self.origin[0] + dx, self.origin[1] + dy)
        raise KeyError((self.name, pname))


class Sch:
    def __init__(self, title):
        self.title = title
        self.lines_wire, self.lines_flag, self.lines_sym, self.lines_text, self.lines_gfx = [], [], [], [], []
        self.parts = {}
        self.maxx = self.maxy = 0
        self.minx = self.miny = 0

    def _ext(self, x, y):
        self.maxx, self.maxy = max(self.maxx, x), max(self.maxy, y)
        self.minx, self.miny = min(self.minx, x), min(self.miny, y)

    # --- primitives --------------------------------------------------------
    def wire(self, *pts):
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            assert x1 == x2 or y1 == y2, ("diagonal wire", pts)
            assert (x1, y1) != (x2, y2), ("zero wire", pts)
            for v in (x1, y1, x2, y2):
                assert v % G == 0, ("off grid", pts)
            self.lines_wire.append("WIRE %d %d %d %d" % (x1, y1, x2, y2))
            self._ext(x1, y1); self._ext(x2, y2)

    def flag(self, pt, name):
        assert pt[0] % G == 0 and pt[1] % G == 0, (name, pt)
        self.lines_flag.append("FLAG %d %d %s" % (pt[0], pt[1], name))
        self._ext(*pt)

    def gnd(self, pt, drop=32):
        """Ground flag `drop` below pt, wired to it (drop=0: flag on the pin)."""
        if drop:
            q = (pt[0], pt[1] + drop)
            self.wire(pt, q)
            pt = q
        self.flag(pt, "0")

    def rail(self, pt, name, dx=0, dy=-32):
        """Rail label at the end of a short wire stub from pt."""
        q = (pt[0] + dx, pt[1] + dy)
        if (dx, dy) != (0, 0):
            self.wire(pt, q)
        self.flag(q, name)
        return q

    def text(self, pt, s, size=2, just="Left", directive=False):
        self.lines_text.append("TEXT %d %d %s %d %s%s" % (pt[0], pt[1], just, size, "!" if directive else ";", s))
        self._ext(*pt)

    def rect(self, p1, p2, style=2):
        self.lines_gfx.append("RECTANGLE Normal %d %d %d %d %d" % (p1[0], p1[1], p2[0], p2[1], style))
        self._ext(*p1); self._ext(*p2)

    def sym(self, sym, name, value, origin, rot="R0", win0=None, win3=None, attrs=()):
        assert name not in self.parts, name
        assert origin[0] % G == 0 and origin[1] % G == 0, (name, origin)
        p = Part(sym, name, origin, rot)
        self.parts[name] = p
        L = ["SYMBOL %s %d %d %s" % (sym, origin[0], origin[1], rot)]
        for idx, w in ((0, win0), (3, win3)):
            if w is not None:
                lx, ly, j = window_for(rot, *w)
                L.append("WINDOW %d %d %d %s 2" % (idx, lx, ly, j))
        L.append("SYMATTR InstName %s" % name)
        if value is not None:
            L.append("SYMATTR Value %s" % value)
        for k, v in attrs:
            L.append("SYMATTR %s %s" % (k, v))
        self.lines_sym.append("\n".join(L))
        for n, x, y in pins_of(sym):
            self._ext(*p.pin(n))
        return p

    # --- two-terminal helper ----------------------------------------------
    def two(self, sym, name, value, p1, direction, side=None, vwin=None):
        """Place a 2-pin symbol with its FIRST pin at p1 and the second pin in
        `direction` ('down', 'up', 'left', 'right').  Labels: vertical parts get
        name/value beside the body (side 'r' or 'l'); horizontal parts above/below."""
        (n1, x1, y1), (n2, x2, y2) = pins_of(sym)
        rot = {"down": "R0", "left": "R90", "up": "R180", "right": "R270"}[direction]
        dx, dy = tf(rot, x1, y1)
        origin = (p1[0] - dx, p1[1] - dy)
        span = abs((x2 - x1) + (y2 - y1))
        ex, ey = tf(rot, x2 - x1, y2 - y1)
        cx, cy = p1[0] + ex // 2 - origin[0], p1[1] + ey // 2 - origin[1]  # body centre rel. origin
        if direction in ("down", "up"):
            side = side or "r"
            off = 20 if sym != "voltage" else 44
            if side == "r":
                w0 = (cx + off, cy - 14, "Left"); w3 = (cx + off, cy + 14, "Left")
            else:
                w0 = (cx - off, cy - 14, "Right"); w3 = (cx - off, cy + 14, "Right")
        else:
            off = 18 if sym != "voltage" else 44
            w0 = (cx, cy - off, "Bottom"); w3 = (cx, cy + off, "Top")
        if vwin is not None:
            w3 = vwin(cx, cy)
        return self.sym(sym, name, value, origin, rot, w0, w3)

    def write(self, path):
        w = (self.maxx - min(0, self.minx)) + 200
        h = (self.maxy - min(0, self.miny)) + 200
        out = ["Version 4", "SHEET 1 %d %d" % (w, h)]
        out += self.lines_wire + self.lines_flag + self.lines_sym + self.lines_gfx + self.lines_text
        with open(path, "w", newline="\r\n") as f:   # LTspice native line ends
            f.write("\n".join(out) + "\n")


# ---------------------------------------------------------------------------
# Values from the design files
# ---------------------------------------------------------------------------
PARTS = CIR.PARTS
V = PAR.v


def val(ref):
    p = PARTS[ref]
    v = p["value"]
    if p["kind"] == "DIODE":
        return "D" + v                       # 1N4007 -> model D1N4007
    if p["kind"] == "NPN":
        return {"PN2222A": "PN2222"}.get(v, v)
    return v


def eng(x):
    for f, s in ((1e6, "Meg"), (1e3, "k"), (1, ""), (1e-3, "m"), (1e-6, "u"), (1e-9, "n")):
        if abs(x) >= f:
            r = x / f
            return ("%g" % r) + s
    return "%g" % x


EMF = V("bat_emf_fresh")
RBAT = V("bat_r_fresh")
CTR_W = V("ctr_white")
CTR_B = V("ctr_black")
RX = V("pwm_rx_nominal")
RV1_BOT = 28e3            # pot RV1 below the wiper (sets VREF ~ 1.5 V, see README)
RV_TOTAL = V("rv1")
RLEAK = "100k"            # simulation-only TIP31C C-E leakage (datasheet ICEO <= 0.3 mA)
assert V("rv2") == RV_TOTAL == 100e3

SURF_L = "PWL(0 {w} 0.3 {w} 0.301 {b} 0.4 {b} 0.401 {w})".format(w=CTR_W, b=CTR_B)
SURF_R = "{:g}".format(CTR_W)

PARAM_LINE = ".param RV1bot=%s Rx=%s" % (eng(RV1_BOT), eng(RX))


def side_refs(s):
    return CIR.CH[s]


# ---------------------------------------------------------------------------
# Block layouts (each takes an origin and returns nothing; uses absolute coords)
# ---------------------------------------------------------------------------
def block_frame(S, p1, p2, title, sub=None):
    S.rect(p1, p2, 2)
    S.text((p1[0] + 16, p1[1] + 32), title, size=3)
    if sub:
        S.text((p1[0] + 16, p1[1] + 72), sub, size=1)


def power_block(S, X, Y, sim_only_note=True):
    """Battery (Vemf+Rbat, sim), SW1 (0 V source = closed switch), C5, D7, C3, C4, D8."""
    # battery model
    pV = (X + 96, Y + 176)                      # Vemf + pin
    vemf = S.two("voltage", "Vemf", "%g" % EMF, pV, "down", side="l")
    pn = vemf.pin("-")
    S.wire(pV, (X + 96, Y + 144), (X + 160, Y + 144))
    rbat = S.two("res", "Rbat", "%g" % RBAT, (X + 160, Y + 144), "right")
    vb = rbat.pin("B")                           # VBAT node start (X+240)
    # SW1 = 0 V source, '-' on BATN (top), '+' on GND (bottom)
    sw_top = (pn[0], pn[1] + 48)
    S.wire(pn, sw_top)
    sw1 = S.two("voltage", "SW1", "0", (sw_top[0], sw_top[1] + 80), "up", side="l")
    assert sw1.pin("-") == sw_top
    S.gnd(sw1.pin("+"))
    # VBAT bus
    xs_c5, xs_d8, xs_d7 = X + 304, X + 400, X + 496
    S.wire(vb, (xs_c5, vb[1]))
    S.wire((xs_c5, vb[1]), (xs_d8, vb[1]))
    S.wire((xs_d8, vb[1]), (xs_d7, vb[1]))
    c5 = S.two("polcap", "C5", PARTS["C5"]["value"], (xs_c5, vb[1] + 48), "down")
    S.wire((xs_c5, vb[1]), c5.pin("A"))
    S.gnd(c5.pin("B"))
    # D8 down to VM
    d8 = S.two("diode", "D8", val("D8"), (xs_d8, vb[1] + 48), "down")
    S.wire((xs_d8, vb[1]), d8.pin("+"))
    S.rail(d8.pin("-"), "VM", dy=48)
    # VBAT flag above the bus at the D8 tap
    S.rail((xs_d8, vb[1]), "VBAT", dy=-48)
    # D7 horizontal -> VL bus
    d7 = S.two("diode", "D7", val("D7"), (xs_d7, vb[1]), "right")
    vl0 = d7.pin("-")
    xs_c3, xs_c4, xs_vl = vl0[0] + 64, vl0[0] + 160, vl0[0] + 224
    S.wire(vl0, (xs_c3, vl0[1]))
    S.wire((xs_c3, vl0[1]), (xs_c4, vl0[1]))
    S.wire((xs_c4, vl0[1]), (xs_vl, vl0[1]))
    c3 = S.two("polcap", "C3", PARTS["C3"]["value"], (xs_c3, vl0[1] + 48), "down")
    S.wire((xs_c3, vl0[1]), c3.pin("A"))
    S.gnd(c3.pin("B"))
    c4 = S.two("cap", "C4", PARTS["C4"]["value"], (xs_c4, vl0[1] + 48), "down")
    S.wire((xs_c4, vl0[1]), c4.pin("A"))
    S.gnd(c4.pin("B"))
    S.flag((xs_vl, vl0[1]), "VL")
    return (X, Y, xs_vl + 96, Y + 480)


def reference_block(S, X, Y):
    """R9 - RV1 (RV1a/RV1b) - R10 divider, C9, plus C8 (LM358 decoupling)."""
    x = X + 112
    top = (x, Y + 112)
    S.flag(top, "VL")
    r9 = S.two("res", "R9", PARTS["R9"]["value"], (x, Y + 144), "down")
    S.wire(top, r9.pin("A"))
    a = S.two("res", "RV1a", "{100k-RV1bot}", (x, r9.pin("B")[1] + 32), "down")
    S.wire(r9.pin("B"), a.pin("A"))
    wip = (x, a.pin("B")[1] + 32)
    S.wire(a.pin("B"), wip)
    b = S.two("res", "RV1b", "{RV1bot}", (x, wip[1] + 32), "down")
    S.wire(wip, b.pin("A"))
    r10 = S.two("res", "R10", PARTS["R10"]["value"], (x, b.pin("B")[1] + 32), "down")
    S.wire(b.pin("B"), r10.pin("A"))
    S.gnd(r10.pin("B"))
    # wiper -> VREF, C9
    xc = x + 176
    S.wire(wip, (xc, wip[1]))
    c9 = S.two("cap", "C9", PARTS["C9"]["value"], (xc, wip[1] + 48), "down")
    S.wire((xc, wip[1]), c9.pin("A"))
    S.gnd(c9.pin("B"))
    S.wire((xc, wip[1]), (xc + 96, wip[1]))
    S.flag((xc + 96, wip[1]), "VREF")
    # pot outline
    S.rect((x - 64, a.pin("A")[1] - 16), (x + 64, b.pin("B")[1] + 16), 1)
    S.text((x - 72, wip[1] - 40), "RV1", size=2, just="Right")
    S.text((x - 72, wip[1] - 8), "B100K", size=1, just="Right")
    S.text((x - 72, wip[1] + 16), "wiper", size=1, just="Right")
    # C8: LM358 supply decoupling, right part of the block
    xd = xc + 240
    S.flag((xd, Y + 112), "VL")
    c8 = S.two("cap", "C8", PARTS["C8"]["value"], (xd, Y + 176), "down")
    S.wire((xd, Y + 112), c8.pin("A"))
    S.gnd(c8.pin("B"))
    S.text((xd - 32, Y + 336), "C8 = LM358 (U2) supply", size=1)
    S.text((xd - 32, Y + 360), "decoupling, pins 8-4", size=1)
    return (X, Y, xd + 192, r10.pin("B")[1] + 96)


def pwm_block(S, X, Y, rx="{Rx}", ry="{100k-Rx}", out_flag="PWM"):
    """NE555 astable with steering diodes: R17, RV2a/RV2b, D9, D10, C10, C11."""
    ux, uy = X + 496, Y + 256
    u3 = S.sym("NE555_BEH", "U3", "NE555_BEH", (ux, uy), "R0",
               win0=(176, 16, "Left"), win3=(176, 176, "Left"))
    # supply: reset + vcc to VBAT, C11
    rst, vcc = u3.pin("reset"), u3.pin("vcc")
    yb = uy - 80
    S.wire(rst, (rst[0], yb))
    S.wire((rst[0], yb), (vcc[0], yb))
    S.wire(vcc, (vcc[0], yb))
    S.wire((vcc[0], yb), (ux + 256, yb))
    S.rail((rst[0], yb), "VBAT", dy=-48)
    c11 = S.two("cap", "C11", PARTS["C11"]["value"], (ux + 256, yb), "down")
    S.gnd(c11.pin("B"))
    S.gnd(u3.pin("gnd"))
    # output
    o = u3.pin("out")
    S.wire(o, (o[0] + 112, o[1]))
    S.flag((o[0] + 112, o[1]), out_flag)
    # timing network
    tx = ux - 96                      # THR / TRIG vertical
    dx = tx - 352                      # DIS / wiper vertical
    dis, thr, trig = u3.pin("dis"), u3.pin("thr"), u3.pin("trig")
    y1, y2 = uy + 240, uy + 352
    # R17 from VBAT to DIS node
    r17 = S.two("res", "R17", PARTS["R17"]["value"], (dx, dis[1] - 128), "down", side="l")
    S.rail(r17.pin("A"), "VBAT", dy=-48)
    S.wire(r17.pin("B"), (dx, dis[1]))
    S.wire((dx, dis[1]), dis)
    S.wire((dx, dis[1]), (dx, y1))
    S.wire((dx, y1), (dx, y2))
    # charge path: W -> RV2a -> SPD_A -> D9 -> THR   (RV2a pin1 = pot pin 1 = SPD_A side)
    a = S.two("res", "RV2a", rx, (dx + 128, y1), "left")
    S.wire((dx, y1), a.pin("B"))
    d9 = S.two("diode", "D9", val("D9"), (dx + 192, y1), "right")
    S.wire(a.pin("A"), d9.pin("+"))
    S.wire(d9.pin("-"), (tx, y1))
    # discharge path: THR -> D10 -> SPD_B -> RV2b -> W
    b = S.two("res", "RV2b", ry, (dx + 48, y2), "right")
    S.wire((dx, y2), b.pin("A"))
    d10 = S.two("diode", "D10", val("D10"), (dx + 256, y2), "left")
    S.wire(b.pin("B"), d10.pin("-"))
    S.wire(d10.pin("+"), (tx, y2))
    # THR vertical, TRIG, C10
    S.wire(thr, (tx, thr[1]))
    S.wire(trig, (tx, trig[1]))
    S.wire((tx, thr[1]), (tx, trig[1]))
    S.wire((tx, trig[1]), (tx, y1))
    S.wire((tx, y1), (tx, y2))
    c10 = S.two("cap", "C10", PARTS["C10"]["value"], (tx, y2 + 48), "down", side="r")
    S.wire((tx, y2), c10.pin("A"))
    S.gnd(c10.pin("B"))
    # pot outline + notes
    S.rect((dx - 32, y1 - 64), (dx + 160, y2 + 64), 1)
    S.text((dx - 24, y2 + 96), "RV2 = B100K speed pot:", size=1)
    S.text((dx - 24, y2 + 120), "RV2a pin-1 side (D9), RV2b pin-3 side (D10)", size=1)
    S.text((ux + 112, uy + 288), "CV (pin 5) open, as built", size=1)
    return (X, Y, o[0] + 200, y2 + 192)


def channel_block(S, X, Y, s, surf_value, surf_name):
    """One sense-compare-drive channel.  s = 'L' or 'R'."""
    c = side_refs(s)
    half = "U2B" if s == "L" else "U2A"
    tag = s  # suffix for net names
    # --- sensor ----------------------------------------------------------
    u = S.sym("TCRT5000_BEH", c["sens"], "TCRT5000_BEH", (X + 224, Y + 224), "R0",
              win0=(144, 40, "Left"), win3=(144, 72, "Left"))
    A, K, Cc, E, RF = (u.pin(p) for p in ("a", "k", "c", "e", "refl"))
    # surface source (sim only), value text along the bottom of the block
    vs = S.two("voltage", surf_name, surf_value, (X + 96, Y + 496), "down", side="r",
               vwin=lambda cx, cy: (-80, cy + 144, "Left"))
    S.wire(RF, (X + 96, RF[1]), vs.pin("+"))
    S.gnd(vs.pin("-"))
    S.text((X + 16, Y + 640), "floor under U%s (simulation only):" % c["sens"][1:], size=1)
    # LED: VL -> R1 -> A ; K -> GND
    r1 = S.two("res", c["rled"], PARTS[c["rled"]]["value"], (A[0], Y + 96), "down", side="l")
    S.wire(r1.pin("B"), A)
    ytop = Y + 64
    S.wire(r1.pin("A"), (A[0], ytop))
    S.wire((A[0], ytop), (Cc[0], ytop))
    S.wire((Cc[0], ytop), Cc)
    S.flag((A[0], ytop), "VL")
    S.gnd(K)
    # emitter -> sens node -> R3 -> R21 -> GND ; sens -> R5
    js = (E[0], E[1] + 48)
    S.wire(E, js)
    re1 = S.two("res", c["re1"], PARTS[c["re1"]]["value"], js, "down", side="l")
    re2 = S.two("res", c["re2"], PARTS[c["re2"]]["value"], (js[0], re1.pin("B")[1] + 16), "down", side="l")
    S.wire(re1.pin("B"), re2.pin("A"))
    S.gnd(re2.pin("B"))
    # --- comparator ------------------------------------------------------
    rin = S.two("res", c["rin"], PARTS[c["rin"]]["value"], (js[0] + 112, js[1]), "right")
    S.wire(js, (js[0] + 48, js[1]))
    S.wire((js[0] + 48, js[1]), rin.pin("A"))
    S.flag((js[0] + 48, js[1]), "sens" + tag)
    xi = rin.pin("B")[0] + 48                     # INP junction
    S.wire(rin.pin("B"), (xi, js[1]))
    ox, oy = xi + 96, js[1] - 80                  # opamp origin so In+ is at js row
    op = S.sym("Opamps\\\\opamp2", half, "LM358_BEH", (ox, oy), "R0",
               win0=(40, 8, "Left"), win3=(40, 112, "Left"))
    inp, inm, vp, vn, out = (op.pin(p) for p in ("In+", "In-", "V+", "V-", "OUT"))
    assert inp[1] == js[1]
    S.wire((xi, js[1]), inp)
    S.wire(inm, (inm[0] - 32, inm[1]), (inm[0] - 32, inm[1] - 96))
    S.flag((inm[0] - 32, inm[1] - 96), "VREF")
    S.wire(vp, (vp[0], vp[1] - 48))
    S.flag((vp[0], vp[1] - 48), "VL")
    S.gnd(vn)
    # hysteresis feedback R7 + R22 below
    yf = js[1] + 160
    S.wire((xi, js[1]), (xi, yf))
    rh1 = S.two("res", c["rh1"], PARTS[c["rh1"]]["value"], (xi, yf), "right")
    rh2 = S.two("res", c["rh2"], PARTS[c["rh2"]]["value"], (rh1.pin("B")[0] + 32, yf), "right")
    S.wire(rh1.pin("B"), rh2.pin("A"))
    xo = rh2.pin("B")[0] + 48                     # OUT junction column
    S.wire(rh2.pin("B"), (xo, yf))
    S.wire((xo, yf), (xo, out[1]))
    S.wire(out, (xo, out[1]))
    S.flag((xo, out[1]), "out" + tag)
    # --- driver ----------------------------------------------------------
    rb = S.two("res", c["rb"], PARTS[c["rb"]]["value"], (xo + 48, out[1]), "right")
    S.wire((xo, out[1]), rb.pin("A"))
    qx, qy = rb.pin("B")[0] + 48, out[1] - 48
    q3 = S.sym("npn", c["qd"], val(c["qd"]), (qx, qy), "R0",
               win0=(80, 32, "Left"), win3=(80, 64, "Left"))
    S.wire(rb.pin("B"), q3.pin("B"))
    S.wire(q3.pin("C"), (q3.pin("C")[0], q3.pin("C")[1] - 48))
    S.flag((q3.pin("C")[0], q3.pin("C")[1] - 48), "PWM")
    e3 = (q3.pin("E")[0], q3.pin("E")[1] + 48)
    S.wire(q3.pin("E"), e3)
    rbe1 = S.two("res", c["rbe1"], PARTS[c["rbe1"]]["value"], e3, "right")
    e3b = (e3[0], e3[1] + 96)
    S.wire(e3, e3b)
    rbe2 = S.two("res", c["rbe2"], PARTS[c["rbe2"]]["value"], e3b, "right")
    xb5 = rbe1.pin("B")[0] + 48
    S.wire(rbe1.pin("B"), (xb5, e3[1]))
    S.wire(rbe2.pin("B"), (xb5, e3b[1]))
    S.wire((xb5, e3[1]), (xb5, e3b[1]))
    rpd = S.two("res", c["rpd"], PARTS[c["rpd"]]["value"], (xb5, e3b[1] + 48), "down", side="r")
    S.wire((xb5, e3b[1]), rpd.pin("A"))
    S.gnd(rpd.pin("B"))
    # TIP31C
    px, py = xb5 + 208, e3[1] - 48
    q5 = S.sym("npn", c["qp"], val(c["qp"]), (px, py), "R0",
               win0=(80, 32, "Left"), win3=(80, 64, "Left"))
    S.wire((xb5, e3[1]), q5.pin("B"))
    S.gnd(q5.pin("E"))
    # motor, flyback, brush cap
    mot = (q5.pin("C")[0], q5.pin("C")[1] - 64)   # MOT node
    S.wire(q5.pin("C"), mot)
    m = S.sym("TT_MOTOR", c["mot"], "TT_MOTOR", (mot[0], mot[1] - 128), "R0",
              win0=(48, -8, "Left"), win3=(48, 16, "Left"))
    S.wire(m.pin("n"), mot) if m.pin("n") != mot else None
    yvm = m.pin("p")[1] - 48
    xd, xc = mot[0] - 112, mot[0] - 224
    S.wire(mot, (xd, mot[1]))
    S.wire((xd, mot[1]), (xc, mot[1]))
    dfb = S.two("diode", c["dfb"], val(c["dfb"]), (xd, mot[1]), "up", side="l")
    cm = S.two("cap", c["cm"], PARTS[c["cm"]]["value"], (xc, mot[1]), "up", side="l")
    S.wire(dfb.pin("-"), (xd, yvm))
    S.wire(cm.pin("B"), (xc, yvm))
    S.wire(m.pin("p"), (mot[0], yvm))
    S.wire((xc, yvm), (xd, yvm))
    S.wire((xd, yvm), (mot[0], yvm))
    S.wire((mot[0], yvm), (mot[0] + 64, yvm))
    S.flag((mot[0] + 64, yvm), "VM")
    spd = m.pin("spd")
    S.wire(spd, (spd[0] + 64, spd[1]))
    S.flag((spd[0] + 64, spd[1]), "spd" + tag)
    S.flag(mot, "mot" + tag)
    leak(S, mot, c["qp"])
    return (X, Y, spd[0] + 208, rpd.pin("B")[1] + 64)


def leak(S, mot, qref):
    """Simulation-only C-E leakage of a TIP31C (see README): MOT node -> 100k -> GND."""
    x = mot[0] + 128
    S.wire(mot, (x, mot[1]))
    r = S.two("res", "Rleak_" + qref, RLEAK, (x, mot[1]), "down", side="r")
    S.gnd(r.pin("B"))
    S.text((x + 20, mot[1] + 104), "sim only", size=1)
    return r


# ---------------------------------------------------------------------------
# Full robot
# ---------------------------------------------------------------------------
FULL_MEAS = [
    ".meas tran VBAT_min MIN V(VBAT) FROM=1m TO=50m",
    ".meas tran VBAT_run AVG V(VBAT) FROM=250m TO=300m",
    ".meas tran VL_run AVG V(VL) FROM=250m TO=300m",
    ".meas tran VREF_run AVG V(VREF) FROM=250m TO=300m",
    ".meas tran VsensL_white AVG V(sensL) FROM=250m TO=300m",
    ".meas tran VsensL_tape AVG V(sensL) FROM=350m TO=390m",
    ".meas tran VsensR AVG V(sensR) FROM=250m TO=300m",
    ".meas tran VoutL_white AVG V(outL) FROM=250m TO=300m",
    ".meas tran VoutL_tape AVG V(outL) FROM=350m TO=390m",
    ".meas tran VoutR AVG V(outR) FROM=250m TO=300m",
    ".meas tran tL_off WHEN V(outL)=2 FALL=1",
    ".meas tran tL_on WHEN V(outL)=2 RISE=1 TD=350m",
    ".meas tran T10 TRIG V(PWM) VAL=2 TD=200m RISE=1 TARG V(PWM) VAL=2 TD=200m RISE=11",
    ".meas tran fPWM PARAM 10/T10",
    ".meas tran spdL_white FIND V(spdL) AT=300m",
    ".meas tran spdL_tape FIND V(spdL) AT=400m",
    ".meas tran spdR_400m FIND V(spdR) AT=400m",
]


def notes(S, x, y, lines, size=1, step=26):
    for i, l in enumerate(lines):
        S.text((x, y + i * step), l, size=size)


def build_full():
    S = Sch("full")
    # Title
    S.text((0, -160), "Analog line-following robot - complete schematic (Rev C, as built 2026-12-16)", size=4)
    S.text((0, -96), "CSULB CECS 311.  Generated from design/circuit.py by generate_ltspice.py - do not hand-edit; "
           "52 real parts, 33 nets.  Rails joined by labels: VBAT, VL, VM, VREF, PWM, ground.", size=2)
    # Row 1
    b = power_block(S, 0, 0)
    block_frame(S, (-32, -32), (b[2], 800), "1  POWER", "4xAA pack, SW1, D7 logic-rail isolation, D8 speed diode")
    rx0 = b[2] + 64
    r = reference_block(S, rx0, 0)
    block_frame(S, (rx0 - 32, -32), (r[2], 800), "2  THRESHOLD REFERENCE", "VREF ~ 1.5 V shared by both comparators")
    px0 = r[2] + 64
    p = pwm_block(S, px0, 0)
    block_frame(S, (px0 - 32, -32), (p[2], 800), "3  555 PWM SPEED CONTROL", "astable, D9/D10 steering, duty set by RV2")
    # simulation box (right of row 1)
    sx = p[2] + 64
    S.rect((sx - 32, -32), (sx + 1280, 800), 2)
    S.text((sx - 16, 0), "SIMULATION ONLY - not parts of the robot", size=3)
    notes(S, sx - 16, 48, [
        "Vemf + Rbat  = battery BT1 (4xAA): %g V EMF measured 2026-12-12, %g ohm internal resistance (estimate)." % (EMF, RBAT),
        "SW1          = chassis switch modelled CLOSED as a 0 V source (click it to plot the total battery current).",
        "Vsurf_L/_R   = floor under each TCRT5000: voltage = surface CTR in A/A (white %g, black tape %g)." % (CTR_W, CTR_B),
        "               Vsurf_L puts the LEFT sensor over the tape from 300 ms to 400 ms; the right one stays on white.",
        "RV1a/RV1b, RV2a/RV2b = the two sides of pots RV1/RV2 (wiper between). Change them with .param below.",
        "spdL/spdR    = motor back-EMF (V), proportional to wheel speed.  Probe: sensL outL outR spdL spdR VBAT VL PWM",
        "Rleak_Q5/_Q6 = 100k C-E leakage of each TIP31C (datasheet ICEO <= 0.3 mA). Keeps the motor node defined",
        "               when a TIP31C is off; the ideal SPICE transistor has no leakage. Draws < 0.1 mA.",
        "method=gear + 5 us max step: stable, converged motor/PWM edges (checked against 1 us).",
    ])
    dy = 320
    S.text((sx - 16, dy), ".include robot_models.lib", size=2, directive=True)
    S.text((sx - 16, dy + 40), PARAM_LINE, size=2, directive=True)
    S.text((sx + 400, dy + 40), "RV1bot = RV1 below wiper (VREF), Rx = RV2 pin-1 side (duty ~ (1k+Rx)/101k)", size=1)
    S.text((sx - 16, dy + 80), ".tran 0 0.6 0 5u uic", size=2, directive=True)
    S.text((sx + 400, dy + 80), ".options method=gear reltol=1e-4", size=2, directive=True)
    for i, m in enumerate(FULL_MEAS):
        col, row = divmod(i, 9)
        S.text((sx - 16 + col * 660, dy + 130 + row * 36), m, size=1, directive=True)
    # Row 2: both channels side by side, then the notes box
    yl = 992
    l = channel_block(S, 0, yl, "L", SURF_L, "Vsurf_L")
    block_frame(S, (-32, yl - 96), (l[2], l[3]), "4  LEFT CHANNEL", "U4 sensor, LM358 half B (pins 5/6/7), Q3/Q5 driver, motor M1")
    xr = l[2] + 96
    rr = channel_block(S, xr, yl, "R", SURF_R, "Vsurf_R")
    block_frame(S, (xr - 32, yl - 96), (rr[2], rr[3]), "5  RIGHT CHANNEL", "U5 sensor, LM358 half A (pins 1/2/3), Q4/Q6 driver, motor M2")
    nx = rr[2] + 64
    S.rect((nx, yl - 96), (sx + 1280, rr[3]), 2)
    S.text((nx + 16, yl - 64), "HOW IT WORKS", size=3)
    notes(S, nx + 16, yl - 8, [
        "Over white, the TCRT5000 phototransistor",
        "saturates: sens ~ VL > VREF, so the LM358",
        "output is high (~3.7 V).  The PN2222A",
        "follows it from the PWM rail and the TIP31C",
        "switches its motor on.",
        "",
        "Over the black tape the photocurrent drops,",
        "sens falls below VREF (~1.5 V) and that",
        "motor stops, which turns the robot back",
        "over the line.  R7+R22 / R8+R25 (200k) add",
        "hysteresis against chatter (~0.18 V at",
        "the sens node, ~0.5 V of photocurrent x RE).",
        "",
        "The 555 gates the PN2222A collectors, so",
        "RV2 scales the speed of both motors",
        "without changing which one runs.",
        "",
        "D7 isolates the logic rail VL; C3 smooths",
        "brush spikes and PWM edges; D8 drops",
        "~0.8 V to slow the motors.",
    ], size=2, step=36)
    return S


# ---------------------------------------------------------------------------
# Test benches
# ---------------------------------------------------------------------------
def sensor_only(S, X, Y, s, surf_value, surf_name):
    """Sensor + LED path of one channel (for sim1)."""
    c = side_refs(s)
    u = S.sym("TCRT5000_BEH", c["sens"], "TCRT5000_BEH", (X + 224, Y + 224), "R0",
              win0=(144, 40, "Left"), win3=(144, 72, "Left"))
    A, K, Cc, E, RF = (u.pin(p) for p in ("a", "k", "c", "e", "refl"))
    vs = S.two("voltage", surf_name, surf_value, (X + 96, RF[1]), "down", side="l")
    S.wire(RF, vs.pin("+"))
    S.gnd(vs.pin("-"))
    r1 = S.two("res", c["rled"], PARTS[c["rled"]]["value"], (A[0], Y + 96), "down", side="l")
    S.wire(r1.pin("B"), A)
    ytop = Y + 64
    S.wire(r1.pin("A"), (A[0], ytop))
    S.wire((A[0], ytop), (Cc[0], ytop))
    S.wire((Cc[0], ytop), Cc)
    S.flag((A[0], ytop), "VL")
    S.gnd(K)
    js = (E[0], E[1] + 48)
    S.wire(E, js)
    re1 = S.two("res", c["re1"], PARTS[c["re1"]]["value"], js, "down", side="l")
    re2 = S.two("res", c["re2"], PARTS[c["re2"]]["value"], (js[0], re1.pin("B")[1] + 16), "down", side="l")
    S.wire(re1.pin("B"), re2.pin("A"))
    S.gnd(re2.pin("B"))
    S.wire(js, (js[0] + 80, js[1]))
    S.flag((js[0] + 80, js[1]), "sens" + s)
    return (X, Y, X + 560, re2.pin("B")[1] + 64)


def build_sim1():
    S = Sch("sim1")
    S.text((0, -160), "Sim 1 - power rails, threshold reference and IR LED current (.op)", size=3)
    S.text((0, -112), "Fresh 4xAA pack, sensors over white, motors not running (logic load only).  "
           "Read the results in View > SPICE Output Log.", size=2)
    b = power_block(S, 0, 0)
    block_frame(S, (-32, -32), (b[2], 528), "POWER")
    rx0 = b[2] + 64
    r = reference_block(S, rx0, 0)
    block_frame(S, (rx0 - 32, -32), (r[2], 704), "THRESHOLD REFERENCE")
    y2 = 800
    a = sensor_only(S, 0, y2, "L", SURF_R, "Vsurf_L")
    bb = sensor_only(S, a[2] + 64, y2, "R", SURF_R, "Vsurf_R")
    block_frame(S, (-32, y2 - 32), (bb[2], bb[3]), "IR SENSORS (white floor)")
    x = bb[2] + 96
    S.text((x, y2), ".include robot_models.lib", directive=True)
    S.text((x, y2 + 40), PARAM_LINE, directive=True)
    S.text((x, y2 + 80), ".op", directive=True)
    notes(S, x, y2 + 140, [
        "Expected (ngspice, same netlist):",
        "see README.md, table 'sim1'.",
        "LED current: click R1 / R2.  Battery current: click SW1.",
        "Vemf, Rbat, SW1 (0 V), Vsurf_L/_R are simulation-only.",
    ], size=2, step=36)
    return S


def build_sim2():
    S = Sch("sim2")
    S.text((0, -160), "Sim 2 - sensor node to comparator: hysteresis (left channel)", size=3)
    S.text((0, -112), "Vsens_sim sweeps the sensor node 0 -> 5.5 V -> 0 through the real R5 / R7+R22 network.  "
           "Plot V(outL) against V(sensL): Plot pane, right-click the x axis, enter V(sensL).", size=2)
    X, Y = 0, 0
    # VL source and reference divider (as built)
    vl = S.two("voltage", "Vl_sim", "5.4", (X + 96, Y + 128), "down", side="l")
    S.gnd(vl.pin("-"))
    S.wire(vl.pin("+"), (X + 96, Y + 96))
    S.flag((X + 96, Y + 96), "VL")
    r = reference_block(S, X + 224, Y - 16)
    block_frame(S, (X - 32, Y - 48), (r[2], 704), "SUPPLY (sim) + THRESHOLD REFERENCE (as built)")
    # comparator half B with the network
    c = side_refs("L")
    cx, cy = r[2] + 96, Y
    js = (cx + 96, cy + 224)
    vs = S.two("voltage", "Vsens_sim", "PWL(0 0 10m 5.5 20m 0)", (js[0], js[1] + 48), "down", side="r")
    S.wire(js, vs.pin("+"))
    S.gnd(vs.pin("-"))
    S.flag(js, "sensL")
    rin = S.two("res", c["rin"], PARTS[c["rin"]]["value"], (js[0] + 96, js[1]), "right")
    S.wire(js, rin.pin("A"))
    xi = rin.pin("B")[0] + 48
    S.wire(rin.pin("B"), (xi, js[1]))
    ox, oy = xi + 96, js[1] - 80
    op = S.sym("Opamps\\\\opamp2", "U2B", "LM358_BEH", (ox, oy), "R0",
               win0=(40, 8, "Left"), win3=(40, 112, "Left"))
    inp, inm, vp, vn, out = (op.pin(p) for p in ("In+", "In-", "V+", "V-", "OUT"))
    S.wire((xi, js[1]), inp)
    S.wire(inm, (inm[0] - 32, inm[1]), (inm[0] - 32, inm[1] - 96))
    S.flag((inm[0] - 32, inm[1] - 96), "VREF")
    S.wire(vp, (vp[0], vp[1] - 48))
    S.flag((vp[0], vp[1] - 48), "VL")
    S.gnd(vn)
    yf = js[1] + 160
    S.wire((xi, js[1]), (xi, yf))
    rh1 = S.two("res", c["rh1"], PARTS[c["rh1"]]["value"], (xi, yf), "right")
    rh2 = S.two("res", c["rh2"], PARTS[c["rh2"]]["value"], (rh1.pin("B")[0] + 32, yf), "right")
    S.wire(rh1.pin("B"), rh2.pin("A"))
    xo = rh2.pin("B")[0] + 48
    S.wire(rh2.pin("B"), (xo, yf))
    S.wire((xo, yf), (xo, out[1]))
    S.wire(out, (xo, out[1]))
    # load: the real driver input R11 + PN2222 base would load OUT; keep a sim-only 1k+0.7 V-ish? no: open
    S.wire((xo, out[1]), (xo + 96, out[1]))
    S.flag((xo + 96, out[1]), "outL")
    block_frame(S, (cx - 32, Y - 48), (xo + 256, 704), "COMPARATOR WITH HYSTERESIS (U2B, R5, R7+R22)")
    x = xo + 320
    S.text((x, 0), ".include robot_models.lib", directive=True)
    S.text((x, 40), PARAM_LINE, directive=True)
    S.text((x, 80), ".tran 0 20m 0 5u", directive=True)
    S.text((x, 130), ".meas tran Vth_up FIND V(sensL) WHEN V(outL)=2 RISE=1", size=1, directive=True)
    S.text((x, 160), ".meas tran Vth_down FIND V(sensL) WHEN V(outL)=2 FALL=1", size=1, directive=True)
    S.text((x, 190), ".meas tran Vhyst PARAM Vth_up-Vth_down", size=1, directive=True)
    S.text((x, 220), ".meas tran VREF_op AVG V(VREF) FROM=1m TO=20m", size=1, directive=True)
    S.text((x, 250), ".meas tran VOH MAX V(outL)", size=1, directive=True)
    S.text((x, 280), ".meas tran VOL MIN V(outL) FROM=1m TO=20m", size=1, directive=True)
    notes(S, x, 340, ["Vl_sim, Vsens_sim: simulation-only sources.",
                      "Comparator output is unloaded here (the driver",
                      "input current is < 4 mA and is covered by Sim 4)."], size=2, step=36)
    return S


def build_sim3():
    S = Sch("sim3")
    S.text((0, -160), "Sim 3 - NE555 PWM: frequency and duty cycle vs speed-pot position", size=3)
    S.text((0, -112), ".step runs the pot wiper through 5 positions (Rx = RV2 pin-1 side).  "
           "Duty ~ (R17+Rx)/(R17+100k) because D9/D10 steer charge and discharge.", size=2)
    vb = S.two("voltage", "Vbat_sim", "6.1", (96, 176), "down", side="l")
    S.gnd(vb.pin("-"))
    S.wire(vb.pin("+"), (96, 128))
    S.flag((96, 128), "VBAT")
    p = pwm_block(S, 192, 0)
    block_frame(S, (-32, -32), (p[2], p[3] + 32), "555 PWM BLOCK (as built) + supply (sim)")
    x = p[2] + 96
    S.text((x, 0), ".include robot_models.lib", directive=True)
    S.text((x, 40), ".param Rx=59k", directive=True)
    S.text((x, 80), ".step param Rx list 5k 25k 50k 75k 95k", directive=True)
    S.text((x, 120), ".tran 0 100m 0 2u", directive=True)
    for i, m in enumerate([
            ".meas tran T5 TRIG V(PWM) VAL=2 TD=20m RISE=1 TARG V(PWM) VAL=2 TD=20m RISE=6",
            ".meas tran fPWM PARAM 5/T5",
            ".meas tran Vavg AVG V(PWM) FROM=20m TO=100m",
            ".meas tran Vhi MAX V(PWM) FROM=20m TO=100m",
            ".meas tran Vlo MIN V(PWM) FROM=20m TO=100m",
            ".meas tran Duty PARAM (Vavg-Vlo)/(Vhi-Vlo)"]):
        S.text((x, 170 + 30 * i), m, size=1, directive=True)
    notes(S, x, 380, ["Vbat_sim = loaded battery (simulation only).",
                      "After the run: View > SPICE Output Log lists fPWM and Duty",
                      "for every step; right-click a .meas line > Plot .step'ed .meas data."], size=2, step=36)
    return S


def build_sim4():
    S = Sch("sim4")
    S.text((0, -160), "Sim 4 - one motor channel: driver, TIP31C switch, flyback clamp, PWM at ~59 %", size=3)
    S.text((0, -112), "Vout_sim stands in for the comparator output (white: high 1-250 ms, tape: low 250-400 ms).  "
           "Vpwm_sim stands in for the 555 (128 Hz, 59 %).", size=2)
    # battery + D8 (power subset)
    pV = (96, 176)
    vemf = S.two("voltage", "Vemf", "%g" % EMF, pV, "down", side="l")
    S.gnd(vemf.pin("-"))
    S.wire(pV, (96, 144), (160, 144))
    rbat = S.two("res", "Rbat", "%g" % RBAT, (160, 144), "right")
    vb = rbat.pin("B")
    S.wire(vb, (304, 144))
    S.wire((304, 144), (400, 144))
    c5 = S.two("polcap", "C5", PARTS["C5"]["value"], (304, 192), "down")
    S.wire((304, 144), c5.pin("A"))
    S.gnd(c5.pin("B"))
    d8 = S.two("diode", "D8", val("D8"), (400, 192), "down")
    S.wire((400, 144), d8.pin("+"))
    S.rail(d8.pin("-"), "VM", dy=48)
    S.rail((400, 144), "VBAT", dy=-48)
    block_frame(S, (-32, -32), (560, 528), "SUPPLY: Vemf+Rbat (sim), C5, D8")
    # driver channel from comparator output onwards (left channel parts)
    c = side_refs("L")
    X, Y = 1120, 96
    o = (X + 96, Y + 288)
    vo = S.two("voltage", "Vout_sim", "PWL(0 0 1m 0 1.01m 3.6 250m 3.6 250.01m 0.05)",
               (o[0], o[1] + 48), "down", side="l")
    S.wire(o, vo.pin("+"))
    S.gnd(vo.pin("-"))
    S.flag(o, "outL")
    rb = S.two("res", c["rb"], PARTS[c["rb"]]["value"], (o[0] + 96, o[1]), "right")
    S.wire(o, rb.pin("A"))
    qx, qy = rb.pin("B")[0] + 48, o[1] - 48
    q3 = S.sym("npn", c["qd"], val(c["qd"]), (qx, qy), "R0", win0=(80, 32, "Left"), win3=(80, 64, "Left"))
    S.wire(rb.pin("B"), q3.pin("B"))
    S.wire(q3.pin("C"), (q3.pin("C")[0], q3.pin("C")[1] - 48))
    S.flag((q3.pin("C")[0], q3.pin("C")[1] - 48), "PWM")
    # PWM source (sim)
    vp = S.two("voltage", "Vpwm_sim", "PULSE(0.1 4.4 0 2u 2u 4.62m 7.8m)", (X + 96, Y + 96), "down", side="l")
    S.gnd(vp.pin("-"))
    S.wire(vp.pin("+"), (X + 96, Y + 64))
    S.flag((X + 96, Y + 64), "PWM")
    e3 = (q3.pin("E")[0], q3.pin("E")[1] + 48)
    S.wire(q3.pin("E"), e3)
    rbe1 = S.two("res", c["rbe1"], PARTS[c["rbe1"]]["value"], e3, "right")
    e3b = (e3[0], e3[1] + 96)
    S.wire(e3, e3b)
    rbe2 = S.two("res", c["rbe2"], PARTS[c["rbe2"]]["value"], e3b, "right")
    xb5 = rbe1.pin("B")[0] + 48
    S.wire(rbe1.pin("B"), (xb5, e3[1]))
    S.wire(rbe2.pin("B"), (xb5, e3b[1]))
    S.wire((xb5, e3[1]), (xb5, e3b[1]))
    rpd = S.two("res", c["rpd"], PARTS[c["rpd"]]["value"], (xb5, e3b[1] + 48), "down", side="r")
    S.wire((xb5, e3b[1]), rpd.pin("A"))
    S.gnd(rpd.pin("B"))
    px, py = xb5 + 144, e3[1] - 48
    q5 = S.sym("npn", c["qp"], val(c["qp"]), (px, py), "R0", win0=(80, 32, "Left"), win3=(80, 64, "Left"))
    S.wire((xb5, e3[1]), q5.pin("B"))
    S.gnd(q5.pin("E"))
    mot = (q5.pin("C")[0], q5.pin("C")[1] - 64)
    S.wire(q5.pin("C"), mot)
    m = S.sym("TT_MOTOR", c["mot"], "TT_MOTOR", (mot[0], mot[1] - 128), "R0",
              win0=(48, -8, "Left"), win3=(48, 16, "Left"))
    xd, xc = mot[0] - 112, mot[0] - 224
    S.wire(mot, (xd, mot[1]))
    S.wire((xd, mot[1]), (xc, mot[1]))
    dfb = S.two("diode", c["dfb"], val(c["dfb"]), (xd, mot[1]), "up", side="l")
    cm = S.two("cap", c["cm"], PARTS[c["cm"]]["value"], (xc, mot[1]), "up", side="l")
    # ammeter between VM and motor + (sim only)
    ytop = m.pin("p")[1] - 128
    am = S.two("voltage", "Vimot", "0", (mot[0], ytop), "down", side="r")
    S.wire(am.pin("-"), m.pin("p"))
    yvm = ytop - 48
    S.wire(dfb.pin("-"), (xd, yvm))
    S.wire(cm.pin("B"), (xc, yvm))
    S.wire((xc, yvm), (xd, yvm))
    S.wire((xd, yvm), (mot[0], yvm))
    S.wire((mot[0], yvm), am.pin("+"))
    S.wire((mot[0], yvm), (mot[0] + 64, yvm))
    S.flag((mot[0] + 64, yvm), "VM")
    spd = m.pin("spd")
    S.wire(spd, (spd[0] + 64, spd[1]))
    S.flag((spd[0] + 64, spd[1]), "spdL")
    S.flag(mot, "motL")
    leak(S, mot, c["qp"])
    fx2 = spd[0] + 256
    block_frame(S, (X - 480, yvm - 96), (fx2, rpd.pin("B")[1] + 64),
                "DRIVER + MOTOR (left channel parts: R11 Q3 R13||R23 R15 Q5 D5 C6 M1)")
    x = fx2 + 64
    S.text((x, -32), ".include robot_models.lib", directive=True)
    S.text((x, 8), ".tran 0 400m 0 5u uic", directive=True)
    S.text((x + 400, 8), ".options method=gear", directive=True)
    for i, mm in enumerate([
            ".meas tran Imot_avg AVG I(Vimot) FROM=200m TO=250m",
            ".meas tran Imot_peak MAX I(Vimot) FROM=0 TO=50m",
            ".meas tran Vce_on FIND V(motL) AT=243.8m",
            ".meas tran VM_on FIND V(VM) AT=243.8m",
            ".meas tran Vfly MAX V(motL,VM) FROM=200m TO=250m",
            ".meas tran spd_on FIND V(spdL) AT=250m",
            ".meas tran spd_off FIND V(spdL) AT=400m",
            ".meas tran VBAT_min MIN V(VBAT) FROM=1m TO=50m"]):
        S.text((x, 60 + 30 * i), mm, size=1, directive=True)
    notes(S, x, 330, ["Simulation-only: Vemf, Rbat, Vout_sim, Vpwm_sim, Rleak_Q5,",
                      "Vimot (0 V ammeter: I(Vimot) = motor current).",
                      "Vfly = peak of V(motL) - V(VM) while PWM chops:",
                      "D5 clamps the TIP31C collector ~0.8 V above VM."], size=2, step=36)
    return S


# ---------------------------------------------------------------------------
# Custom symbols (.asy)
# ---------------------------------------------------------------------------
def write_asy(name, graphics, w0, w3):
    d = CUSTOM[name]
    L = ["Version 4", "SymbolType CELL"] + graphics
    L.append("WINDOW 0 %d %d %s 2" % w0)
    L.append("WINDOW 3 %d %d %s 2" % w3)
    L += ["SYMATTR Value %s" % name, "SYMATTR Prefix X", "SYMATTR Description %s" % d["desc"]]
    for i, (pn, x, y, j) in enumerate(d["pins"]):
        L.append("PIN %d %d %s %d" % (x, y, j, 40 if j != "NONE" else 0))
        L.append("PINATTR PinName %s" % d["labels"][i])
        L.append("PINATTR SpiceOrder %d" % (i + 1))
    with open(os.path.join(HERE, name + ".asy"), "w", newline="\r\n") as f:
        f.write("\n".join(L) + "\n")


def write_symbols():
    # NE555: box 0..160 x 0..192, pin stubs
    g = ["RECTANGLE Normal 0 0 160 192"]
    g += ["LINE Normal 48 -32 48 0", "LINE Normal 112 -32 112 0", "LINE Normal 80 192 80 224",
          "LINE Normal 128 192 128 224", "LINE Normal -32 48 0 48", "LINE Normal -32 96 0 96",
          "LINE Normal -32 144 0 144", "LINE Normal 160 96 192 96",
          "TEXT 72 124 Center 2 NE555",
          # DIP pin numbers beside the stubs
          "TEXT 88 212 Left 0 1", "TEXT -16 136 Center 0 2", "TEXT 176 88 Center 0 3", "TEXT 56 -16 Left 0 4",
          "TEXT 136 212 Left 0 5", "TEXT -16 88 Center 0 6", "TEXT -16 40 Center 0 7", "TEXT 120 -16 Left 0 8"]
    write_asy("NE555_BEH", g, (80, -72, "Center"), (80, 272, "Center"))
    # TCRT5000: box -16..144 x 16..112 ; LED on the left (x=32), phototransistor on the right (x=96)
    g = ["RECTANGLE Normal 0 16 128 112",
         "LINE Normal 32 0 32 16", "LINE Normal 32 112 32 128",
         "LINE Normal 96 0 96 16", "LINE Normal 96 112 96 128", "LINE Normal -32 64 0 64",
         # LED (triangle pointing down) between y 40 and 72
         "LINE Normal 32 16 32 44", "LINE Normal 20 44 44 44", "LINE Normal 20 44 32 68",
         "LINE Normal 44 44 32 68", "LINE Normal 20 68 44 68", "LINE Normal 32 68 32 112",
         # IR arrows
         "LINE Normal 52 52 76 60", "LINE Normal 52 68 76 76", "LINE Normal 76 60 70 54", "LINE Normal 76 76 70 70",
         # phototransistor: base bar at x=84, collector/emitter legs
         "LINE Normal 84 44 84 84", "LINE Normal 84 56 96 44", "LINE Normal 96 44 96 16",
         "LINE Normal 84 72 96 84", "LINE Normal 96 84 96 112", "LINE Normal 96 84 90 76",
         "TEXT 64 100 Center 0 TCRT5000", "TEXT -16 52 Center 0 refl",
         "TEXT 22 6 Right 0 A", "TEXT 22 122 Right 0 K", "TEXT 106 6 Left 0 C", "TEXT 106 122 Left 0 E"]
    write_asy("TCRT5000_BEH", g, (144, 40, "Left"), (144, 72, "Left"))
    # Motor: circle centred (0,64) r=40
    g = ["CIRCLE Normal -40 24 40 104", "LINE Normal 0 0 0 24", "LINE Normal 0 104 0 128",
         "LINE Normal 40 64 64 64", "TEXT 0 64 Center 3 M",
         "TEXT -12 12 Right 1 +", "TEXT 52 52 Center 0 spd"]
    write_asy("TT_MOTOR", g, (48, -8, "Left"), (48, 16, "Left"))


def main():
    write_symbols()
    for name, fn in (("LineFollower_full", build_full), ("sim1_power_reference", build_sim1),
                     ("sim2_sensor_comparator", build_sim2), ("sim3_555_pwm", build_sim3),
                     ("sim4_motor_driver", build_sim4)):
        S = fn()
        S.write(os.path.join(HERE, name + ".asc"))
        print("wrote %s.asc (%d symbols, %d wires, %d flags)" % (
            name, len(S.parts), len(S.lines_wire), len(S.lines_flag)))


if __name__ == "__main__":
    main()
