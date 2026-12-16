"""
ltspice_asc.py - a small, independent reader for LTspice .asc schematics.

Used by verify_ltspice.py (connectivity + netlist extraction) and
render_asc.py (preview images).  It does NOT import the generator: pin
offsets of the built-in LTspice symbols are listed here from the LTspice
symbol library (lib/sym/*.asy), and custom symbols are read from the .asy
files next to the schematic.

LTspice symbol orientation (checked against wired example schematics):
  R<k>  rotate the local pin offset k/90 times with (x, y) -> (-y, x)
  M<k>  same rotation, then mirror: x -> -x
"""

import os
import re
from collections import defaultdict

# lib/sym/<name>.asy : (pin name, x, y, SpiceOrder, Prefix)
BUILTIN_SYMBOLS = {
    "res":     dict(prefix="R", pins=[("A", 16, 16), ("B", 16, 96)]),
    "cap":     dict(prefix="C", pins=[("A", 16, 0), ("B", 16, 64)]),
    "polcap":  dict(prefix="C", pins=[("A", 16, 0), ("B", 16, 64)]),
    "diode":   dict(prefix="D", pins=[("+", 16, 0), ("-", 16, 64)]),
    "npn":     dict(prefix="Q", pins=[("C", 64, 0), ("B", 0, 48), ("E", 64, 96)]),
    "voltage": dict(prefix="V", pins=[("+", 0, 16), ("-", 0, 96)]),
    "bv":      dict(prefix="B", pins=[("+", 0, 16), ("-", 0, 96)]),
    "opamps\\opamp2": dict(prefix="X", pins=[("In+", -32, 80), ("In-", -32, 48), ("V+", 0, 32),
                                             ("V-", 0, 96), ("OUT", 32, 64)]),
}


def norm_symname(s):
    return s.replace("\\\\", "\\").lower()


