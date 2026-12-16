#!/usr/bin/env python3
"""
analysis/calculations.py - independent hand calculations for the Rev C robot.

No SPICE.  Every input comes from design/parameters.py (or, where a value is
missing there, from the LOCAL table below, which is tagged the same way and
reported in the output so it can be promoted into parameters.py).

Outputs
  analysis/calculations.json        {key: {value, unit, desc, section}}
  docs/design/calculations.md       formula -> numbers -> result, GitHub math

Run:  python3 analysis/calculations.py
"""

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(ROOT, "design"))

from parameters import P, v  # noqa: E402

# ---------------------------------------------------------------------------
# Inputs that are not (yet) in design/parameters.py.  Same tagging scheme.
# ---------------------------------------------------------------------------
LOCAL = {
    "vf_1n4148_timing": (0.45, "V", "datasheet",
                         "1N4148 forward drop at the 555 timing current (~50 uA; "
                         "datasheet VF-IF curve ~0.4-0.5 V)"),
    "vce_sat_tip31": (0.10, "V", "datasheet",
                      "TIP31C VCE(sat) at ~0.25 A with forced beta ~6-8 (datasheet 1.2 V max is at 3 A)"),
    "vce_sat_555_dis": (0.05, "V", "datasheet", "NE555 discharge transistor saturation at < 0.1 mA"),
    "hfe_pn2222_typ": (200, "", "datasheet", "PN2222A typical hFE at tens of mA (SPICE model BF=200)"),
    "i_lm358_q": (0.7e-3, "A", "datasheet", "LM358 supply current, both halves, no load (0.7 mA typ at 5 V)"),
    "i_555_q": (3e-3, "A", "datasheet", "NE555 supply current at VCC = 5-6 V, output high (3 mA typ)"),
    "bat_capacity": (2.0, "Ah", "estimate", "AA alkaline at low drain; ~1.5 Ah at 0.3-0.5 A continuous"),
    "bat_capacity_hd": (1.5, "Ah", "estimate", "AA alkaline at the robot's ~0.35 A average drain"),
    "ne555_iout_max": (0.2, "A", "datasheet", "NE555 output source/sink rating"),
    "lm358_isource": (20e-3, "A", "datasheet", "LM358 output source current (typ 40 mA, min 20 mA)"),
    "rating_r_250mw": (0.25, "W", "datasheet", "1/4 W resistors"),
    "pd_pn2222_max": (0.625, "W", "datasheet", "PN2222A TO-92 total dissipation at 25 C"),
    "pd_tip31_free_air": (2.0, "W", "datasheet", "TIP31C free-air dissipation at 25 C (40 W with heatsink)"),
    "if_led_max": (60e-3, "A", "datasheet", "TCRT5000 emitter continuous forward current"),
}


def L(key):
    return LOCAL[key][0]


R = {}      # results: key -> dict
SECTIONS = []  # (title, [markdown lines])
_cur = None


def section(title, intro=""):
    global _cur
    _cur = [intro] if intro else []
    SECTIONS.append((title, _cur))


def md(text):
    _cur.append(text)


def res(key, value, unit, desc, formula=None, subst=None, fmt="%.4g"):
    """Record a result and append a formula -> numbers -> result block."""
    R[key] = dict(value=float(value) if not isinstance(value, (int,)) else value,
                  unit=unit, desc=desc, section=SECTIONS[-1][0])
    vs = (fmt % value) + (" " + unit if unit else "")
    if formula:
        _cur.append("**%s**" % desc)
        _cur.append("")
        _cur.append("$$%s$$" % formula)
        if subst:
            _cur.append("$$= %s = \\mathbf{%s}$$" % (subst, vs.replace(" ", "\\,").replace("%", "\\%")))
        else:
            _cur.append("$$= \\mathbf{%s}$$" % vs.replace(" ", "\\,").replace("%", "\\%"))
        _cur.append("")
    return value


def f(x, n=3):
    """Number for substitution strings."""
    if x == 0:
        return "0"
    a = abs(x)
    if a >= 1e4 or a < 1e-3:
        e = int(math.floor(math.log10(a)))
        return "%.*g\\times10^{%d}" % (n, x / 10 ** e, e)
    return "%.*g" % (n, x)


def table(header, rows):
    _cur.append("| " + " | ".join(header) + " |")
    _cur.append("|" + "|".join(["---"] * len(header)) + "|")
    for r in rows:
        _cur.append("| " + " | ".join(str(c) for c in r) + " |")
    _cur.append("")


# ===========================================================================
# Shorthand for inputs
# ===========================================================================
EMF, RBAT = v("bat_emf_fresh"), v("bat_r_fresh")
VF = v("vf_1n4007")
RLED, VFLED = v("r_led"), v("vf_ir_led")
RE, VCES_PT = v("re_load"), v("vce_sat_pt")
R9, RV1, R10 = v("r9"), v("rv1"), v("r10")
RIN, RH = v("r_in"), v("r_hys")
VOH_DROP, VOL = v("lm358_voh_drop"), v("lm358_vol")
RB3, RB5, RPD = v("r_b3"), v("r_b5"), v("r_pd")
VBE3, VBE5 = v("vbe_pn2222"), v("vbe_tip31_on")
B5MIN, B3MIN = v("hfe_tip31_min"), v("hfe_pn2222_min")
RW, LW, CM, RM = v("motor_r"), v("motor_l"), v("motor_cmech"), v("motor_rmech")
RA, RVP, CT = v("r17_ra"), v("rv2"), v("c_t")
RX = v("pwm_rx_nominal")
RY = RVP - RX
VOH555 = v("ne555_voh_drop")
C9 = 100e-9   # C9 value: circuit.py "100n"
C3 = 100e-6   # C3 value: circuit.py "100u"
VD4148 = L("vf_1n4148_timing")
VCES5 = L("vce_sat_tip31")
B3TYP = L("hfe_pn2222_typ")


def ln(x):
    return math.log(x)


