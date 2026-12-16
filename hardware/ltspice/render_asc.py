#!/usr/bin/env python3
"""
render_asc.py - draw an LTspice .asc schematic to PNG without LTspice.

The drawing comes from the parsed file (ltspice_asc.py): wires, junction dots,
net labels, ground symbols, symbols (simple glyphs for the built-in LTspice
symbols, the real graphics of the custom .asy files), instance names and
values at their WINDOW positions, comments and SPICE directives.

    python3 render_asc.py                 (all five schematics -> *_preview.png)
    python3 render_asc.py file.asc [out.png] [--crop x0 y0 x1 y1] [--ppu pixels-per-unit]
"""

import math
import sys
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle   # noqa: E402

from ltspice_asc import Asc, norm_symname, tf    # noqa: E402

WIRE = "#1f4e9c"
SYM = "#1a1a1a"
NAME = "#1a1a1a"
VALUE = "#5b5b5b"
FLAGC = "#8a1c1c"
COMMENT = "#1f4e9c"
DIRECT = "#1a1a1a"
FRAME = "#8c8c8c"

SIZE_PX = {0: 11, 1: 14, 2: 18, 3: 26, 4: 34, 5: 42, 6: 60, 7: 84}

# Built-in glyphs, local coordinates: list of polylines (and circles as ('c', x, y, r))
ZIG = [(16, 16), (16, 24)] + [(0 if i % 2 else 32, 28 + i * 8) for i in range(8)] + [(16, 88), (16, 96)]
GLYPH = {
    "res": [ZIG],
    "cap": [[(16, 0), (16, 24)], [(0, 24), (32, 24)], [(0, 40), (32, 40)], [(16, 40), (16, 64)]],
    "polcap": [[(16, 0), (16, 26)], [(0, 26), (32, 26)],
               [(0 + i * 4, 40 - 6 * math.sin(math.pi * i / 8)) for i in range(9)],
               [(16, 36), (16, 64)], [(2, 12), (10, 12)], [(6, 8), (6, 16)]],
    "diode": [[(16, 0), (16, 16)], [(0, 16), (32, 16), (16, 48), (0, 16)], [(0, 48), (32, 48)], [(16, 48), (16, 64)]],
    "npn": [[(16, 16), (16, 80)], [(0, 48), (16, 48)], [(16, 36), (64, 8), (64, 0)],
            [(16, 60), (64, 88), (64, 96)], [(64, 88), (50, 87)], [(64, 88), (57, 76)],
            ("c", 40, 48, 34)],
    "voltage": [("c", 0, 56, 40), [(0, 16), (0, 16)], [(-8, 40), (8, 40)], [(0, 32), (0, 48)], [(-8, 76), (8, 76)]],
    "bv": [("c", 0, 56, 40), [(-8, 40), (8, 40)], [(0, 32), (0, 48)], [(-8, 76), (8, 76)]],
    "opamps\\opamp2": [[(-32, 16), (-32, 112), (32, 64), (-32, 16)],
                       [(0, 32), (0, 40)], [(0, 88), (0, 96)],
                       [(-24, 80), (-12, 80)], [(-18, 74), (-18, 86)], [(-24, 48), (-12, 48)]],
}
DEFAULT_WIN = {
    "res": {0: (36, 40, "Left"), 3: (36, 76, "Left")},
    "cap": {0: (24, 8, "Left"), 3: (24, 56, "Left")},
    "polcap": {0: (24, 8, "Left"), 3: (24, 57, "Left")},
    "diode": {0: (24, 0, "Left"), 3: (24, 64, "Left")},
    "npn": {0: (56, 32, "Left"), 3: (56, 68, "Left")},
    "voltage": {0: (24, 16, "Left"), 3: (24, 96, "Left")},
    "bv": {0: (24, 16, "Left"), 3: (24, 96, "Left")},
    "opamps\\opamp2": {0: (16, 32, "Left"), 3: (16, 96, "Left")},
}
JDIR = {"Left": (1, 0), "Right": (-1, 0), "Top": (0, 1), "Bottom": (0, -1), "Center": (0, 0),
        "VLeft": (0, -1), "VRight": (0, 1), "VTop": (1, 0), "VBottom": (-1, 0), "VCenter": (0, 0)}


