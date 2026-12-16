#!/usr/bin/env python3
"""
verify_ltspice.py - prove the LTspice schematics in this folder are right.

LTspice itself is not available in the build environment, so every .asc is
checked in three independent ways:

 1. STRUCTURE  each .asc is parsed (ltspice_asc.py, which knows the LTspice
    symbol geometry but not the generator) and its connectivity rebuilt from
    wire end points, T-junctions, pins and net labels.  Dangling wire ends,
    unconnected pins, pins touching pins, labels or pins in the middle of a
    wire, and overlapping wires are errors.  Net labels may only JOIN wire
    groups for the shared rails VBAT, VL, VM, VREF, PWM and ground; every other
    label (sensL, outL, ...) must appear once and only name a wired net.
 2. TOPOLOGY   LineFollower_full.asc is mapped back to the canonical parts and
    pins of design/circuit.py and compared net by net with design/netlist.json
    (all 52 real parts, all 33 nets, exact pin identity).
 3. SIMULATION the parsed schematic is netlisted the way LTspice does it and run
    in ngspice; a reference deck is written straight from design/circuit.py
    (not from the .asc) and run too; key results must agree within 1 %.
    The four block test benches are smoke-run and checked against expected
    ranges from hand calculations.

Results go to VERIFY.md.  Exit status 0 only if every check passes.  The last
line printed is a one-line summary.

    cd hardware/ltspice && python3 verify_ltspice.py
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "design"))

from ltspice_asc import Asc       # noqa: E402
import circuit as CIR             # noqa: E402
import parameters as PAR          # noqa: E402

RAILS = {"vbat", "vl", "vm", "vref", "pwm", "0"}
LIB = "robot_models.lib"
SCHEMATICS = ["LineFollower_full", "sim1_power_reference", "sim2_sensor_comparator",
              "sim3_555_pwm", "sim4_motor_driver"]
ALLOWED_NC = {("U3", "CV")}            # 555 control-voltage pin, open as built
RV1_BOT = 28e3                          # RV1 below the wiper (VREF ~ 1.5 V); see README
RLEAK = "100k"                          # simulation-only TIP31C C-E leakage; see README
TOL = 0.01                              # 1 % agreement between extracted and reference decks

results = []        # (section, check, detail, ok)


def check(section, name, ok, detail=""):
    results.append((section, name, detail, bool(ok)))
    return ok


# ---------------------------------------------------------------------------
# 1. structure
# ---------------------------------------------------------------------------
def structure(name):
    a = Asc(os.path.join(HERE, name + ".asc"))
    check(name, "parse", not a.errors, "; ".join(a.errors) or "Version 4, %d symbols, %d wires, %d labels" % (
        len(a.symbols), len(a.wires), len(a.flags)))
    net_of_pin, problems, netnames, unconnected = a.connectivity()
    check(name, "wiring (dangling ends, pin shorts, ambiguous T, overlaps)", not problems,
          "; ".join(problems[:6]) or "none found")
    bad_nc = [u for u in unconnected if u not in ALLOWED_NC]
    check(name, "every pin connected", not bad_nc,
          ("unconnected: %s" % bad_nc) if bad_nc else
          ("all pins wired" + (" (U3 pin 5 CV open, as built)" if unconnected else "")))
    # label rules: compare connectivity with and without joining labels by name
    pieces = wire_pieces(a)
    by_name = defaultdict(set)
    for (x, y, n) in a.flags:
        by_name[n.lower()].add(pieces[(x, y)])
    bad = []
    for n, ps in by_name.items():
        if n in RAILS:
            continue
        cnt = sum(1 for f in a.flags if f[2].lower() == n)
        if cnt != 1 or len(ps) != 1:
            bad.append("%s used %d times" % (n, cnt))
    check(name, "labels join only VBAT/VL/VM/VREF/PWM/ground", not bad,
          "; ".join(bad) or "naming labels: " + ", ".join(sorted(n for n in by_name if n not in RAILS)))
    # instance names unique
    insts = [s.inst for s in a.symbols]
    dup = sorted({i for i in insts if insts.count(i) > 1})
    check(name, "unique InstNames", not dup, ", ".join(dup) or "%d unique" % len(insts))
    # no symbol bodies overlapping (pin bounding boxes)
    return a


def wire_pieces(a):
    """Point -> wire-group id, WITHOUT joining labels by name."""
    parent = {}

    def find(p):
        parent.setdefault(p, p)
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p

    def union(p, q):
        parent[find(p)] = find(q)

    ends = set()
    for x1, y1, x2, y2 in a.wires:
        union((x1, y1), (x2, y2)); ends |= {(x1, y1), (x2, y2)}
    for x1, y1, x2, y2 in a.wires:
        for (x, y) in ends:
            if (x1 == x2 == x and min(y1, y2) < y < max(y1, y2)) or (y1 == y2 == y and min(x1, x2) < x < max(x1, x2)):
                union((x1, y1), (x, y))
    for s in a.symbols:
        for _, x, y in s.pins:
            find((x, y))
    for (x, y, n) in a.flags:
        find((x, y))
    return {p: find(p) for p in list(parent)}


# ---------------------------------------------------------------------------
# 2. topology of the full robot against design/netlist.json
# ---------------------------------------------------------------------------
OPAMP_PINS = {"U2A": {"In+": "3", "In-": "2", "V+": "8", "V-": "4", "OUT": "1"},
              "U2B": {"In+": "5", "In-": "6", "V+": "8", "V-": "4", "OUT": "7"}}
POT_HALVES = {"RV1a": ("RV1", {"A": "1", "B": "W"}), "RV1b": ("RV1", {"A": "W", "B": "3"}),
              "RV2a": ("RV2", {"A": "1", "B": "W"}), "RV2b": ("RV2", {"A": "W", "B": "3"})}
NE555_DIP = {"GND": "1", "TRIG": "2", "OUT": "3", "RST": "4", "CV": "5", "THR": "6", "DIS": "7", "VCC": "8"}
SIM_ONLY = {"Vemf", "Rbat", "Vsurf_L", "Vsurf_R", "Rleak_Q5", "Rleak_Q6"}


def canonical(sym, pin, kinds):
    """Map an .asc (instance, pin name) to the canonical (ref, pin) of circuit.py.
    Returns None for simulation-only pins."""
    inst = sym.inst
    if inst in OPAMP_PINS:
        return ("U2", OPAMP_PINS[inst][pin])
    if inst in POT_HALVES:
        ref, m = POT_HALVES[inst]
        return (ref, m[pin])
    if inst == "SW1":                     # 0 V source = closed switch: '-' on BATN, '+' on GND
        return ("SW1", {"-": "1", "+": "2"}[pin])
    if inst == "Vemf":
        return ("BT1", "-") if pin == "-" else None
    if inst == "Rbat":
        return ("BT1", "+") if pin == "B" else None
    if inst in SIM_ONLY:
        return None
    kind = kinds.get(inst)
    if kind is None:
        raise KeyError("unknown instance " + inst)
    if kind in ("R", "C"):
        return (inst, {"A": "1", "B": "2"}[pin])
    if kind == "CPOL":
        return (inst, {"A": "+", "B": "-"}[pin])
    if kind == "DIODE":
        return (inst, {"+": "A", "-": "K"}[pin])
    if kind == "NPN":
        return (inst, pin)
    if kind == "NE555":
        return (inst, NE555_DIP[pin])
    if kind == "TCRT5000":
        return None if pin == "refl" else (inst, pin)
    if kind == "MOTOR":
        return None if pin == "spd" else (inst, pin)
    raise KeyError((inst, pin, kind))


def topology(a):
    sec = "LineFollower_full"
    with open(os.path.join(ROOT, "design", "netlist.json")) as f:
        ref = json.load(f)
    kinds = {p["ref"]: p["kind"] for p in ref["parts"]}
    values = {p["ref"]: p["value"] for p in ref["parts"]}
    net_of_pin, problems, netnames, unconnected = a.connectivity()
    canon_net = {}
    conflicts = []
    sim_nets = defaultdict(list)
    for s in a.symbols:
        for (pn, x, y) in s.pins:
            if (s.inst, pn) in unconnected:
                continue
            nid = net_of_pin[(s.inst, pn)]
            c = canonical(s, pn, kinds)
            if c is None:
                sim_nets[nid].append((s.inst, pn))
                continue
            if c in canon_net and canon_net[c] != nid:
                conflicts.append(c)
            canon_net[c] = nid
    check(sec, "pot halves / LM358 halves join consistently", not conflicts,
          ("conflicting: %s" % conflicts) if conflicts else "RV1a/RV1b and RV2a/RV2b meet at their wipers; "
                                                             "U2A/U2B share pins 8 and 4")
    # all real parts present with correct values
    found = {}
    for s in a.symbols:
        r = s.inst
        if r in OPAMP_PINS:
            found["U2"] = "LM358P"
        elif r in POT_HALVES:
            found[POT_HALVES[r][0]] = "100k"
        elif r == "SW1":
            found["SW1"] = "SPST"
        elif r in ("Vemf",):
            found["BT1"] = "4xAA"
        elif r not in SIM_ONLY:
            found[r] = s.value
    missing = sorted(set(kinds) - set(found))
    extra = sorted(set(found) - set(kinds))
    check(sec, "all 52 real parts present", not missing and not extra and len(found) == len(kinds) == 52,
          "%d parts; missing %s; extra %s" % (len(found), missing or "none", extra or "none"))
    badval = []
    for r, v in found.items():
        k = kinds.get(r)
        want = values.get(r)
        if k in ("R", "C", "CPOL") and v != want:
            badval.append("%s=%s (want %s)" % (r, v, want))
        if k == "DIODE" and v != "D" + want:
            badval.append("%s=%s" % (r, v))
        if k == "NPN" and v != {"PN2222A": "PN2222"}.get(want, want):
            badval.append("%s=%s" % (r, v))
    check(sec, "values match design/circuit.py", not badval, "; ".join(badval) or "R, C, diode and transistor values identical")
    # build canonical nets
    groups = defaultdict(set)
    for c, nid in canon_net.items():
        groups[nid].add(c)
    asc_sets = {frozenset(v) for v in groups.values()}
    ref_sets = {frozenset(tuple(p) for p in pins): n for n, pins in ref["nets"].items()}
    missing_nets = [n for s, n in ref_sets.items() if s not in asc_sets]
    extra_sets = [sorted(s) for s in asc_sets if s not in ref_sets]
    check(sec, "all 33 nets identical (exact pin sets)", not missing_nets and not extra_sets and len(asc_sets) == 33,
          "%d nets in .asc, %d in netlist.json; mismatched: %s %s" % (
              len(asc_sets), len(ref_sets), missing_nets or "", extra_sets[:3] or ""))
    # NC pins
    nc = sorted(tuple(p) for p in ref["no_connect"])
    asc_nc = sorted(canonical(next(s for s in a.symbols if s.inst == i), p, kinds) for i, p in unconnected)
    check(sec, "no-connect pins match", nc == asc_nc, "NC: %s" % asc_nc)
    # rail names: the net carrying each rail label is the canonical net of that name
    name_ok = []
    for nid, names in netnames.items():
        pins = frozenset(c for c in groups.get(nid, ()))
        cname = ref_sets.get(pins)
        for n in names:
            want = {"0": "GND", "vbat": "VBAT", "vl": "VL", "vm": "VM", "vref": "VREF", "pwm": "PWM",
                    "sensl": "SENS_L", "sensr": "SENS_R", "outl": "OUT_L", "outr": "OUT_R",
                    "motl": "MOT_L", "motr": "MOT_R"}.get(n.lower())
            if want and cname != want:
                name_ok.append("%s on %s" % (n, cname))
    check(sec, "net labels sit on the right nets", not name_ok, "; ".join(name_ok) or
          "0=GND, VBAT, VL, VM, VREF, PWM, sensL/R, outL/R, motL/R")
    # simulation-only wiring
    simdesc = []
    ok = True
    batt_int = [v for v in sim_nets.values() if sorted(v) == [("Rbat", "A"), ("Vemf", "+")]]
    ok &= len(batt_int) == 1
    simdesc.append("Vemf(+)-Rbat internal node private" if batt_int else "Vemf/Rbat internal node WRONG")
    for vs, u in (("Vsurf_L", "U4"), ("Vsurf_R", "U5")):
        sp = next(s for s in a.symbols if s.inst == vs)
        up = next(s for s in a.symbols if s.inst == u)
        n_plus = net_of_pin[(vs, "+")]
        n_minus = net_of_pin[(vs, "-")]
        good = n_plus == net_of_pin[(u, "refl")] and n_minus == canon_net[("U3", "1")] and \
            sorted(sim_nets[n_plus]) == sorted([(vs, "+"), (u, "refl")])
        ok &= good
        simdesc.append("%s -> %s.refl %s" % (vs, u, "ok" if good else "WRONG"))
    for rl, q in (("Rleak_Q5", "Q5"), ("Rleak_Q6", "Q6")):
        good = net_of_pin[(rl, "A")] == net_of_pin[(q, "C")] and net_of_pin[(rl, "B")] == net_of_pin[(q, "E")]
        ok &= good
        simdesc.append("%s across %s C-E %s" % (rl, q, "ok" if good else "WRONG"))
    for m, n in (("M1", "spdL"), ("M2", "spdR")):
        nid = net_of_pin[(m, "spd")]
        good = n in netnames.get(nid, set()) and sim_nets[nid] == [(m, "spd")]
        ok &= good
        simdesc.append("%s.spd = %s %s" % (m, n, "ok" if good else "WRONG"))
    check(sec, "simulation-only elements wired as documented", ok, "; ".join(simdesc))
    return canon_net


# ---------------------------------------------------------------------------
# 3. simulation
# ---------------------------------------------------------------------------
def translate_directives(lines):
    """LTspice directives -> ngspice.  Returns (lines, step) where step is
    (param, [values]) for a .step param list directive."""
    out, step = [], None
    for d in lines:
        d = d.strip()
        low = d.lower()
        if low.startswith(".include") or low.startswith(".inc ") or low.startswith(".lib"):
            out.append(".include " + LIB)
        elif low.startswith(".step"):
            m = re.match(r"\.step\s+param\s+(\w+)\s+list\s+(.*)", d, re.I)
            step = (m.group(1), m.group(2).split())
        elif low.startswith(".meas"):
            m = re.match(r"(\.meas\w*\s+\w+\s+\w+)\s+PARAM\s+(.*)$", d, re.I)
            if m:
                d = "%s param='%s'" % (m.group(1), m.group(2))
            # differential V(a,b) -> par('v(a)-v(b)') (ngspice .meas takes one vector)
            d = re.sub(r"\bV\((\w+),(\w+)\)", r"par('v(\1)-v(\2)')", d, flags=re.I)
            out.append(d)
        elif low.startswith(".tran"):
            t = d.split()
            if float(spice_num(t[1])) == 0:          # LTspice allows Tstep = 0
                t[1] = t[4] if len(t) > 4 and t[4].lower() != "uic" else "%g" % (spice_num(t[2]) / 1000)
            out.append(" ".join(t))
        else:
            out.append(d)
    return out, step


def spice_num(s):
    m = re.match(r"([-+0-9.eE]+)(meg|[fpnumkgt])?", s.lower())
    mult = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "meg": 1e6, "g": 1e9, "t": 1e12}
    return float(m.group(1)) * mult.get(m.group(2), 1.0)


def run_ngspice(deck_lines, workdir, tag, vectors=None, op=False):
    """Run a deck; returns (stdout, data array or None)."""
    path = os.path.join(workdir, tag + ".cir")
    ctl = [".control", "set noaskquit"]
    if op:
        ctl += ["op", "print all"]
    else:
        ctl += ["run"]
        if vectors:
            ctl += ["wrdata %s.txt %s" % (tag, " ".join(vectors))]
    ctl += ["quit", ".endc"]
    with open(path, "w") as f:
        f.write("\n".join(deck_lines + ctl + [".end"]) + "\n")
    p = subprocess.run(["ngspice", "-b", path], cwd=workdir, capture_output=True, text=True, timeout=900)
    data = None
    if vectors and not op and os.path.exists(os.path.join(workdir, tag + ".txt")):
        data = np.loadtxt(os.path.join(workdir, tag + ".txt"))
    return p.stdout + p.stderr, data


def parse_meas(out):
    vals = {}
    for line in out.splitlines():
        m = re.match(r"^\s*([a-z_0-9#().]+)\s*=\s*([-+0-9.eE]+)", line, re.I)
        if m:
            try:
                vals[m.group(1).lower()] = float(m.group(2))
            except ValueError:
                pass
    return vals


def extracted_deck(a, title):
    lines, node_of_pin = a.to_spice()
    dirs, step = translate_directives(a.directives())
    return ["* " + title] + lines[1:] + dirs, step, node_of_pin


def reference_deck(stop_lines):
    """Deck written straight from design/circuit.py + parameters.py."""
    pn = CIR.pin_to_net()
    V = PAR.v

    def n(r, p):
        x = pn.get((r, p))
        if x is None:
            return ("%s_%s_nc" % (r, p)).lower()
        return "0" if x == "GND" else x.lower()

    w, b = V("ctr_white"), V("ctr_black")
    L = ["* reference deck generated directly from design/circuit.py (Rev C)",
         ".include " + LIB,
         ".param RV1bot=%g Rx=%g" % (RV1_BOT, V("pwm_rx_nominal"))]
    for r, p in CIR.PARTS.items():
        k, v = p["kind"], p["value"]
        if k == "R":
            L.append("R%s %s %s %s" % (r, n(r, "1"), n(r, "2"), v))
        elif k == "C":
            L.append("C%s %s %s %s" % (r, n(r, "1"), n(r, "2"), v))
        elif k == "CPOL":
            L.append("C%s %s %s %s" % (r, n(r, "+"), n(r, "-"), v))
        elif k == "DIODE":
            L.append("D%s %s %s D%s" % (r, n(r, "A"), n(r, "K"), v))
        elif k == "NPN":
            L.append("Q%s %s %s %s %s" % (r, n(r, "C"), n(r, "B"), n(r, "E"), "PN2222" if v == "PN2222A" else v))
        elif k == "BATTERY":
            L += ["Vemf bt1_emf %s %g" % (n(r, "-"), V("bat_emf_fresh")),
                  "Rbat bt1_emf %s %g" % (n(r, "+"), V("bat_r_fresh"))]
        elif k == "SWITCH":
            L.append("V%s %s %s 0" % (r, n(r, "2"), n(r, "1")))
        elif k == "POT":
            if r == "RV1":
                L += ["R%sa %s %s {100k-RV1bot}" % (r, n(r, "1"), n(r, "W")),
                      "R%sb %s %s {RV1bot}" % (r, n(r, "W"), n(r, "3"))]
            else:
                L += ["R%sa %s %s {Rx}" % (r, n(r, "1"), n(r, "W")),
                      "R%sb %s %s {100k-Rx}" % (r, n(r, "W"), n(r, "3"))]
        elif k == "LM358":
            L.append("X%sA %s %s %s %s %s LM358_BEH" % (r, n(r, "3"), n(r, "2"), n(r, "8"), n(r, "4"), n(r, "1")))
            L.append("X%sB %s %s %s %s %s LM358_BEH" % (r, n(r, "5"), n(r, "6"), n(r, "8"), n(r, "4"), n(r, "7")))
        elif k == "NE555":
            L.append("X%s %s NE555_BEH" % (r, " ".join(n(r, str(i)) for i in range(1, 9))))
        elif k == "TCRT5000":
            s = "l" if r == "U4" else "r"
            L.append("X%s %s %s %s %s surf_%s TCRT5000_BEH" % (r, n(r, "A"), n(r, "K"), n(r, "C"), n(r, "E"), s))
        elif k == "MOTOR":
            s = "l" if r == "M1" else "r"
            L.append("X%s %s %s spd%s TT_MOTOR" % (r, n(r, "+"), n(r, "-"), s))
    L.append("Vsurf_L surf_l 0 PWL(0 {w} 0.3 {w} 0.301 {b} 0.4 {b} 0.401 {w})".format(w=w, b=b))
    L.append("Vsurf_R surf_r 0 %g" % w)
    for q in ("Q5", "Q6"):          # simulation-only TIP31C leakage, see README
        L.append("Rleak_%s %s %s %s" % (q, n(q, "C"), n(q, "E"), RLEAK))
    return L + stop_lines


# --- metrics computed identically from both runs -----------------------------
def metrics(t, S):
    def avg(k, a, b):
        m = (t >= a) & (t <= b)
        return float(np.trapezoid(S[k][m], t[m]) / (t[m][-1] - t[m][0]))

    def at(k, tt):
        return float(np.interp(tt, t, S[k]))

    def edges(k, th=2.0, after=1e-3):
        x = S[k]
        s = x > th
        idx = np.where(s[1:] != s[:-1])[0]
        return [(float(t[i] + (th - x[i]) * (t[i + 1] - t[i]) / (x[i + 1] - x[i])), "rise" if s[i + 1] else "fall")
                for i in idx if t[i] > after]

    eL, eR = edges("outl"), edges("outr")
    pe = edges("pwm", after=0.2)
    rises = [tt for tt, d in pe if d == "rise" and tt < 0.3]
    per = float(np.mean(np.diff(rises)))
    m = (t >= rises[0]) & (t <= rises[-1])
    duty = float(np.trapezoid((S["pwm"][m] > 2.0).astype(float), t[m]) / (t[m][-1] - t[m][0]))
    return {
        "VBAT min while motors start, 1-50 ms (V)": float(S["vbat"][(t > 1e-3) & (t < 0.05)].min()),
        "VBAT running, 250-300 ms (V)": avg("vbat", .25, .30),
        "VL running (V)": avg("vl", .25, .30),
        "VREF (V)": avg("vref", .25, .30),
        "V(sensL) over white (V)": avg("sensl", .25, .30),
        "V(sensL) over tape (V)": avg("sensl", .35, .39),
        "V(sensR) over white (V)": avg("sensr", .25, .30),
        "V(outL) white (V)": avg("outl", .25, .30),
        "V(outL) tape (V)": avg("outl", .35, .39),
        "V(outR) (V)": avg("outr", .25, .30),
        "left comparator transitions after 1 ms": len(eL),
        "left off at (ms)": 1e3 * eL[0][0] if eL else float("nan"),
        "left on again at (ms)": 1e3 * eL[1][0] if len(eL) > 1 else float("nan"),
        "right comparator transitions after 1 ms": len(eR),
        "555 frequency, 200-300 ms (Hz)": 1.0 / per,
        "555 duty cycle, 200-300 ms (%)": 100 * duty,
        "VM average, 250-300 ms (V)": avg("vm", .25, .30),
        "VM peak after 1 ms (V)": float(S["vm"][t > 1e-3].max()),
        "spdL at 300 ms (V)": at("spdl", .30),
        "spdL at 400 ms (V)": at("spdl", .40),
        "spdR at 400 ms (V)": at("spdr", .40),
    }


def compare_full(a, work):
    sec = "simulation: full robot"
    deck, step, node_of_pin = extracted_deck(a, "LineFollower_full.asc (extracted)")
    vec_x = ["v(vbat)", "v(vl)", "v(vref)", "v(sensl)", "v(sensr)", "v(outl)", "v(outr)", "v(pwm)", "v(spdl)", "v(spdr)",
             "v(vm)"]
    out_x, dx = run_ngspice(deck, work, "full_extracted", vec_x)
    ok_x = check(sec, "extracted netlist runs in ngspice", dx is not None and "error" not in out_x.lower(),
                 "%d elements, %d time points" % (len(a.symbols), 0 if dx is None else len(dx)))
    stop = [l for l in translate_directives(a.directives())[0] if l.lower().startswith((".tran", ".option"))]
    ref = reference_deck(stop)
    vec_r = ["v(vbat)", "v(vl)", "v(vref)", "v(sens_l)", "v(sens_r)", "v(out_l)", "v(out_r)", "v(pwm)", "v(spdl)", "v(spdr)",
             "v(vm)"]
    out_r, dr = run_ngspice(ref, work, "full_reference", vec_r)
    ok_r = check(sec, "reference deck (from circuit.py) runs", dr is not None, "")
    rows = []
    if not (ok_x and ok_r):
        return rows, {}
    keys = ["vbat", "vl", "vref", "sensl", "sensr", "outl", "outr", "pwm", "spdl", "spdr", "vm"]
    mx = metrics(dx[:, 0], {k: dx[:, 2 * i + 1] for i, k in enumerate(keys)})
    mr = metrics(dr[:, 0], {k: dr[:, 2 * i + 1] for i, k in enumerate(keys)})
    worst = 0.0
    allok = True
    for k in mx:
        x, r = mx[k], mr[k]
        if isinstance(x, int):
            d = abs(x - r)
            good = d == 0
            rel = 0.0 if good else 1.0
        else:
            rel = abs(x - r) / max(abs(r), 1e-9)
            good = rel < TOL or abs(x - r) < 2e-3
            if "(ms)" in k:
                good = abs(x - r) < 0.2   # edge times: 0.2 ms
            worst = max(worst, rel if abs(x - r) >= 2e-3 else 0.0)
        allok &= good
        rows.append((k, x, r, rel, good))
    check(sec, "extracted .asc vs reference deck agree (< 1 %)", allok, "worst relative difference %.3f %%" % (100 * worst))
    # expected behaviour
    check(sec, "left comparator: off at ~300 ms, on at ~400 ms",
          mx["left comparator transitions after 1 ms"] == 2 and abs(mx["left off at (ms)"] - 300) < 5
          and abs(mx["left on again at (ms)"] - 400) < 5,
          "%d transitions, at %.1f ms and %.1f ms" % (mx["left comparator transitions after 1 ms"],
                                                     mx["left off at (ms)"], mx["left on again at (ms)"]))
    check(sec, "right comparator: no transition after start-up", mx["right comparator transitions after 1 ms"] == 0,
          "%d transitions" % mx["right comparator transitions after 1 ms"])
    check(sec, "VREF close to the 1.5 V set point", 1.35 < mx["VREF (V)"] < 1.65, "%.3f V" % mx["VREF (V)"])
    check(sec, "motor rail VM well behaved (no floating-node run-away)",
          mx["VM peak after 1 ms (V)"] < 15 and 4 < mx["VM average, 250-300 ms (V)"] < 7,
          "VM average %.2f V, peak %.2f V" % (mx["VM average, 250-300 ms (V)"], mx["VM peak after 1 ms (V)"]))
    check(sec, "left wheel slows on the tape, right keeps going",
          mx["spdL at 400 ms (V)"] < mx["spdL at 300 ms (V)"] - 0.2 and mx["spdR at 400 ms (V)"] > mx["spdL at 400 ms (V)"],
          "spdL %.2f -> %.2f V, spdR %.2f V" % (mx["spdL at 300 ms (V)"], mx["spdL at 400 ms (V)"], mx["spdR at 400 ms (V)"]))
    meas = parse_meas(out_x)
    want = ["vbat_min", "vl_run", "vref_run", "vsensl_white", "vsensl_tape", "voutl_white", "voutl_tape",
            "tl_off", "tl_on", "fpwm", "spdl_white", "spdl_tape", "spdr_400m"]
    missing = [w for w in want if w not in meas]
    check(sec, ".meas directives evaluate (ngspice)", not missing, "missing: %s" % missing if missing else
          "%d of %d .meas results" % (len(want), len(want)))
    return rows, meas


def bench(a, work, name):
    sec = "simulation: " + name
    deck, step, node_of_pin = extracted_deck(a, name)
    if name.startswith("sim1"):
        out, _ = run_ngspice(deck, work, name, op=True)
        vals = parse_meas(out)
        ok = check(sec, ".op runs", "vl" in vals and "vref" in vals, "")
        if not ok:
            return {}
        led_l = (vals["vl"] - vals[node_of_pin[("R1", "B")].lower()]) / 220.0
        led_r = (vals["vl"] - vals[node_of_pin[("R2", "B")].lower()]) / 220.0
        ibat = -vals.get("vsw1#branch", float("nan"))
        r = {"VBAT (V)": vals["vbat"], "VL (V)": vals["vl"], "VREF (V)": vals["vref"],
             "V(sensL) white (V)": vals["sensl"], "IR LED current U4 (mA)": 1e3 * led_l,
             "IR LED current U5 (mA)": 1e3 * led_r, "battery current, logic only (mA)": 1e3 * abs(ibat)}
        check(sec, "values in expected range",
              6.0 < r["VBAT (V)"] < 6.44 and 5.3 < r["VL (V)"] < 6.0 and 1.4 < r["VREF (V)"] < 1.65
              and 15 < r["IR LED current U4 (mA)"] < 22,
              "VL %.3f V, VREF %.3f V, LED %.1f mA" % (r["VL (V)"], r["VREF (V)"], r["IR LED current U4 (mA)"]))
        return r
    if name.startswith("sim2"):
        out, _ = run_ngspice(deck, work, name, vectors=["v(sensl)", "v(outl)"])
        m = parse_meas(out)
        ok = check(sec, "runs, .meas evaluate", all(k in m for k in ("vth_up", "vth_down", "vhyst")), "")
        if not ok:
            return {}
        vref = m.get("vref_op", float("nan"))
        voh = m.get("voh", float("nan"))
        # hand calculation with the measured VREF and VOH
        up = vref + (vref - 0.05) * 10e3 / 200e3
        dn = vref - (voh - vref) * 10e3 / 200e3
        r = {"VREF (V)": vref, "switch-on threshold (V)": m["vth_up"], "switch-off threshold (V)": m["vth_down"],
             "hysteresis (mV)": 1e3 * m["vhyst"], "hand calc on / off (V)": "%.3f / %.3f" % (up, dn),
             "VOH / VOL (V)": "%.2f / %.3f" % (voh, m.get("vol", float("nan")))}
        check(sec, "thresholds match hand calculation (+-20 mV)",
              abs(m["vth_up"] - up) < 0.02 and abs(m["vth_down"] - dn) < 0.02,
              "on %.3f (calc %.3f), off %.3f (calc %.3f)" % (m["vth_up"], up, m["vth_down"], dn))
        return r
    if name.startswith("sim3"):
        p, vals = step
        rows = {}
        ok_all = True
        for v in vals:
            d2 = [re.sub(r"^\.param\s+%s\s*=\s*\S+" % p, ".param %s=%s" % (p, v), l, flags=re.I) for l in deck]
            out, data = run_ngspice(d2, work, "%s_%s" % (name, v), vectors=["v(pwm)"])
            m = parse_meas(out)
            t, x = data[:, 0], data[:, 1]
            k = t >= 0.02
            duty = float(np.trapezoid((x[k] > 2).astype(float), t[k]) / (t[k][-1] - t[k][0]))
            rx = spice_num(v)
            calc = (1e3 + rx) / 101e3
            rows["Rx = %s" % v] = "f = %.1f Hz, duty = %.1f %% (meas %.1f %%; ideal (1k+Rx)/101k = %.1f %%)" % (
                m.get("fpwm", float("nan")), 100 * duty, 100 * m.get("duty", float("nan")), 100 * calc)
            ok_all &= ("fpwm" in m and 90 < m["fpwm"] < 170 and abs(duty - calc) < 0.06)
        check(sec, ".step over 5 pot positions: f 90-170 Hz, duty within 6 % of (1k+Rx)/101k", ok_all,
              "; ".join("%s: %s" % kv for kv in rows.items()))
        return rows
    if name.startswith("sim4"):
        out, data = run_ngspice(deck, work, name, vectors=["v(motl)", "v(vm)", "v(spdl)"])
        m = parse_meas(out)
        need = ("imot_avg", "imot_peak", "vce_on", "vm_on", "vfly", "spd_on", "spd_off", "vbat_min")
        ok = check(sec, "runs, .meas evaluate", all(k in m for k in need), "missing %s" % [k for k in need if k not in m])
        if not ok:
            return {}
        r = {"motor current, average while driven (mA)": 1e3 * m["imot_avg"],
             "motor current, start-up peak (A)": m["imot_peak"],
             "TIP31C VCE(sat), PWM high, at 243.8 ms (V)": m["vce_on"],
             "VM while driven, at 243.8 ms (V)": m["vm_on"],
             "flyback clamp: peak V(motL) - V(VM) (V)": m["vfly"],
             "speed (back-EMF) at 250 ms, driven (V)": m["spd_on"],
             "speed (back-EMF) at 400 ms, after 150 ms undriven (V)": m["spd_off"],
             "VBAT minimum while the motor starts, 1-50 ms (V)": m["vbat_min"]}
        check(sec, "driver saturates, D5 clamps the collector, motor coasts down when output low",
              m["vce_on"] < 0.5 and 0.3 < m["vfly"] < 1.5 and m["spd_off"] < m["spd_on"] - 0.3
              and m["imot_avg"] > 0.05,
              "VCE(sat) %.2f V, clamp %.2f V above VM, speed %.2f -> %.2f V, I %.0f mA" % (
                  m["vce_on"], m["vfly"], m["spd_on"], m["spd_off"], 1e3 * m["imot_avg"]))
        return r
    return {}


# ---------------------------------------------------------------------------
def lib_checks():
    sec = "model library"
    mine = os.path.join(HERE, LIB)
    shared = os.path.join(ROOT, "simulation", "models", LIB)
    h = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()[:12]
    same = os.path.exists(shared) and h(mine) == h(shared)
    check(sec, "robot_models.lib identical to simulation/models/robot_models.lib", same,
          "sha256 %s" % h(mine))
    txt = open(mine).read()
    subckt = {m.group(1): m.group(2).split() for m in re.finditer(r"^\.subckt\s+(\S+)\s+(.*)$", txt, re.M | re.I)}
    from ltspice_asc import read_asy, BUILTIN_SYMBOLS
    exp = {"NE555_BEH": ["GND", "TRIG", "OUT", "RST", "CV", "THR", "DIS", "VCC"],
           "TCRT5000_BEH": ["A", "K", "C", "E", "refl"], "TT_MOTOR": ["+", "-", "spd"]}
    sub_exp = {"NE555_BEH": "gnd trig out reset ctrl thr dis vcc".split(), "TCRT5000_BEH": "a k c e refl".split(),
               "TT_MOTOR": "p n spd".split(), "LM358_BEH": "inp inm vcc vee out".split()}
    msgs, ok = [], True
    for name, labels in exp.items():
        d = read_asy(os.path.join(HERE, name + ".asy"))
        got = [p["name"] for p in d["pins"]]
        good = got == labels and subckt.get(name) == sub_exp[name] and d["prefix"] == "X" and d["value"] == name
        ok &= good
        msgs.append("%s %s" % (name, "ok" if good else "MISMATCH %s / %s" % (got, subckt.get(name))))
    op = [p[0] for p in BUILTIN_SYMBOLS["opamps\\opamp2"]["pins"]]
    good = op == ["In+", "In-", "V+", "V-", "OUT"] and subckt.get("LM358_BEH") == sub_exp["LM358_BEH"]
    ok &= good
    msgs.append("opamp2 -> LM358_BEH %s" % ("ok" if good else "MISMATCH"))
    check(sec, "symbol pin order = subcircuit pin order", ok, "; ".join(msgs))


def write_report(full_rows, full_meas, bench_vals, summary):
    L = ["# LTspice schematics - verification report", "",
         "Generated by `verify_ltspice.py`.  LTspice itself was not available in the build environment, "
         "so each `.asc` was parsed by an independent reader (`ltspice_asc.py`), checked structurally, "
         "compared with `design/netlist.json`, netlisted the way LTspice does it and simulated in "
         "**ngspice %s** with the same `robot_models.lib`." % NGSPICE_VERSION, "",
         "**Result: %s**" % summary, "", "## Checks", "", "| Section | Check | Result | Detail |", "|---|---|---|---|"]
    for sec, name, detail, ok in results:
        L.append("| %s | %s | %s | %s |" % (sec, name, "PASS" if ok else "**FAIL**", detail.replace("|", "/")))
    L += ["", "## Full robot: extracted schematic vs reference deck", "",
          "Both decks run `.tran 0 0.6 0 5u uic` with `.options method=gear reltol=1e-4` (start from rest, caps discharged).  "
          "*Extracted* = netlist pulled out of `LineFollower_full.asc`; *reference* = deck written directly "
          "from `design/circuit.py`.  Same metric code for both.", "",
          "| Quantity | Extracted .asc | Reference | Difference | |", "|---|---:|---:|---:|---|"]
    for k, x, r, rel, ok in full_rows:
        fx = ("%d" % x) if isinstance(x, int) else "%.4g" % x
        fr = ("%d" % r) if isinstance(r, int) else "%.4g" % r
        L.append("| %s | %s | %s | %.3f %% | %s |" % (k, fx, fr, 100 * rel, "ok" if ok else "**differs**"))
    if full_meas:
        L += ["", "### `.meas` results of the extracted deck (what LTspice's log should show)", "",
              "| .meas | value |", "|---|---:|"]
        for k in ["vbat_min", "vbat_run", "vl_run", "vref_run", "vsensl_white", "vsensl_tape", "vsensr",
                  "voutl_white", "voutl_tape", "voutr", "tl_off", "tl_on", "t10", "fpwm", "spdl_white",
                  "spdl_tape", "spdr_400m"]:
            if k in full_meas:
                L.append("| %s | %.5g |" % (k, full_meas[k]))
    for name, vals in bench_vals.items():
        L += ["", "## %s" % name, "", "| Quantity | ngspice result |", "|---|---|"]
        for k, v in vals.items():
            L.append("| %s | %s |" % (k, ("%.4g" % v) if isinstance(v, float) else v))
    L += ["", "## Simulation set-up notes", "",
          "* **Rleak_Q5 / Rleak_Q6 (100 k, simulation only)** sit across each TIP31C collector-emitter.  When a "
          "TIP31C is off, the motor node (VM, the motor, D5/D6, C6/C7) is connected to the rest of the circuit only "
          "through reverse-biased junctions; the ideal SPICE transistor and diode have no leakage, so the node "
          "floats.  Without Rleak, ngspice aborted Sim 4 with *timestep too small* after the channel switched off.  "
          "100 k is well inside the TIP31C's datasheet leakage (ICEO <= 0.3 mA) and draws < 0.1 mA.",
          "* **`.options method=gear` and a 5 us maximum step.**  With the default trapezoidal rule and a 20 us "
          "step, the PWM turn-off edges produced numerical spikes of hundreds of volts on VM and an error of 2.5 % in "
          "wheel speed.  Gear at 5 us agrees with a 1 us run to < 0.1 % and keeps VM physical.",
          "* The ngspice `.meas` names are the same as in the schematics; `PARAM` expressions and `V(a,b)` are "
          "translated automatically (`param='...'`, `par('v(a)-v(b)')`).  `.step param ... list` is run as one "
          "ngspice job per value.", ""]
    with open(os.path.join(HERE, "VERIFY.md"), "w") as f:
        f.write("\n".join(L) + "\n")


NGSPICE_VERSION = "?"


def main():
    global NGSPICE_VERSION
    try:
        v = subprocess.run(["ngspice", "-v"], capture_output=True, text=True).stdout
        NGSPICE_VERSION = re.search(r"ngspice-(\S+)", v).group(1)
    except Exception:
        print("ngspice not found"); print("LTspice verification: FAIL (ngspice not installed)")
        return 2
    work = tempfile.mkdtemp(prefix="ltspice_verify_")
    shutil.copy(os.path.join(HERE, LIB), work)
    lib_checks()
    parsed = {n: structure(n) for n in SCHEMATICS}
    topology(parsed["LineFollower_full"])
    rows, meas = compare_full(parsed["LineFollower_full"], work)
    bench_vals = {}
    for n in SCHEMATICS[1:]:
        bench_vals[n] = bench(parsed[n], work, n)
    shutil.rmtree(work, ignore_errors=True)
    nfail = sum(1 for r in results if not r[3])
    per_sch = {n: all(r[3] for r in results if r[0] == n or r[0] == "simulation: " + n or
                      (n == "LineFollower_full" and r[0] == "simulation: full robot")) for n in SCHEMATICS}
    worst = max([r[3] for r in rows if not isinstance(r[1], int)] or [0.0])
    summary = ("LTspice verification: %d/%d schematics PASS, full robot 52 parts / 33 nets %s, "
               "sim delta max %.3f %%, %d/%d checks pass" % (
                   sum(per_sch.values()), len(SCHEMATICS),
                   "match" if all(r[3] for r in results if r[0] == "LineFollower_full") else "MISMATCH",
                   100 * worst, len(results) - nfail, len(results)))
    write_report(rows, meas, bench_vals, summary)
    for sec, name, detail, ok in results:
        print("%-4s %-28s %s%s" % ("PASS" if ok else "FAIL", sec[:28], name, "" if ok else "  -> " + detail))
    print(summary)
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