# ===========================================================================
# 1. 555 timing (needed first: the duty sets the motor load)
# ===========================================================================
section("1. 555 PWM timing (ideal)",
        "Charge path: VBAT → R17 (Ra) → RV2 pin 1–wiper section $R_x$ → D9 → C10. "
        "Discharge path: C10 → D10 → RV2 wiper–pin 3 section $R_y$ → pin 7. "
        "$R_x + R_y = 100\\,\\text{k}\\Omega$, so the pot moves the duty while the period "
        "stays nearly fixed. Nominal (as-run) setting: $R_x = %.0f\\,\\text{k}\\Omega$." % (RX / 1e3))


def t555(vcc_on, vcc_off, rx, vd=VD4148, vsat=L("vce_sat_555_dis")):
    """Timing with diode drops.  The 555 runs from VBAT, which sags while the motors
    conduct: the high phase charges from Voff/3 to 2Von/3 (supply = Von); the low
    phase discharges from 2Von/3 to Voff/3."""
    ry = RVP - rx
    th = (RA + rx) * CT * ln((vcc_on - vd - vcc_off / 3) / (vcc_on - vd - 2 * vcc_on / 3))
    tl = ry * CT * ln((2 * vcc_on / 3 - vd - vsat) / (vcc_off / 3 - vd - vsat))
    return th, tl


th0 = res("pwm_th_ideal", 0.693 * (RA + RX) * CT * 1e3, "ms", "High time, ideal diodes",
          "t_H = \\ln 2\\,(R_a+R_x)\\,C_t",
          "0.693\\times(%s+%s)\\times%s" % (f(RA), f(RX), f(CT)))
tl0 = res("pwm_tl_ideal", 0.693 * RY * CT * 1e3, "ms", "Low time, ideal diodes",
          "t_L = \\ln 2\\,R_y\\,C_t", "0.693\\times%s\\times%s" % (f(RY), f(CT)))
res("pwm_freq_ideal", 1e3 / (th0 + tl0), "Hz", "Frequency, ideal diodes",
    "f = \\frac{1}{\\ln 2\\,(R_a+R_x+R_y)\\,C_t} = \\frac{1.443}{(R_a+R_{V2})C_t}",
    "\\frac{1.443}{%s\\times%s}" % (f(RA + RVP), f(CT)))
res("pwm_duty_ideal", 100 * (RA + RX) / (RA + RVP), "%", "Duty cycle, ideal diodes",
    "D = \\frac{R_a+R_x}{R_a+R_{V2}}", "\\frac{%s+%s}{%s}" % (f(RA), f(RX), f(RA + RVP)))
md("With the steering-diode drop $V_D$ the capacitor charges towards $V_{CC}-V_D$ and "
   "discharges towards $V_D + V_{sat}$, which stretches both phases. The 555 is powered from "
   "VBAT, which is lower while the motors conduct ($V_{on}$, high phase) than while they are "
   "off ($V_{off}$), so the thresholds move with the load:")
md("")
md("$$t_H = (R_a+R_x)C_t\\ln\\frac{V_{on}-V_D-V_{off}/3}{V_{on}-V_D-2V_{on}/3},\\qquad "
   "t_L = R_yC_t\\ln\\frac{2V_{on}/3-V_D-V_{sat}}{V_{off}/3-V_D-V_{sat}}$$")
md("")

# ===========================================================================
# 2. Supply operating point (fixed point: battery sag <-> motor load)
# ===========================================================================
section("2. Supply, motor operating point and corrected 555 timing (fresh cells, nominal duty)",
        "Low-frequency PWM with $\\tau_e = L/R \\ll T_{off}$: motor current flows only while "
        "the 555 output is high (discontinuous conduction). In steady state the rotor "
        "\"capacitor\" $C_m$ carries no average current, so the friction load "
        "$E/R_m$ equals the average winding current:")
md("$$\\frac{E}{R_m} = D\\,\\frac{V_{on}-E}{R_w}\\;\\Rightarrow\\; E = \\frac{D\\,V_{on}}{D + R_w/R_m}$$")
md("")
md("with $V_{on} = V_{M,on} - V_{CE(sat)}$ and $V_{M,on} = V_{BAT,on} - V_{F(D8)}$. "
   "The battery sags by $R_{bat}$ times the on-phase current. Solved by fixed-point "
   "iteration (inputs: EMF %.2f V, $R_{bat}$ %.1f Ω, $V_F$ %.2f V, $V_{CE(sat)}$ %.2f V)." %
   (EMF, RBAT, VF, VCES5))


def i_led(vl):
    return max(0.0, (vl - VFLED) / RLED)


def operating_point(emf, rbat, duty, vcc_for_555=None):
    vbat_on = vbat_off = emf
    for _ in range(200):
        vl = duty * vbat_on + (1 - duty) * vbat_off - VF
        il = 2 * i_led(vl)
        i_pt = 2 * min((vl - VCES_PT) / RE, 0.02 * i_led(vl))
        voh = vl - VOH_DROP
        # Q3/Q5 chain (see section 6) -> Q3 emitter current per channel
        a = RB3 / (RB5 * (B3TYP + 1))
        ve3 = (voh - VBE3 + a * VBE5) / (1 + a)
        ie3 = max(0.0, (ve3 - VBE5) / RB5)
        i_logic = il + i_pt + L("i_lm358_q") + 2 * ie3 / (B3TYP + 1) + vl / (R9 + RV1 + R10)
        vm_on = vbat_on - VF
        von = vm_on - VCES5
        e = duty * von / (duty + RW / RM)
        im_on = (von - e) / RW
        i_on = 2 * im_on + i_logic + L("i_555_q") + 2 * ie3
        i_off = i_logic + L("i_555_q")
        nb_on = emf - rbat * i_on
        nb_off = emf - rbat * i_off
        if abs(nb_on - vbat_on) < 1e-7 and abs(nb_off - vbat_off) < 1e-7:
            break
        vbat_on = 0.5 * (vbat_on + nb_on)
        vbat_off = 0.5 * (vbat_off + nb_off)
    i_avg = duty * i_on + (1 - duty) * i_off
    return dict(vbat_on=vbat_on, vbat_off=vbat_off, vbat_avg=duty * vbat_on + (1 - duty) * vbat_off,
                vl=vl, vm_on=vm_on, e=e, im_on=im_on, im_avg=duty * im_on, i_on=i_on,
                i_off=i_off, i_avg=i_avg, i_logic=i_logic, ie3=ie3, ve3=ve3, voh=voh)


