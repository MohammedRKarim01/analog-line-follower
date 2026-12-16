#!/usr/bin/env python3
"""Write media/figures/breadboard_map.svg (+ 2000 px PNG): schematic top view of the two 30-row boards.

View as in docs/build/breadboard-layout.md: robot's wide (front) end toward the viewer, row 1 at the
back (top of the picture, by the switch), row 30 at the front.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "media", "figures")
FONT = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"
INK, MUTED = "#1f2933", "#52606d"

W, H = 1600, 1100
Y0, RH = 170, 26          # top of row 1, row pitch
def ry(r):                # row centre
    return Y0 + (r - 0.5) * RH

# columns
LA = 520                  # left board, column a
LCOL = {c: LA + 22 * i + (14 if i >= 5 else 0) for i, c in enumerate("abcdefghij")}
RA = 850                  # right board, column a
RCOL = {c: RA + 22 * i + (14 if i >= 5 else 0) for i, c in enumerate("abcdefghij")}
LBG = (LCOL["a"] - 14, LCOL["j"] + 14)
RBG = (RCOL["a"] - 14, RCOL["j"] + 14)

o = []
add = o.append


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;")


def text(x, y, s, size=14, weight=400, fill=INK, anchor="middle", extra=""):
    add(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" {extra}>{esc(s)}</text>')


add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{FONT}">')
add(f'<rect width="{W}" height="{H}" fill="#fff"/>')
text(40, 50, "Breadboard map: where every block sits", 28, 700, INK, "start")
text(40, 78, "Schematic top view, as built 2026-12-16. Robot's wide (front) end toward the viewer; row 1 at the back by the switch. "
     "Board hole columns not to scale.", 14.5, 400, MUTED, "start")

# ---- bands --------------------------------------------------------------
BANDS = [
    # board, r0, r1, fill, stroke, title, lines
    ("L", 1, 1, "#fde8e8", "#c0392b", "Power entry, row 1", ["D7 1N4007 at 1a (stripe at 1a)", "orange jumper 1e to right VL rail"]),
    ("L", 5, 13, "#efe6fa", "#6b46c1", "Back driver, rows 5-13 (RIGHT channel)", ["R12 1k, Q4 PN2222A, R14||R26 100, R16 470,", "Q6 TIP31C, M2, D6, C7"]),
    ("L", 16, 17, "#e8ecef", "#52606d", "Motor node, rows 16-17", ["D8 speed diode: VBAT rail to row 16", "motor supplies, flyback and 104s"]),
    ("L", 20, 28, "#efe6fa", "#6b46c1", "Front driver, rows 20-28 (LEFT channel)", ["R11 1k, Q3 PN2222A, R13||R23 100, R15 470,", "Q5 TIP31C, M1, D5, C6"]),
    ("R", 3, 7, "#fff4d6", "#b7791f", "Reference, rows 3-7", ["R9 10k, RV1 pot (wiper row 5),", "R10 2k, C9 104; VREF about 1.5 V"]),
    ("R", 9, 12, "#e1ecfb", "#2b6cb0", "LM358 (U2), rows 9-12", ["notch toward row 1; pins 1-4 inner (a-e),", "pins 5-8 rail side (f-j); C8 104"]),
    ("R", 14, 19, "#e3f4e6", "#2f855a", "Sensor LEFT, rows 14-19", ["R3+R21 load, R1 220, R5 10k", "TCRT5000 U4 harness: rows 14/15, 18/19"]),
    ("R", 24, 29, "#e3f4e6", "#2f855a", "Sensor RIGHT, rows 24-29", ["R4+R24 load, R2 220, R6 10k", "TCRT5000 U5 harness: rows 24/25, 28/29"]),
]

for b, r0, r1, fill, stroke, title, lines in BANDS:
    x0, x1 = LBG if b == "L" else RBG
    y0, y1 = Y0 + (r0 - 1) * RH + 2, Y0 + r1 * RH - 2
    # (drawn after the board bodies, see below)

# ---- board bodies -------------------------------------------------------
for (x0, x1), nm in ((LBG, "LEFT BOARD"), (RBG, "RIGHT BOARD")):
    add(f'<rect x="{x0}" y="{Y0 - 4}" width="{x1 - x0}" height="{30 * RH + 8}" rx="8" fill="#f4f1ea" stroke="#9aa5b1" stroke-width="2"/>')
    text((x0 + x1) / 2, 118, nm, 16, 700, INK)

# groove
for cols in (LCOL, RCOL):
    gx = (cols["e"] + cols["f"]) / 2
    add(f'<rect x="{gx - 6}" y="{Y0}" width="12" height="{30 * RH}" fill="#d9d3c4"/>')

# bands
for b, r0, r1, fill, stroke, title, lines in BANDS:
    x0, x1 = LBG if b == "L" else RBG
    y0, y1 = Y0 + (r0 - 1) * RH + 2, Y0 + r1 * RH - 2
    add(f'<rect x="{x0 + 3}" y="{y0}" width="{x1 - x0 - 6}" height="{y1 - y0}" rx="6" fill="{fill}" fill-opacity="0.85" stroke="{stroke}" stroke-width="2"/>')

# holes and column letters / row numbers
for cols, bg in ((LCOL, LBG), (RCOL, RBG)):
    for c, x in cols.items():
        text(x, Y0 - 12, c, 12, 600, MUTED)
        text(x, Y0 + 30 * RH + 20, c, 12, 600, MUTED)
        for r in range(1, 31):
            add(f'<circle cx="{x}" cy="{ry(r)}" r="3.2" fill="#6b7785" fill-opacity="0.75"/>')
for r in range(1, 31):
    bold = 700 if r % 5 == 0 or r == 1 else 400
    text(LBG[0] - 14, ry(r) + 4, str(r), 12, bold, MUTED, "end")
    text(RBG[1] + 14, ry(r) + 4, str(r), 12, bold, MUTED, "start")

# rails
def rail(x, colour, label, sub):
    add(f'<rect x="{x}" y="{Y0}" width="14" height="{30 * RH}" rx="4" fill="{colour}"/>')
    text(x + 7, Y0 - 26, label, 13, 700, colour)
    text(x + 7, Y0 - 12, sub, 11, 400, MUTED)
    for r in range(1, 31):
        add(f'<circle cx="{x + 7}" cy="{ry(r)}" r="2.6" fill="#ffffff" fill-opacity="0.9"/>')

rail(LBG[0] - 102, "#c0392b", "VBAT", "red")
rail(LBG[0] - 66, "#2b6cb0", "GND", "blue")
rail(RBG[1] + 40, "#c0392b", "VL", "red")
rail(RBG[1] + 70, "#2b6cb0", "GND", "blue")
add(f'<path d="M{LBG[0] - 59} {Y0 + 30 * RH + 28} v14 H{RBG[1] + 77} v-14" fill="none" stroke="#2b6cb0" stroke-width="2.4" stroke-dasharray="6 4"/>')
text((LBG[0] + RBG[1]) / 2, Y0 + 30 * RH + 62, "blue jumper near row 30 joins the two GND rails", 12, 500, "#2b6cb0")

# chips
def chip(xl, xr, r0, r1, label, pins_l, pins_r, fill="#2d3640"):
    y0, y1 = ry(r0) - 11, ry(r1) + 11
    add(f'<rect x="{xl + 6}" y="{y0}" width="{xr - xl - 12}" height="{y1 - y0}" rx="5" fill="{fill}" stroke="#111" stroke-width="1.6"/>')
    cx = (xl + xr) / 2
    add(f'<path d="M{cx - 7} {y0} a7 7 0 0 0 14 0" fill="#f4f1ea"/>')
    text(cx, (y0 + y1) / 2 + 6, label, 14, 700, "#ffffff", extra=f'transform="rotate(-90 {cx} {(y0 + y1) / 2})"')
    for i, p in enumerate(pins_l):
        text(xl - 6, ry(r0 + i) + 4, p, 11, 700, "#111", "end")
    for i, p in enumerate(pins_r):
        text(xr + 6, ry(r0 + i) + 4, p, 11, 700, "#111", "start")

# NE555 straddles the seam: left legs in left column j, right legs in right column a (rows 18-21)
chip(LCOL["j"], RCOL["a"], 18, 21, "U3  NE555", [], [])
for i, (pl, pr) in enumerate([("1", "8"), ("2", "7"), ("3", "6"), ("4", "5")]):
    y = ry(18 + i) + 4
    add(f'<rect x="{LCOL["j"] + 8}" y="{y - 11}" width="16" height="16" rx="3" fill="#ffffff" fill-opacity="0.92"/>')
    text(LCOL["j"] + 16, y + 1, pl, 12, 700, "#c05621")
    add(f'<rect x="{RCOL["a"] - 24}" y="{y - 11}" width="16" height="16" rx="3" fill="#ffffff" fill-opacity="0.92"/>')
    text(RCOL["a"] - 16, y + 1, pr, 12, 700, "#c05621")
text((LCOL["j"] + RCOL["a"]) / 2, ry(22) + 6, "NE555 (U3)", 12, 700, "#c05621")
text((LCOL["j"] + RCOL["a"]) / 2, ry(22) + 22, "straddles seam", 11.5, 500, "#c05621")
text((LCOL["j"] + RCOL["a"]) / 2, ry(22) + 37, "rows 18-21", 11.5, 500, "#c05621")

# LM358 across the right board's groove, rows 9-12, notch toward row 1
gx = (RCOL["e"] + RCOL["f"]) / 2
y0, y1 = ry(9) - 11, ry(12) + 11
add(f'<rect x="{gx - 25}" y="{y0}" width="50" height="{y1 - y0}" rx="5" fill="#2d3640" stroke="#111" stroke-width="1.6"/>')
add(f'<path d="M{gx - 7} {y0} a7 7 0 0 0 14 0" fill="#f4f1ea"/>')
text(gx, (y0 + y1) / 2 + 5, "U2  LM358", 13, 700, "#ffffff", extra=f'transform="rotate(-90 {gx} {(y0 + y1) / 2})"')
for i, (pl, pr) in enumerate([("1", "8"), ("2", "7"), ("3", "6"), ("4", "5")]):
    text(gx - 31, ry(9 + i) + 4, pl, 11.5, 700, "#111", "end")
    text(gx + 31, ry(9 + i) + 4, pr, 11.5, 700, "#111", "start")
text(RCOL["c"], ry(9) - 14 + 1, "", 1)

# speed pot RV2 on the left board rows 24-26 (exact legs hidden under the knob)
add(f'<rect x="{LCOL["f"] - 10}" y="{ry(24) - 11}" width="{LCOL["j"] - LCOL["f"] + 20}" height="{3 * RH - 4}" rx="6" fill="#ffffff" fill-opacity="0.7" stroke="#c05621" stroke-width="1.6" stroke-dasharray="5 3"/>')
text((LCOL["f"] + LCOL["j"]) / 2, ry(25) + 4, "RV2 speed pot", 12, 700, "#c05621")

# ---- margin labels ------------------------------------------------------
def margin_label(b, r0, r1, stroke, title, lines):
    y0, y1 = Y0 + (r0 - 1) * RH + 2, Y0 + r1 * RH - 2
    if b == "L":
        bx, tx, anc = LBG[0] - 120, LBG[0] - 134, "end"
    else:
        bx, tx, anc = RBG[1] + 120, RBG[1] + 134, "start"
    add(f'<path d="M{bx - 4 if b == "L" else bx + 4} {y0} H{bx} V{y1} H{bx - 4 if b == "L" else bx + 4}" fill="none" stroke="{stroke}" stroke-width="2.6"/>')
    n = len(lines)
    cy = (y0 + y1) / 2
    top = cy - (18 + 17 * n) / 2 + 14
    text(tx, top, title, 14.5, 700, stroke, anc)
    for i, ln in enumerate(lines):
        text(tx, top + 19 + 17 * i, ln, 12.5, 400, MUTED, anc)

for b, r0, r1, fill, stroke, title, lines in BANDS:
    margin_label(b, r0, r1, stroke, title, lines)

# ---- front / back markers ----------------------------------------------
fx0, fx1 = LBG[0] - 102, RBG[1] + 84
fy = Y0 + 30 * RH + 84
add(f'<rect x="{fx0}" y="{fy}" width="{fx1 - fx0}" height="40" rx="20" fill="#1f2933"/>')
text((fx0 + fx1) / 2, fy + 26, "FRONT of robot (wide end): TCRT5000s on the mini breadboard under the lip, lens down, about 3 mm up", 14.5, 700, "#ffffff")
add(f'<rect x="{fx0}" y="{Y0 - 70}" width="{fx1 - fx0}" height="26" rx="13" fill="#e4e7eb"/>')
text((fx0 + fx1) / 2, Y0 - 52, "BACK of robot: switch and battery holder", 13.5, 700, "#3e4c59")

add("</svg>")
svg = "\n".join(o)
os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, "breadboard_map.svg"), "w") as f:
    f.write(svg)
try:
    import cairosvg
    cairosvg.svg2png(bytestring=svg.encode(), write_to=os.path.join(OUT, "breadboard_map.png"), output_width=2000)
except ImportError:
    print("cairosvg missing: PNG not written")
print("ok")