def screen_text_align(rot, just):
    """Body direction of a WINDOW text on screen -> matplotlib ha/va."""
    dx, dy = JDIR[just]
    sx, sy = tf(rot, dx, dy)
    ha = {1: "left", -1: "right", 0: "center"}[sx]
    va = {1: "top", -1: "bottom", 0: "center"}[sy]
    return ha, va


class Renderer:
    def __init__(self, asc, scale=1.0):
        self.a = asc
        self.scale = scale

    def bbox(self):
        xs, ys = [], []
        for x1, y1, x2, y2 in self.a.wires:
            xs += [x1, x2]; ys += [y1, y2]
        for s in self.a.symbols:
            xs.append(s.x); ys.append(s.y)
            for _, x, y in s.pins:
                xs.append(x); ys.append(y)
        for x, y, j, sz, t in self.a.texts:
            xs.append(x); ys.append(y)
            w = len(t) * SIZE_PX[sz] * 0.55
            xs.append(x + (w if j == "Left" else 0)); ys.append(y + SIZE_PX[sz])
        for g in self.a.gfx:
            v = g.split()
            if v[0] == "RECTANGLE":
                xs += [int(v[2]), int(v[4])]; ys += [int(v[3]), int(v[5])]
        return min(xs) - 60, min(ys) - 60, max(xs) + 60, max(ys) + 60

    def draw(self, out, crop=None, px_per_unit=1.0, title=None):
        x0, y0, x1, y1 = crop or self.bbox()
        W, H = (x1 - x0) * px_per_unit, (y1 - y0) * px_per_unit
        dpi = 100
        fig = plt.figure(figsize=(W / dpi, H / dpi), dpi=dpi)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(x0, x1); ax.set_ylim(y1, y0)
        ax.set_aspect("equal"); ax.axis("off")
        fig.patch.set_facecolor("white")
        self.k = px_per_unit * 72.0 / dpi  # points per schematic unit
        self._gfx(ax)
        self._wires(ax)
        self._symbols(ax)
        self._flags(ax)
        self._texts(ax)
        fig.savefig(out, dpi=dpi, facecolor="white")
        plt.close(fig)

    def fs(self, size):
        return SIZE_PX[size] * self.k * 0.80

    def lw(self, w=1.6):
        return max(0.6, w * self.k * 1.4)

    # ------------------------------------------------------------------
    def _gfx(self, ax):
        for g in self.a.gfx:
            v = g.split()
            if v[0] == "RECTANGLE":
                xa, ya, xb, yb = map(int, v[2:6])
                style = int(v[6]) if len(v) > 6 else 0
                ls = {0: "-", 1: (0, (6, 4)), 2: (0, (2, 3)), 3: "-.", 4: "-."}.get(style, "-")
                ax.add_patch(Rectangle((min(xa, xb), min(ya, yb)), abs(xb - xa), abs(yb - ya), fill=False,
                                       ec=FRAME, lw=self.lw(1.2), ls=ls))
            elif v[0] == "LINE":
                xa, ya, xb, yb = map(int, v[2:6])
                ax.plot([xa, xb], [ya, yb], color=FRAME, lw=self.lw(1.2))

    def _wires(self, ax):
        cnt = defaultdict(int)
        for x1, y1, x2, y2 in self.a.wires:
            ax.plot([x1, x2], [y1, y2], color=WIRE, lw=self.lw(1.8), solid_capstyle="round", zorder=2)
            cnt[(x1, y1)] += 1; cnt[(x2, y2)] += 1
        for s in self.a.symbols:
            for _, x, y in s.pins:
                cnt[(x, y)] += 1
        for pt, n in cnt.items():
            if n >= 3:
                ax.add_patch(Circle(pt, 5.5, color=WIRE, zorder=3))

    def _poly(self, ax, s, pts, color=SYM, lw=1.6):
        P = [tf(s.rot, x, y) for x, y in pts]
        ax.plot([s.x + p[0] for p in P], [s.y + p[1] for p in P], color=color, lw=self.lw(lw),
                solid_joinstyle="round", zorder=4)

    def _circle(self, ax, s, cx, cy, r):
        px, py = tf(s.rot, cx, cy)
        ax.add_patch(Circle((s.x + px, s.y + py), r, fill=False, ec=SYM, lw=self.lw(1.6), zorder=4))

    def _symbols(self, ax):
        for s in self.a.symbols:
            key = norm_symname(s.symname)
            if key in GLYPH:
                for g in GLYPH[key]:
                    if g[0] == "c":
                        self._circle(ax, s, g[1], g[2], g[3])
                    else:
                        self._poly(ax, s, g)
                wins = dict(DEFAULT_WIN[key])
            elif s.asy is not None:
                for line in s.asy["graphics"]:
                    v = line.split()
                    if v[0] == "LINE":
                        a, b, c, d = map(int, v[2:6])
                        self._poly(ax, s, [(a, b), (c, d)])
                    elif v[0] == "RECTANGLE":
                        a, b, c, d = map(int, v[2:6])
                        self._poly(ax, s, [(a, b), (c, b), (c, d), (a, d), (a, b)])
                    elif v[0] == "CIRCLE":
                        a, b, c, d = map(int, v[2:6])
                        self._circle(ax, s, (a + c) / 2, (b + d) / 2, abs(c - a) / 2)
                    elif v[0] == "TEXT":
                        m = line.split(None, 5)
                        tx, ty = tf(s.rot, int(m[1]), int(m[2]))
                        ha, va = screen_text_align(s.rot, m[3])
                        ax.text(s.x + tx, s.y + ty, m[5], ha=ha, va=va, fontsize=self.fs(int(m[4])) ,
                                color=SYM, family="DejaVu Sans", zorder=5)
                # pin labels
                for p in s.asy["pins"]:
                    if p["just"] == "NONE":
                        continue
                    # LTspice PIN justification: LEFT = text left-justified, `off` units to the
                    # right of the pin; RIGHT = to the left; TOP = below; BOTTOM = above.
                    off = p.get("off", 8)
                    lx, ly, jj = {"LEFT": (p["x"] + off, p["y"], "Left"), "RIGHT": (p["x"] - off, p["y"], "Right"),
                                  "TOP": (p["x"], p["y"] + off, "Top"),
                                  "BOTTOM": (p["x"], p["y"] - off, "Bottom")}[p["just"]]
                    tx, ty = tf(s.rot, lx, ly)
                    ha, va = screen_text_align(s.rot, jj)
                    ax.text(s.x + tx, s.y + ty, p["name"], ha=ha, va=va, fontsize=self.fs(0), color="#444",
                            family="DejaVu Sans", zorder=5)
                wins = {k: v for k, v in s.asy["windows"].items()}
            else:
                continue
            for idx, w in s.windows.items():
                wins[idx] = w[:3]
            for idx, attr, color, weight in ((0, "InstName", NAME, "bold"), (3, "Value", VALUE, "normal")):
                if idx not in wins:
                    continue
                lx, ly, just = wins[idx][:3]
                tx, ty = tf(s.rot, lx, ly)
                ha, va = screen_text_align(s.rot, just)
                ax.text(s.x + tx, s.y + ty, s.attrs.get(attr, ""), ha=ha, va=va, fontsize=self.fs(2),
                        color=color, weight=weight, family="DejaVu Sans", zorder=6)

    def _flags(self, ax):
        wires_at = defaultdict(list)
        for x1, y1, x2, y2 in self.a.wires:
            wires_at[(x1, y1)].append((x2 - x1, y2 - y1))
            wires_at[(x2, y2)].append((x1 - x2, y1 - y2))
        pin_dir = {}
        for s in self.a.symbols:
            if not s.pins:
                continue
            cx = sum(p[1] for p in s.pins) / len(s.pins); cy = sum(p[2] for p in s.pins) / len(s.pins)
            for _, x, y in s.pins:
                pin_dir[(x, y)] = (cx - x, cy - y)
        for x, y, n in self.a.flags:
            dirs = wires_at.get((x, y), []) or ([pin_dir[(x, y)]] if (x, y) in pin_dir else [(0, 1)])
            dx = sum(math.copysign(1, d[0]) if d[0] else 0 for d in dirs)
            dy = sum(math.copysign(1, d[1]) if d[1] else 0 for d in dirs)
            if n == "0":
                L = [(-16, 0, 16, 0), (-10, 6, 10, 6), (-4, 12, 4, 12)]
                for a, b, c, d in L:
                    ax.plot([x + a, x + c], [y + b, y + d], color=SYM, lw=self.lw(1.6), zorder=4)
                continue
            # label goes on the side away from the wire
            if abs(dy) >= abs(dx):
                tx, ty = x, y + (-10 if dy > 0 else 10)
                ha, va = "center", ("bottom" if dy > 0 else "top")
            else:
                tx, ty = x + (-10 if dx > 0 else 10), y
                ha, va = ("right" if dx > 0 else "left"), "center"
            rail = n.upper() in ("VBAT", "VL", "VM", "VREF", "PWM")
            ax.text(tx, ty, n, ha=ha, va=va, fontsize=self.fs(2), color=FLAGC if rail else "#2d6a2d",
                    weight="bold", family="DejaVu Sans", zorder=6,
                    bbox=dict(boxstyle="round,pad=0.18", fc="#fff6f6" if rail else "#f2fbf2",
                              ec=FLAGC if rail else "#2d6a2d", lw=self.lw(0.8)))
            ax.add_patch(Circle((x, y), 4, color=FLAGC if rail else "#2d6a2d", zorder=5))

    def _texts(self, ax):
        for x, y, just, size, s in self.a.texts:
            directive = s.startswith("!")
            body = s[1:]
            ha = {"Left": "left", "Right": "right", "Center": "center"}.get(just, "left")
            for i, line in enumerate(body.split("\\n")):
                ax.text(x, y + i * SIZE_PX[size] * 1.3, line, ha=ha, va="center", fontsize=self.fs(size),
                        color=DIRECT if directive else COMMENT, family="DejaVu Sans Mono" if directive else "DejaVu Sans",
                        weight="bold" if size >= 3 else "normal", zorder=6)


def render(path, out, crop=None, ppu=1.0):
    a = Asc(path)
    Renderer(a).draw(out, crop=crop, px_per_unit=ppu)


ALL = ["LineFollower_full", "sim1_power_reference", "sim2_sensor_comparator", "sim3_555_pwm", "sim4_motor_driver"]


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--all"] or not args:
        import os
        here = os.path.dirname(os.path.abspath(__file__))
        for n in ALL:
            render(os.path.join(here, n + ".asc"), os.path.join(here, n + "_preview.png"),
                   ppu=0.6 if n == "LineFollower_full" else 0.9)
            print("wrote", n + "_preview.png")
        sys.exit(0)
    crop = None
    if "--crop" in args:
        i = args.index("--crop")
        crop = tuple(int(v) for v in args[i + 1:i + 5])
        del args[i:i + 5]
    ppu = 1.0
    if "--ppu" in args:
        i = args.index("--ppu")
        ppu = float(args[i + 1]); del args[i:i + 2]
    src = args[0]
    out = args[1] if len(args) > 1 else src.replace(".asc", "_preview.png")
    render(src, out, crop, ppu)
    print("wrote", out)