# 555 VCC = VBAT (pins 8/4).  Iterate duty with the diode-corrected formula.


def solve(rx, emf=EMF, rbat=RBAT):
    d = (RA + rx) / (RA + RVP)
    for _ in range(30):
        o = operating_point(emf, rbat, d)
        a, b = t555(o["vbat_on"], o["vbat_off"], rx)
        d = a / (a + b)
    return o, a, b, d


op, th, tl, duty = solve(RX)
VON, VOFF = op["vbat_on"], op["vbat_off"]
res("pwm_th", th * 1e3, "ms", "High time with diode drops and load-dependent VCC",
    "t_H = (R_a+R_x)C_t\\ln\\frac{V_{on}-V_D-V_{off}/3}{V_{on}-V_D-2V_{on}/3}",
    "%s\\times%s\\times\\ln\\frac{%s-%s-%s}{%s-%s-%s}" % (
        f(RA + RX), f(CT), f(VON), f(VD4148), f(VOFF / 3), f(VON), f(VD4148), f(2 * VON / 3)))
res("pwm_tl", tl * 1e3, "ms", "Low time with diode drops and load-dependent VCC",
    "t_L = R_yC_t\\ln\\frac{2V_{on}/3-V_D-V_{sat}}{V_{off}/3-V_D-V_{sat}}",
    "%s\\times%s\\times\\ln\\frac{%s-%s-%s}{%s-%s-%s}" % (
        f(RY), f(CT), f(2 * VON / 3), f(VD4148), f(L("vce_sat_555_dis")),
        f(VOFF / 3), f(VD4148), f(L("vce_sat_555_dis"))))
res("pwm_freq", 1 / (th + tl), "Hz", "PWM frequency with diode drops",
    "f = 1/(t_H+t_L)", "1/(%s+%s)\\,\\text{ms}" % (f(th * 1e3), f(tl * 1e3)))
res("pwm_duty", 100 * duty, "%", "PWM duty with diode drops", "D = t_H/(t_H+t_L)",
    "%s/%s" % (f(th * 1e3), f((th + tl) * 1e3)))
md("$V_{on}$ = %.2f V and $V_{off}$ = %.2f V come from the supply solution in section 2 "
   "(solved together with the duty)." % (VON, VOFF))
md("")

rows = []
CALC_PWM_SWEEP = []
for rx in (5e3, 15e3, 25e3, 35e3, 50e3, 59e3, 65e3, 75e3, 85e3, 95e3):
    o_, a, b, d_ = solve(rx)
    rows.append(("%.0f k" % (rx / 1e3), "%.1f" % (100 * (RA + rx) / (RA + RVP)),
                 "%.1f" % (100 * d_), "%.1f" % (1 / (a + b)), "%.2f / %.2f" % (o_["vbat_on"], o_["vbat_off"])))
    CALC_PWM_SWEEP.append((rx, 100 * d_, 1 / (a + b)))
md("Pot sweep (each row re-solves the supply, because the motor load changes with duty):")
md("")
table(["$R_x$", "D ideal (%)", "D with diodes (%)", "f with diodes (Hz)", "$V_{on}$ / $V_{off}$ (V)"], rows)

res("vbat_on", op["vbat_on"], "V", "VBAT while the motors conduct (555 high)")
res("vbat_off", op["vbat_off"], "V", "VBAT while the 555 output is low")
res("vbat_avg", op["vbat_avg"], "V", "VBAT, time average (what a DC meter shows)",
    "\\overline{V_{BAT}} = D\\,V_{BAT,on} + (1-D)\\,V_{BAT,off}",
    "%s\\times%s + %s\\times%s" % (f(duty), f(op["vbat_on"]), f(1 - duty), f(op["vbat_off"])))
res("vl", op["vl"], "V", "Logic rail VL (follows VBAT − V_F(D7))",
    "V_L \\approx \\overline{V_{BAT}} - V_{F(D7)}", "%s - %s" % (f(op["vbat_avg"]), f(VF)))
res("vm_on", op["vm_on"], "V", "Motor rail VM during the on-phase",
    "V_{M,on} = V_{BAT,on} - V_{F(D8)}", "%s - %s" % (f(op["vbat_on"]), f(VF)))
res("motor_emf", op["e"], "V", "Motor back-EMF (speed) at nominal duty",
    "E = \\frac{D\\,(V_{M,on}-V_{CE(sat)})}{D+R_w/R_m}",
    "\\frac{%s\\times(%s-%s)}{%s+%s/%s}" % (f(duty), f(op["vm_on"]), f(VCES5), f(duty), f(RW), f(RM)))
res("motor_i_on", op["im_on"], "A", "Motor current during the on-phase",
    "I_{on} = \\frac{V_{M,on}-V_{CE(sat)}-E}{R_w}",
    "\\frac{%s-%s-%s}{%s}" % (f(op["vm_on"]), f(VCES5), f(op["e"]), f(RW)))
res("motor_i_avg", op["im_avg"], "A", "Motor current, average (per motor)",
    "\\overline{I_m} = D\\,I_{on} = E/R_m", "%s\\times%s" % (f(duty), f(op["im_on"])))
e100 = (op["vm_on"] - VCES5) / (1 + RW / RM)
res("speed_rel_100", 100 * op["e"] / e100, "%", "Speed at nominal duty relative to 100 % duty",
    "\\frac{E(D)}{E(1)} = \\frac{D\\,(1+R_w/R_m)}{D+R_w/R_m}",
    "\\frac{%s\\times%s}{%s}" % (f(duty), f(1 + RW / RM), f(duty + RW / RM)))
md("Because the current is discontinuous, speed is **not** proportional to duty: "
   "above ~50 % duty the wheels run close to full speed, and the pot mainly acts at low settings. "
   "(With continuous conduction, $f \\gg 1/\\tau_e \\approx 3.5$ kHz, speed would scale with $D$.)")
