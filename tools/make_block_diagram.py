#!/usr/bin/env python3
"""Write media/figures/block_diagram.svg (and render the 2000 px PNG).

The SVG is laid out by hand-picked coordinates; this script only keeps the
repetitive boxes consistent.  Run from the repo root:  python3 tools/make_block_diagram.py
"""
import os
import json as _json
try:
    _R = _json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "simulation", "results", "results.json")))
    PWM_TEXT = "≈ %.0f Hz (sim)" % _R["pwm_freq_nominal"]["value"]
except Exception:
    PWM_TEXT = "≈ 125–145 Hz"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "media", "figures")

W, H = 1860, 1080
FONT = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"
INK, MUTED, LINE = "#1f2933", "#52606d", "#3e4c59"
SW = 2.2  # one stroke width for everything

# subsystem colours: (fill, stroke)
C = dict(
    power=("#fde8e8", "#c0392b"),
    ref=("#fff4d6", "#b7791f"),
    sens=("#e3f4e6", "#2f855a"),
    comp=("#e1ecfb", "#2b6cb0"),
    drv=("#efe6fa", "#6b46c1"),
    mot=("#e8ecef", "#52606d"),
    pwm=("#fde9d9", "#c05621"),
)
TAG = dict(VBAT=("#c0392b", "#fff"), VL=("#b7791f", "#fff"), VM=("#6b46c1", "#fff"))

o = []
add = o.append


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;")


def text(x, y, s, size=15, weight=400, fill=INK, anchor="middle", style=""):
    add(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
        f'text-anchor="{anchor}" {style}>{esc(s)}</text>')


def box(x, y, w, h, kind, title, lines=(), tag=None, tsize=19):
    fill, stroke = C[kind]
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" stroke="{stroke}" stroke-width="{SW}"/>')
    n = len(lines)
    block = tsize + 8 + n * 21
    y0 = y + (h - block) / 2 + tsize - 2
    text(x + w / 2, y0, title, tsize, 700)
    for i, ln in enumerate(lines):
        text(x + w / 2, y0 + 8 + 21 * (i + 1) - 4, ln, 14.5, 400, MUTED)
    if tag:
        pill(x + w - 8, y - 12, tag, right=True)


def pill(x, y, name, right=False):
    bg, fg = TAG[name]
    w = 14 + 9.2 * len(name)
    x0 = x - w if right else x
    add(f'<rect x="{x0:.1f}" y="{y}" width="{w:.1f}" height="24" rx="12" fill="{bg}"/>')
    text(x0 + w / 2, y + 17, name, 13, 700, fg)


