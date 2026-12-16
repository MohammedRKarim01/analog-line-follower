#!/usr/bin/env python3
"""
netlist_gen.py - build ngspice decks for the Rev C robot from design/circuit.py.

Every real part is emitted under its exact reference designator (with the
SPICE type letter prefixed where the simulator needs it, e.g. U2 -> XU2A,
M1 -> XM1).  Potentiometers become two resistors, RV1a (pin 1 to wiper) and
RV1b (wiper to pin 3).  Elements that exist only in the simulation are
emitted in a separate, clearly marked block:

  Vemf + Rbat    : the 4xAA pack (open-circuit EMF + internal resistance)
  VSW1           : SW1 as a short (0 V source = battery current probe)
  Vsurf_L/_R     : drive the TCRT5000 "refl" pins (surface CTR, A/A)
  V*_SIM, R*_SIM : boundary sources in the reduced (single-channel) decks

Component values come from circuit.py (part values) and parameters.py
(battery, pot settings, operating assumptions).  Decks are written to
simulation/decks/ and each one includes ../models/robot_models.lib, so it
can be run by hand:  cd simulation/decks && ngspice -b <deck>.cir
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "design"))

import circuit as C          # noqa: E402
from parameters import P, v  # noqa: E402

DECK_DIR = os.path.join(ROOT, "simulation", "decks")
LIB_REL = "../models/robot_models.lib"
R_LEAK_SIM = 100e3   # simulation-only collector leakage (see robot_deck)

MODEL = {"1N4007": "D1N4007", "1N4148": "D1N4148",
         "PN2222A": "PN2222", "TIP31C": "TIP31C"}

PIN2NET = C.pin_to_net()

# ---------------------------------------------------------------------------
# value helpers
# ---------------------------------------------------------------------------
_SUF = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3,
        "k": 1e3, "M": 1e6, "Meg": 1e6}


def val(s):
    """'10k' -> 10000.0 (circuit.py value strings)."""
    s = str(s).strip()
    for suf in ("Meg", "k", "M", "m", "u", "n", "p", "f"):
        if s.endswith(suf):
            return float(s[:-len(suf)]) * _SUF[suf]
    return float(s)


def part_value(ref):
    return val(C.PARTS[ref]["value"])


def eng(x):
    """SPICE-friendly number."""
    return "%.6g" % x


OVERRIDE = {}   # {(ref, pin): net} - set temporarily by robot_deck(override=...)


def node(ref, pin):
    """Net name of a pin; GND -> 0; declared no-connects get a private node."""
    if (ref, pin) in OVERRIDE:
        return OVERRIDE[(ref, pin)]
    if (ref, pin) in C.NO_CONNECT:
        return "NC_%s_%s" % (ref, pin)
    n = PIN2NET[(ref, pin)]
    return "0" if n == "GND" else n


# ---------------------------------------------------------------------------
# potentiometer settings
# ---------------------------------------------------------------------------
def rv1_split(vref, vl):
    """RV1 wiper position (pin1-W, W-pin3) giving VREF at a given VL."""
    r9, r10, rv = v("r9"), v("r10"), v("rv1")
    low = vref / vl * (r9 + rv + r10) - r10       # W -> pin 3 section
    low = min(max(low, 1.0), rv - 1.0)
    return rv - low, low


def rv2_split(rx):
    """RV2: Rx = pin1-W (charge path, via D9), Ry = W-pin3 (discharge, D10)."""
    rv = v("rv2")
    return rx, rv - rx


# ---------------------------------------------------------------------------
# element emitters
# ---------------------------------------------------------------------------
def emit_part(ref, settings, lm358_halves=("A", "B")):
    p = C.PARTS[ref]
    k = p["kind"]
    n = lambda pin: node(ref, pin)  # noqa: E731
    if k == "R":
        return ["%s %s %s %s" % (ref, n("1"), n("2"), p["value"])]
    if k == "C":
        return ["%s %s %s %s" % (ref, n("1"), n("2"), p["value"])]
    if k == "CPOL":
        return ["%s %s %s %s" % (ref, n("+"), n("-"), p["value"])]
    if k == "DIODE":
        return ["%s %s %s %s" % (ref, n("A"), n("K"), MODEL[p["value"]])]
    if k == "NPN":
        return ["%s %s %s %s %s" % (ref, n("C"), n("B"), n("E"), MODEL[p["value"]])]
    if k == "POT":
        a, b = settings[ref]
        return ["%sa %s %s %s   ; pot %s, pin 1 - wiper" % (ref, n("1"), n("W"), eng(a), p["value"]),
                "%sb %s %s %s   ; pot %s, wiper - pin 3" % (ref, n("W"), n("3"), eng(b), p["value"])]
    if k == "LM358":
        out = []
        if "A" in lm358_halves:   # inp inm vcc vee out
            out.append("X%sA %s %s %s %s %s LM358_BEH   ; half A = right channel" % (
                ref, n("3"), n("2"), n("8"), n("4"), n("1")))
        if "B" in lm358_halves:
            out.append("X%sB %s %s %s %s %s LM358_BEH   ; half B = left channel" % (
                ref, n("5"), n("6"), n("8"), n("4"), n("7")))
        return out
    if k == "NE555":
        pins = " ".join(n(str(i)) for i in range(1, 9))
        return ["X%s %s NE555_BEH" % (ref, pins)]
    if k == "TCRT5000":
        side = "L" if ref == C.CH["L"]["sens"] else "R"
        return ["X%s %s %s %s %s REFL_%s TCRT5000_BEH" % (
            ref, n("A"), n("K"), n("C"), n("E"), side)]
    if k == "MOTOR":
        side = "L" if ref == C.CH["L"]["mot"] else "R"
        return ["X%s %s %s SPD_%s TT_MOTOR" % (ref, n("+"), n("-"), side)]
    if k in ("BATTERY", "SWITCH"):
        return []   # simulation-only stand-ins, emitted separately
    raise ValueError(k)


def header(title, lines=()):
    out = ["* " + title,
           "* Generated by simulation/scripts/netlist_gen.py from design/circuit.py",
           "* (Rev C, as built 2026-12-16) and design/parameters.py - do not edit by hand.",
           "* Run:  cd simulation/decks && ngspice -b %s" % "<this file>"]
    out += ["* " + l for l in lines]
    out += [".include " + LIB_REL, ""]
    return out


def surf_src(name, spec):
    return "%s REFL_%s 0 %s" % (name, name[-1], spec)


# ---------------------------------------------------------------------------
# full robot
# ---------------------------------------------------------------------------
def robot_deck(title, emf, rbat, rx, rv1, surf_L, surf_R, analysis, control,
               notes=(), override=None):
    """Complete Rev C robot (all 52 parts).

    rv1     : (pin1-W, W-pin3) ohms
    surf_L/R: SPICE source spec for the reflectance (CTR) drive, e.g. 'DC 0.02'
    analysis: analysis card(s)
    control : list of lines placed inside .control/.endc
    override: {(ref, pin): net} re-wiring for "what-if" variants (documented
              in the deck header), e.g. the pre-555 build with the Q3/Q4
              collectors on VBAT.
    """
    OVERRIDE.clear()
    if override:
        OVERRIDE.update(override)
        notes = list(notes) + ["VARIANT - re-wired pins: " + ", ".join(
            "%s.%s -> %s" % (r, p_, n_) for (r, p_), n_ in override.items())]
    settings = {"RV1": rv1, "RV2": rv2_split(rx)}
    L = header(title, list(notes) + [
        "Battery EMF %.3f V, Rbat %.3f ohm; RV1 %s/%s; RV2 Rx %s / Ry %s" % (
            emf, rbat, eng(rv1[0]), eng(rv1[1]), eng(settings["RV2"][0]), eng(settings["RV2"][1]))])
    L.append("* ---- real parts (refs as in design/circuit.py) ----")
    for block in ("power", "reference", "comparator", "pwm", "left", "right"):
        L.append("* [%s]" % block)
        for ref, p in C.PARTS.items():
            if p["block"] == block:
                L += emit_part(ref, settings)
    L += ["",
          "* ---- simulation-only elements ----",
          "* BT1 (4xAA): EMF in series with internal resistance; BT1- = BATN, BT1+ = VBAT",
          "Vemf BT_EMF BATN DC %s" % eng(emf),
          "Rbat BT_EMF VBAT %s" % eng(rbat),
          "* SW1 closed: modelled as a 0 V source (also measures total battery current)",
          "VSW1 BATN 0 DC 0",
          "* Surface reflectance seen by each TCRT5000 (volts = CTR in A/A)",
          surf_src("Vsurf_L", surf_L),
          surf_src("Vsurf_R", surf_R),
          "* Off-state leakage of the TIP31C collectors.  Without a DC path the motor",
          "* loop (M, C6/C7, D5/D6 and VM) floats while the PWM is low and SPICE parks",
          "* it at an arbitrary level (VM up to ~9 V).  ~60 uA is negligible next to",
          "* the 0.25 A motor current but makes the off-phase level determinate.",
          "RLK_L_SIM MOT_L 0 %s" % eng(R_LEAK_SIM),
          "RLK_R_SIM MOT_R 0 %s" % eng(R_LEAK_SIM),
          "",
          ".options method=gear reltol=1e-4 abstol=1e-11 vntol=1e-6 itl4=100",
          analysis,
          ".control",
          "set wr_singlescale", "set wr_vecnames", "option numdgt=7"]
    L += control
    L += [".endc", ".end", ""]
    OVERRIDE.clear()
    return "\n".join(L)


# ---------------------------------------------------------------------------
# reduced single-channel deck (left channel): sensor -> comparator -> driver
# ---------------------------------------------------------------------------
LEFT_CHAIN = ["U4", "R1", "R3", "R21", "R5", "R7", "R22", "R11", "Q3",
              "R13", "R23", "R15", "Q5", "R9", "RV1", "R10", "C9"]


def channel_deck(title, vl, vpwm, vm, emf_motor, rv1, surf_L, analysis, control,
                 values=None, models=None, vref_force=None, notes=(), emf_spec=None,
                 extra=()):
    """Left channel only, with ideal boundary sources.

    vl, vpwm, vm : rail voltages taken from the full-robot operating point
    emf_motor    : motor back-EMF during the on-phase (motor = 7 ohm + EMF)
    values       : {ref: ohms} overrides (Monte Carlo)
    models       : {ref: model-name} overrides (Monte Carlo beta)
    vref_force   : if given, VREF is driven by an ideal source (Monte Carlo
                   'set error' study: the pot is trimmed with a meter)
    """
    values = values or {}
    models = models or {}
    settings = {"RV1": rv1}
    L = header(title, list(notes) + ["Reduced deck: left channel only (U2 half B)."])
    L.append("* ---- real parts (refs as in design/circuit.py) ----")
    for ref in LEFT_CHAIN:
        if vref_force is not None and ref in ("R9", "RV1", "R10"):
            continue
        lines = emit_part(ref, settings)
        if ref in values:
            f = lines[0].split()
            f[3] = eng(values[ref])
            lines = [" ".join(f)]
        if ref in models:
            f = lines[0].split()
            f[4] = models[ref]
            lines = [" ".join(f)]
        L += lines
    L += emit_part("U2", settings, lm358_halves=("B",))
    rmot = v("motor_r")
    L += ["",
          "* ---- simulation-only boundary elements ----",
          "VL_SIM VL 0 DC %s        ; logic rail (from full-robot op)" % eng(vl),
          "VPWM_SIM PWM 0 DC %s     ; 555 output high (on-phase)" % eng(vpwm),
          "VM_SIM VM 0 DC %s        ; motor rail after D8" % eng(vm),
          "RMOT_SIM VM MOTW_SIM %s  ; M1 winding resistance" % eng(rmot),
          "VEMF_SIM MOTW_SIM MOT_L %s ; M1 back-EMF (on-phase)" % (
              emf_spec or "DC " + eng(emf_motor)),
          surf_src("Vsurf_L", surf_L)]
    if vref_force is not None:
        L.append("VREF_SIM VREF 0 DC %s   ; VREF trimmed with the meter" % eng(vref_force))
    L += list(extra)
    L += ["",
          ".options method=gear reltol=1e-4 abstol=1e-11 vntol=1e-6",
          analysis, ".control", "set wr_singlescale", "set wr_vecnames", "option numdgt=7"]
    L += control
    L += [".endc", ".end", ""]
    return "\n".join(L)


def mc_models(bf_pn2222, bf_tip31):
    """Extra .model cards with a modified BF (appended to a deck)."""
    return [".model PN2222_MC NPN(IS=14.3f BF=%s VAF=74 IKF=0.28 RB=10 RC=1 ISE=14f NE=1.3 "
            "CJE=22p CJC=7p TF=0.4n TR=46n)" % eng(bf_pn2222),
            ".model TIP31C_MC NPN(IS=1p BF=%s VAF=100 IKF=1.5 RB=1.5 RC=0.15 RE=0.05 BR=4 "
            "CJE=150p CJC=60p TF=10n TR=1u)" % eng(bf_tip31)]


def write_deck(name, text, directory=DECK_DIR):
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, name)
    with open(path, "w") as f:
        f.write(text.replace("<this file>", name))
    return path


if __name__ == "__main__":
    # Quick self-check: emit a nominal full-robot op deck.
    rv1 = rv1_split(v("vref_set"), 5.56)
    d = robot_deck("Rev C robot - nominal operating point", v("bat_emf_fresh"), v("bat_r_fresh"),
                   v("pwm_rx_nominal"), rv1, "DC %g" % v("ctr_white"), "DC %g" % v("ctr_white"),
                   ".tran 20u 50m uic", ["run", "print V(VL) V(VREF)"])
    print(d)