md("")
res("ibat_on", op["i_on"], "A", "Battery current, on-phase (both motors)")
res("ibat_avg", op["i_avg"], "A", "Battery current, average (both motors running)",
    "\\overline{I_{BAT}} = D\\,I_{on} + (1-D)\\,I_{off}",
    "%s\\times%s + %s\\times%s" % (f(duty), f(op["i_on"]), f(1 - duty), f(op["i_off"])))
res("i_logic", op["i_logic"], "A", "Logic-rail current (LEDs, phototransistors, LM358, Q3 bases, VREF divider)")

VL = op["vl"]

# ===========================================================================
# 3. Sensor
# ===========================================================================
section("3. TCRT5000 sensor",
        "IR LED from VL through $R_1$ = %d Ω; phototransistor collector on VL, emitter load "
        "$R_E$ = %.0f kΩ (two 10 k in series)." % (RLED, RE / 1e3))
rows = []
for vl_ in (4.0, 4.5, 5.0, VL, 6.0):
    il_ = i_led(vl_)
    rows.append(("%.2f" % vl_, "%.1f" % (il_ * 1e3), "%.1f" % (il_ * VFLED * 1e3),
                 "%.1f" % (il_ ** 2 * RLED * 1e3)))
iled = res("i_led", i_led(VL), "A", "IR LED current at the running VL",
           "I_{LED} = \\frac{V_L - V_F}{R_1}", "\\frac{%s-%s}{%s}" % (f(VL), f(VFLED), f(RLED)))
table(["VL (V)", "I_LED (mA)", "P_LED (mW)", "P_R1 (mW)"], rows)
md("All well inside the TCRT5000 emitter rating (%d mA) and the 1/4 W resistor rating." %
   (L("if_led_max") * 1e3))
md("")
isat = res("i_pt_sat", (VL - VCES_PT) / RE, "A", "Photocurrent that saturates the 20 k load",
           "I_{sat} = \\frac{V_L - V_{CE(sat)}}{R_E}", "\\frac{%s-%s}{%s}" % (f(VL), f(VCES_PT), f(RE)))
res("ctr_sat", isat / iled, "A/A", "Surface CTR that saturates the sensor",
    "CTR_{sat} = I_{sat}/I_{LED}", "%s/%s" % (f(isat), f(iled)))
res("vsens_white", min(v("ctr_white") * iled * RE, VL - VCES_PT), "V",
    "Sensor over white (estimated CTR %.3g → saturated)" % v("ctr_white"),
    "V_{s} = \\min(CTR\\,I_{LED}R_E,\\;V_L - V_{CE(sat)})",
    "\\min(%s,\\;%s)" % (f(v("ctr_white") * iled * RE), f(VL - VCES_PT)))
vs_tape = res("vsens_tape_open", v("ctr_black") * iled * RE, "V",
              "Sensor over tape, unloaded (estimated CTR %.3g)" % v("ctr_black"),
              "V_{s0} = CTR\\,I_{LED}R_E", "%s\\times%s\\times%s" % (f(v("ctr_black")), f(iled), f(RE)))
res("ic_test_scaled", v("tcrt_ic_test") * iled / 10e-3, "A",
    "Datasheet IC (1 mA at 10 mA, 12 mm mirror) scaled to I_LED - a mirror, not paper")
md("The datasheet test (mirror, 12 mm) implies a mirror CTR of ~%.2f; white board at 3 mm "
   "(near the 2.5 mm peak) is assumed at %.2f, comfortably above $CTR_{sat}$." % (
       v("tcrt_ic_test") / 10e-3, v("ctr_white")))
md("")

# ===========================================================================
# 4. Reference
# ===========================================================================
section("4. Threshold reference VREF",
        "$R_9$ = 10 k, RV1 = B100K, $R_{10}$ = 2 k across VL; $x$ = RV1 resistance "
        "from wiper to pin 3 (the low side).")
x = v("vref_set") / VL * (R9 + RV1 + R10) - R10
res("rv1_low", x, "ohm", "RV1 wiper-to-pin-3 resistance for VREF = %.2f V" % v("vref_set"),
    "x = V_{REF}\\frac{R_9+R_{V1}+R_{10}}{V_L} - R_{10}",
    "%s\\times\\frac{%s}{%s} - %s" % (f(v("vref_set")), f(R9 + RV1 + R10), f(VL), f(R10)), fmt="%.0f")
res("vref_ratio", v("vref_set") / VL, "", "VREF / VL (ratiometric: tracks the battery)")
res("vref_min", VL * R10 / (R9 + RV1 + R10), "V", "VREF range, minimum",
    "V_{REF,min} = V_L\\frac{R_{10}}{R_9+R_{V1}+R_{10}}", "%s\\times\\frac{%s}{%s}" % (
        f(VL), f(R10), f(R9 + RV1 + R10)))
res("vref_max", VL * (R10 + RV1) / (R9 + RV1 + R10), "V", "VREF range, maximum",
    "V_{REF,max} = V_L\\frac{R_{10}+R_{V1}}{R_9+R_{V1}+R_{10}}", "%s\\times\\frac{%s}{%s}" % (
        f(VL), f(R10 + RV1), f(R9 + RV1 + R10)))
rth = (R9 + RV1 - x) * (x + R10) / (R9 + RV1 + R10)
res("vref_rth", rth, "ohm", "Thevenin resistance at the wiper",
    "R_{th} = (R_9 + R_{V1} - x)\\,\\|\\,(x + R_{10})", "%s\\,\\|\\,%s" % (f(R9 + RV1 - x), f(x + R10)),
    fmt="%.0f")
fc9 = res("c9_fc", 1 / (2 * math.pi * rth * C9), "Hz", "C9 filter corner",
          "f_c = \\frac{1}{2\\pi R_{th} C_9}", "\\frac{1}{2\\pi\\times%s\\times%s}" % (f(rth), f(C9)))
fp = R["pwm_freq"]["value"]
res("c9_atten_pwm", 1 / math.sqrt(1 + (fp / fc9) ** 2), "", "C9 attenuation of VL ripple at the PWM frequency",
    "|H| = 1/\\sqrt{1+(f_{PWM}/f_c)^2}", "1/\\sqrt{1+(%s/%s)^2}" % (f(fp), f(fc9)))
