#!/usr/bin/env python3
"""
Verify the KiCad schematic against the canonical design, pin for pin.

    python3 hardware/kicad/verify_kicad.py           # exit code 0 = all checks pass

1. Exports the netlist with KiCad's own engine (kicad-cli sch export netlist ->
   LineFollower.net) and compares it with design/netlist.json:
   parts, values, footprints, every net as a set of (ref, pin), no-connects,
   and the names of every net that carries a label or power symbol.
2. Rebuilds the connectivity independently from the .kicad_sch geometry
   (wires, pins, junctions, labels, power symbols) and checks it agrees with
   KiCad's netlist.
3. Runs structural / ERC-style checks (kicad-cli 7 has no ERC command):
   unconnected pins, dangling wires, T-junctions without dots, superfluous
   dots, wires crossing symbol bodies, wire crossings, off-grid points,
   duplicate references, missing units, power nets without a driver/PWR_FLAG,
   output-to-output conflicts and (estimated) text collisions.

The report is written to netlist_check.txt.
"""

import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "design"))

from kicad_lib import parse, uq, find, find_all, symbol_pins, symbol_body_points, transform  # noqa: E402
import generate_kicad  # noqa: E402  (import only: does not regenerate)

SCH = os.path.join(HERE, "LineFollower.kicad_sch")
NET = os.path.join(HERE, "LineFollower.net")
REPORT = os.path.join(HERE, "netlist_check.txt")
GRID = 1.27

out_lines = []
failures = []


def log(s=""):
    out_lines.append(s)
    print(s)


def check(ok, msg):
    log(("  [PASS] " if ok else "  [FAIL] ") + msg)
    if not ok:
        failures.append(msg)


def key(x, y):
    return (round(x, 3), round(y, 3))


