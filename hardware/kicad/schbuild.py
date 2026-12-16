"""
A tiny programmatic KiCad 7 schematic writer used by generate_kicad.py.

It knows how to place library symbols (with their pins located exactly the
way eeschema computes them), draw orthogonal wires, labels, power symbols,
no-connect flags, text and graphic boxes, and it post-processes the wiring:

  * wires are split wherever another connection point lies on them, so every
    connection in the file is an explicit end-to-end connection;
  * junction dots are added wherever three or more wire ends / pins meet.

All coordinates are in millimetres and must sit on the 1.27 mm (50 mil) grid.
"""

import uuid

from kicad_lib import q, transform, symbol_pins, symbol_body_points

GRID = 1.27
NS = uuid.UUID("6f1d7a52-3c1e-4b8e-9a8e-1c0ffee0c311")


def snap(v):
    return round(round(v / GRID) * GRID, 4)


def fmt(v):
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


class Placed:
    def __init__(self, sch, lib_id, ref, value, x, y, rot, unit, mirror, sym):
        self.sch, self.lib_id, self.ref, self.value = sch, lib_id, ref, value
        self.x, self.y, self.rot, self.unit, self.mirror, self.sym = x, y, rot, unit, mirror, sym
        self.fields = []        # (name, value, x, y, justify, hidden)
        self.pins = {}
        for p in symbol_pins(sym):
            if p["unit"] in (0, unit):
                dx, dy = transform(p["x"], p["y"], rot, mirror)
                self.pins[p["number"]] = (snap(x + dx), snap(y + dy))
        self.pin_types = {p["number"]: p["type"] for p in symbol_pins(sym) if p["unit"] in (0, unit)}

    def p(self, number):
        return self.pins[str(number)]

    def bbox(self):
        pts = [transform(a, b, self.rot, self.mirror) for a, b in symbol_body_points(self.sym, self.unit)]
        if not pts:
            return None
        xs = [self.x + a for a, b in pts]
        ys = [self.y + b for a, b in pts]
        return min(xs), min(ys), max(xs), max(ys)