md("**Historical cross-check (2026-12-12, old 10 k pot + 10 k/2 k).** The measured range "
   "0.50–3.08 V implies")
md("")
vl_from_min = 0.50 * (R9 + 10e3 + R10) / R10
vl_from_max = 3.08 * (R9 + 10e3 + R10) / (R10 + 10e3)
res("hist_vl_from_vref_min", vl_from_min, "V", "VL implied by VREF_min = 0.50 V (old 10 k pot)",
    "V_L = V_{REF,min}\\frac{R_9+R_{pot}+R_{10}}{R_{10}}", "0.50\\times\\frac{22\\text{k}}{2\\text{k}}")
res("hist_vl_from_vref_max", vl_from_max, "V", "VL implied by VREF_max = 3.08 V (old 10 k pot)",
    "V_L = V_{REF,max}\\frac{R_9+R_{pot}+R_{10}}{R_{pot}+R_{10}}", "3.08\\times\\frac{22\\text{k}}{12\\text{k}}")
md("Both agree with the 5.5 V measured on LM358 pin 8 (M04) within meter and resistor tolerance "
   "(the 5 %% resistors alone allow ±%.2f V)." % (0.05 * 5.5 * 1.4))
md("")

# ===========================================================================
# 5. Comparator with hysteresis
# ===========================================================================
section("5. Comparator trip points and margins",
        "The phototransistor is a current source, so the sensor's Thevenin source is "
        "$V_{s0} = I_{ph}R_E$ behind $R_E$. With $R_s = R_E + R_5$ and $R_h = R_7+R_{22}$, the "
        "+ input is $V_+ = (V_{s0}R_h + V_{out}R_s)/(R_s+R_h)$. Trip when $V_+ = V_{REF}$:")
RS = RE + RIN
voh = VL - VOH_DROP
vref = v("vref_set")
res("rs", RS, "ohm", "Source resistance R_E + R_5", fmt="%.0f")
res("voh", voh, "V", "LM358 output high", "V_{OH} = V_L - %.2f" % v("lm358_voh_drop"), "%s - %.2f" % (f(VL), v("lm358_voh_drop")))
vr = res("v_rise", vref * (1 + RS / RH) - VOL * RS / RH, "V",
         "Rising trip (tape → white), unloaded sensor voltage",
         "V_{rise} = V_{REF}\\left(1+\\frac{R_s}{R_h}\\right) - V_{OL}\\frac{R_s}{R_h}",
         "%s\\times%s - %s\\times%s" % (f(vref), f(1 + RS / RH), f(VOL), f(RS / RH)))
vfall = res("v_fall", vref * (1 + RS / RH) - voh * RS / RH, "V",
            "Falling trip (white → tape), unloaded sensor voltage",
            "V_{fall} = V_{REF}\\left(1+\\frac{R_s}{R_h}\\right) - V_{OH}\\frac{R_s}{R_h}",
            "%s\\times%s - %s\\times%s" % (f(vref), f(1 + RS / RH), f(voh), f(RS / RH)))
res("v_hyst", vr - vfall, "V", "Hysteresis width",
    "\\Delta V = (V_{OH}-V_{OL})\\frac{R_s}{R_h}", "(%s-%s)\\times%s" % (f(voh), f(VOL), f(RS / RH)))
res("v_rise_node", vref + (vref - VOL) * RIN / RH, "V",
    "Rising trip as read on the sensor node (row 15/25)",
    "V_{node,rise} = V_{REF} + (V_{REF}-V_{OL})\\frac{R_5}{R_h}",
    "%s + (%s-%s)\\times%s" % (f(vref), f(vref), f(VOL), f(RIN / RH)))
res("v_fall_node", vref - (voh - vref) * RIN / RH, "V",
    "Falling trip as read on the sensor node",
    "V_{node,fall} = V_{REF} - (V_{OH}-V_{REF})\\frac{R_5}{R_h}",
    "%s - (%s-%s)\\times%s" % (f(vref), f(voh), f(vref), f(RIN / RH)))
cw = res("ctr_white_min", vr / RE / iled, "A/A", "Minimum surface CTR that reads white",
         "CTR_{white,min} = \\frac{V_{rise}}{R_E\\,I_{LED}}", "\\frac{%s}{%s\\times%s}" % (f(vr), f(RE), f(iled)))
ct = res("ctr_tape_max", vfall / RE / iled, "A/A", "Maximum surface CTR that still reads tape",
         "CTR_{tape,max} = \\frac{V_{fall}}{R_E\\,I_{LED}}", "\\frac{%s}{%s\\times%s}" % (f(vfall), f(RE), f(iled)))
res("margin_white_ctr", v("ctr_white") / cw, "x", "White margin: assumed CTR / CTR_white_min")
res("margin_tape_ctr", ct / v("ctr_black"), "x", "Tape margin: CTR_tape_max / assumed CTR")
res("margin_white_v", (VL - VCES_PT) - vr, "V", "White margin in volts (saturated sensor − V_rise)",
    "M_w = (V_L - V_{CE(sat)}) - V_{rise}", "%s - %s" % (f(VL - VCES_PT), f(vr)))
res("margin_tape_v", vfall - vs_tape, "V", "Tape margin in volts (V_fall − tape reading)",
    "M_t = V_{fall} - V_{s0,tape}", "%s - %s" % (f(vfall), f(vs_tape)))
md("**Robustness reading.** The robot followed the replica track in the recorded run, which implies the real tape CTR is below "
   "$CTR_{tape,max}$ and the real white CTR above $CTR_{white,min}$ on that surface. The two estimates "
   "(0.02 and 0.001) sit %.1f× and %.1f× away from those limits." % (
       v("ctr_white") / cw, ct / v("ctr_black")))
md("")
# LM358 common-mode
vin_w = ((VL - VCES_PT) * RH + voh * RIN) / (RIN + RH)
cm = VL - v("lm358_cm_headroom")
res("lm358_vin_white", vin_w, "V", "LM358 + input over white (output high)",
    "V_+ = \\frac{V_{s}R_h + V_{OH}R_5}{R_5+R_h}",
    "\\frac{%s\\times%s + %s\\times%s}{%s}" % (f(VL - VCES_PT), f(RH), f(voh), f(RIN), f(RIN + RH)))