# ---------------------------------------------------------------------------
# 1. KiCad netlist vs design/netlist.json
# ---------------------------------------------------------------------------
def export_netlist():
    exe = shutil.which("kicad-cli")
    if exe:
        r = subprocess.run([exe, "sch", "export", "netlist", "-o", NET, SCH],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit("kicad-cli failed:\n" + r.stdout + r.stderr)
        with open(NET) as f:                 # keep the committed file free of local paths
            text = f.read()
        text = text.replace('(source "%s")' % SCH, '(source "LineFollower.kicad_sch")')
        text = text.replace('(uri "%s")' % os.path.join(HERE, "LineFollower.kicad_sym"), '(uri "${KIPRJMOD}/LineFollower.kicad_sym")')
        with open(NET, "w") as f:
            f.write(text)
        ver = subprocess.run([exe, "version"], capture_output=True, text=True).stdout.strip()
        return "kicad-cli %s" % ver
    if not os.path.exists(NET):
        raise SystemExit("kicad-cli not found and no LineFollower.net to check")
    return "existing LineFollower.net (kicad-cli not found)"


def read_kicad_netlist():
    root = parse(open(NET).read())[0]
    comps = {}
    for c in find_all(find(root, "components"), "comp"):
        ref = uq(find(c, "ref")[1])
        comps[ref] = dict(value=uq(find(c, "value")[1]),
                          footprint=uq(find(c, "footprint")[1]) if find(c, "footprint") else "")
    nets = {}
    for n in find_all(find(root, "nets"), "net"):
        name = uq(find(n, "name")[1])
        nets[name] = [(uq(find(nd, "ref")[1]), uq(find(nd, "pin")[1])) for nd in find_all(n, "node")]
    return comps, nets


def compare_netlist():
    log("== 1. KiCad netlist (kicad-cli) vs design/netlist.json ==")
    src = export_netlist()
    log("  netlist source: " + src)
    design = json.load(open(os.path.join(ROOT, "design", "netlist.json")))
    d_parts = {p["ref"]: p for p in design["parts"]}
    d_nets = {k: set(map(tuple, v)) for k, v in design["nets"].items()}
    d_nc = set(map(tuple, design["no_connect"]))
    pinmap = generate_kicad.canonical_pin_map()

    # design/netlist.json must be current with circuit.py
    import circuit
    same = (set(circuit.PARTS) == set(d_parts) and
            {k: set(v) for k, v in circuit.NETS.items()} == d_nets)
    check(same, "design/netlist.json is in sync with design/circuit.py")

    comps, knets = read_kicad_netlist()
    comps = {r: c for r, c in comps.items() if not r.startswith("#")}
    log("  design: %d parts, %d nets, %d pin connections, %d no-connect"
        % (len(d_parts), len(d_nets), sum(len(v) for v in d_nets.values()), len(d_nc)))

    missing_parts = sorted(set(d_parts) - set(comps))
    extra_parts = sorted(set(comps) - set(d_parts))
    check(not missing_parts and not extra_parts,
          "parts: %d in schematic, %d in design, missing %s, extra %s"
          % (len(comps), len(d_parts), missing_parts or 0, extra_parts or 0))
    bad_val = [(r, comps[r]["value"], d_parts[r]["value"]) for r in comps
               if r in d_parts and comps[r]["value"] != d_parts[r]["value"]]
    check(not bad_val, "values identical to design (%d mismatches %s)" % (len(bad_val), bad_val or ""))
    no_fp = [r for r, c in comps.items() if not c["footprint"]]
    check(not no_fp, "every part has a footprint assigned (%d without)" % len(no_fp))

    # translate KiCad pins to canonical pins
    k_canon = {}
    nc_nets = {}
    unknown = []
    for name, nodes in knets.items():
        s = set()
        for ref, pin in nodes:
            if ref.startswith("#"):
                continue
            if ref not in pinmap or pin not in pinmap[ref]:
                unknown.append((ref, pin))
                continue
            s.add((ref, pinmap[ref][pin]))
        if name.startswith("unconnected-") and len(s) == 1:
            nc_nets[name] = s
        else:
            k_canon[name] = s
    check(not unknown, "every KiCad pin maps to a canonical pin (%d unknown)" % len(unknown))

    k_pin_net = {}
    for name, s in k_canon.items():
        for p in s:
            k_pin_net[p] = name
    d_pin_net = {p: n for n, s in d_nets.items() for p in s}
    missing = sorted(p for p in d_pin_net if p not in k_pin_net)
    extra = sorted(p for p in k_pin_net if p not in d_pin_net)
    splits = {n: sorted({k_pin_net[p] for p in s if p in k_pin_net})
              for n, s in d_nets.items()}
    splits = {n: v for n, v in splits.items() if len(v) > 1}
    shorts = {kn: sorted({d_pin_net[p] for p in s if p in d_pin_net}) for kn, s in k_canon.items()}
    shorts = {k: v for k, v in shorts.items() if len(v) > 1}
    exact = sum(1 for n, s in d_nets.items()
                if s and next(iter(s)) in k_pin_net and k_canon[k_pin_net[next(iter(s))]] == s)
    log("  schematic: %d nets (+%d single-pin no-connect), %d pin connections"
        % (len(k_canon), len(nc_nets), sum(len(v) for v in k_canon.values())))
    check(len(k_canon) == len(d_nets), "net count %d == %d" % (len(k_canon), len(d_nets)))
    check(exact == len(d_nets), "nets matching pin-for-pin: %d / %d" % (exact, len(d_nets)))
    check(not missing, "missing pin connections: %d %s" % (len(missing), missing or ""))
    check(not extra, "extra pin connections: %d %s" % (len(extra), extra or ""))
    check(not shorts, "shorts (design nets merged): %d %s" % (len(shorts), shorts or ""))
    check(not splits, "splits (design net broken apart): %d %s" % (len(splits), splits or ""))
    nc_pins = set().union(*nc_nets.values()) if nc_nets else set()
    check(nc_pins == d_nc, "unconnected pins = design no-connects %s" % sorted(nc_pins))

    named = 0
    bad_names = []
    for kn, s in k_canon.items():
        if kn.startswith("Net-("):
            continue
        dn = d_pin_net[next(iter(s))] if s else None
        named += 1
        if kn.lstrip("/") != dn:
            bad_names.append((kn, dn))
    check(not bad_names, "labelled/power net names equal design names: %d named nets, %d wrong %s"
          % (named, len(bad_names), bad_names or ""))
    return k_canon


# ---------------------------------------------------------------------------
# 2./3. Geometry: independent connectivity + structural checks
# ---------------------------------------------------------------------------
class SchModel:
    def __init__(self, path):
        root = parse(open(path).read())[0]
        self.libs = {uq(s[1]): s for s in find_all(find(root, "lib_symbols"), "symbol")}
        self.wires = []
        for w in find_all(root, "wire"):
            pts = find(w, "pts")
            (x1, y1), (x2, y2) = [(float(p[1]), float(p[2])) for p in pts[1:3]]
            self.wires.append((key(x1, y1), key(x2, y2)))
        self.junctions = {key(float(find(j, "at")[1]), float(find(j, "at")[2])) for j in find_all(root, "junction")}
        self.ncs = {key(float(find(j, "at")[1]), float(find(j, "at")[2])) for j in find_all(root, "no_connect")}
        self.labels = []
        for kind in ("label", "global_label"):
            for l in find_all(root, kind):
                at = find(l, "at")
                self.labels.append(dict(kind=kind, text=uq(l[1]), xy=key(float(at[1]), float(at[2])),
                                        angle=int(float(at[3])), size=1.27))
        self.texts = []
        for t in find_all(root, "text"):
            at = find(t, "at")
            size = float(find(find(find(t, "effects"), "font"), "size")[1])
            self.texts.append(dict(text=uq(t[1]), x=float(at[1]), y=float(at[2]), size=size,
                                   just=" ".join(find(find(t, "effects"), "justify")[1:])))
        self.symbols = []
        for s in find_all(root, "symbol"):
            lib_id = uq(find(s, "lib_id")[1])
            at = find(s, "at")
            x, y, rot = float(at[1]), float(at[2]), int(float(at[3]))
            m = find(s, "mirror")
            mirror = m[1] if m else None
            unit = int(find(s, "unit")[1])
            props = {uq(p[1]): p for p in find_all(s, "property")}
            lib = self.libs[lib_id]
            pins = []
            for p in symbol_pins(lib):
                if p["unit"] in (0, unit):
                    dx, dy = transform(p["x"], p["y"], rot, mirror)
                    pins.append(dict(num=p["number"], name=p["name"], type=p["type"],
                                     xy=key(x + dx, y + dy)))
            body = [transform(a, b, rot, mirror) for a, b in symbol_body_points(lib, unit)]
            bbox = None
            if body:
                xs = [x + a for a, b in body]
                ys = [y + b for a, b in body]
                bbox = (min(xs), min(ys), max(xs), max(ys))
            fields = []
            for name in ("Reference", "Value"):
                p = props[name]
                eff = find(p, "effects")
                hidden = "hide" in eff
                if hidden:
                    continue
                pat = find(p, "at")
                j = find(eff, "justify")
                just = j[1] if j else "center"
                if rot in (90, 180):
                    just = {"left": "right", "right": "left"}.get(just, just)
                text = uq(p[2])
                n_units = len({int(uq(sub[1]).rsplit("_", 2)[-2]) for sub in find_all(lib, "symbol")} - {0})
                if name == "Reference" and n_units > 1:
                    text += chr(64 + unit)          # eeschema shows U2A, U2B, U2C
                fields.append(dict(text=text, x=float(pat[1]), y=float(pat[2]), just=just))
            self.symbols.append(dict(lib_id=lib_id, ref=uq(props["Reference"][2]),
                                     value=uq(props["Value"][2]), unit=unit, x=x, y=y, rot=rot,
                                     pins=pins, bbox=bbox, fields=fields,
                                     power=find(lib, "power") is not None))

    # -- connectivity -----------------------------------------------------
    def nets(self):
        parent = {}

        def f(a):
            parent.setdefault(a, a)
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def u(a, b):
            parent[f(a)] = f(b)

        for a, b in self.wires:
            u(("pt", a), ("pt", b))
        for s in self.symbols:
            for p in s["pins"]:
                u(("pin", s["ref"], p["num"]), ("pt", p["xy"]))
                if s["power"] and p["type"] == "power_in":   # PWR_FLAG (power_out) names no net
                    u(("pt", p["xy"]), ("global", s["value"]))
        for l in self.labels:
            u(("pt", l["xy"]), ("global" if l["kind"] == "global_label" else "local", l["text"]))
        # interior points of wires (only legal with a junction; reported separately)
        groups = {}
        for s in self.symbols:
            if s["ref"].startswith("#"):
                continue
            for p in s["pins"]:
                groups.setdefault(f(("pin", s["ref"], p["num"])), set()).add((s["ref"], p["num"]))
        return list(groups.values()), f

    def structural(self):
        log("")
        log("== 3. Structural / ERC-style checks on the .kicad_sch ==")
        ends = {}
        for a, b in self.wires:
            ends[a] = ends.get(a, 0) + 1
            ends[b] = ends.get(b, 0) + 1
        pin_pts = {}
        for s in self.symbols:
            for p in s["pins"]:
                pin_pts.setdefault(p["xy"], []).append((s, p))
        label_pts = {l["xy"] for l in self.labels}

        def on_interior(pt):
            for a, b in self.wires:
                if a[0] == b[0] == pt[0] and min(a[1], b[1]) < pt[1] < max(a[1], b[1]):
                    return True
                if a[1] == b[1] == pt[1] and min(a[0], b[0]) < pt[0] < max(a[0], b[0]):
                    return True
            return False

        # unconnected pins
        uncon = []
        for s in self.symbols:
            for p in s["pins"]:
                xy = p["xy"]
                touching = ends.get(xy, 0) + len(pin_pts[xy]) - 1 + (xy in label_pts)
                if xy in self.ncs:
                    continue
                if touching == 0:
                    uncon.append("%s pin %s" % (s["ref"], p["num"]))
        check(not uncon, "every symbol pin is wired or carries a no-connect flag (%d unconnected %s)"
              % (len(uncon), uncon or ""))
        nc_pins = [(s["ref"], p["num"]) for s in self.symbols for p in s["pins"] if p["xy"] in self.ncs]
        check(nc_pins == [("U3", "5")], "no-connect flags: %s" % nc_pins)
        nc_wired = [xy for xy in self.ncs if ends.get(xy, 0)]
        check(not nc_wired, "no wire lands on a no-connect flag")

        # dangling wire ends
        dangling = [xy for xy, n in ends.items() if n == 1 and xy not in pin_pts and xy not in label_pts]
        check(not dangling, "no dangling wire ends (%d)" % len(dangling))

        # T-connections must be explicit: no wire end / pin on another wire's interior
        tees = [xy for xy in list(ends) + list(pin_pts) if on_interior(xy)]
        check(not tees, "no wire end or pin touches the middle of a wire (%d)" % len(tees))

        # junction dots exactly where 3+ items meet
        need = {xy for xy in set(ends) | set(pin_pts)
                if ends.get(xy, 0) + (len(pin_pts.get(xy, [])) if xy in ends else 0) >= 3}
        check(need == self.junctions, "junction dots at every 3+-way node and nowhere else "
              "(%d dots, %d missing, %d superfluous)"
              % (len(self.junctions), len(need - self.junctions), len(self.junctions - need)))

        # wires crossing each other without a connection
        cross = 0
        hs = [(a, b) for a, b in self.wires if a[1] == b[1]]
        vs = [(a, b) for a, b in self.wires if a[0] == b[0]]
        for ha, hb in hs:
            for va, vb in vs:
                x, y = va[0], ha[1]
                if (min(ha[0], hb[0]) < x < max(ha[0], hb[0]) and
                        min(va[1], vb[1]) < y < max(va[1], vb[1])):
                    cross += 1
        check(cross == 0, "wire-over-wire crossings without connection: %d" % cross)

        # wires passing through symbol bodies
        through = []
        for s in self.symbols:
            if s["power"] or not s["bbox"]:
                continue
            x1, y1, x2, y2 = s["bbox"]
            x1, y1, x2, y2 = x1 + 0.05, y1 + 0.05, x2 - 0.05, y2 - 0.05
            for a, b in self.wires:
                if a[1] == b[1] and y1 < a[1] < y2 and max(min(a[0], b[0]), x1) < min(max(a[0], b[0]), x2):
                    through.append(s["ref"])
                if a[0] == b[0] and x1 < a[0] < x2 and max(min(a[1], b[1]), y1) < min(max(a[1], b[1]), y2):
                    through.append(s["ref"])
        check(not through, "no wire passes through a symbol body (%d %s)" % (len(through), sorted(set(through)) or ""))

        # grid
        def off(v):
            return abs(v / GRID - round(v / GRID)) > 1e-6
        offgrid = [w for w in self.wires if any(off(c) for pt in w for c in pt)]
        offgrid += [s["ref"] for s in self.symbols if off(s["x"]) or off(s["y"])]
        offgrid += [p["xy"] for s in self.symbols for p in s["pins"] if off(p["xy"][0]) or off(p["xy"][1])]
        offgrid += [l["text"] for l in self.labels if off(l["xy"][0]) or off(l["xy"][1])]
        check(not offgrid, "all symbols, pins, wires and labels on the 1.27 mm (50 mil) grid (%d off)" % len(offgrid))

        # references
        seen = {}
        for s in self.symbols:
            seen.setdefault((s["ref"], s["unit"]), 0)
            seen[(s["ref"], s["unit"])] += 1
        dups = [k for k, v in seen.items() if v > 1]
        check(not dups, "no duplicate reference/unit (%d)" % len(dups))
        u2 = sorted(s["unit"] for s in self.symbols if s["ref"] == "U2")
        check(u2 == [1, 2, 3], "U2 (LM358) placed as units A, B and power unit C")
        n_pwr = sum(1 for s in self.symbols if s["ref"].startswith("#PWR"))
        n_flg = sum(1 for s in self.symbols if s["ref"].startswith("#FLG"))
        log("  info: %d symbol units, %d power symbols, %d PWR_FLAGs, %d wires, %d junctions, "
            "%d labels" % (len(self.symbols), n_pwr, n_flg, len(self.wires), len(self.junctions), len(self.labels)))

    def erc(self, groups, f):
        # power nets need a driver
        net_types = {}
        for s in self.symbols:
            for p in s["pins"]:
                root = f(("pin", s["ref"], p["num"]))
                net_types.setdefault(root, []).append((s["ref"], p["type"], s["value"]))
        undriven, outconf, single = [], [], []
        for root, items in net_types.items():
            types = [t for r, t, v in items]
            names = sorted({v for r, t, v in items if r.startswith("#PWR")})
            real = [(r, t) for r, t, v in items if not r.startswith("#")]
            if "power_in" in [t for r, t, v in items if not r.startswith("#PWR")] or names:
                if "power_out" not in types:
                    undriven.append(names or [r for r, t in real])
            outs = [r for r, t in real if t == "output"]
            if len(outs) > 1:
                outconf.append(outs)
            if len(real) == 1 and not any(t == "power_out" for t in types):
                single.append(real)
        check(not undriven, "every power net has a driver or PWR_FLAG (%d undriven %s)"
              % (len(undriven), undriven or ""))
        check(not outconf, "no output-to-output conflicts (%d)" % len(outconf))
        nc_single = [x for x in single if x != [("U3", "input")]]
        check(not nc_single, "no single-pin nets apart from the U3 CV no-connect (%d)" % len(nc_single))

    # -- text collisions (estimated with the stroke-font metrics) ----------
    def text_boxes(self):
        boxes = []
        cw = 0.95  # mean glyph advance / size for the KiCad stroke font

        def box(tag, text, x, y, size, just, valign="center"):
            w = len(text) * size * cw
            h = size * 1.1
            if just == "left":
                x1 = x
            elif just == "right":
                x1 = x - w
            else:
                x1 = x - w / 2
            if valign == "bottom":
                y1 = y - h
            else:
                y1 = y - h / 2
            boxes.append((tag, (x1, y1, x1 + w, y1 + h)))

        for s in self.symbols:
            for fl in s["fields"]:
                if s["power"]:
                    # rail/flag symbols: value text is centred above the arrow
                    box(s["ref"] + ":" + fl["text"], fl["text"], fl["x"], fl["y"], 1.27, "center")
                else:
                    box(s["ref"] + ":" + fl["text"], fl["text"], fl["x"], fl["y"], 1.27, fl["just"])
        for l in self.labels:
            x, y = l["xy"]
            n = len(l["text"]) * 1.27 * cw + (2.5 if l["kind"] == "global_label" else 0.3)
            h = 2.4 if l["kind"] == "global_label" else 1.4
            if l["kind"] == "label":
                x1 = x if l["angle"] == 0 else x - n
                boxes.append(("label:" + l["text"], (x1, y - 0.25 - h, x1 + n, y - 0.25)))
            else:
                x1 = x if l["angle"] == 0 else x - n
                boxes.append(("glabel:" + l["text"], (x1, y - h / 2, x1 + n, y + h / 2)))
        for t in self.texts:
            j = t["just"].split()
            box("text:" + t["text"][:24], t["text"], t["x"], t["y"], t["size"],
                "left" if "left" in j else "right" if "right" in j else "center",
                "bottom" if "bottom" in j else "center")
        return boxes

    def collisions(self):
        boxes = self.text_boxes()

        def inter(a, b, pad=0.0):
            return a[0] < b[2] - pad and b[0] < a[2] - pad and a[1] < b[3] - pad and b[1] < a[3] - pad

        hits = []
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                if inter(boxes[i][1], boxes[j][1], 0.1):
                    hits.append((boxes[i][0], boxes[j][0]))
        check(not hits, "no text-on-text collisions (estimated): %d %s" % (len(hits), hits[:10] or ""))
        wires_hit = []
        for tag, b in boxes:
            if tag.startswith(("label:", "glabel:")):
                continue
            for a, c in self.wires:
                wx1, wx2 = sorted((a[0], c[0]))
                wy1, wy2 = sorted((a[1], c[1]))
                if inter(b, (wx1 - 0.05, wy1 - 0.05, wx2 + 0.05, wy2 + 0.05), 0.0):
                    wires_hit.append(tag)
                    break
        check(not wires_hit, "no text crosses a wire (estimated): %d %s" % (len(wires_hit), wires_hit[:10] or ""))
        body_hit = []
        for tag, b in boxes:
            for s in self.symbols:
                if s["power"] or not s["bbox"]:
                    continue
                if inter(b, s["bbox"], 0.05):
                    body_hit.append((tag, s["ref"]))
        check(not body_hit, "no text overlaps a symbol body (estimated): %d %s" % (len(body_hit), body_hit[:10] or ""))


def main():
    k_canon = compare_netlist()
    log("")
    log("== 2. Independent connectivity from the schematic geometry ==")
    m = SchModel(SCH)
    groups, f = m.nets()
    pinmap = generate_kicad.canonical_pin_map()
    geo = sorted(sorted((r, pinmap[r][p]) for r, p in g) for g in groups if len(g) > 1)
    kic = sorted(sorted(s) for s in k_canon.values())
    check(geo == kic, "geometry-derived nets (%d) identical to kicad-cli netlist (%d)" % (len(geo), len(kic)))
    m.structural()
    m.erc(groups, f)
    m.collisions()
    log("")
    log("RESULT: %s (%d failed checks)" % ("PASS" if not failures else "FAIL", len(failures)))
    with open(REPORT, "w") as fo:
        fo.write("LineFollower KiCad schematic verification\n")
        fo.write("generated by hardware/kicad/verify_kicad.py\n\n")
        fo.write("\n".join(out_lines) + "\n")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