def arrow(x1, y1, x2, y2, label=None, lx=None, ly=None, dash=False, color=LINE):
    d = ' stroke-dasharray="7 5"' if dash else ""
    add(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{SW}"{d} marker-end="url(#ah)"/>')
    if label:
        text(lx if lx is not None else (x1 + x2) / 2, ly if ly is not None else (y1 + y2) / 2 - 9, label, 12.5, 600, MUTED)


def lane(x, y, w, h, label, bottom=False):
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="#f7f9fb" stroke="#cbd2d9" stroke-width="1.6" stroke-dasharray="3 6"/>')
    text(x + 20, y + (h - 14 if bottom else 30), label, 16, 700, LINE, anchor="start", style='letter-spacing="0.4"')


add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{FONT}">')
add(f'<defs><marker id="ah" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
    f'<path d="M0,0 L10,5 L0,10 z" fill="{LINE}"/></marker></defs>')
add(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')

text(40, 52, "All-analog line-following robot: system block diagram", 28, 700, INK, "start")
text(40, 80, "Rev C, as built 2026-12-16  |  CSULB CECS 311  |  left / right are the robot's own sides, wide (breadboard) end forward",
     15, 400, MUTED, "start")

# ---------------------------------------------------------------- power column
PX, PW = 40, 300
box(PX + 40, 120, 220, 84, "power", "4 x AA battery", ["BT1, 6.44 V open circuit"])
arrow(PX + 150, 204, PX + 150, 250)
box(PX + 40, 250, 220, 70, "power", "SW1", ["rocker switch, negative lead"])
arrow(PX + 150, 320, PX + 150, 366)
box(PX + 10, 366, 280, 70, "power", "VBAT rail", ["C5 100 uF bulk"])
# branches
arrow(PX + 70, 436, PX + 70, 490, "", dash=False)
arrow(PX + 235, 436, PX + 235, 490)
box(PX - 5, 490, 150, 76, "power", "D7 1N4007", ["logic isolation"], tsize=17)
box(PX + 165, 490, 150, 76, "power", "D8 1N4007", ["speed diode"], tsize=17)
arrow(PX + 70, 566, PX + 70, 616)
arrow(PX + 240, 566, PX + 240, 616)
box(PX - 5, 616, 150, 84, "power", "VL rail", ["C3 100 uF", "C4 100 nF"], tsize=17)
box(PX + 165, 616, 150, 84, "power", "VM rail", ["motor supply"], tsize=17)
pill(PX + 12, 604, "VL")
pill(PX + 182, 604, "VM")
text(PX + 150, 372 - 18 + 4, "", 1)

# legend
lx, ly = 50, 800
text(lx, ly, "Supply tags", 15, 700, LINE, "start")
pill(lx, ly + 14, "VBAT"); text(lx + 74, ly + 31, "battery, 6.44 V open circuit", 13.5, 400, MUTED, "start")
pill(lx, ly + 48, "VL"); text(lx + 74, ly + 65, "logic rail, through D7", 13.5, 400, MUTED, "start")
pill(lx, ly + 82, "VM"); text(lx + 74, ly + 99, "motor rail, through D8", 13.5, 400, MUTED, "start")
text(lx, ly + 140, "Subsystem colours", 15, 700, LINE, "start")
for i, (k, nm) in enumerate([("sens", "sensing"), ("comp", "comparison"), ("drv", "driver"), ("mot", "motor"),
                             ("ref", "reference"), ("pwm", "PWM"), ("power", "power")]):
    cx = lx + (i % 2) * 150
    cy = ly + 156 + (i // 2) * 28
    add(f'<rect x="{cx}" y="{cy}" width="22" height="16" rx="4" fill="{C[k][0]}" stroke="{C[k][1]}" stroke-width="1.8"/>')
    text(cx + 30, cy + 13, nm, 13.5, 400, MUTED, "start")

# ---------------------------------------------------------------- channel lanes
LX, LW = 370, 1470
XS, WS = 395, 250   # sensor
XC, WC = 715, 270   # comparator
XP, WP = 1055, 210  # PN2222A
XT, WT = 1335, 210  # TIP31C
XM, WM = 1615, 205  # motor


def channel(y, side, half, pins, drv, sens, led, load, rin, rh, qd, rb, qp, rbe, rpd, dfb, cm, mot):
    lane(LX, y, LW, 230, f"{side} CHANNEL  |  LM358 half {half} (pins {pins})  |  {drv} driver", bottom=(side == "RIGHT"))
    by, bh = (y + 62, 140) if side == "LEFT" else (y + 26, 140)
    box(XS, by, WS, bh, "sens", "TCRT5000 IR sensor", [f"{sens}, ~3 mm above floor", f"IR LED {led} 220 Ω", f"load {load} = 20 kΩ"], tag="VL")
    box(XC, by, WC, bh, "comp", f"LM358 comparator ({'U2B' if half == 'B' else 'U2A'})", [f"input {rin} 10 kΩ", f"hysteresis {rh} = 200 kΩ", "threshold = shared VREF"], tag="VL")
    box(XP, by, WP, bh, "drv", "PN2222A", ["emitter follower", f"{qd}, base {rb} 1 kΩ"])
    box(XT, by, WT, bh, "drv", "TIP31C", [f"low-side switch, {qp}", f"base {rbe} = 50 Ω", f"pull-down {rpd} 470 Ω"])
    box(XM, by, WM, bh, "mot", f"TT gear motor {mot}", [f"flyback {dfb} 1N4007", f"+ {cm} 100 nF"], tag="VM")
    cy = by + bh / 2
    arrow(XS + WS, cy, XC, cy, "sense", (XS + WS + XC) / 2, cy - 9)
    arrow(XC + WC, cy, XP, cy, "out", (XC + WC + XP) / 2, cy - 9)
    arrow(XP + WP, cy, XT, cy, "drive", (XP + WP + XT) / 2, cy - 9)
    arrow(XT + WT, cy, XM, cy, "sinks", (XT + WT + XM) / 2, cy - 9)
    return by, bh


LY, RY = 100, 740
lby, lbh = channel(LY, "LEFT", "B", "5/6/7", "FRONT", "U4", "R1", "R3 + R21", "R5", "R7 + R22",
                   "Q3", "R11", "Q5", "R13 || R23", "R15", "D5", "C6", "M1")
rby, rbh = channel(RY, "RIGHT", "A", "1/2/3", "BACK", "U5", "R2", "R4 + R24", "R6", "R8 + R25",
                   "Q4", "R12", "Q6", "R14 || R26", "R16", "D6", "C7", "M2")

# ---------------------------------------------------------------- middle band
MY, MH = 465, 170
RCX = XC + WC / 2
box(XC, MY, WC, MH, "ref", "Shared threshold (VREF)",
    ["R9 10 kΩ - RV1 100 kΩ pot - R10 2 kΩ", "RV1 wiper ≈ 1.5 V (row 5)", "C9 100 nF filter"], tag="VL")
arrow(RCX, MY, RCX, lby + lbh, "VREF", RCX + 30, MY - 52)
arrow(RCX, MY + MH, RCX, rby, "VREF", RCX + 30, MY + MH + 66)

PCX = XP + 105
PX2, PW2 = 1055, 490
box(PX2, MY, PW2, MH, "pwm", "NE555 astable PWM (U3)",
    ["%s, duty set by RV2 speed pot (100 kΩ)" % PWM_TEXT, "R17 1 kΩ, steering diodes D9 / D10, C10 100 nF", "pin 3 gates the PN2222A collectors of both channels"], tag="VBAT")
arrow(PCX, MY, PCX, lby + lbh, "PWM", PCX + 28, MY - 52)
arrow(PCX, MY + MH, PCX, rby, "PWM", PCX + 28, MY + MH + 66)

# note: white / tape
nx, nw = XS, 250
add(f'<rect x="{nx}" y="{MY + 20}" width="{nw}" height="{MH - 40}" rx="12" fill="#ffffff" stroke="#9aa5b1" stroke-width="1.8" stroke-dasharray="7 5"/>')
text(nx + nw / 2, MY + 62, "white  →  motor ON", 17, 700, "#2f855a")
text(nx + nw / 2, MY + 92, "tape  →  motor OFF", 17, 700, "#c0392b")
text(nx + nw / 2, MY + 120, "each side steers itself", 13.5, 400, MUTED)

# ---------------------------------------------------------------- bottom banner
bx, by_, bw, bh_ = 395, 1000, 1425, 52
add(f'<rect x="{bx}" y="{by_}" width="{bw}" height="{bh_}" rx="26" fill="#1f2933"/>')
text(bx + bw / 2, by_ + 33, "Comparators decide WHICH motor,  the 555 decides HOW HARD.", 20, 700, "#ffffff")

add("</svg>")
svg = "\n".join(o)
os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, "block_diagram.svg"), "w") as f:
    f.write(svg)
try:
    import cairosvg
    cairosvg.svg2png(bytestring=svg.encode(), write_to=os.path.join(OUT, "block_diagram.png"), output_width=2000)
except ImportError:
    print("cairosvg missing: PNG not written")
print("ok")