res("lm358_cm_max", cm, "V", "LM358 common-mode limit", "V_{CM,max} = V_L - 1.5", "%s - 1.5" % f(VL))
res("lm358_cm_excess", vin_w - cm, "V", "Amount the + input exceeds the common-mode range over white")
md("**Flag:** over white the + input sits %.2f V above the LM358's specified common-mode "
   "range. The inverting input (VREF ≈ 1.5 V) stays inside it, the input stage is not damaged "
   "(inputs tolerate up to 32 V). TI's LM358 datasheet (Input Common-Mode Range) states that the "
   "output phase is correct as long as at least one input is within the valid range, and TI "
   "application note SLOA277 confirms that in comparator use the other input may sit above it; "
   "VREF always does, so the output correctly goes high. The behavioural SPICE model does not "
   "model the common-mode limit. Lowering $R_E$ to 10 k would bring the white level back inside "
   "the range with margin." % (vin_w - cm))
md("")

# ===========================================================================
# 6. Driver chain
# ===========================================================================
section("6. Motor driver chain (LM358 → PN2222A → TIP31C)",
        "Q3 is an emitter follower fed by the LM358 through $R_{11}$; its collector is the "
        "555 output. $R_{13}\\|R_{23}$ = 50 Ω feeds the TIP31C base; $R_{15}$ = 470 Ω pulls it down.")
a_t = RB3 / (RB5 * (B3TYP + 1))
a_m = RB3 / (RB5 * (B3MIN + 1))
ve3 = (voh - VBE3 + a_t * VBE5) / (1 + a_t)
ve3m = (voh - VBE3 + a_m * VBE5) / (1 + a_m)
res("ve3", ve3, "V", "Q3 emitter voltage (β = %d)" % B3TYP,
    "V_{E3} = \\frac{V_{OH} - V_{BE3} + \\frac{R_{11}}{R_{b5}(\\beta_3+1)}V_{BE5}}{1+\\frac{R_{11}}{R_{b5}(\\beta_3+1)}}",
    "\\frac{%s - %s + %s\\times%s}{1+%s}" % (f(voh), f(VBE3), f(a_t), f(VBE5), f(a_t)))
ie3 = (ve3 - VBE5) / RB5
ib5 = res("q5_ib", ie3 - VBE5 / RPD, "A", "TIP31C base current (β3 = %d)" % B3TYP,
          "I_{B5} = \\frac{V_{E3}-V_{BE5}}{R_{b5}} - \\frac{V_{BE5}}{R_{15}}",
          "\\frac{%s-%s}{%s} - \\frac{%s}{%s}" % (f(ve3), f(VBE5), f(RB5), f(VBE5), f(RPD)))
ib5m = res("q5_ib_min_beta", (ve3m - VBE5) / RB5 - VBE5 / RPD, "A",
           "TIP31C base current with PN2222A at β_min = %d" % B3MIN)
res("q3_ib", ie3 / (B3TYP + 1), "A", "LM358 output current into Q3 base",
    "I_{B3} = I_{E3}/(\\beta_3+1)", "%s/%s" % (f(ie3), f(B3TYP + 1)))
i_oth = op["i_logic"] + L("i_555_q") + 2 * ie3   # everything except the motors


def vbat_stall(rb):
    """Both motors stalled (start-up): V = EMF - Rb(2(V - V_F - V_CE)/R_w + I_other)."""
    return (EMF + rb * (2 * (VF + VCES5) / RW - i_oth)) / (1 + 2 * rb / RW)



i_run = op["im_on"]
vbat_st = vbat_stall(RBAT)
i_start = (vbat_st - VF - VCES5) / RW
res("vbat_start_dip", vbat_st, "V", "VBAT with both motors stalled (start-up)",
    "V_{BAT,stall} = \\frac{EMF + R_{bat}\\left(2\\frac{V_F+V_{CE(sat)}}{R_w} - I_{other}\\right)}{1+2R_{bat}/R_w}",
    "\\frac{%s + %s\\times(2\\times%s/%s - %s)}{1+2\\times%s/%s}" % (
        f(EMF), f(RBAT), f(VF + VCES5), f(RW), f(i_oth), f(RBAT), f(RW)))
res("motor_i_start", i_start, "A", "Motor start (stall) current per motor, incl. battery sag",
    "I_{start} = \\frac{V_{BAT,stall}-V_F-V_{CE(sat)}}{R_w}", "\\frac{%s-%s-%s}{%s}" % (
        f(vbat_st), f(VF), f(VCES5), f(RW)))
res("beta_forced_run", i_run / ib5, "", "TIP31C forced β while running",
    "\\beta_F = I_{C}/I_{B5}", "%s/%s" % (f(i_run), f(ib5)))
res("beta_forced_start", i_start / ib5, "", "TIP31C forced β at start-up",
    "\\beta_F = I_{start}/I_{B5}", "%s/%s" % (f(i_start), f(ib5)))
md("Both are below the TIP31C's minimum β of %d, so Q5 saturates even at start-up — "
   "with the least margin (×%.1f) at the start-up current, and less with a low-β PN2222A "
   "($I_{B5}$ = %.1f mA)." % (B5MIN, B5MIN / (i_start / ib5), ib5m * 1e3))
md("")
vpwm = op["vbat_on"] - VOH555
pq3 = (vpwm - ve3) * ie3
res("q3_vce", vpwm - ve3, "V", "Q3 VCE in the on-phase (555 high = VBAT − 1.7 V)",
    "V_{CE3} = (V_{BAT,on} - 1.7) - V_{E3}", "%s - %s" % (f(vpwm), f(ve3)))
res("q3_p_on", pq3, "W", "Q3 dissipation, on-phase", "P_{Q3} = V_{CE3}\\,I_{E3}",
    "%s\\times%s" % (f(vpwm - ve3), f(ie3)))
res("q3_p_avg", pq3 * duty, "W", "Q3 dissipation, average", "\\overline{P_{Q3}} = D\\,P_{Q3}",
    "%s\\times%s" % (f(duty), f(pq3)))
