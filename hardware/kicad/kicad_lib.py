"""
Small helpers shared by generate_kicad.py and verify_kicad.py:

  * a minimal S-expression reader / writer for KiCad files
  * loading symbols from the installed KiCad libraries (resolving `extends`)
  * the symbol pin geometry and the KiCad symbol transform (rotation / mirror)

No third-party packages are needed.
"""

import copy
import os
import re

KICAD_SYMBOL_DIRS = [
    os.environ.get("KICAD7_SYMBOL_DIR", ""),
    os.environ.get("KICAD_SYMBOL_DIR", ""),
    "/usr/share/kicad/symbols",
    "/usr/local/share/kicad/symbols",
    "/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols",
    r"C:\Program Files\KiCad\7.0\share\kicad\symbols",
]

_TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


# ---------------------------------------------------------------------------
# S-expressions.  Atoms are kept as raw tokens: strings keep their quotes.
# ---------------------------------------------------------------------------
def parse(text):
    stack = [[]]
    for t in _TOKEN.findall(text):
        if t == "(":
            stack.append([])
        elif t == ")":
            x = stack.pop()
            stack[-1].append(x)
        else:
            stack[-1].append(t)
    return stack[0]


def q(s):
    """Quote a Python string as a KiCad string atom."""
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def uq(tok):
    """Unquote a string atom."""
    if isinstance(tok, str) and len(tok) >= 2 and tok[0] == '"':
        return tok[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return tok


def dump(node, indent=0):
    """Serialise a node; short lists stay on one line like KiCad does."""
    if not isinstance(node, list):
        return node
    flat = "(" + " ".join(dump(x) if not isinstance(x, list) else _flat(x) for x in node) + ")"
    if len(flat) + indent <= 100 and not any(
            isinstance(x, list) and x and x[0] in ("symbol", "property", "pin", "polyline",
                                                   "rectangle", "circle", "arc", "text")
            for x in node):
        return flat
    pad = "  " * (indent + 1)
    parts = ["(" + " ".join(x for x in _leading_atoms(node))]
    for x in node[len(_leading_atoms(node)):]:
        if isinstance(x, list):
            parts.append("\n" + pad + dump(x, indent + 1))
        else:
            parts.append(" " + x)
    return "".join(parts) + "\n" + "  " * indent + ")"


def _flat(node):
    return "(" + " ".join(_flat(x) if isinstance(x, list) else x for x in node) + ")"


def _leading_atoms(node):
    out = []
    for x in node:
        if isinstance(x, list):
            break
        out.append(x)
    return out


def find(node, key):
    for x in node:
        if isinstance(x, list) and x and x[0] == key:
            return x
    return None


def find_all(node, key):
    return [x for x in node if isinstance(x, list) and x and x[0] == key]


# ---------------------------------------------------------------------------
# Libraries
# ---------------------------------------------------------------------------
_lib_cache = {}


def symbol_dir():
    for d in KICAD_SYMBOL_DIRS:
        if d and os.path.isfile(os.path.join(d, "Device.kicad_sym")):
            return d
    raise SystemExit("KiCad symbol libraries not found; set KICAD_SYMBOL_DIR")


def load_lib(path):
    if path not in _lib_cache:
        with open(path) as f:
            root = parse(f.read())[0]
        _lib_cache[path] = {uq(s[1]): s for s in find_all(root, "symbol")}
    return _lib_cache[path]


def resolve(lib_path, name):
    """Return a flattened copy of symbol `name` (handles `extends`)."""
    syms = load_lib(lib_path)
    sym = copy.deepcopy(syms[name])
    ext = find(sym, "extends")
    if ext is None:
        return sym
    parent = resolve(lib_path, uq(ext[1]))
    pname = uq(parent[1])
    out = [x for x in parent if not (isinstance(x, list) and x[0] in ("property", "symbol"))]
    out[1] = q(name)
    child_props = {uq(p[1]): p for p in find_all(sym, "property")}
    for p in find_all(parent, "property"):
        out.append(child_props.pop(uq(p[1]), p))
    out.extend(child_props.values())
    for sub in find_all(parent, "symbol"):
        sub = copy.deepcopy(sub)
        sub[1] = q(uq(sub[1]).replace(pname + "_", name + "_", 1))
        out.append(sub)
    return out


def set_property(sym, key, value):
    for p in find_all(sym, "property"):
        if uq(p[1]) == key:
            p[2] = q(value)
            return
    raise KeyError(key)


def rename_symbol(sym, new):
    old = uq(sym[1])
    sym[1] = q(new)
    for sub in find_all(sym, "symbol"):
        sub[1] = q(uq(sub[1]).replace(old + "_", new + "_", 1))


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------
def symbol_pins(sym):
    """[(number, name, unit, x, y, angle, length, type)] in library coords (Y up)."""
    out = []
    for sub in find_all(sym, "symbol"):
        unit = int(uq(sub[1]).rsplit("_", 2)[-2])
        for pin in find_all(sub, "pin"):
            at = find(pin, "at")
            out.append(dict(number=uq(find(pin, "number")[1]), name=uq(find(pin, "name")[1]),
                            unit=unit, x=float(at[1]), y=float(at[2]), angle=float(at[3]),
                            length=float(find(pin, "length")[1]), type=pin[1]))
    return out


def symbol_body_points(sym, unit):
    """All graphic coordinates of a unit (library coords), for a bounding box."""
    pts = []
    for sub in find_all(sym, "symbol"):
        u = int(uq(sub[1]).rsplit("_", 2)[-2])
        if u not in (0, unit):
            continue
        for g in sub:
            if not isinstance(g, list):
                continue
            if g[0] == "polyline":
                pts += [(float(p[1]), float(p[2])) for p in find(g, "pts")[1:]]
            elif g[0] == "rectangle":
                for k in ("start", "end"):
                    a = find(g, k)
                    pts.append((float(a[1]), float(a[2])))
            elif g[0] == "circle":
                c = find(g, "center")
                r = float(find(g, "radius")[1])
                pts += [(float(c[1]) - r, float(c[2]) - r), (float(c[1]) + r, float(c[2]) + r)]
            elif g[0] == "arc":
                for k in ("start", "mid", "end"):
                    a = find(g, k)
                    pts.append((float(a[1]), float(a[2])))
    return pts


def transform(px, py, rot, mirror=None):
    """Library point -> offset in schematic coords (Y down), KiCad convention.

    rot is the symbol's (at x y rot) angle, counter-clockwise on screen.
    mirror 'x' flips vertically, 'y' flips horizontally (applied after rotation)."""
    x, y = px, -py
    for _ in range(int(rot) // 90 % 4):
        x, y = y, -x
    if mirror == "y":
        x = -x
    elif mirror == "x":
        y = -y
    return x, y