def tf(rot, x, y):
    k = (int(rot[1:]) // 90) % 4
    for _ in range(k):
        x, y = -y, x
    if rot[0] == "M":
        x = -x
    return x, y


def read_asy(path):
    """Parse a custom .asy: pins (in SpiceOrder), prefix, value, graphics, windows."""
    d = dict(pins=[], prefix=None, value=None, graphics=[], windows={})
    cur = None
    with open(path, encoding="latin-1") as f:
        for raw in f:
            line = raw.strip()
            t = line.split()
            if not t:
                continue
            if t[0] == "PIN":
                cur = dict(x=int(t[1]), y=int(t[2]), just=t[3], off=int(t[4]) if len(t) > 4 else 8,
                           name=None, order=None)
                d["pins"].append(cur)
            elif t[0] == "PINATTR" and cur is not None:
                if t[1] == "PinName":
                    cur["name"] = line.split(None, 2)[2]
                elif t[1] == "SpiceOrder":
                    cur["order"] = int(t[2])
            elif t[0] == "SYMATTR":
                key = t[1]
                v = line.split(None, 2)[2] if len(t) > 2 else ""
                if key == "Prefix":
                    d["prefix"] = v
                elif key == "Value":
                    d["value"] = v
            elif t[0] == "WINDOW":
                d["windows"][int(t[1])] = (int(t[2]), int(t[3]), t[4])
            elif t[0] in ("LINE", "RECTANGLE", "CIRCLE", "ARC", "TEXT"):
                d["graphics"].append(line)
    d["pins"].sort(key=lambda p: p["order"])
    return d


class Symbol:
    def __init__(self, name, x, y, rot):
        self.symname, self.x, self.y, self.rot = name, x, y, rot
        self.attrs = {}
        self.windows = {}
        self.pins = []          # (pin name, abs x, abs y) in SpiceOrder
        self.prefix = None
        self.asy = None

    @property
    def inst(self):
        return self.attrs.get("InstName", "?")

    @property
    def value(self):
        return self.attrs.get("Value", "")


class Asc:
    """Parsed schematic."""

    def __init__(self, path):
        self.path = path
        self.dir = os.path.dirname(os.path.abspath(path))
        self.wires, self.flags, self.symbols, self.texts, self.gfx = [], [], [], [], []
        self.sheet = None
        self.errors = []
        self._parse()

    def _symdef(self, name):
        key = norm_symname(name)
        if key in BUILTIN_SYMBOLS:
            b = BUILTIN_SYMBOLS[key]
            return dict(prefix=b["prefix"], pins=[dict(name=n, x=x, y=y) for n, x, y in b["pins"]],
                        graphics=None, builtin=True, value=None)
        p = os.path.join(self.dir, name + ".asy")
        if not os.path.exists(p):
            self.errors.append("symbol %s: no built-in definition and no %s.asy" % (name, name))
            return None
        d = read_asy(p)
        d["builtin"] = False
        return d

    def _parse(self):
        with open(self.path, encoding="latin-1") as f:
            lines = [l.rstrip("\r\n") for l in f]
        if not lines or lines[0].strip() != "Version 4":
            self.errors.append("header is not 'Version 4'")
        cur = None
        for line in lines:
            t = line.split()
            if not t:
                continue
            k = t[0]
            if k == "SHEET":
                self.sheet = (int(t[2]), int(t[3]))
            elif k == "WIRE":
                self.wires.append(tuple(int(v) for v in t[1:5]))
            elif k == "FLAG":
                self.flags.append((int(t[1]), int(t[2]), t[3]))
            elif k == "SYMBOL":
                cur = Symbol(t[1], int(t[2]), int(t[3]), t[4])
                self.symbols.append(cur)
            elif k == "WINDOW" and cur is not None:
                cur.windows[int(t[1])] = (int(t[2]), int(t[3]), t[4], int(t[5]))
            elif k == "SYMATTR" and cur is not None:
                parts = line.split(None, 2)
                cur.attrs[parts[1]] = parts[2] if len(parts) > 2 else ""
            elif k == "TEXT":
                m = re.match(r"TEXT (-?\d+) (-?\d+) (\S+) (\d+) (.*)$", line)
                self.texts.append((int(m.group(1)), int(m.group(2)), m.group(3), int(m.group(4)), m.group(5)))
            elif k in ("RECTANGLE", "LINE", "CIRCLE", "ARC"):
                self.gfx.append(line)
            elif k in ("Version", "IOPIN", "DATAFLAG"):
                pass
            else:
                self.errors.append("unknown line: " + line)
        for s in self.symbols:
            d = self._symdef(s.symname)
            if d is None:
                continue
            s.asy = d
            s.prefix = d["prefix"]
            for p in d["pins"]:
                dx, dy = tf(s.rot, p["x"], p["y"])
                s.pins.append((p["name"], s.x + dx, s.y + dy))

    # ------------------------------------------------------------------
    def directives(self):
        out = []
        for x, y, j, sz, s in self.texts:
            if s.startswith("!"):
                out += s[1:].split("\\n")
        return out

    def connectivity(self):
        """Union-find over points.  Returns (net_of_pin, problems, netnames)
        net_of_pin: {(inst, pin): net id}; netnames: {net id: set(flag names)}"""
        parent = {}

        def find(a):
            parent.setdefault(a, a)
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        problems = []
        endpoint_count = defaultdict(int)
        for (x1, y1, x2, y2) in self.wires:
            if x1 != x2 and y1 != y2:
                problems.append("diagonal wire %s" % ((x1, y1, x2, y2),))
            union(("P", x1, y1), ("P", x2, y2))
            endpoint_count[(x1, y1)] += 1
            endpoint_count[(x2, y2)] += 1
        pin_pts = defaultdict(list)
        for s in self.symbols:
            for (pn, x, y) in s.pins:
                pin_pts[(x, y)].append((s.inst, pn))
                find(("P", x, y))
        flag_pts = defaultdict(list)
        for (x, y, n) in self.flags:
            flag_pts[(x, y)].append(n)
            find(("P", x, y))

        # wire interiors: anything landing strictly inside a segment
        def interior(seg, pt):
            x1, y1, x2, y2 = seg
            x, y = pt
            if x1 == x2 == x:
                return min(y1, y2) < y < max(y1, y2)
            if y1 == y2 == y:
                return min(x1, x2) < x < max(x1, x2)
            return False

        for seg in self.wires:
            for pt in endpoint_count:
                if interior(seg, pt):
                    union(("P", seg[0], seg[1]), ("P",) + pt)      # T-junction (LTspice joins these)
            for pt in pin_pts:
                if interior(seg, pt):
                    problems.append("pin %s lies inside wire %s (ambiguous)" % (pin_pts[pt], seg))
            for pt in flag_pts:
                if interior(seg, pt):
                    problems.append("flag %s lies inside wire %s (ambiguous)" % (flag_pts[pt], seg))
        # collinear overlapping wires
        for i, a in enumerate(self.wires):
            for b in self.wires[i + 1:]:
                if a[0] == a[2] == b[0] == b[2]:
                    lo = max(min(a[1], a[3]), min(b[1], b[3])); hi = min(max(a[1], a[3]), max(b[1], b[3]))
                    if hi > lo:
                        problems.append("overlapping wires %s %s" % (a, b))
                if a[1] == a[3] == b[1] == b[3]:
                    lo = max(min(a[0], a[2]), min(b[0], b[2])); hi = min(max(a[0], a[2]), max(b[0], b[2]))
                    if hi > lo:
                        problems.append("overlapping wires %s %s" % (a, b))
        # dangling wire ends
        for pt, n in endpoint_count.items():
            if n == 1 and pt not in pin_pts and pt not in flag_pts:
                if not any(interior(seg, pt) for seg in self.wires):
                    problems.append("dangling wire end at %s" % (pt,))
        # pin-to-pin contacts (two pins on one point) are reported
        for pt, lst in pin_pts.items():
            if len(lst) > 1:
                problems.append("pins touching directly at %s: %s" % (pt, lst))
        # flags with the same name are one net
        byname = defaultdict(list)
        for (x, y, n) in self.flags:
            byname[n.lower()].append(("P", x, y))
        for n, pts in byname.items():
            for p in pts[1:]:
                union(pts[0], p)
        net_of_pin = {}
        unconnected = []
        for pt, lst in pin_pts.items():
            touched = endpoint_count.get(pt, 0) > 0 or pt in flag_pts or len(lst) > 1
            for ip in lst:
                net_of_pin[ip] = find(("P",) + pt)
                if not touched:
                    unconnected.append(ip)
        netnames = defaultdict(set)
        for (x, y, n) in self.flags:
            netnames[find(("P", x, y))].add(n)
        # single-point flags that touch nothing
        for (x, y, n) in self.flags:
            if endpoint_count.get((x, y), 0) == 0 and (x, y) not in pin_pts:
                problems.append("flag %s at %s touches nothing" % (n, (x, y)))
        return net_of_pin, problems, netnames, unconnected

    # ------------------------------------------------------------------
    def to_spice(self, include_dir=None):
        """Netlist the schematic the way LTspice does (one element per symbol,
        pins in SpiceOrder, instance name prefixed with the symbol prefix when
        it does not already start with it).  Returns (lines, node_of_pin)."""
        net_of_pin, problems, netnames, unconnected = self.connectivity()
        names = {}
        counter = [0]

        def nodename(nid):
            if nid in names:
                return names[nid]
            fl = sorted(netnames.get(nid, []))
            if "0" in fl:
                n = "0"
            elif fl:
                n = fl[0]
            else:
                counter[0] += 1
                n = "N%03d" % counter[0]
            names[nid] = n
            return n

        lines = ["* netlist extracted from %s by ltspice_asc.py" % os.path.basename(self.path)]
        for s in self.symbols:
            nodes = []
            for (pn, x, y) in s.pins:
                if (s.inst, pn) in unconnected:
                    nodes.append("NC_%s_%s" % (s.inst, re.sub(r"\W", "", pn)))
                else:
                    nodes.append(nodename(net_of_pin[(s.inst, pn)]))
            pre = (s.prefix or "X")[0].upper()
            nm = s.inst if s.inst.upper().startswith(pre) else pre + s.inst
            val = s.value
            if pre == "X":
                lines.append("%s %s %s" % (nm, " ".join(nodes), val))
            else:
                lines.append("%s %s %s" % (nm, " ".join(nodes), val))
        node_of_pin = {k: nodename(v) for k, v in net_of_pin.items()}
        return lines, node_of_pin