p5 = VCES5 * i_run + VBE5 * ib5
res("q5_p_avg", duty * p5, "W", "TIP31C dissipation, average",
    "\\overline{P_{Q5}} = D\\,(V_{CE(sat)}I_C + V_{BE}I_B)",
    "%s\\times(%s\\times%s + %s\\times%s)" % (f(duty), f(VCES5), f(i_run), f(VBE5), f(ib5)))
res("r13_p_on", (ie3 / 2) ** 2 * 2 * RB5, "W", "Dissipation in each 100 Ω base resistor, on-phase",
    "P = (I_{E3}/2)^2\\times100", "(%s)^2\\times100" % f(ie3 / 2))
res("i555_out", 2 * ie3, "A", "555 output current (both Q3 collectors)",
    "I_{555} = 2I_{C3}", "2\\times%s" % f(ie3))
md("Well inside the NE555's %.0f mA rating. Off-phase: with pin 3 low, Q3's base–collector "
   "junction conducts from the LM358 through $R_{11}$ into pin 3:" % (L("ne555_iout_max") * 1e3))
md("")
res("lm358_i_offphase", (voh - VBE3 - 0.1) / RB3, "A", "LM358 output current while the 555 is low",
    "I = \\frac{V_{OH} - V_{BC3} - V_{OL,555}}{R_{11}}", "\\frac{%s - %s - 0.1}{%s}" % (f(voh), f(VBE3), f(RB3)))

# ===========================================================================
# 7. Flyback and time constants
# ===========================================================================
section("7. Flyback clamp and time constants")
res("flyback_clamp", op["vm_on"] + VF, "V", "Collector clamp at turn-off",
    "V_{C,peak} \\approx V_M + V_{F(D5)}", "%s + %s" % (f(op["vm_on"]), f(VF)))
res("flyback_energy", 0.5 * LW * i_run ** 2, "J", "Inductive energy per turn-off",
    "W = \\tfrac12 L I_{on}^2", "0.5\\times%s\\times%s^2" % (f(LW), f(i_run)))
res("flyback_p_d5", 0.5 * LW * i_run ** 2 * fp, "W", "Average power into D5 from flyback",
    "P = W f_{PWM}", "%s\\times%s" % (f(0.5 * LW * i_run ** 2), f(fp)))
te = res("tau_e", LW / RW * 1e3, "ms", "Electrical time constant",
         "\\tau_e = L/R_w", "%s/%s" % (f(LW), f(RW)))
res("t_pwm", 1e3 / fp, "ms", "PWM period", "T = 1/f", "1/%s" % f(fp))
res("t_off", tl * 1e3, "ms", "PWM off-time")
tm = res("tau_m", CM * (RW * RM / (RW + RM)) * 1e3, "ms", "Mechanical time constant (motor on)",
         "\\tau_m = C_m\\,(R_w\\|R_m)", "%s\\times%s" % (f(CM), f(RW * RM / (RW + RM))))
res("tau_m_coast", CM * RM * 1e3, "ms", "Mechanical time constant while coasting",
    "\\tau_{m,coast} = C_m R_m", "%s\\times%s" % (f(CM), f(RM)))
md("$\\tau_e$ (%.2f ms) ≪ $t_{off}$ (%.1f ms): the winding current falls to zero every cycle "
   "(discontinuous). $\\tau_m$ (%.0f ms) ≫ $T$ (%.1f ms): speed ripple is small, so the "
   "wheels see the average drive." % (te, tl * 1e3, tm, 1e3 / fp))
md("")

# ===========================================================================
# 8. C3 hold-up and supply dips
# ===========================================================================
section("8. Logic-rail hold-up (C3) and motor-start dip")
i_log = op["i_logic"]
res("c3_droop_rate", i_log / C3, "V/s", "C3 droop rate when D7 is reverse biased",
    "\\frac{dV}{dt} = \\frac{I_{logic}}{C_3}", "\\frac{%s}{%s}" % (f(i_log), f(C3)))
res("c3_hold_0p5v", C3 * 0.5 / i_log * 1e3, "ms", "Time C3 holds VL within 0.5 V",
    "t = \\frac{C_3\\,\\Delta V}{I_{logic}}", "\\frac{%s\\times0.5}{%s}" % (f(C3), f(i_log)))
dv_pwm = RBAT * (op["i_on"] - op["i_off"])
res("vbat_ripple_pwm", dv_pwm, "V", "VBAT step between PWM phases",
    "\\Delta V_{BAT} = R_{bat}(I_{on}-I_{off})", "%s\\times(%s-%s)" % (f(RBAT), f(op["i_on"]), f(op["i_off"])))
md("C3 bridges about %.1f ms, shorter than the %.1f ms on-phase, so VL follows "
   "VBAT − $V_F$ through each on-phase and the VL ripple is roughly the VBAT step above. It "
   "does ride through brush spikes and PWM edges." % (C3 * 0.5 / i_log * 1e3, th * 1e3))
md("")
res("vl_start_dip", vbat_st - VF, "V", "VL during a two-motor start (dip longer than C3 hold-up)",
    "V_{L,min} \\approx V_{BAT,start} - V_F", "%s - %s" % (f(vbat_st), f(VF)))

# ===========================================================================
# 9. Power budget and run time
# ===========================================================================
section("9. Power budget and run time (fresh cells, nominal duty, both motors running)")
rows = [
    ("IR LEDs (2)", 2 * iled, "VL"),
    ("Phototransistors (2, saturated)", 2 * min(isat, v("ctr_white") * iled), "VL"),
    ("LM358 quiescent", L("i_lm358_q"), "VL"),
    ("Q3 base drive (2, avg)", duty * 2 * ie3 / (B3TYP + 1), "VL"),
    ("VREF divider", VL / (R9 + RV1 + R10), "VL"),
    ("NE555 quiescent", L("i_555_q"), "VBAT"),
    ("Q3/TIP31C base current via 555 (2, avg)", duty * 2 * ie3, "VBAT"),
    ("Motors (2, avg)", 2 * op["im_avg"], "VM"),
]
tot = sum(r[1] for r in rows)
table(["Load", "Current (mA)", "From"], [(r[0], "%.2f" % (r[1] * 1e3), r[2]) for r in rows] +
      [("**Total**", "**%.1f**" % (tot * 1e3), "")])