class Sheet:
    def __init__(self, project, root_uuid_key="root"):
        self.project = project
        self.root_uuid = self.uid(root_uuid_key)
        self.symbols = []
        self.wires = []          # [(x1,y1,x2,y2)]
        self.labels = []         # (kind, text, x, y, angle, shape)
        self.noconnects = []
        self.texts = []          # (text, x, y, size, bold, justify)
        self.rects = []          # (x1,y1,x2,y2, dashed, width)
        self.lines = []          # graphic lines (x1,y1,x2,y2,width)
        self.lib_symbols = {}    # lib_id -> sexpr (already renamed to lib_id)
        self._pwr = 0
        self._flg = 0
        self._uid_count = {}

    # deterministic UUIDs so regenerating gives a clean git diff
    def uid(self, key):
        n = self._uid_count.get(key, 0) if hasattr(self, "_uid_count") else 0
        if hasattr(self, "_uid_count"):
            self._uid_count[key] = n + 1
        return str(uuid.uuid5(NS, "%s#%d" % (key, n)))

    def add(self, lib_id, sym, ref, value, x, y, rot=0, unit=1, mirror=None,
            ref_at=None, val_at=None, ref_just="left", val_just="left",
            footprint="", datasheet="~", hide_value=False, hide_ref=False, extra=None):
        assert lib_id in self.lib_symbols, lib_id
        x, y = snap(x), snap(y)
        s = Placed(self, lib_id, ref, value, x, y, rot, unit, mirror, sym)
        s.footprint, s.datasheet = footprint, datasheet
        s.ref_at = ref_at
        s.val_at = val_at
        s.ref_just, s.val_just = ref_just, val_just
        s.hide_value, s.hide_ref = hide_value, hide_ref
        s.extra = extra or {}
        self.symbols.append(s)
        return s

    def power(self, lib_id, sym, name, x, y, rot=0, show=True, val_at=None, val_just="center"):
        if lib_id.endswith("PWR_FLAG"):
            self._flg += 1
            ref = "#FLG%02d" % self._flg
        else:
            self._pwr += 1
            ref = "#PWR%02d" % self._pwr
        return self.add(lib_id, sym, ref, name, x, y, rot=rot, hide_ref=True,
                        hide_value=not show, ref_at=(0, 0), val_at=val_at, val_just=val_just,
                        datasheet="")

    def wire(self, *pts):
        pts = [(snap(a), snap(b)) for a, b in pts]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            assert x1 == x2 or y1 == y2, ("non-orthogonal wire", pts)
            if (x1, y1) != (x2, y2):
                self.wires.append((x1, y1, x2, y2))

    def label(self, text, x, y, angle=0):
        self.labels.append(("label", text, snap(x), snap(y), angle, None))

    def glabel(self, text, x, y, angle=0, shape="input"):
        self.labels.append(("global_label", text, snap(x), snap(y), angle, shape))

    def nc(self, x, y):
        self.noconnects.append((snap(x), snap(y)))

    def text(self, s, x, y, size=1.27, bold=False, justify="left bottom", italic=False):
        self.texts.append((s, x, y, size, bold, justify, italic))

    def rect(self, x1, y1, x2, y2, dashed=True, width=0.0):
        self.rects.append((x1, y1, x2, y2, dashed, width))

    def line(self, x1, y1, x2, y2, width=0.0):
        self.lines.append((x1, y1, x2, y2, width))

    # ------------------------------------------------------------------
    # connectivity post-processing
    # ------------------------------------------------------------------
    def pin_points(self):
        pts = []
        for s in self.symbols:
            for num, xy in s.pins.items():
                pts.append((xy, s, num))
        return pts

    def split_wires(self):
        points = set()
        for (xy, s, n) in self.pin_points():
            points.add(xy)
        for w in self.wires:
            points.add((w[0], w[1]))
            points.add((w[2], w[3]))
        for l in self.labels:
            points.add((l[2], l[3]))
        changed = True
        while changed:
            changed = False
            out = []
            for (x1, y1, x2, y2) in self.wires:
                cut = None
                for (px, py) in points:
                    if (px, py) in ((x1, y1), (x2, y2)):
                        continue
                    if x1 == x2 == px and min(y1, y2) < py < max(y1, y2):
                        cut = (px, py)
                        break
                    if y1 == y2 == py and min(x1, x2) < px < max(x1, x2):
                        cut = (px, py)
                        break
                if cut:
                    out.append((x1, y1, cut[0], cut[1]))
                    out.append((cut[0], cut[1], x2, y2))
                    changed = True
                else:
                    out.append((x1, y1, x2, y2))
            self.wires = out
        # remove exact duplicates
        seen, uniq = set(), []
        for w in self.wires:
            k = tuple(sorted([(w[0], w[1]), (w[2], w[3])]))
            if k not in seen:
                seen.add(k)
                uniq.append(w)
        self.wires = uniq

    def junction_points(self):
        count = {}
        for w in self.wires:
            for p in ((w[0], w[1]), (w[2], w[3])):
                count[p] = count.get(p, 0) + 1
        for (xy, s, n) in self.pin_points():
            if xy in count:
                count[xy] += 1
        return sorted(p for p, c in count.items() if c >= 3)

    # ------------------------------------------------------------------
    # output
    # ------------------------------------------------------------------
    def render(self, title_block, lib_order):
        self.split_wires()
        o = []
        o.append('(kicad_sch (version 20230121) (generator eeschema)\n')
        o.append('  (uuid %s)\n' % self.root_uuid)
        o.append('  (paper "A3")\n')
        o.append('  (title_block\n')
        for k in ("title", "date", "rev", "company"):
            o.append('    (%s %s)\n' % (k, q(title_block[k])))
        for i, c in enumerate(title_block.get("comments", []), 1):
            o.append('    (comment %d %s)\n' % (i, q(c)))
        o.append('  )\n\n')
        o.append('  (lib_symbols\n')
        from kicad_lib import dump
        for lib_id in lib_order:
            o.append('    ' + dump(self.lib_symbols[lib_id], 2) + '\n')
        o.append('  )\n\n')

        for (x, y) in self.junction_points():
            o.append('  (junction (at %s %s) (diameter 0) (color 0 0 0 0)\n    (uuid %s)\n  )\n'
                     % (fmt(x), fmt(y), self.uid("junction%s,%s" % (x, y))))
        for (x, y) in self.noconnects:
            o.append('  (no_connect (at %s %s) (uuid %s))\n' % (fmt(x), fmt(y), self.uid("nc%s,%s" % (x, y))))
        for (x1, y1, x2, y2) in self.wires:
            o.append('  (wire (pts (xy %s %s) (xy %s %s))\n    (stroke (width 0) (type default))\n'
                     '    (uuid %s)\n  )\n' % (fmt(x1), fmt(y1), fmt(x2), fmt(y2),
                                               self.uid("w%s,%s,%s,%s" % (x1, y1, x2, y2))))
        for (x1, y1, x2, y2, dashed, width) in self.rects:
            o.append('  (rectangle (start %s %s) (end %s %s)\n    (stroke (width %s) (type %s) (color 72 72 72 1))\n'
                     '    (fill (type none))\n    (uuid %s)\n  )\n'
                     % (fmt(x1), fmt(y1), fmt(x2), fmt(y2), fmt(width), "dash" if dashed else "solid",
                        self.uid("rect%s,%s" % (x1, y1))))
        for (x1, y1, x2, y2, width) in self.lines:
            o.append('  (polyline (pts (xy %s %s) (xy %s %s))\n    (stroke (width %s) (type solid) (color 72 72 72 1))\n'
                     '    (uuid %s)\n  )\n' % (fmt(x1), fmt(y1), fmt(x2), fmt(y2), fmt(width),
                                               self.uid("line%s,%s,%s,%s" % (x1, y1, x2, y2))))
        for (s, x, y, size, bold, justify, italic) in self.texts:
            o.append('  (text %s (at %s %s 0)\n    (effects (font (size %s %s)%s%s) (justify %s))\n'
                     '    (uuid %s)\n  )\n' % (q(s), fmt(x), fmt(y), fmt(size), fmt(size),
                                               " bold" if bold else "", " italic" if italic else "",
                                               justify, self.uid("text" + s[:20])))
        for (kind, text, x, y, angle, shape) in self.labels:
            just = "left" if angle in (0, 90) else "right"
            if kind == "label":
                o.append('  (label %s (at %s %s %d) (fields_autoplaced)\n'
                         '    (effects (font (size 1.27 1.27)) (justify %s bottom))\n'
                         '    (uuid %s)\n  )\n' % (q(text), fmt(x), fmt(y), angle, just,
                                                   self.uid("label" + text)))
            else:
                o.append('  (global_label %s (shape %s) (at %s %s %d) (fields_autoplaced)\n'
                         '    (effects (font (size 1.27 1.27)) (justify %s))\n'
                         '    (uuid %s)\n'
                         '    (property "Intersheetrefs" "${INTERSHEET_REFS}" (at %s %s 0)\n'
                         '      (effects (font (size 1.27 1.27)) (justify %s) hide)\n    )\n  )\n'
                         % (q(text), shape, fmt(x), fmt(y), angle, just, self.uid("glabel" + text),
                            fmt(x), fmt(y), just))
        for s in self.symbols:
            o.append(self._render_symbol(s))
        o.append('\n  (sheet_instances\n    (path "/" (page "1"))\n  )\n)\n')
        return "".join(o)

    def _render_symbol(self, s):
        fa = 0 if s.rot % 180 == 0 else 90       # keeps field text horizontal on screen
        mirror = " (mirror %s)" % s.mirror if s.mirror else ""
        o = ['  (symbol (lib_id %s) (at %s %s %d)%s (unit %d)\n' % (q(s.lib_id), fmt(s.x), fmt(s.y), s.rot, mirror, s.unit)]
        o.append('    (in_bom %s) (on_board %s) (dnp no)\n' % (("no", "no") if s.ref.startswith("#") else ("yes", "yes")))
        o.append('    (uuid %s)\n' % self.uid("sym" + s.ref + str(s.unit)))

        def field(name, value, at, just, hidden):
            if at is None:
                at = (0, 0)
                hidden = True
            x, y = s.x + at[0], s.y + at[1]
            if s.rot in (90, 180):      # eeschema flips justification for these
                just = {"left": "right", "right": "left"}.get(just, just)
            j = "" if just == "center" else " (justify %s)" % just
            return ('    (property %s %s (at %s %s %d)\n      (effects (font (size 1.27 1.27))%s%s)\n    )\n'
                    % (q(name), q(value), fmt(x), fmt(y), fa, j, " hide" if hidden else ""))
        o.append(field("Reference", s.ref, s.ref_at, s.ref_just, s.hide_ref))
        o.append(field("Value", s.value, s.val_at, s.val_just, s.hide_value))
        o.append(field("Footprint", s.footprint, None, "center", True))
        o.append(field("Datasheet", s.datasheet, None, "center", True))
        for k, v in s.extra.items():
            o.append(field(k, v, None, "center", True))
        for num in sorted(s.pins, key=lambda n: (len(n), n)):
            o.append('    (pin %s (uuid %s))\n' % (q(num), self.uid("pin" + s.ref + num + str(s.unit))))
        o.append('    (instances\n      (project %s\n        (path "/%s"\n          (reference %s) (unit %d)\n'
                 '        )\n      )\n    )\n  )\n' % (q(self.project), self.root_uuid, q(s.ref), s.unit))
        return "".join(o)