res("i_total_budget", tot, "A", "Total average battery current (budget)")
res("p_total", tot * EMF, "W", "Average power drawn from the cells",
    "P = EMF\\times\\overline{I}", "%s\\times%s" % (f(EMF), f(tot)))
res("p_motors_share", 100 * 2 * op["im_avg"] / tot, "%", "Share of current used by the motors")
res("runtime_h", L("bat_capacity_hd") / tot, "h", "Estimated run time (1.5 Ah effective at this drain)",
    "t = C_{eff}/\\overline{I}", "%s/%s" % (f(L("bat_capacity_hd")), f(tot)))
res("runtime_h_nominal", L("bat_capacity") / tot, "h", "Run time with the nominal 2000 mAh label capacity",
    "t = C/\\overline{I}", "%s/%s" % (f(L("bat_capacity")), f(tot)))

# ===========================================================================
# 10. Measured-data cross checks
# ===========================================================================
section("10. Cross-checks against bench data")
res("lm358_drop_check", 5.5 - 4.4, "V", "LM358 VOH drop implied by M04/M13 (VL 5.5 V with sensors running, VOH 4.4 V)",
    "V_L - V_{OH}", "5.5 - 4.4")
md("Pairing M13 with the light-load VL of M03 (6.18 V, before the sensors were connected) would give 1.78 V; "
   "that is kept as the pessimistic bracket in design/parameters.py. Measuring VOH and VL at the same moment (todo T07) settles it.")
res("pwm_voh_meas_drop", EMF - v("pwm_pin3_swing_meas"), "V",
    "555 pin-3 drop implied by M17 (4.6 V high, assuming VBAT ≈ open-circuit 6.44 V)",
    "V_{BAT} - V_{OH,555}", "%s - %s" % (f(EMF), f(v("pwm_pin3_swing_meas"))))
md("M17 gives a 1.84 V drop, close to the 1.7 V datasheet figure (VBAT was not logged at that moment).")
md("")
# Calibration hint: Rbat that would give the measured 5.3 V
md("**Measured loaded VBAT (M18 = 5.3 V).** Solving $V_{BAT}$ = 5.3 V for $R_{bat}$ with the "
   "average-current model:")
md("")
lo, hi = 0.1, 20.0
for _ in range(60):
    mid = 0.5 * (lo + hi)
    if operating_point(EMF, mid, duty)["vbat_avg"] > v("vbat_loaded_meas"):
        lo = mid
    else:
        hi = mid
res("rbat_for_5p3_avg", mid, "ohm", "Rbat that gives an average 5.3 V at nominal duty (hand model)")
lo, hi = 0.01, 20.0
for _ in range(60):
    mid2 = 0.5 * (lo + hi)
    if vbat_stall(mid2) > v("vbat_loaded_meas"):
        lo = mid2
    else:
        hi = mid2
res("rbat_for_5p3_stall", mid2, "ohm", "Rbat that gives 5.3 V with both motors stalled (start-up)")
md("A fresh 4×AA pack is typically ~0.6–1.2 Ω including holder and switch, so the steady-running fit "
   "is high. Both values are kept as bounding cases. The likelier cause is that the estimated motor "
   "model (7 Ω winding) under-predicts the real TT-motor current; measuring VBAT, VL and motor "
   "current together (todo T04) resolves it. See the simulation calibration (analysis H).")

# ===========================================================================
# write outputs
# ===========================================================================


def write():
    out = {k: dict(value=d["value"], unit=d["unit"], desc=d["desc"]) for k, d in R.items()}
    out["_inputs_not_in_parameters_py"] = {k: dict(value=a, unit=b, source=c, note=n)
                                           for k, (a, b, c, n) in LOCAL.items()}
    with open(os.path.join(HERE, "calculations.json"), "w") as fh:
        json.dump(out, fh, indent=1)
    lines = ["# Hand calculations — Rev C (as built, 2026-12-16)", "",
             "> Generated by `analysis/calculations.py` (no SPICE). Every input comes from "
             "`design/parameters.py`; the few that are not there yet are listed in the last "
             "table with their source tag. Values: `analysis/calculations.json`. "
             "Comparison with simulation and bench data: [calc_vs_sim.md](calc_vs_sim.md).", "",
             "Operating point used throughout: fresh cells (EMF %.2f V, $R_{bat}$ = %.1f Ω), speed pot at "
             "$R_x$ = %.0f kΩ, both sensors over white, VREF set to %.2f V." % (
                 EMF, RBAT, RX / 1e3, v("vref_set")), "", "## Contents", ""]
    for t, _ in SECTIONS:
        anchor = t.lower().replace(" ", "-")
        anchor = "".join(ch for ch in anchor if ch.isalnum() or ch == "-")
        lines.append("- [%s](#%s)" % (t, anchor))
    lines.append("")
    for t, body in SECTIONS:
        lines.append("## " + t)
        lines.append("")
        lines += body
        lines.append("")
    lines += ["## Summary of key results", "",
              "| Key | Value | Unit | Description |", "|---|---|---|---|"]
    for k, d in R.items():
        lines.append("| `%s` | %.4g | %s | %s |" % (k, d["value"], d["unit"], d["desc"]))
    lines += ["", "## Inputs not yet in `design/parameters.py`", "",
              "| Key | Value | Unit | Source | Note |", "|---|---|---|---|---|"]
    for k, (a, b, c, n) in LOCAL.items():
        lines.append("| `%s` | %g | %s | %s | %s |" % (k, a, b, c, n))
    lines.append("")
    path = os.path.join(ROOT, "docs", "design", "calculations.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write("\n".join(lines))


def results():
    return {k: dict(value=d["value"], unit=d["unit"], desc=d["desc"]) for k, d in R.items()}


write()

if __name__ == "__main__":
    for k, d in R.items():
        print("%-24s %12.5g %-5s %s" % (k, d["value"], d["unit"], d["desc"]))
