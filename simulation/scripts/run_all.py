#!/usr/bin/env python3
"""
run_all.py - every simulation analysis for the Rev C robot, end to end.

    python3 simulation/scripts/run_all.py            (about 5 minutes on 2 cores)

Solver options (netlist_gen.py): gear, reltol = 1e-4, abstol = 1e-11, vntol = 1e-6.  The
earlier reltol = 1e-3 produced a spurious ~30-90 V spike on VM during motor start-up
(see eco_vm_cap.py, case as_built_loose).

Builds the decks with netlist_gen.py, runs ngspice 42 in batch mode, and writes
  simulation/decks/*.cir             one self-contained deck per case
  simulation/results/*.csv           tables and decimated traces
  simulation/results/results.json    flat {key: {value, unit, desc}}
  simulation/results/calc_vs_sim.csv hand calculation vs simulation vs bench
  docs/design/calc_vs_sim.md         the same, rendered for GitHub
  media/figures/sim_*.png|svg        figures (200 dpi PNG + SVG)

Analyses
  A  operating points vs battery state (fresh / half / weak / calibrated)
  B  hysteresis loop of one comparator channel
  C  sensor transfer vs surface CTR and the CTR robustness limits
  D  555 PWM vs speed-pot position
  E  motor drive: start-up, speed vs duty, flyback clamp, transistor stress
  F  full robot line crossing (fresh and weak cells) - headline figure
  G  battery-life sweep -> "change cells below X V"
  H  calibration of the pack resistance against the measured 5.3 V
  I  tolerance Monte Carlo
Raw ngspice output goes to simulation/results/raw/ (git-ignored, regenerated).
"""

import csv
import json
import math
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "design"))
sys.path.insert(0, os.path.join(ROOT, "analysis"))

import netlist_gen as N          # noqa: E402
import simplot as S              # noqa: E402
from parameters import P, v      # noqa: E402
import circuit as CIR            # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

SIM = os.path.join(ROOT, "simulation")
DECKS = os.path.join(SIM, "decks")
RES = os.path.join(SIM, "results")
RAW = os.path.join(RES, "raw")
TMP = os.path.join(SIM, ".mc_tmp")
DOCS = os.path.join(ROOT, "docs", "design")
WORKERS = 2

RESULTS = {}
T0 = time.time()


def log(msg):
    print("[%6.1f s] %s" % (time.time() - T0, msg), flush=True)


def put(key, value, unit, desc):
    if isinstance(value, (np.floating, np.integer)):
        value = value.item()
    if isinstance(value, float):
        value = float("%.6g" % value)
    RESULTS[key] = dict(value=value, unit=unit, desc=desc)


def pv(ref):
    return N.part_value(ref)


R_LED = pv("R1")
R_E = pv("R3") + pv("R21")
R_IN = pv("R5")
R_H = pv("R7") + pv("R22")
R_W = v("motor_r")
EST_WHITE, EST_TAPE = v("ctr_white"), v("ctr_black")

# ---------------------------------------------------------------------------
# ngspice plumbing
# ---------------------------------------------------------------------------
VEC_ROBOT = ["v(vbat)", "v(vl)", "v(vm)", "v(vref)", "v(sens_l)", "v(sens_r)", "v(inp_l)",
             "v(inp_r)", "v(out_l)", "v(out_r)", "v(pwm)", "v(thr)", "v(mot_l)", "v(mot_r)",
             "v(spd_l)", "v(spd_r)", "v(e3_l)", "v(b3_l)", "v(b5_l)", "v(led_l)", "v(led_r)",
             "v(xm1.x)", "v(xm1.y)", "v(xm2.x)", "v(xm2.y)", "@q5[ic]", "@q5[ib]",
             "@q6[ic]", "@q6[ib]", "@q3[ic]", "@q3[ib]", "@d5[id]", "i(vsw1)"]
VEC_CH = ["v(vl)", "v(vref)", "v(sens_l)", "v(inp_l)", "v(out_l)", "v(led_l)", "v(e3_l)",
          "v(b5_l)", "v(mot_l)", "@q5[ib]", "@q5[ic]", "@q3[ib]"]


def control(datfile, vecs):
    return ["save time " + " ".join(vecs), "run", "wrdata %s %s" % (datfile, " ".join(vecs))]


def key_of(name):
    n = name.lower()
    if n.startswith("v(") and n.endswith(")"):
        return n[2:-1]
    if n.startswith("i(") and n.endswith(")"):
        return "i_" + n[2:-1]
    if n.startswith("@"):
        return n[1:].replace("[", "_").replace("]", "")
    return n


class Run(dict):
    """Loaded ngspice wrdata file: dict of arrays + helpers."""

    def __init__(self, path):
        super().__init__()
        with open(path) as fh:
            names = fh.readline().split()
        data = np.loadtxt(path, skiprows=1)
        for i, n in enumerate(names):
            self[key_of(n)] = data[:, i]
        self.t = self["time"]
        if "xm1.x" in self:
            self["imot_l"] = (self["xm1.x"] - self["xm1.y"]) / R_W
            self["imot_r"] = (self["xm2.x"] - self["xm2.y"]) / R_W
        if "i_vsw1" in self:
            self["ibat"] = -self["i_vsw1"]
        if "led_l" in self:
            self["iled_l"] = (self["vl"] - self["led_l"]) / R_LED
        if "led_r" in self:
            self["iled_r"] = (self["vl"] - self["led_r"]) / R_LED

    def m(self, a, b):
        return (self.t >= a) & (self.t <= b)

    def avg(self, k, a, b):
        mk = self.m(a, b)
        t, y = self.t[mk], self[k][mk]
        return float(np.trapezoid(y, t) / (t[-1] - t[0]))

    def mn(self, k, a, b):
        return float(self[k][self.m(a, b)].min())

    def mx(self, k, a, b):
        return float(self[k][self.m(a, b)].max())

    def pp(self, k, a, b):
        return self.mx(k, a, b) - self.mn(k, a, b)

    def at(self, k, t):
        return float(np.interp(t, self.t, self[k]))

    def resample(self, keys, a, b, dt):
        tt = np.arange(a, b + dt / 2, dt)
        return tt, {k: np.interp(tt, self.t, self[k]) for k in keys}


def run_deck(name, text, directory=DECKS, dat=None, keep_dat=True):
    """Write a deck, run ngspice in its directory, return the loaded Run."""
    path = N.write_deck(name, text, directory)
    r = subprocess.run(["ngspice", "-b", os.path.basename(path)], cwd=directory,
                       capture_output=True, text=True, timeout=600)
    datp = os.path.join(directory, dat) if dat else None
    if r.returncode != 0 or (datp and not os.path.exists(datp)):
        raise RuntimeError("ngspice failed on %s\n%s\n%s" % (name, r.stdout[-2000:], r.stderr[-2000:]))
    out = Run(datp) if datp else None
    if datp and not keep_dat:
        os.remove(datp)
    return out


def robot_run(name, title, emf, rbat, surf_L, surf_R, tran, rx=None, notes=(), override=None):
    rx = v("pwm_rx_nominal") if rx is None else rx
    dat = "../results/raw/%s.dat" % name
    text = N.robot_deck(title, emf, rbat, rx, RV1, surf_L, surf_R, tran,
                        control(dat, VEC_ROBOT), notes=notes, override=override)
    return run_deck(name + ".cir", text, dat=dat)


def parallel(jobs):
    """jobs: list of (key, callable) -> {key: result}"""
    with ThreadPoolExecutor(WORKERS) as ex:
        futs = {k: ex.submit(fn) for k, fn in jobs}
        return {k: f.result() for k, f in futs.items()}


# ---------------------------------------------------------------------------
# signal helpers
# ---------------------------------------------------------------------------
def crossings(t, y, level, direction=+1):
    """Interpolated times where y crosses level (direction +1 rising, -1 falling)."""
    s = np.sign(y - level)
    idx = np.where(np.diff(s) == 2 * direction)[0] if direction else np.where(np.diff(s) != 0)[0]
    out = []
    for i in idx:
        y0, y1 = y[i], y[i + 1]
        out.append(t[i] + (level - y0) * (t[i + 1] - t[i]) / (y1 - y0))
    return np.array(out)


def transitions(run, out_key, t_from):
    """Schmitt-style count of comparator output transitions after t_from.
    The expected high level follows VL (VOH = VL - 1.1 V), so the thresholds do too."""
    mk = run.t >= t_from
    t, y, vl = run.t[mk], run[out_key][mk], run["vl"][mk]
    voh = np.maximum(vl - v("lm358_voh_drop"), 0.3)
    hi, lo = 0.7 * voh, 0.3 * voh
    state = y[0] > 0.5 * voh[0]
    events = []
    for i in range(1, len(t)):
        if state and y[i] < lo[i]:
            state = False
            events.append((t[i], "fall"))
        elif (not state) and y[i] > hi[i]:
            state = True
            events.append((t[i], "rise"))
    # precise time at the 50 % point
    precise = []
    for te, kind in events:
        w = (t > te - 2e-3) & (t <= te)
        c = crossings(t[w], y[w] - 0.5 * voh[w], 0.0, +1 if kind == "rise" else -1)
        precise.append((c[-1] if len(c) else te, kind))
    return precise


def trip_time(run, t_out, kind):
    """Instant the + input crosses VREF just before an output event (the true trip)."""
    w = (run.t > t_out - 2e-3) & (run.t <= t_out)
    c = crossings(run.t[w], run["inp_l"][w] - run["vref"][w], 0.0, +1 if kind == "rise" else -1)
    return float(c[-1])


def pwm_stats(run, a, b):
    mk = run.m(a, b)
    t, y = run.t[mk], run["pwm"][mk]
    lvl = 0.5 * (y.max() + y.min())
    r = crossings(t, y, lvl, +1)
    f_ = crossings(t, y, lvl, -1)
    per, hi = [], []
    for i in range(len(r) - 1):
        ff = f_[(f_ > r[i]) & (f_ < r[i + 1])]
        if len(ff):
            per.append(r[i + 1] - r[i])
            hi.append(ff[0] - r[i])
    per, hi = np.array(per), np.array(hi)
    voh = float(np.median(y[y > lvl]))
    return dict(freq=1 / per.mean(), duty=100 * (hi / per).mean(), th=hi.mean(),
                tl=(per - hi).mean(), voh=voh, vol=float(np.median(y[y < lvl])))


def align(run, a, b):
    """Shrink [a, b] to a whole number of PWM periods (rising edge to rising edge), so that
    averages are not biased by a partial period."""
    mk = run.m(a, b)
    y = run["pwm"][mk]
    e = crossings(run.t[mk], y, 0.5 * (y.max() + y.min()), +1)
    return (float(e[0]), float(e[-1])) if len(e) >= 3 else (a, b)


def on_mask(run, a, b, side="l"):
    pw = run["pwm"]
    lvl = 0.5 * (pw[run.m(a, b)].max() + pw[run.m(a, b)].min())
    out = run["out_" + side]
    return run.m(a, b) & (pw > lvl) & (out > 0.5 * (run["vl"] - v("lm358_voh_drop")))


# ---------------------------------------------------------------------------
# surface (CTR) drive waveforms - Vsurf_L / Vsurf_R
# ---------------------------------------------------------------------------
EDGE = 5e-3   # tape-edge transit time (~3 mm sensor spot at ~0.5 m/s)


def pwl(points):
    return "PWL(" + " ".join("%.6g %.6g" % p for p in points) + ")"


def surf_steps(seq):
    """seq: [(t_start, ctr), ...] piecewise-constant with EDGE ramps."""
    pts = [(0.0, seq[0][1])]
    for (t, c) in seq[1:]:
        pts.append((t, pts[-1][1]))
        pts.append((t + EDGE, c))
    return pwl(pts)


W, K = EST_WHITE, EST_TAPE
TRAN_STD = ".tran 10u {stop} 0 10u uic"

# ===========================================================================
# helpers to measure a full-robot run
# ===========================================================================


def op_metrics(r, a, b, ta, tb):
    """Operating point of a run: running window [a, b] (both white), tape window [ta, tb]."""
    a, b = align(r, a, b)
    ta, tb = align(r, ta, tb)
    mk = on_mask(r, a, b, "l")
    ps = pwm_stats(r, a, b)
    q3p = (r["pwm"] - r["e3_l"]) * r["q3_ic"] + (r["b3_l"] - r["e3_l"]) * r["q3_ib"]
    q5p = r["mot_l"] * r["q5_ic"] + r["b5_l"] * r["q5_ib"]
    m = dict(
        vbat=r.avg("vbat", a, b), vbat_on=float(np.median(r["vbat"][mk])),
        vl=r.avg("vl", a, b), vl_pp=r.pp("vl", a, b),
        vm=float(np.median(r["vm"][mk])), vm_avg=r.avg("vm", a, b),
        vref=r.avg("vref", a, b), vref_pp=r.pp("vref", a, b),
        iled=r.avg("iled_l", a, b),
        vsens_white=r.avg("sens_l", a, b), vsens_white_pp=r.pp("sens_l", a, b),
        vsens_tape=r.avg("sens_l", ta, tb), vsens_tape_pp=r.pp("sens_l", ta, tb),
        cmp_high=r.avg("out_l", a, b), cmp_low=r.avg("out_l", ta, tb),
        tip31_vce=float(np.median(r["mot_l"][mk])), q5_ib=float(np.median(r["q5_ib"][mk])),
        q5_ic_on=float(np.median(r["q5_ic"][mk])),
        q3_p=float(np.trapezoid(q3p[r.m(a, b)], r.t[r.m(a, b)]) / (b - a)),
        q5_p=float(np.trapezoid(q5p[r.m(a, b)], r.t[r.m(a, b)]) / (b - a)),
        motor_i=r.avg("imot_l", a, b), motor_i_on=float(np.median(r["imot_l"][mk])),
        motor_v=r.avg("vm", a, b) - r.avg("mot_l", a, b),
        speed=r.avg("spd_l", a, b), speed_r=r.avg("spd_r", a, b),
        ibat=r.avg("ibat", a, b), ibat_idle=r.avg("ibat", ta, tb),
        pwm_voh=ps["voh"], pwm_freq=ps["freq"], pwm_duty=ps["duty"],
        vin_white=r.avg("inp_l", a, b),
    )
    m["ctr_white_min"] = rise_trip(m["vref"], m["vl"]) / R_E / m["iled"]
    m["ctr_tape_max"] = fall_trip(m["vref"], m["vl"]) / R_E / m["iled"]
    return m


def rise_trip(vref, vl):
    rs = R_E + R_IN
    return vref * (1 + rs / R_H) - v("lm358_vol") * rs / R_H


def fall_trip(vref, vl):
    rs = R_E + R_IN
    return vref * (1 + rs / R_H) - (vl - v("lm358_voh_drop")) * rs / R_H


OP_DESC = dict(
    vbat=("V", "Battery terminal voltage, average, both motors running"),
    vl=("V", "Logic rail VL, average"),
    vm=("V", "Motor rail VM (after D8) while the motors conduct (on-phase median)"),
    vm_avg=("V", "VM time average (off-phase level depends on leakage - see README)"),
    vref=("V", "Threshold VREF, average"), iled=("A", "IR LED current, average"),
    vsens_white=("V", "Sensor node over white, average"),
    vsens_tape=("V", "Sensor node over tape (comparator low), average"),
    cmp_high=("V", "Comparator output high, average"), cmp_low=("V", "Comparator output low"),
    tip31_vce=("V", "TIP31C VCE while on (median of on-phase)"),
    q5_ib=("A", "TIP31C base current while on (median of on-phase)"),
    motor_i=("A", "Motor current, average (one motor)"),
    motor_i_on=("A", "Motor current during the on-phase (median)"),
    motor_v=("V", "Motor terminal voltage, average"),
    speed=("V", "Motor speed as back-EMF, average"),
    ibat=("A", "Battery current, average, both motors running"),
    ibat_idle=("A", "Battery current with both sensors on tape (motors off)"),
    pwm_voh=("V", "555 output high level"), pwm_freq=("Hz", "PWM frequency"),
    pwm_duty=("%", "PWM duty"), vl_pp=("V", "VL ripple, peak-to-peak"),
    vref_pp=("V", "VREF ripple, peak-to-peak"),
    vbat_on=("V", "VBAT during the on-phase"), q3_p=("W", "Q3 (PN2222A) dissipation, average"),
    q5_p=("W", "Q5 (TIP31C) dissipation, average"),
    ctr_white_min=("A/A", "Min. surface CTR read as white (trip formula, simulated rails)"),
    ctr_tape_max=("A/A", "Max. surface CTR read as tape (trip formula, simulated rails)"),
    vin_white=("V", "LM358 + input over white"),
)


# ===========================================================================
# A. operating points
# ===========================================================================
A_STOP, A_RUN, A_TAPE = 0.9, (0.65, 0.75), (0.85, 0.9)
A_SURF = surf_steps([(0, W), (0.75, K)])


def analysis_A_run(tag, emf, rbat, notes=()):
    r = robot_run("A_op_%s" % tag, "A - operating point, %s cells (EMF %.2f V, Rbat %.2f ohm)" % (
        tag, emf, rbat), emf, rbat, A_SURF, A_SURF, TRAN_STD.format(stop=A_STOP),
        notes=["Both sensors white 0-0.75 s (running op 0.65-0.75 s), both on tape 0.75-0.9 s."]
        + list(notes))
    m = op_metrics(r, *A_RUN, *A_TAPE)
    m["vbat_start_min"] = r.mn("vbat", 2e-3, 0.1)
    m["vl_start_min"] = r.mn("vl", 5e-3, 0.1)
    return m


STATES = [("fresh", v("bat_emf_fresh"), v("bat_r_fresh")),
          ("half", v("bat_emf_half"), v("bat_r_half")),
          ("weak", v("bat_emf_weak"), v("bat_r_weak"))]


# ===========================================================================
# B. hysteresis (reduced deck, left channel)
# ===========================================================================
def analysis_B(op):
    surf = pwl([(0, 1e-4), (0.1, 0.008), (0.2, 1e-4)])
    dat = "../results/raw/B_hysteresis.dat"
    text = N.channel_deck(
        "B - comparator hysteresis, left channel (slow CTR triangle)", op["vl"], op["pwm_voh"],
        op["vm"], op["speed"], RV1, surf, ".tran 5u 0.2 0 5u", control(dat, VEC_CH),
        notes=["VL, 555-high, VM and motor EMF fixed at the fresh-cell operating point (analysis A).",
               "Vsurf_L sweeps the surface CTR 1e-4 -> 0.008 -> 1e-4 over 200 ms."])
    r = run_deck("B_hysteresis.cir", text, dat=dat)
    r["iph"] = r["sens_l"] / R_E + (r["sens_l"] - r["inp_l"]) / R_IN
    r["vs0"] = r["iph"] * R_E
    ev = transitions(r, "out_l", 0.0)
    rise = [te for te, k in ev if k == "rise"]
    fall = [te for te, k in ev if k == "fall"]
    assert len(rise) == 1 and len(fall) == 1, ev
    tr, tf = trip_time(r, rise[0], "rise"), trip_time(r, fall[0], "fall")
    res = dict(rise=r.at("vs0", tr), fall=r.at("vs0", tf),
               rise_node=r.at("sens_l", tr), fall_node=r.at("sens_l", tf),
               rise_ctr=r.at("iph", tr) / r.at("iled_l", tr), fall_ctr=r.at("iph", tf) / r.at("iled_l", tf),
               vref=r.avg("vref", 0, 0.2), voh=r.mx("out_l", 0, 0.2), vol=r.mn("out_l", 0, 0.2),
               iled=r.avg("iled_l", 0, 0.2))
    res["width"] = res["rise"] - res["fall"]
    # CSV
    tt, d = r.resample(["vs0", "sens_l", "inp_l", "out_l", "vref"], 0, 0.2, 1e-4)
    with open(os.path.join(RES, "hysteresis.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["time_s", "ctr", "vs0_unloaded_V", "v_sens_node_V", "v_inp_V", "v_out_V", "vref_V"])
        ctr = np.interp(tt, [0, 0.1, 0.2], [1e-4, 0.008, 1e-4])
        for i in range(len(tt)):
            w.writerow(["%.5f" % tt[i], "%.6g" % ctr[i]] + ["%.5f" % d[k][i] for k in
                                                           ("vs0", "sens_l", "inp_l", "out_l", "vref")])
    # figure
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.9), sharey=True)
    up, dn = r.t <= 0.1, r.t > 0.1
    for ax, xk, title, rt, ft in (
            (axs[0], "vs0", "(a) vs. unloaded sensor voltage $I_{ph}R_E$ (design view)", res["rise"], res["fall"]),
            (axs[1], "sens_l", "(b) vs. sensor-node voltage, row 15 (meter view)", res["rise_node"], res["fall_node"])):
        ax.plot(r[xk][up], r["out_l"][up], color=S.BLUE, label="CTR rising (tape → white)")
        ax.plot(r[xk][dn], r["out_l"][dn], color=S.RED, ls="--", label="CTR falling (white → tape)")
        ytop = res["voh"]
        for x_, c_, lab in ((rt, S.BLUE, "rise %.3f V" % rt), (ft, S.RED, "fall %.3f V" % ft)):
            ax.axvline(x_, color=c_, lw=0.8, ls=":")
            ax.annotate(lab, (x_, ytop + 0.3), xytext=(4 if c_ == S.BLUE else -4, 0), textcoords="offset points",
                        ha="left" if c_ == S.BLUE else "right", va="bottom", fontsize=8.5, color=c_)
        ax.axvline(res["vref"], color=S.GREY, lw=0.8)
        ax.text(res["vref"], ytop + 0.85, "VREF %.2f V" % res["vref"], ha="center", va="bottom", fontsize=8.5,
                color=S.GREY, bbox=dict(fc="white", ec="none", pad=1.0))
        ax.set_xlim(0.6, 2.4)
        ax.set_ylim(-0.2, ytop + 1.35)
        ax.set_title(title, fontsize=10)
        ax.set_xlabel("Sensor voltage (V)")
    axs[0].set_ylabel("Comparator output V(OUT_L) (V)")
    axs[0].legend(loc="center right", bbox_to_anchor=(1.0, 0.33))
    axs[0].annotate("", xy=(res["fall"], 3.0), xytext=(res["rise"], 3.0),
                    arrowprops=dict(arrowstyle="<->", color="#404040", lw=0.8))
    axs[0].text(0.5 * (res["fall"] + res["rise"]), 3.1, "hysteresis %.3f V" % res["width"], ha="center",
                va="bottom", fontsize=8.5, color="#404040", bbox=dict(fc="white", ec="none", pad=1.0))
    S.note(axs[1], "node jumps when\nthe output switches\n(feedback current\nthrough $R_5$)",
           xy=(0.98, 0.05), ha="right", va="bottom")
    fig.suptitle("Comparator hysteresis - left channel, fresh-cell rails (VL %.2f V)" % op["vl"],
                 x=0.01, ha="left", fontsize=11, fontweight="bold")
    fig.tight_layout()
    S.save(fig, "sim_hysteresis")
    return res


# ===========================================================================
# C. sensor transfer vs surface CTR
# ===========================================================================
C_LO, C_HI = 1e-4, 0.05
C_T = (0.3, 1.3, 2.3)


def c_surface():
    n = 120
    pts = [(0.0, C_HI)]
    for i in range(n + 1):     # log ramp down
        pts.append((C_T[0] + (C_T[1] - C_T[0]) * i / n, C_HI * (C_LO / C_HI) ** (i / n)))
    for i in range(1, n + 1):  # log ramp up
        pts.append((C_T[1] + (C_T[2] - C_T[1]) * i / n, C_LO * (C_HI / C_LO) ** (i / n)))
    return pwl(pts)


def c_ctr(t):
    t = np.asarray(t)
    x = np.where(t < C_T[0], 0, np.where(t < C_T[1], (t - C_T[0]) / (C_T[1] - C_T[0]),
                                          1 - (t - C_T[1]) / (C_T[2] - C_T[1])))
    return C_HI * (C_LO / C_HI) ** np.clip(x, 0, 1)


def analysis_C_run(tag, emf, rbat):
    r = robot_run("C_ctr_sweep_%s" % tag, "C - sensor transfer vs surface CTR, %s cells" % tag,
                  emf, rbat, c_surface(), "DC %g" % W, ".tran 20u %g 0 20u uic" % C_T[2],
                  notes=["Left CTR: 0.05 until 0.3 s, log ramp to 1e-4 at 1.3 s, back to 0.05 at 2.3 s.",
                         "Right sensor on white throughout (right motor running, PWM active)."])
    r["ctr"] = c_ctr(r.t)
    ev = transitions(r, "out_l", 0.1)
    falls = [te for te, k in ev if k == "fall"]
    rises = [te for te, k in ev if k == "rise"]
    out = dict(n_events=len(ev), tape_max=float(c_ctr(falls[0])) if falls else float("nan"),
               white_min=float(c_ctr(rises[0])) if rises else float("nan"),
               t_fall=falls, t_rise=rises,
               vl=r.avg("vl", 0.2, 0.3), iled=r.avg("iled_l", 0.2, 0.3))
    out["node_fall"] = r.at("sens_l", falls[0] - 20e-6) if falls else float("nan")
    out["node_rise"] = r.at("sens_l", rises[0] - 20e-6) if rises else float("nan")
    tt, d = r.resample(["sens_l", "out_l", "vl", "vref", "iled_l"], 0, C_T[2], 5e-4)
    with open(os.path.join(RES, "ctr_sweep_%s.csv" % tag), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["time_s", "ctr_left", "v_sens_l_V", "v_out_l_V", "vl_V", "vref_V", "iled_l_A"])
        cc = c_ctr(tt)
        for i in range(len(tt)):
            w.writerow(["%.4f" % tt[i], "%.6g" % cc[i]] + ["%.5g" % d[k][i] for k in
                                                          ("sens_l", "out_l", "vl", "vref", "iled_l")])
    return r, out


def figure_C(runs, outs, ops):
    fig, axs = plt.subplots(1, 2, figsize=(10.5, 4.2), sharey=True)
    for ax, tag in zip(axs, ("fresh", "weak")):
        r, o = runs[tag], outs[tag]
        dn = (r.t >= C_T[0]) & (r.t < C_T[1])
        up = (r.t >= C_T[1])
        # PWM-period moving average for readability; raw ripple shown as a light envelope
        for mk, col, ls, lab in ((dn, S.RED, "--", "CTR falling (white → tape)"),
                                 (up, S.BLUE, "-", "CTR rising (tape → white)")):
            t_, y_ = r.t[mk], r["sens_l"][mk]
            tu = np.arange(t_[0], t_[-1], 2e-4)
            yu = np.interp(tu, t_, y_)
            k = 40   # 8 ms ~ one PWM period
            ya = np.convolve(yu, np.ones(k) / k, mode="same")
            win = np.lib.stride_tricks.sliding_window_view(np.pad(yu, k // 2, mode="edge"), k)[:len(yu)]
            ax.fill_between(c_ctr(tu[k:-k]), win.min(axis=1)[k:-k], win.max(axis=1)[k:-k],
                            color=col, alpha=0.12, lw=0)
            ax.plot(c_ctr(tu[k:-k]), ya[k:-k], color=col, ls=ls, label=lab)
        lo, hi = o["tape_max"], o["white_min"]
        ax.axvspan(lo, hi, color=S.LIGHT, alpha=0.6, lw=0)
        ax.axvline(lo, color=S.RED, lw=0.9, ls=":")
        ax.axvline(hi, color=S.BLUE, lw=0.9, ls=":")
        ax.text(math.sqrt(lo * hi), 5.75, "dead band\n(holds state)", ha="center", va="top", fontsize=8, color="#404040",
                bbox=dict(fc="white", ec="none", pad=1.0, alpha=0.9))
        ax.text(lo / 1.12, 2.3, "tape if\nCTR < %.4f" % lo, ha="right", va="bottom", fontsize=8.5, color=S.RED,
                bbox=dict(fc="white", ec="none", pad=1.0))
        ax.text(hi * 1.15, 0.35, "white if\nCTR > %.4f" % hi, ha="left", va="bottom", fontsize=8.5, color=S.BLUE)
        for cx, lab in ((EST_TAPE, "tape est.\n%.3g" % EST_TAPE), (EST_WHITE, "white est.\n%.2g" % EST_WHITE)):
            ax.axvline(cx, color=S.GREY, lw=0.8, ls="-.")
            ax.text(cx, -0.15, lab, ha="center", va="top", fontsize=8, color=S.GREY,
                    bbox=dict(fc="white", ec="none", pad=1.0))
        ax.set_xscale("log")
        ax.set_xlim(C_LO, C_HI)
        ax.set_ylim(-0.95, 6.0)
        ax.set_xlabel("Surface current-transfer ratio CTR (A/A, log)")
        ax.set_title("(%s) %s cells: VL %.2f V, I$_{LED}$ %.1f mA" % (
            "a" if tag == "fresh" else "b", tag, o["vl"], o["iled"] * 1e3), fontsize=10)
        ax.text(0.02, 0.56, "margins vs. estimates:\nwhite ×%.1f, tape ×%.1f" % (EST_WHITE / hi, lo / EST_TAPE),
                transform=ax.transAxes, ha="left", va="center", fontsize=8.5, color="#202020")
    axs[0].set_ylabel("Sensor node V(SENS_L) (V)")
    axs[0].legend(loc="upper left")
    fig.suptitle("Sensor transfer and robustness - TCRT5000 at 3 mm, 20 kΩ load (PWM-period average; "
                 "shading = ripple)", x=0.01, ha="left", fontsize=11, fontweight="bold")
    fig.tight_layout()
    S.save(fig, "sim_sensor_ctr")


# ===========================================================================
# D / E. PWM sweep and motor drive
# ===========================================================================
RX_LIST = [5e3, 15e3, 25e3, 35e3, 50e3, 59e3, 65e3, 75e3, 85e3, 95e3]
D_STOP, D_WIN = 1.4, (1.2, 1.4)


def analysis_D_run(rx, bypass=False):
    tag = "bypass" if bypass else "rx%02dk" % round(rx / 1e3)
    ov = {("Q3", "C"): "VBAT", ("Q4", "C"): "VBAT"} if bypass else None
    notes = ["Both sensors on white, fresh cells; power-on at t = 0; averages over 1.2-1.4 s."]
    if bypass:
        notes.append("Reference '100 % duty' case = the pre-555 build (Q3/Q4 collectors on VBAT).")
    r = robot_run("D_pwm_%s" % tag, "D/E - PWM and motor drive, Rx = %.0f k%s" % (
        rx / 1e3, " (pre-555 build reference)" if bypass else ""), v("bat_emf_fresh"),
        v("bat_r_fresh"), "DC %g" % W, "DC %g" % W, TRAN_STD.format(stop=D_STOP), rx=rx,
        notes=notes, override=ov)
    a, b = align(r, *D_WIN)
    o = dict(rx=rx, speed=r.avg("spd_l", a, b), motor_i=r.avg("imot_l", a, b),
             ibat=r.avg("ibat", a, b), vbat=r.avg("vbat", a, b), vl=r.avg("vl", a, b),
             start_peak=r.mx("imot_l", 0, 0.1), t_start_peak=float(r.t[r.m(0, 0.1)][np.argmax(r["imot_l"][r.m(0, 0.1)])]))
    if not bypass:
        o.update(pwm_stats(r, a, b))
    # settle: first time the 1-period moving average of speed reaches 95 % of final
    tu = np.arange(0, b, 2e-4)
    su = np.interp(tu, r.t, r["spd_l"])
    sa = np.convolve(su, np.ones(40) / 40, mode="same")
    o["t_settle95"] = float(tu[np.argmax(sa >= 0.95 * o["speed"])])
    return r, o


def figure_D(rows, calc):
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.8))
    rx = np.array([o["rx"] for o in rows]) / 1e3
    f_ = np.array([o["freq"] for o in rows])
    d_ = np.array([o["duty"] for o in rows])
    cx = np.array([c[0] for c in calc["sweep"]]) / 1e3
    cd = np.array([c[1] for c in calc["sweep"]])
    cf = np.array([c[2] for c in calc["sweep"]])
    ra, rvp = v("r17_ra"), v("rv2")
    xx = np.linspace(0, 100, 101)
    ax = axs[0]
    ax.plot(xx, 100 * (ra + xx * 1e3) / (ra + rvp), color=S.GREY, lw=1.0, ls=":", label="ideal  (Ra+Rx)/(Ra+RV2)")
    ax.plot(cx, cd, color=S.GREEN, ls="--", marker="s", ms=4, label="hand calc. with diode drops")
    ax.plot(rx, d_, color=S.BLUE, marker="o", ms=5, lw=1.4, label="ngspice (full robot)")
    ax.set_xlabel("Speed pot RV2, $R_x$ (kΩ)")
    ax.set_ylabel("Duty cycle (%)")
    ax.set_title("(a) Duty cycle", fontsize=10)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.legend(loc="upper left")
    i59 = RX_LIST.index(v("pwm_rx_nominal"))
    ax.annotate("as run: %.1f %%" % d_[i59], (rx[i59], d_[i59]), xytext=(18, -22), textcoords="offset points",
                fontsize=8.5, arrowprops=dict(arrowstyle="-", color="#555555", lw=0.7))
    ax = axs[1]
    ax.axhline(1.443 / ((ra + rvp) * v("c_t")), color=S.GREY, lw=1.0, ls=":", label="ideal 1.443/((Ra+RV2)C)")
    ax.plot(cx, cf, color=S.GREEN, ls="--", marker="s", ms=4, label="hand calc. with diode drops")
    ax.plot(rx, f_, color=S.BLUE, marker="o", ms=5, lw=1.4, label="ngspice (full robot)")
    ax.set_xlabel("Speed pot RV2, $R_x$ (kΩ)")
    ax.set_ylabel("Frequency (Hz)")
    ax.set_title("(b) Frequency", fontsize=10)
    ax.set_xlim(0, 100)
    ax.set_ylim(80, 160)
    ax.legend(loc="lower center")
    fig.suptitle("555 PWM vs speed-pot position - fresh cells, both motors running", x=0.01, ha="left",
                 fontsize=11, fontweight="bold")
    fig.tight_layout()
    S.save(fig, "sim_pwm_sweep")


def figure_E(rows, ref, rnom, calc):
    # (1) speed & current vs duty
    d_ = np.array([o["duty"] for o in rows])
    sp = np.array([o["speed"] for o in rows]) / ref["speed"] * 100
    im = np.array([o["motor_i"] for o in rows]) * 1e3
    rr = v("motor_r") / v("motor_rmech")
    dd = np.linspace(0.01, 1, 200)
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.8))
    ax = axs[0]
    ax.plot(dd * 100, dd * 100, color=S.GREY, ls=":", lw=1.0, label="proportional (continuous conduction)")
    ax.plot(dd * 100, 100 * dd * (1 + rr) / (dd + rr), color=S.GREEN, ls="--",
            label="hand calc. $D(1+R_w/R_m)/(D+R_w/R_m)$")
    ax.plot(d_, sp, color=S.BLUE, marker="o", ms=5, label="ngspice")
    ax.set_xlabel("PWM duty (%)")
    ax.set_ylabel("Wheel speed (% of 100 % duty)")
    ax.set_title("(a) Speed vs duty", fontsize=10)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 105)
    ax.legend(loc="lower right")
    i59 = RX_LIST.index(v("pwm_rx_nominal"))
    ax.annotate("as run: %.0f %% duty\n→ %.0f %% speed" % (d_[i59], sp[i59]), (d_[i59], sp[i59]),
                xytext=(4, 92), textcoords="data", ha="left", va="bottom", fontsize=8.5,
                arrowprops=dict(arrowstyle="-", color="#555555", lw=0.7))
    ax = axs[1]
    ax.plot(d_, im, color=S.BLUE, marker="o", ms=5, label="ngspice, average per motor")
    ax.axhline(ref["motor_i"] * 1e3, color=S.GREY, ls=":", lw=1.0, label="100 %% duty (%.0f mA)" % (ref["motor_i"] * 1e3))
    ax.set_xlabel("PWM duty (%)")
    ax.set_ylabel("Motor current, average (mA)")
    ax.set_title("(b) Average motor current", fontsize=10)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, max(im.max(), ref["motor_i"] * 1e3) * 1.2)
    ax.legend(loc="lower right")
    fig.suptitle("Motor speed vs PWM duty - discontinuous conduction (τe = 0.29 ms ≪ off-time)",
                 x=0.01, ha="left", fontsize=11, fontweight="bold")
    fig.tight_layout()
    S.save(fig, "sim_motor_speed_vs_duty")

    # (2) turn-off clamp zoom on the nominal run
    r = rnom
    a, b = D_WIN
    ps = pwm_stats(r, a, b)
    mk = r.m(a, b)
    lvl = 0.5 * (r["pwm"][mk].max() + r["pwm"][mk].min())
    fe = crossings(r.t[mk], r["pwm"][mk], lvl, -1)[2]
    w = r.m(fe - 0.15e-3, fe + 0.6e-3)
    tz = (r.t[w] - fe) * 1e6
    fig, axs = plt.subplots(2, 1, figsize=(8.5, 6.0), sharex=True, gridspec_kw=dict(height_ratios=[1.8, 1]))
    ax = axs[0]
    ax.plot(tz, r["mot_l"][w], color=S.RED, label="TIP31C collector V(MOT_L)")
    ax.plot(tz, r["vm"][w], color=S.BLUE, ls="--", label="motor rail V(VM)")
    ax.plot(tz, r["pwm"][w], color=S.GREY, lw=1.0, label="555 output V(PWM)")
    # clamp: collector peak during the D5 conduction interval, and the collector-to-VM drop there
    # (the same quantity as results.json flyback_over_vm, which is the maximum over 1.2-1.4 s)
    d5on = r["d5_id"][w] > 1e-3
    col, vmw = r["mot_l"][w], r["vm"][w]
    i_pk = int(np.argmax(np.where(d5on, col, -np.inf)))
    pk, tpk = float(col[i_pk]), tz[i_pk]
    over_all = float((r["mot_l"] - r["vm"])[r.m(a, b)].max())
    i_vm = int(np.argmax(vmw))
    ytxt = max(pk, vmw.max()) + 0.7
    ax.annotate("collector peak %.2f V while D5 conducts\n(collector − VM, max over 1.2–1.4 s: %.2f V = D5 drop)"
                % (pk, over_all), (tpk, pk), xytext=(tz[0] + 5, ytxt), textcoords="data", fontsize=8.5,
                va="bottom", ha="left", arrowprops=dict(arrowstyle="-", color="#555555", lw=0.7))
    ax.annotate("VM peak %.2f V after D5 stops conducting:\nthe motor loop floats and VM rings above VBAT" % vmw[i_vm],
                (tz[i_vm], vmw[i_vm]), xytext=(tz[i_vm] + 170, ytxt), textcoords="data", fontsize=8.5,
                va="bottom", ha="left", arrowprops=dict(arrowstyle="-", color="#555555", lw=0.7))
    ax.set_ylabel("Voltage (V)")
    ax.set_ylim(-0.5, ytxt + 3.6)
    ax.legend(loc="upper left", ncol=3)
    ax.set_title("(a) Q5 turns off: D5 clamps the collector one diode drop above VM", fontsize=10)
    ax = axs[1]
    ax.plot(tz, r["imot_l"][w] * 1e3, color=S.BLUE, label="motor current")
    ax.plot(tz, r["d5_id"][w] * 1e3, color=S.RED, ls="--", label="flyback diode D5")
    ax.plot(tz, r["q5_ic"][w] * 1e3, color=S.GREEN, lw=1.2, label="TIP31C collector")
    ax.set_ylabel("Current (mA)")
    ax.set_xlabel("Time from 555 falling edge (µs)")
    ax.legend(loc="upper right")
    t_d5 = tz[d5on]
    t_zero = float(t_d5[-1]) if len(t_d5) else float("nan")
    ax.set_title("(b) D5 takes the current, which ramps ~linearly to zero in ≈ %.0f µs (L·di/dt ≈ −(E + V$_F$));\n"
                 "afterwards the winding only rings with its 100 nF capacitor (C6)" % t_zero, fontsize=10)
    fig.suptitle("Flyback clamp at PWM turn-off - nominal setting, fresh cells", x=0.01, ha="left",
                 fontsize=11, fontweight="bold")
    fig.tight_layout()
    S.save(fig, "sim_flyback_zoom")

    # (3) start-up
    w = r.m(0, 0.6)
    fig, axs = plt.subplots(2, 1, figsize=(8.5, 4.8), sharex=True)
    axs[0].plot(r.t[w] * 1e3, r["imot_l"][w] * 1e3, color=S.BLUE, lw=0.6)
    tp = rows[i59]["t_start_peak"]
    axs[0].annotate("peak %.0f mA" % (rows[i59]["start_peak"] * 1e3), (tp * 1e3, rows[i59]["start_peak"] * 1e3),
                    xytext=(25, -8), textcoords="offset points", fontsize=8.5,
                    arrowprops=dict(arrowstyle="-", color="#555555", lw=0.7))
    axs[0].set_ylabel("Left motor current (mA)")
    axs[0].set_title("(a) Winding current (PWM-chopped; envelope decays as the back-EMF builds)", fontsize=10)
    axs[1].plot(r.t[w] * 1e3, r["spd_l"][w], color=S.BLUE, label="speed (back-EMF)")
    fin = rows[i59]["speed"]
    axs[1].axhline(0.95 * fin, color=S.GREY, ls=":", lw=1.0)
    axs[1].axvline(rows[i59]["t_settle95"] * 1e3, color=S.GREY, ls=":", lw=1.0)
    axs[1].text(rows[i59]["t_settle95"] * 1e3 + 8, 0.95 * fin - 0.15, "95 %% of final at %.0f ms" % (
        rows[i59]["t_settle95"] * 1e3), fontsize=8.5, va="top", color="#404040")
    axs[1].set_ylabel("Back-EMF (V)")
    axs[1].set_xlabel("Time after switch-on (ms)")
    axs[1].set_title("(b) Speed", fontsize=10)
    fig.suptitle("Motor start-up from rest - nominal PWM, fresh cells", x=0.01, ha="left",
                 fontsize=11, fontweight="bold")
    fig.tight_layout()
    S.save(fig, "sim_motor_startup")


# ===========================================================================
# F. line crossing
# ===========================================================================
F_STOP = 0.6
F_TAPE = (0.3, 0.4)
F_SURF_L = surf_steps([(0, W), (F_TAPE[0], K), (F_TAPE[1], W)])


def analysis_F_run(tag, emf, rbat, name=None, tape=F_TAPE, stop=F_STOP, win=(0.2, 0.3)):
    surf = surf_steps([(0, W), (tape[0], K), (tape[1], W)])
    r = robot_run(name or "F_line_crossing_%s" % tag, "F - line crossing, %s cells (EMF %.2f V, Rbat %.2f ohm)" % (
        tag, emf, rbat), emf, rbat, surf, "DC %g" % W, TRAN_STD.format(stop=stop),
        notes=["Left sensor over tape %.0f-%.0f ms (5 ms edges), right sensor on white; 555 at nominal." % (
            tape[0] * 1e3, tape[1] * 1e3)])
    evL = transitions(r, "out_l", 0.05)
    evR = transitions(r, "out_r", 0.05)
    a, b = align(r, *win)
    tw = (tape[0] + 0.02, tape[1] - 0.005)
    mk = on_mask(r, a, b, "l")
    o = dict(nL=len(evL), nR=len(evR), evL=evL, evR=evR, tape=tape,
             vbat_min=r.mn("vbat", 0.05, stop), vl_min=r.mn("vl", 0.05, stop),
             vbat_avg=r.avg("vbat", a, b), vl_avg=r.avg("vl", a, b), vref=r.avg("vref", a, b),
             vref_pp=r.pp("vref", a, b), vl_pp=r.pp("vl", a, b),
             sens_white_pp=r.pp("sens_r", a, b), sens_white=r.avg("sens_r", a, b),
             sens_tape_pp=r.pp("sens_l", *tw), sens_tape=r.avg("sens_l", *tw),
             iled=r.avg("iled_l", a, b), voh=r.avg("out_r", a, b),
             mL_i=r.avg("imot_l", a, b), mR_i=r.avg("imot_r", a, b),
             mL_spd=r.avg("spd_l", a, b), mR_spd=r.avg("spd_r", a, b),
             mL_spd_tape_end=r.at("spd_l", tape[1]), mR_i_tape=r.avg("imot_r", *tw),
             restart_peak=r.mx("imot_l", tape[1], tape[1] + 0.05),
             tip31_vce=float(np.median(r["mot_l"][mk])), q5_ib=float(np.median(r["q5_ib"][mk])),
             motor_i_on=float(np.median(r["imot_l"][mk])),
             motor_v=r.avg("vm", a, b) - r.avg("mot_l", a, b))
    o["ok"] = (o["nL"] == 2 and o["nR"] == 0 and [k for _, k in evL] == ["fall", "rise"])
    o["t_off"] = evL[0][0] if len(evL) > 0 else float("nan")
    o["t_on"] = evL[1][0] if len(evL) > 1 else float("nan")
    o["ctr_white_min"] = rise_trip(o["vref"], o["vl_avg"]) / R_E / o["iled"]
    o["ctr_tape_max"] = fall_trip(o["vref"], o["vl_avg"]) / R_E / o["iled"]
    return r, o


def figure_F(r, o, tag, op):
    a, b = 0.2, 0.5
    w = r.m(a, b)
    t = r.t[w] * 1e3
    fig, axs = plt.subplots(4, 1, figsize=(9.5, 9.2), sharex=True,
                            gridspec_kw=dict(height_ratios=[1.25, 1, 1, 1]))
    for ax in axs:
        ax.axvspan(F_TAPE[0] * 1e3, F_TAPE[1] * 1e3, color=S.TAPE, alpha=0.35, lw=0)
    # (a) sensors
    ax = axs[0]
    ax.plot(t, r["sens_l"][w], color=S.BLUE, lw=1.0, label="left sensor V(SENS_L)")
    ax.plot(t, r["sens_r"][w], color=S.RED, lw=1.0, ls="--", label="right sensor V(SENS_R)")
    vr = rise_trip(o["vref"], o["vl_avg"])
    vf = fall_trip(o["vref"], o["vl_avg"])
    vrn = o["vref"] + (o["vref"] - v("lm358_vol")) * R_IN / R_H
    vfn = o["vref"] - (o["voh"] - o["vref"]) * R_IN / R_H
    ax.axhspan(vfn, vrn, color=S.GREEN, alpha=0.15, lw=0)
    ax.text(b * 1e3 - 2, vrn + 0.35, "trip band at the node %.2f–%.2f V\n(at the simulated average VREF %.3f V)"
            % (vfn, vrn, o["vref"]), ha="right", va="bottom", fontsize=8.5, color="#2f6b45")
    ax.plot(t, r["vref"][w], color=S.GREY, lw=0.9, label="VREF")
    smax, swhite_min = float(r["sens_r"][w].max()), float(r["sens_r"][w].min())
    ax.text((F_TAPE[0] + F_TAPE[1]) / 2 * 1e3, 0.5 * (vrn + swhite_min), "left sensor over black tape",
            ha="center", va="center", fontsize=9, color="#404040")
    ax.set_ylabel("Sensor (V)")
    ax.set_ylim(-0.2, smax + 1.3)
    ax.legend(loc="upper left", ncol=3)
    ax.set_title("(a) Sensor nodes and the comparator trip band", fontsize=10)
    # (b) comparator outputs
    ax = axs[1]
    ax.plot(t, r["out_l"][w], color=S.BLUE, lw=1.2, label="left  V(OUT_L)")
    ax.plot(t, r["out_r"][w], color=S.RED, lw=1.2, ls="--", label="right V(OUT_R)")
    for te, kind in o["evL"]:
        ax.annotate("%s %.1f ms" % ("OFF" if kind == "fall" else "ON", te * 1e3), (te * 1e3, 1.2),
                    xytext=(5, 0), textcoords="offset points", fontsize=8.5, color=S.BLUE,
                    ha="left", va="center")
    ax.set_ylabel("Comparator (V)")
    ax.set_ylim(-0.3, 4.8)
    ax.legend(loc="lower left", ncol=2)
    ax.set_title("(b) Comparator outputs: left %d transitions, right %d (after 50 ms)" % (o["nL"], o["nR"]),
                 fontsize=10)
    # (c) speeds
    ax = axs[2]
    ax.plot(t, r["spd_l"][w], color=S.BLUE, label="left motor")
    ax.plot(t, r["spd_r"][w], color=S.RED, ls="--", label="right motor")
    ax.set_ylabel("Speed, back-EMF (V)")
    ax.legend(loc="lower right", ncol=2)
    ax.set_title("(c) Motor speed: left motor coasts while its sensor is over the tape (no robot motion simulated)",
                 fontsize=10)
    ax.set_ylim(0, max(r["spd_r"][w].max(), r["spd_l"][w].max()) * 1.25)
    # (d) rails
    ax = axs[3]
    ax.plot(t, r["vbat"][w], color=S.BLUE, lw=0.8, label="VBAT")
    ax.plot(t, r["vl"][w], color=S.GREEN, lw=0.8, label="VL (logic)")
    ax.axhline(v("lm358_vcc_min"), color=S.GREY, ls=":", lw=1.0)
    ax.text(a * 1e3 + 2, v("lm358_vcc_min") - 0.06, "LM358 minimum 3 V", fontsize=8, color=S.GREY, va="top")
    ax.set_ylabel("Supply (V)")
    ax.set_xlabel("Time (ms)")
    ax.set_ylim(2.5, max(7.0, float(r["vbat"][w].max()) + 1.1))
    ax.legend(loc="upper right", ncol=2)
    ax.set_title("(d) Supply: VBAT min %.2f V, VL min %.2f V; PWM ripple on VL %.2f V p-p" % (
        o["vbat_min"], o["vl_min"], o["vl_pp"]), fontsize=10)
    ax.set_xlim(a * 1e3, b * 1e3)
    fig.suptitle("Line crossing, full robot in ngspice - %s cells (EMF %.2f V), 555 at %.0f %% duty" % (
        tag, op["emf"], op["duty"]), x=0.01, ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout()
    S.save(fig, "sim_line_crossing_%s" % tag)


def csv_F(r, tag):
    keys = ["vbat", "vl", "vm", "vref", "sens_l", "sens_r", "out_l", "out_r", "pwm", "mot_l", "mot_r",
            "spd_l", "spd_r", "imot_l", "imot_r", "ibat"]
    tt, d = r.resample(keys, 0, F_STOP, 1e-4)
    with open(os.path.join(RES, "line_crossing_%s.csv" % tag), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["time_s"] + [k + ("_A" if k.startswith("i") else "_V") for k in keys])
        for i in range(len(tt)):
            w.writerow(["%.4f" % tt[i]] + ["%.5g" % d[k][i] for k in keys])


# ===========================================================================
# G. battery-life sweep
# ===========================================================================
G_EMF = np.linspace(v("bat_emf_fresh"), 4.0, 13)
G_TAPE, G_STOP, G_WIN = (0.6, 0.7), 0.85, (0.45, 0.6)   # steady state before the crossing


def g_rbat(emf):
    return 1.0 + 2.0 * (v("bat_emf_fresh") - emf) / (v("bat_emf_fresh") - 4.0)


VCE_SAT_LIMIT = 0.5    # V: TIP31C "on" with more than this is out of saturation (hard fail)
VCE_HEALTHY = 0.15     # V: "healthy" drive - still deep in saturation (recommendation margin)


G_CRIT = [  # key, short label for figures
    ("steer", "wrong comparator transitions"),
    ("vl", "VL min < LM358 %.1f V" % v("lm358_vcc_min")),
    ("ne555", "loaded VBAT < NE555 rated %.1f V" % v("ne555_vcc_min")),
    ("vce", "TIP31C VCE(on) > %.1f V" % VCE_SAT_LIMIT),
    ("white", "white CTR below rising trip"),
    ("tape", "tape CTR above falling trip"),
]


def g_eval(o):
    """Failure criteria of the battery sweep -> list of messages; o["fail_keys"] gets the keys."""
    fails, keys = [], []
    if not o["ok"]:
        keys.append("steer")
        fails.append("wrong comparator transitions (L %d, R %d)" % (o["nL"], o["nR"]))
    if o["vl_min"] < v("lm358_vcc_min"):
        keys.append("vl")
        fails.append("VL < %.1f V (min %.2f V)" % (v("lm358_vcc_min"), o["vl_min"]))
    if o["vbat_avg"] < v("ne555_vcc_min"):
        keys.append("ne555")
        fails.append("NE555 below its rated %.1f V supply (VBAT %.2f V)" % (v("ne555_vcc_min"), o["vbat_avg"]))
    if o["tip31_vce"] > VCE_SAT_LIMIT:
        keys.append("vce")
        fails.append("TIP31C out of saturation (VCE %.2f V)" % o["tip31_vce"])
    if o["ctr_white_min"] > EST_WHITE:
        keys.append("white")
        fails.append("white below rising trip")
    if o["ctr_tape_max"] < EST_TAPE:
        keys.append("tape")
        fails.append("tape above falling trip")
    o["fail_keys"] = keys
    return fails


def figure_G(rows, fail_emf, change_v, last_pass):
    emf = np.array([o["emf"] for o in rows])
    fig, axs = plt.subplots(2, 2, figsize=(10.5, 7.6), sharex=True)
    for ax in axs.flat:
        if fail_emf is not None:
            ax.axvspan(3.9, fail_emf, color=S.AMBER, alpha=0.10, lw=0)
            ax.axvline(fail_emf, color=S.AMBER, lw=1.0, ls="--")
        ax.set_xlim(6.55, 3.9)
    ax = axs[0, 0]
    ax.plot(emf, [o["vbat_avg"] for o in rows], color=S.BLUE, marker="o", ms=4, label="VBAT (loaded, avg)")
    ax.plot(emf, [o["vl_avg"] for o in rows], color=S.GREEN, marker="s", ms=4, label="VL (avg)")
    ax.plot(emf, [o["vl_min"] for o in rows], color=S.GREEN, ls=":", lw=1.2, label="VL (min)")
    ax.plot(emf, [o["voh"] for o in rows], color=S.RED, marker="^", ms=4, ls="--", label="comparator high")
    ax.plot(emf, [o["vref"] for o in rows], color=S.GREY, marker="d", ms=4, label="VREF")
    for lvl, lab, x_, ha in ((v("ne555_vcc_min"), "NE555 min %.1f V" % v("ne555_vcc_min"), 3.95, "right"),
                             (v("lm358_vcc_min"), "LM358 min %.1f V" % v("lm358_vcc_min"), 6.5, "left")):
        ax.axhline(lvl, color=S.GREY, lw=0.8, ls=":")
        ax.text(x_, lvl + 0.05, lab, fontsize=8, color=S.GREY, va="bottom", ha=ha)
    ax.set_ylim(0.5, 7.9)
    ax.set_ylabel("Voltage (V)")
    ax.set_title("(a) Rails sag with the cells; VREF tracks VL", fontsize=10)
    ax.legend(loc="upper right", fontsize=8, ncol=3, columnspacing=1.0, handlelength=1.8, frameon=True,
              framealpha=1.0, edgecolor="white")
    ax = axs[0, 1]
    ax.plot(emf, [o["ctr_white_min"] for o in rows], color=S.BLUE, marker="o", ms=4, label="CTR$_{white,min}$")
    ax.plot(emf, [o["ctr_tape_max"] for o in rows], color=S.RED, marker="s", ms=4, ls="--", label="CTR$_{tape,max}$")
    ax.axhline(EST_WHITE, color=S.BLUE, lw=0.8, ls="-.")
    ax.axhline(EST_TAPE, color=S.RED, lw=0.8, ls="-.")
    ax.text(6.5, EST_WHITE * 1.08, "white estimate %.2g" % EST_WHITE, fontsize=8, color=S.BLUE)
    ax.text(6.5, EST_TAPE * 1.08, "tape estimate %.3g" % EST_TAPE, fontsize=8, color=S.RED)
    ax.set_yscale("log")
    ax.set_ylim(5e-4, 5e-2)
    ax.set_ylabel("Surface CTR (A/A)")
    ax.set_title("(b) CTR limits drift up as VL falls, still inside the estimates", fontsize=10)
    ax.legend(loc="center", bbox_to_anchor=(0.5, 0.66), ncol=2, fontsize=8)
    ax = axs[1, 0]
    ax.plot(emf, [o["q5_ib"] * 1e3 for o in rows], color=S.BLUE, marker="o", ms=4, label="TIP31C base current")
    ax.set_ylabel("I$_{B5}$, on-phase (mA)")
    ax.set_title("(c) Base drive falls ~linearly with VL", fontsize=10)
    ax.set_xlabel("Battery EMF, open circuit (V)  ← fresh … drained →")
    ax.legend(loc="upper right", fontsize=8)
    ax = axs[1, 1]
    vce = np.array([o["tip31_vce"] for o in rows])
    ax.plot(emf, vce, color=S.RED, marker="s", ms=4, label="TIP31C VCE (on, median)")
    ax.axhline(VCE_SAT_LIMIT, color=S.GREY, ls=":", lw=1.0)
    ax.text(6.5, VCE_SAT_LIMIT - 0.02, "fail limit used: VCE(on) > %.1f V" % VCE_SAT_LIMIT, fontsize=8,
            color=S.GREY, va="top")
    ax.axhline(VCE_HEALTHY, color=S.GREY, ls="-.", lw=0.8)
    ax.text(6.5, VCE_HEALTHY + 0.01, "deep saturation: ≤ %.2f V" % VCE_HEALTHY, fontsize=8, color=S.GREY,
            va="bottom")
    ax.set_ylim(0, max(0.62, vce.max() * 1.1))
    ax.set_ylabel("VCE while on (V)")
    ax.set_xlabel("Battery EMF, open circuit (V)  ← fresh … drained →")
    ax.set_title("(d) TIP31C saturation and failure criteria (typical β)" if vce.max() <= VCE_HEALTHY
                 else "(d) Low-side switch leaves saturation on drained cells", fontsize=10)
    ax.legend(loc="lower left", fontsize=8)
    # failure reasons: first EMF at which each criterion trips
    first = []
    for key, lab in G_CRIT:
        hit = [o for o in rows if key in o["fail_keys"]]
        if hit:
            first.append((hit[0]["emf"], lab))
    lines = ["%s: from EMF %.2f V" % (lab, e) for e, lab in sorted(first, reverse=True)]
    if not lines:
        lines = ["no criterion trips down to EMF %.2f V" % emf.min()]
    ax.text(0.97, 0.72, "Failure criteria tripped (shaded):\n" + "\n".join(lines), transform=ax.transAxes,
            ha="right", va="top", fontsize=8, color="#404040",
            bbox=dict(boxstyle="round,pad=0.35", fc="white", ec=S.LIGHT, lw=0.8))
    if fail_emf is not None:
        axs[0, 0].annotate("first failure\nEMF %.2f V" % fail_emf, xy=(fail_emf, 0.72), xycoords=("data", "axes fraction"),
                           xytext=(4, 0), textcoords="offset points", ha="left", va="center", fontsize=8.5,
                           color=S.AMBER)
    crit = "; ".join(last_pass.get("next_fail", [])) or "none"
    fig.suptitle("Battery-life sweep (Rbat 1 → 3 Ω), typical parts: last pass at loaded VBAT %.2f V (EMF %.2f V) → "
                 "change cells ≈ %.1f V\nFirst failure at EMF %.2f V: %s" % (
                     last_pass["vbat_avg"], last_pass["emf"], change_v,
                     fail_emf if fail_emf is not None else float("nan"), crit),
                 x=0.01, ha="left", fontsize=11, fontweight="bold")
    fig.tight_layout()
    S.save(fig, "sim_battery_sweep")


# ===========================================================================
# I. Monte Carlo (reduced deck)
# ===========================================================================
MC_N = 200
MC_TOL = 0.05
MC_RES = ["R1", "R3", "R21", "R5", "R7", "R22", "R11", "R13", "R23", "R15"]


def mc_sample(rng, i, op):
    vals = {ref: pv(ref) * (1 + rng.uniform(-MC_TOL, MC_TOL)) for ref in MC_RES}
    b3 = rng.uniform(v("hfe_pn2222_min"), 300)
    b5 = rng.uniform(v("hfe_tip31_min"), 60)
    vref = v("vref_set") + rng.uniform(-0.05, 0.05)
    if i == 0:   # run 0 = nominal
        vals = {ref: pv(ref) for ref in MC_RES}
        b3, b5, vref = 200.0, 60.0, v("vref_set")
    return vals, b3, b5, vref


def mc_one(i, sample, op, keep=False):
    vals, b3, b5, vref = sample
    surf = pwl([(0, 1e-4), (0.010, 0.008), (0.020, 1e-4), (0.0205, 0.02), (0.035, 0.02)])
    emf = "PWL(0 %.4g 0.025 %.4g 0.0251 0 0.035 0)" % (op["speed"], op["speed"])
    dat = "mc_%03d.dat" % i if not keep else "../results/raw/I_mc_nominal.dat"
    text = N.channel_deck(
        "I - Monte Carlo run %d (b3 %.0f, b5 %.1f, VREF %.3f)" % (i, b3, b5, vref),
        op["vl"], op["pwm_voh"], op["vm"], op["speed"], RV1, surf, ".tran 2u 0.035 0 2u",
        control(dat, VEC_CH), values=vals, models={"Q3": "PN2222_MC", "Q5": "TIP31C_MC"},
        vref_force=vref, emf_spec=emf, extra=N.mc_models(b3, b5),
        notes=["CTR triangle 0-20 ms (trip points), white 20.5-35 ms; motor running EMF until 25 ms,",
               "then EMF = 0 (stalled / start-up) to 35 ms.  VREF forced = meter-trimmed set point."])
    if keep:
        r = run_deck("I_monte_carlo_nominal.cir", text, dat=dat)
    else:
        r = run_deck("mc_%03d.cir" % i, text, directory=TMP, dat=dat, keep_dat=False)
    r["iph"] = r["sens_l"] / (vals["R3"] + vals["R21"]) + (r["sens_l"] - r["inp_l"]) / vals["R5"]
    re_ = vals["R3"] + vals["R21"]
    ev = transitions(r, "out_l", 0.0)
    tri = [e for e in ev if e[0] < 0.0200]           # triangle part only (0-20 ms)
    rise = [te for te, k in tri if k == "rise"]
    fall = [te for te, k in tri if k == "fall"]
    o = dict(i=i, b3=b3, b5=b5, vref=vref, **{"R_" + k: x for k, x in vals.items()})
    tr, tf = trip_time(r, rise[0], "rise"), trip_time(r, fall[0], "fall")
    o["rise"] = r.at("iph", tr) * R_E   # referred to the nominal 20 k: same scale as B/calc
    o["fall"] = r.at("iph", tf) * R_E
    o["rise_ctr"] = r.at("iph", tr) / r.at("iled_l", tr)
    o["fall_ctr"] = r.at("iph", tf) / r.at("iled_l", tf)
    o["rise_vs0"] = r.at("iph", tr) * re_
    o["fall_vs0"] = r.at("iph", tf) * re_
    o["width"] = o["rise"] - o["fall"]
    o["q5_ib_run"] = r.at("q5_ib", 0.0245)
    o["vce_run"] = r.at("mot_l", 0.0245)
    o["q5_ib_stall"] = r.at("q5_ib", 0.034)
    o["vce_stall"] = r.at("mot_l", 0.034)
    o["ic_stall"] = r.at("q5_ic", 0.034)
    o["n_events"] = len(tri)
    return o


def analysis_I(op):
    rng = np.random.default_rng(311)
    samples = [mc_sample(rng, i, op) for i in range(MC_N)]
    os.makedirs(TMP, exist_ok=True)
    mc_one(0, samples[0], op, keep=True)
    with ThreadPoolExecutor(WORKERS) as ex:
        outs = list(ex.map(lambda i: mc_one(i, samples[i], op), range(MC_N)))
    shutil.rmtree(TMP, ignore_errors=True)
    keys = list(outs[0].keys())
    with open(os.path.join(RES, "monte_carlo.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(keys)
        for o in outs:
            w.writerow(["%.6g" % o[k] if isinstance(o[k], float) else o[k] for k in keys])
    return outs


def figure_I(outs):
    nom = outs[0]
    rise = np.array([o["rise"] for o in outs])
    fall = np.array([o["fall"] for o in outs])
    ib = np.array([o["q5_ib_run"] for o in outs]) * 1e3
    vst = np.array([o["vce_stall"] for o in outs])
    b5 = np.array([o["b5"] for o in outs])
    cw = np.array([o["rise_ctr"] for o in outs])
    ct = np.array([o["fall_ctr"] for o in outs])
    fig, axs = plt.subplots(2, 2, figsize=(10.5, 7))
    ax = axs[0, 0]
    bins = np.linspace(min(fall.min(), rise.min()) - 0.02, max(fall.max(), rise.max()) + 0.02, 45)
    ax.hist(fall, bins=bins, color=S.RED, alpha=0.75, label="falling trip", edgecolor="white", lw=0.5)
    ax.hist(rise, bins=bins, color=S.BLUE, alpha=0.75, label="rising trip", edgecolor="white", lw=0.5)
    for x_, c_ in ((nom["rise"], S.BLUE), (nom["fall"], S.RED)):
        ax.axvline(x_, color=c_, lw=0.9, ls=":")
    ax.set_xlabel("Trip point, unloaded sensor voltage $I_{ph}R_E$ (V)")
    ax.set_ylabel("Runs")
    ax.set_title("(a) Trip points: rise %.3f–%.3f V, fall %.3f–%.3f V;\nhysteresis width %.3f–%.3f V" % (
        rise.min(), rise.max(), fall.min(), fall.max(), (rise - fall).min(), (rise - fall).max()), fontsize=10)
    ax.legend(loc="upper center")
    ax = axs[0, 1]
    lb = np.logspace(-4, -1.5, 60)
    ax.hist(ct, bins=lb, color=S.RED, alpha=0.75, label="CTR$_{tape,max}$", edgecolor="white", lw=0.5)
    ax.hist(cw, bins=lb, color=S.BLUE, alpha=0.75, label="CTR$_{white,min}$", edgecolor="white", lw=0.5)
    ax.axvline(EST_TAPE, color=S.GREY, ls="-.", lw=0.9)
    ax.axvline(EST_WHITE, color=S.GREY, ls="-.", lw=0.9)
    ax.text(EST_TAPE, ax.get_ylim()[1] * 0.9, "tape est. ", ha="right", fontsize=8, color=S.GREY)
    ax.text(EST_WHITE, ax.get_ylim()[1] * 0.9, "white est. ", ha="right", fontsize=8, color=S.GREY)
    ax.set_xscale("log")
    ax.set_xlabel("Surface CTR limit (A/A)")
    ax.set_title("(b) Worst-case margins: white ×%.1f, tape ×%.1f" % (EST_WHITE / cw.max(), ct.min() / EST_TAPE),
                 fontsize=10)
    ax.legend(loc="center left")
    ax = axs[1, 0]
    ax.hist(ib, bins=30, color=S.BLUE, alpha=0.85, edgecolor="white", lw=0.5)
    ax.axvline(ib[0], color=S.GREY, ls=":", lw=0.9)
    ax.set_xlabel("TIP31C base current while running (mA)")
    ax.set_ylabel("Runs")
    ax.set_title("(c) Q5 base drive, running: min %.1f mA, nominal %.1f mA" % (ib.min(), ib[0]), fontsize=10)
    ax.set_xlabel("TIP31C base current while running (mA; dotted = MC nominal run)")
    ax = axs[1, 1]
    vrun = np.array([o["vce_run"] for o in outs])
    ax.scatter(b5, vst, s=12, color=S.RED, alpha=0.7, edgecolor="none", label="stalled motor (start-up, EMF = 0)")
    ax.scatter(b5, vrun, s=12, color=S.BLUE, alpha=0.7, edgecolor="none", label="running (nominal EMF)")
    iw = int(np.argmax(vst))
    ax.annotate("worst start-up VCE %.2f V\n(β = %.1f, I$_C$ = %.2f A)" % (vst[iw], b5[iw], outs[iw]["ic_stall"]),
                (b5[iw], vst[iw]), xytext=(b5[iw] + 4, vst.max() * 1.15), textcoords="data", fontsize=8.5,
                va="bottom",
                arrowprops=dict(arrowstyle="-", color="#555555", lw=0.7))
    ax.axhline(VCE_HEALTHY, color=S.GREY, ls="-.", lw=0.8)
    ax.text(60, VCE_HEALTHY + 0.008, "deep saturation ≤ %.2f V" % VCE_HEALTHY, ha="right", va="bottom",
            fontsize=8, color=S.GREY)
    ax.set_ylim(0, max(vst.max() * 1.65, VCE_HEALTHY * 1.8))
    ax.set_xlabel("TIP31C current gain β (sampled 25–60)")
    ax.set_ylabel("TIP31C VCE while on (V)")
    ax.set_title("(d) TIP31C VCE: running ≤ %.2f V, start-up (stall) ≤ %.2f V" % (vrun.max(), vst.max()),
                 fontsize=10)
    ax.legend(loc="upper right", fontsize=8)
    fig.suptitle("Tolerance Monte Carlo - %d runs on a reduced deck: left channel only, ideal DC rails\n"
                 "(no PWM ripple, no TCRT5000 gain spread); resistors ±5 %%, VREF ±50 mV, β PN2222A %.0f–300, "
                 "TIP31C %.0f–60" % (len(outs), v("hfe_pn2222_min"), v("hfe_tip31_min")),
                 x=0.01, ha="left", fontsize=11.5, fontweight="bold")
    fig.tight_layout()
    S.save(fig, "sim_monte_carlo")


# ===========================================================================
# H. calibration
# ===========================================================================
def h_vbat(rbat, bypass=False):
    ov = {("Q3", "C"): "VBAT", ("Q4", "C"): "VBAT"} if bypass else None
    name = "H_cal_%s_r%.3f" % ("bypass" if bypass else "pwm", rbat)
    r = robot_run(name, "H - calibration probe", v("bat_emf_fresh"), rbat, "DC %g" % W, "DC %g" % W,
                  TRAN_STD.format(stop=0.75), override=ov)
    vb = r.avg("vbat", *align(r, 0.65, 0.75))
    start_min = r.mn("vbat", 2e-3, 0.1)
    for ext in (".cir",):
        os.remove(os.path.join(DECKS, name + ext))
    os.remove(os.path.join(RAW, name + ".dat"))
    return vb, start_min


def analysis_H():
    target = v("vbat_loaded_meas")
    lo, hi = 1.0, 15.0
    hist = []
    for _ in range(9):
        mid = 0.5 * (lo + hi)
        vb, _ = h_vbat(mid)
        hist.append((mid, vb))
        if vb > target:
            lo = mid
        else:
            hi = mid
    # refine with linear interpolation between the bracketing points
    (r1, v1), (r2, v2) = sorted(hist, key=lambda p: abs(p[1] - target))[:2]
    rcal = r1 + (target - v1) * (r2 - r1) / (v2 - v1) if v2 != v1 else r1
    vb_cal, _ = h_vbat(rcal)
    # alternatives at the nominal 1 ohm
    vb_bypass, start_min_bypass = h_vbat(v("bat_r_fresh"), bypass=True)
    vb_nom, start_min_nom = h_vbat(v("bat_r_fresh"))
    return dict(rcal=rcal, vb_cal=vb_cal, hist=hist, vb_bypass=vb_bypass, start_min_nom=start_min_nom,
                start_min_bypass=start_min_bypass, vb_nom=vb_nom)


# ===========================================================================
# main
# ===========================================================================
RV1 = None


def main():
    global RV1
    os.makedirs(RAW, exist_ok=True)
    os.makedirs(RES, exist_ok=True)
    import calculations as CALC   # writes analysis/calculations.json and docs/design/calculations.md
    calc = CALC.results()
    log("hand calculations done (%d results)" % len(calc))

    # ---- RV1: the pot is trimmed for VREF = 1.5 V on fresh cells while running -----------------
    RV1 = N.rv1_split(v("vref_set"), calc["vl"]["value"])
    for _ in range(2):
        m = analysis_A_run("fresh", v("bat_emf_fresh"), v("bat_r_fresh"))
        RV1 = N.rv1_split(v("vref_set"), m["vl"])
    log("RV1 trimmed: %.0f / %.0f ohm (VREF %.3f V at VL %.3f V)" % (RV1[0], RV1[1], m["vref"], m["vl"]))
    put("rv1_low_sim", RV1[1], "ohm", "RV1 wiper-to-pin-3 resistance giving VREF = 1.5 V on fresh cells (sim trim)")

    # ---- stage 1: everything that only needs RV1 ------------------------------------------------
    jobs = [("A_" + s, (lambda s=s, e=e, rb=rb: analysis_A_run(s, e, rb))) for s, e, rb in STATES]
    jobs += [("C_fresh", lambda: analysis_C_run("fresh", v("bat_emf_fresh"), v("bat_r_fresh"))),
             ("C_weak", lambda: analysis_C_run("weak", v("bat_emf_weak"), v("bat_r_weak")))]
    jobs += [("D_%d" % rx, (lambda rx=rx: analysis_D_run(rx))) for rx in RX_LIST]
    jobs += [("D_bypass", lambda: analysis_D_run(100e3, bypass=True))]
    jobs += [("F_fresh", lambda: analysis_F_run("fresh", v("bat_emf_fresh"), v("bat_r_fresh"))),
             ("F_weak", lambda: analysis_F_run("weak", v("bat_emf_weak"), v("bat_r_weak")))]
    jobs += [("G_%d" % i, (lambda e=e, i=i: analysis_F_run(
        "g", e, g_rbat(e), name="G_battery_%02d" % i, tape=G_TAPE, stop=G_STOP, win=G_WIN)))
        for i, e in enumerate(G_EMF)]
    R1 = parallel(jobs)
    log("stage 1 done (%d full-robot runs)" % len(jobs))

    # ---- A: operating points -----------------------------------------------------------------
    ops = {s: R1["A_" + s] for s, _, _ in STATES}
    for s, e, rb in STATES:
        ops[s]["emf"], ops[s]["rbat"] = e, rb

    # ---- stage 2: B, H, I (need the fresh op) --------------------------------------------------
    opf = ops["fresh"]
    R2 = parallel([("B", lambda: analysis_B(opf)), ("H", analysis_H)])
    hyst, cal = R2["B"], R2["H"]
    log("B (hysteresis) and H (calibration) done")
    mc = analysis_I(opf)
    log("I (Monte Carlo, %d runs) done" % len(mc))
    ops["cal"] = analysis_A_run("cal", v("bat_emf_fresh"), cal["rcal"],
                                notes=["Rbat calibrated so the running VBAT matches the measured 5.3 V (M18)."])
    ops["cal"]["emf"], ops["cal"]["rbat"] = v("bat_emf_fresh"), cal["rcal"]
    log("A (calibrated) done")

    # ---------------------------------------------------------------------------------------------
    # write A
    req = ["vbat", "vl", "vm", "vref", "iled", "vsens_white", "vsens_tape", "cmp_high", "cmp_low",
           "tip31_vce", "q5_ib", "motor_i", "ibat"]
    extra = ["motor_i_on", "motor_v", "speed", "ibat_idle", "pwm_voh", "pwm_freq", "pwm_duty", "vl_pp",
             "vref_pp", "vm_avg", "vbat_on", "q3_p", "q5_p", "ctr_white_min", "ctr_tape_max", "vin_white"]
    for s in ("fresh", "half", "weak", "cal"):
        for k in req + extra:
            u, d = OP_DESC[k]
            put("op_%s_%s" % (s, k), ops[s][k], u, "%s [%s cells: EMF %.2f V, Rbat %.2f ohm]" % (
                d, s, ops[s]["emf"], ops[s]["rbat"]))
        put("op_%s_vbat_start_min" % s, ops[s]["vbat_start_min"], "V",
            "VBAT minimum during the first 100 ms after switch-on (both motors starting) [%s]" % s)
        put("op_%s_vl_start_min" % s, ops[s]["vl_start_min"], "V", "VL minimum during start-up [%s]" % s)
    with open(os.path.join(RES, "operating_points.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["quantity", "unit", "fresh", "half", "weak", "calibrated"])
        w.writerow(["battery EMF", "V"] + ["%.3f" % ops[s]["emf"] for s in ("fresh", "half", "weak", "cal")])
        w.writerow(["battery Rbat", "ohm"] + ["%.3f" % ops[s]["rbat"] for s in ("fresh", "half", "weak", "cal")])
        for k in req + extra + ["vbat_start_min", "vl_start_min"]:
            u, d = OP_DESC.get(k, ("V", k))
            w.writerow([d, u] + ["%.5g" % ops[s][k] for s in ("fresh", "half", "weak", "cal")])

    # ---- B
    put("hyst_rise", hyst["rise"], "V", "Rising trip (tape→white), unloaded sensor voltage I_ph*R_E (fresh rails)")
    put("hyst_fall", hyst["fall"], "V", "Falling trip (white→tape), unloaded sensor voltage I_ph*R_E")
    put("hyst_width", hyst["width"], "V", "Hysteresis width (unloaded sensor voltage)")
    put("hyst_rise_node", hyst["rise_node"], "V", "Rising trip as seen on the sensor node (row 15/25)")
    put("hyst_fall_node", hyst["fall_node"], "V", "Falling trip as seen on the sensor node")
    put("hyst_rise_ctr", hyst["rise_ctr"], "A/A", "Surface CTR at the rising trip (ideal-rail deck)")
    put("hyst_fall_ctr", hyst["fall_ctr"], "A/A", "Surface CTR at the falling trip (ideal-rail deck)")
    put("hyst_vref", hyst["vref"], "V", "VREF in the hysteresis deck")

    # ---- C
    Cruns = {t: R1["C_" + t][0] for t in ("fresh", "weak")}
    Couts = {t: R1["C_" + t][1] for t in ("fresh", "weak")}
    put("ctr_white_min", Couts["fresh"]["white_min"], "A/A",
        "Min. surface CTR that turns the comparator to 'white' (full robot, fresh, PWM ripple included)")
    put("ctr_tape_max", Couts["fresh"]["tape_max"], "A/A",
        "Max. surface CTR that still turns the comparator to 'tape' (full robot, fresh)")
    put("ctr_white_min_weak", Couts["weak"]["white_min"], "A/A", "As ctr_white_min, weak cells")
    put("ctr_tape_max_weak", Couts["weak"]["tape_max"], "A/A", "As ctr_tape_max, weak cells")
    for t in ("fresh", "weak"):
        put("ctr_margin_white_%s" % t, EST_WHITE / Couts[t]["white_min"], "x",
            "Estimated white CTR (%.3g) / CTR_white_min [%s]" % (EST_WHITE, t))
        put("ctr_margin_tape_%s" % t, Couts[t]["tape_max"] / EST_TAPE, "x",
            "CTR_tape_max / estimated tape CTR (%.3g) [%s]" % (EST_TAPE, t))
        put("ctr_sweep_events_%s" % t, Couts[t]["n_events"], "", "Comparator transitions in the CTR sweep "
            "(2 = clean, no chatter) [%s]" % t)
    figure_C(Cruns, Couts, ops)

    # ---- D/E
    Drows = [R1["D_%d" % rx][1] for rx in RX_LIST]
    rnom = R1["D_%d" % v("pwm_rx_nominal")][0]
    onom = R1["D_%d" % v("pwm_rx_nominal")][1]
    ref = R1["D_bypass"][1]
    calc_sweep = dict(sweep=CALC.CALC_PWM_SWEEP)
    with open(os.path.join(RES, "pwm_sweep.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["rx_ohm", "ry_ohm", "freq_Hz", "duty_pct", "t_high_ms", "t_low_ms", "voh_V",
                    "duty_calc_pct", "freq_calc_Hz", "speed_emf_V", "speed_pct_of_100pct_duty",
                    "motor_i_avg_A", "ibat_avg_A", "vbat_avg_V"])
        for o, c in zip(Drows, CALC.CALC_PWM_SWEEP):
            w.writerow(["%.0f" % o["rx"], "%.0f" % (v("rv2") - o["rx"]), "%.2f" % o["freq"], "%.2f" % o["duty"],
                        "%.4f" % (o["th"] * 1e3), "%.4f" % (o["tl"] * 1e3), "%.3f" % o["voh"],
                        "%.2f" % c[1], "%.2f" % c[2], "%.4f" % o["speed"], "%.2f" % (100 * o["speed"] / ref["speed"]),
                        "%.5f" % o["motor_i"], "%.5f" % o["ibat"], "%.4f" % o["vbat"]])
        w.writerow(["bypass(100%)", "", "", "100", "", "", "", "", "", "%.4f" % ref["speed"], "100",
                    "%.5f" % ref["motor_i"], "%.5f" % ref["ibat"], "%.4f" % ref["vbat"]])
    fr = [o["freq"] for o in Drows]
    du = [o["duty"] for o in Drows]
    put("pwm_freq_min", min(fr), "Hz", "PWM frequency, minimum over Rx 5-95 k (fresh)")
    put("pwm_freq_max", max(fr), "Hz", "PWM frequency, maximum over Rx 5-95 k (fresh)")
    put("pwm_duty_min", min(du), "%", "PWM duty at Rx = 5 k")
    put("pwm_duty_max", max(du), "%", "PWM duty at Rx = 95 k")
    put("pwm_freq_nominal", onom["freq"], "Hz", "PWM frequency at the nominal Rx = 59 k (fresh)")
    put("pwm_duty_nominal", onom["duty"], "%", "PWM duty at Rx = 59 k (fresh)")
    put("pwm_voh", onom["voh"], "V", "555 output high level, nominal, fresh (loaded by both Q3)")
    put("pwm_th_rx5k", Drows[0]["th"] * 1e3, "ms", "555 high time at Rx = 5 k (cf. student LTspice M19 0.4106 ms)")
    put("motor_start_peak_i", onom["start_peak"], "A", "Peak motor current after switch-on (left motor, nominal PWM, fresh)")
    put("motor_settle_95_ms", onom["t_settle95"] * 1e3, "ms", "Time for speed to reach 95 % of final after switch-on")
    put("motor_run_i", ops["fresh"]["motor_i"], "A", "Average running current per motor (fresh, nominal PWM)")
    put("motor_run_i_on", ops["fresh"]["motor_i_on"], "A", "Motor current during the on-phase (fresh, nominal)")
    put("motor_i_100pct", ref["motor_i"], "A", "Average motor current at 100 % duty (pre-555 build reference)")
    put("speed_at_nominal_duty_pct", 100 * onom["speed"] / ref["speed"], "%",
        "Wheel speed at the nominal 59 % setting relative to 100 % duty (pre-555 build)")
    mk = rnom.m(*D_WIN)
    put("flyback_peak_v", float(rnom["mot_l"][mk].max()), "V", "Peak TIP31C collector voltage at PWM turn-off (D5 clamp)")
    put("flyback_over_vm", float((rnom["mot_l"] - rnom["vm"])[mk].max()), "V",
        "Peak collector voltage above VM at turn-off (= D5 forward drop)")
    put("flyback_d5_peak_i", float(rnom["d5_id"][mk].max()), "A", "Peak flyback-diode current")
    put("tip31_vce_sat", ops["fresh"]["tip31_vce"], "V", "TIP31C VCE(sat) while on (fresh, nominal)")
    put("q3_p_avg", ops["fresh"]["q3_p"], "W", "Q3 PN2222A average dissipation (fresh, nominal)")
    put("q5_p_avg", ops["fresh"]["q5_p"], "W", "Q5 TIP31C average dissipation (fresh, nominal)")
    figure_D(Drows, calc_sweep)
    figure_E(Drows, ref, rnom, calc)

    # ---- F
    F = {t: R1["F_" + t] for t in ("fresh", "weak")}
    lines = []
    for t in ("fresh", "weak"):
        r, o = F[t]
        put("line_%s_left_transitions" % t, o["nL"], "", "Left comparator transitions after 50 ms (expect 2)")
        put("line_%s_right_transitions" % t, o["nR"], "", "Right comparator transitions after 50 ms (expect 0)")
        put("line_%s_vbat_min" % t, o["vbat_min"], "V", "VBAT minimum after 50 ms [%s]" % t)
        put("line_%s_vl_min" % t, o["vl_min"], "V", "VL minimum after 50 ms [%s]" % t)
        put("line_%s_left_off_ms" % t, o["t_off"] * 1e3, "ms", "Left comparator falls (motor off); tape edge starts at 300 ms")
        put("line_%s_left_on_ms" % t, o["t_on"] * 1e3, "ms", "Left comparator rises (motor on); tape edge ends from 400 ms")
        put("line_%s_vref_ripple" % t, o["vref_pp"], "V", "VREF ripple p-p from the PWM [%s]" % t)
        put("line_%s_vl_ripple" % t, o["vl_pp"], "V", "VL ripple p-p from the PWM [%s]" % t)
        put("line_%s_sens_white_ripple" % t, o["sens_white_pp"], "V", "Sensor ripple over white p-p [%s]" % t)
        put("line_%s_sens_tape_ripple" % t, o["sens_tape_pp"], "V", "Sensor ripple over tape p-p [%s]" % t)
        put("line_%s_sens_tape" % t, o["sens_tape"], "V", "Sensor node over tape, average [%s]" % t)
        put("line_%s_left_motor_i" % t, o["mL_i"], "A", "Left motor average current before the crossing [%s]" % t)
        put("line_%s_right_motor_i" % t, o["mR_i"], "A", "Right motor average current before the crossing [%s]" % t)
        put("line_%s_left_speed" % t, o["mL_spd"], "V", "Left motor speed (back-EMF) before the crossing [%s]" % t)
        put("line_%s_left_speed_after_tape" % t, o["mL_spd_tape_end"], "V", "Left speed at 400 ms after coasting [%s]" % t)
        put("line_%s_restart_peak_i" % t, o["restart_peak"], "A", "Left motor current peak when it restarts after the tape [%s]" % t)
        put("line_%s_pass" % t, int(o["ok"]), "", "1 = correct steering response [%s]" % t)
        csv_F(r, t)
        figure_F(r, o, t, dict(emf=ops[t]["emf"], duty=ops[t]["pwm_duty"]))
        lines.append(o)

    # ---- G
    Grows = []
    fail_emf = None
    for i, e in enumerate(G_EMF):
        o = R1["G_%d" % i][1]
        o["emf"], o["rbat"] = float(e), g_rbat(e)
        o["fails"] = g_eval(o)
        o["speed_pct"] = 100 * o["mL_spd"] / R1["G_0"][1]["mL_spd"]
        Grows.append(o)
        if o["fails"] and fail_emf is None:
            fail_emf = float(e)
    last_pass = [o for o in Grows if not o["fails"] and (fail_emf is None or o["emf"] > fail_emf)][-1]
    healthy = [o for o in Grows if not o["fails"] and o["tip31_vce"] <= VCE_HEALTHY
               and (fail_emf is None or o["emf"] > fail_emf)]
    last_healthy = healthy[-1]
    change_v = math.ceil(last_healthy["vbat_avg"] * 10) / 10
    first_fail = Grows[[o["emf"] for o in Grows].index(fail_emf)] if fail_emf is not None else None
    last_pass["next_fail"] = first_fail["fails"] if first_fail else []
    crit_txt = ("steering (L 2 / R 0 comparator transitions), VL min >= %.1f V (LM358), loaded VBAT >= %.1f V "
                "(NE555 rated supply), TIP31C VCE(on) <= %.1f V, CTR limits inside the white/tape estimates"
                % (v("lm358_vcc_min"), v("ne555_vcc_min"), VCE_SAT_LIMIT))
    bind = "; ".join(first_fail["fails"]) if first_fail else "none"
    # loaded VBAT crosses the NE555 rated supply: interpolate EMF between sweep points
    vb = np.array([o["vbat_avg"] for o in Grows])
    em = np.array([o["emf"] for o in Grows])
    ne555_emf = float(np.interp(v("ne555_vcc_min"), vb[::-1], em[::-1])) if vb.min() < v("ne555_vcc_min") else float("nan")
    with open(os.path.join(RES, "battery_sweep.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["emf_V", "rbat_ohm", "vbat_loaded_avg_V", "vbat_min_V", "vl_avg_V", "vl_min_V", "vref_V",
                    "cmp_high_V", "iled_mA", "ctr_white_min", "ctr_tape_max", "left_transitions",
                    "right_transitions", "q5_ib_mA", "tip31_vce_V", "motor_v_avg_V", "speed_emf_V",
                    "speed_pct_of_fresh", "motor_i_on_mA", "status"])
        for o in Grows:
            w.writerow(["%.3f" % o["emf"], "%.3f" % o["rbat"], "%.4f" % o["vbat_avg"], "%.4f" % o["vbat_min"],
                        "%.4f" % o["vl_avg"], "%.4f" % o["vl_min"], "%.4f" % o["vref"], "%.4f" % o["voh"],
                        "%.3f" % (o["iled"] * 1e3), "%.5f" % o["ctr_white_min"], "%.5f" % o["ctr_tape_max"],
                        o["nL"], o["nR"], "%.3f" % (o["q5_ib"] * 1e3), "%.4f" % o["tip31_vce"],
                        "%.4f" % o["motor_v"], "%.4f" % o["mL_spd"], "%.1f" % o["speed_pct"],
                        "%.1f" % (o["motor_i_on"] * 1e3),
                        "PASS" if not o["fails"] else "FAIL: " + "; ".join(o["fails"])])
    put("fail_emf", fail_emf if fail_emf is not None else float("nan"), "V",
        "Highest battery EMF in the sweep (6.44 -> 4.0 V in 13 steps, Rbat 1 -> 3 ohm) at which any failure "
        "criterion trips. Criteria: " + crit_txt)
    put("fail_reason", 0, "", "Criteria tripped at the first failing sweep point (EMF %s V, loaded VBAT %s V): %s" % (
        "%.2f" % fail_emf if fail_emf is not None else "-",
        "%.2f" % first_fail["vbat_avg"] if first_fail else "-", bind))
    put("fail_vbat_loaded", first_fail["vbat_avg"] if first_fail else float("nan"), "V",
        "Loaded (running) VBAT at the first failing sweep point")
    put("last_pass_emf", last_pass["emf"], "V", "Lowest EMF in the sweep (above the first failure) that passes every "
        "criterion: " + crit_txt)
    put("last_pass_vbat_loaded", last_pass["vbat_avg"], "V",
        "Loaded VBAT (both motors running, average) at the last passing sweep point (same criteria as last_pass_emf)")
    put("hard_limit_vbat_loaded", math.ceil(last_pass["vbat_avg"] * 10) / 10, "V",
        "last_pass_vbat_loaded rounded up to 0.1 V")
    put("ne555_limit_emf", ne555_emf, "V", "EMF at which the loaded VBAT falls to the NE555 rated %.1f V "
        "(linear interpolation between sweep points)" % v("ne555_vcc_min"))
    put("last_healthy_emf", last_healthy["emf"], "V",
        "Lowest passing EMF where the TIP31C is also deep in saturation (VCE(on) <= %.2f V)" % VCE_HEALTHY)
    put("last_healthy_vbat_loaded", last_healthy["vbat_avg"], "V", "Loaded VBAT at that point")
    put("change_cells_v", change_v, "V",
        "Typical-part cell-change level, VBAT measured with both motors running: loaded VBAT at the last sweep point "
        "that passes every criterion (%s) and keeps TIP31C VCE(on) <= %.2f V, rounded up to 0.1 V. The next sweep "
        "point fails on: %s. The report's worst-case-beta rule is derived separately in tools/render_docs.py." % (
            crit_txt, VCE_HEALTHY, bind))
    put("motor_i_on_last_pass", last_pass["motor_i_on"], "A",
        "Left motor on-phase current (median) at the last passing battery-sweep point")
    put("motor_i_on_weak", ops["weak"]["motor_i_on"], "A",
        "Motor on-phase current (median) at the weak-cell operating point (EMF %.2f V, Rbat %.2f ohm)" % (
            ops["weak"]["emf"], ops["weak"]["rbat"]))
    figure_G(Grows, fail_emf, change_v, last_pass)

    # ---- H
    put("cal_rbat", cal["rcal"], "ohm", "Pack resistance that makes the running VBAT = 5.3 V at the nominal PWM (fit)")
    put("cal_vbat_check", cal["vb_cal"], "V", "Running VBAT with the calibrated Rbat (check)")
    put("cal_vbat_nominal_rbat", cal["vb_nom"], "V", "Running VBAT with the nominal 1 ohm pack (nominal PWM)")
    put("cal_vbat_100pct_rbat1", cal["vb_bypass"], "V", "Running VBAT with 1 ohm at 100 % duty (pre-555 build)")
    put("cal_vbat_startup_min_rbat1", cal["start_min_nom"], "V", "VBAT minimum during motor start-up with 1 ohm (nominal PWM)")
    put("cal_vbat_startup_min_100pct", cal["start_min_bypass"], "V", "VBAT minimum during start-up with 1 ohm at 100 % duty")
    with open(os.path.join(RES, "calibration.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["case", "rbat_ohm", "vbat_V", "note"])
        for rb, vb in cal["hist"]:
            w.writerow(["bisection", "%.4f" % rb, "%.4f" % vb, "running average, nominal PWM"])
        w.writerow(["calibrated", "%.4f" % cal["rcal"], "%.4f" % cal["vb_cal"], "target %.2f V (M18)" % v("vbat_loaded_meas")])
        w.writerow(["nominal pack, running", "1.0", "%.4f" % cal["vb_nom"], "nominal PWM"])
        w.writerow(["nominal pack, 100% duty", "1.0", "%.4f" % cal["vb_bypass"], "pre-555 build"])
        w.writerow(["nominal pack, start-up min", "1.0", "%.4f" % cal["start_min_nom"], "first 100 ms"])
        w.writerow(["nominal pack, start-up min 100%", "1.0", "%.4f" % cal["start_min_bypass"], "first 100 ms"])

    # ---- I
    rise = np.array([o["rise"] for o in mc])
    fall = np.array([o["fall"] for o in mc])
    wid = rise - fall
    ib = np.array([o["q5_ib_run"] for o in mc])
    put("mc_runs", len(mc), "", "Monte Carlo runs (run 0 = nominal) on the reduced deck: left channel only, ideal DC "
        "rails (no PWM ripple), no TCRT5000 gain spread; resistors +-5 %, VREF +-50 mV, transistor beta ranges")
    put("mc_rise_min", rise.min(), "V", "MC rising trip, minimum (unloaded sensor V, nominal 20 k scale)")
    put("mc_rise_max", rise.max(), "V", "MC rising trip, maximum")
    put("mc_fall_min", fall.min(), "V", "MC falling trip, minimum")
    put("mc_fall_max", fall.max(), "V", "MC falling trip, maximum")
    put("mc_rise_mean", rise.mean(), "V", "MC rising trip, mean")
    put("mc_rise_std", rise.std(ddof=1), "V", "MC rising trip, standard deviation")
    put("mc_fall_mean", fall.mean(), "V", "MC falling trip, mean")
    put("mc_fall_std", fall.std(ddof=1), "V", "MC falling trip, standard deviation")
    put("mc_width_min", wid.min(), "V", "MC hysteresis width, minimum")
    put("mc_width_max", wid.max(), "V", "MC hysteresis width, maximum")
    put("mc_q5_ib_min", ib.min(), "A", "MC TIP31C base current while running, minimum")
    put("mc_q5_ib_nominal", ib[0], "A", "MC TIP31C base current while running, nominal run")
    put("mc_ctr_white_min_worst", max(o["rise_ctr"] for o in mc), "A/A", "MC worst (highest) CTR needed to read white")
    put("mc_ctr_tape_max_worst", min(o["fall_ctr"] for o in mc), "A/A", "MC worst (lowest) CTR that still reads tape")
    put("mc_vce_stall_max", max(o["vce_stall"] for o in mc), "V",
        "MC worst TIP31C VCE at start-up (stalled motor, EMF = 0) current, reduced deck with ideal rails")
    put("mc_vce_run_max", max(o["vce_run"] for o in mc), "V", "MC worst TIP31C VCE while running")
    put("mc_chatter_runs", sum(1 for o in mc if o["n_events"] != 2), "", "MC runs with anything but 2 clean transitions")
    figure_I(mc)

    # ---- model / lib consistency notes
    put("sim_r_leak", N.R_LEAK_SIM, "ohm", "Simulation-only TIP31C off-state leakage resistor (see netlist_gen)")

    # ---- results.json
    with open(os.path.join(RES, "results.json"), "w") as fh:
        json.dump(RESULTS, fh, indent=1, sort_keys=True)
    calc_vs_sim(calc, ops, hyst, Couts, onom, ref, F, cal, Drows)
    log("all done: %d result keys" % len(RESULTS))


# ===========================================================================
# calc vs sim vs measured
# ===========================================================================
def calc_vs_sim(calc, ops, hyst, Couts, onom, ref, F, cal, Drows):
    c = {k: d["value"] for k, d in calc.items()}
    of = ops["fresh"]
    vs_tape_node_calc = (c["vsens_tape_open"] * (R_IN + R_H) + v("lm358_vol") * R_E) / (R_E + R_IN + R_H)
    rows = [
        # quantity, unit, calc, sim, measured, explanation
        ("VBAT, running average (fresh)", "V", c["vbat_avg"], of["vbat"], 5.3,
         "Measured 5.3 V (M18, motors running) is lower than both. Two bounding cases: the nominal 1 ohm pack "
         "(this row) and the fitted %.1f ohm that reproduces 5.3 V (pack-resistance row). The motor model (7 ohm "
         "winding, estimated) is unvalidated: a motor drawing more current than modelled closes the gap at a lower "
         "pack resistance. Todo T04 (VBAT and VL with both motors running) resolves it." % cal["rcal"]),
        ("VBAT during two-motor start-up (fresh, 1 ohm)", "V", c["vbat_start_dip"], of["vbat_start_min"], 5.3,
         "Calc uses stalled motors with no 555 chopping; the sim start is PWM-chopped and inrush into C5 "
         "is excluded (window starts at 2 ms). The dip lasts tens of ms, too short for a meter's averaged reading, "
         "so it is not offered as the explanation of M18."),
        ("VL, running average", "V", c["vl"], of["vl"], None,
         "M04 (5.5 V, 2026-12-12) was taken with the old sensors and no PWM, so it is not listed as a match."),
        ("VREF", "V", v("vref_set"), of["vref"], 1.5,
         "Input, not an independent check: RV1 is trimmed to the 1.5 V set point in calc and sim. M05 was taken "
         "with the old 10 k pot and discrete sensors (re-measure: todo T03)."),
        ("IR LED current", "mA", c["i_led"] * 1e3, of["iled"] * 1e3, None, ""),
        ("Sensor over white (saturated)", "V", c["vsens_white"], of["vsens_white"], None,
         "Not yet measured with the TCRT5000 (todo T01)."),
        ("Sensor node over tape (output low)", "V", vs_tape_node_calc, of["vsens_tape"], None,
         "Estimated tape CTR 0.001; not yet measured (todo T02)."),
        ("Comparator output high", "V", c["voh"], of["cmp_high"], 4.4,
         "Input, not an independent check: VOH = VL - 1.1 V is calibrated on this reading (4.4 V, M13, with "
         "VL 5.5 V, M04, both 12-12 with the old sensors). The sim value is a time average over the PWM ripple."),
        ("Comparator output low", "V", v("lm358_vol"), of["cmp_low"], 0.05,
         "Input, not an independent check: the model output-low level is set to the measured 0.05 V."),
        ("Rising trip (unloaded sensor V)", "V", c["v_rise"], hyst["rise"], None, ""),
        ("Falling trip (unloaded sensor V)", "V", c["v_fall"], hyst["fall"], None, ""),
        ("Hysteresis width", "V", c["v_hyst"], hyst["width"], None, ""),
        ("Rising trip at the sensor node", "V", c["v_rise_node"], hyst["rise_node"], None, ""),
        ("Falling trip at the sensor node", "V", c["v_fall_node"], hyst["fall_node"], None, ""),
        ("CTR_white_min (fresh)", "A/A", c["ctr_white_min"], Couts["fresh"]["white_min"], None,
         "Sim includes PWM ripple on VL/VREF/LED current: the switch happens at a ripple extreme."),
        ("CTR_tape_max (fresh)", "A/A", c["ctr_tape_max"], Couts["fresh"]["tape_max"], None,
         "Same ripple effect as above."),
        ("PWM frequency, nominal", "Hz", c["pwm_freq"], onom["freq"], None,
         "Agreement needs both the 1N4148 drop and the load-dependent 555 supply (VBAT sags while the "
         "motors conduct); the ideal formula gives 143 Hz."),
        ("PWM duty, nominal", "%", c["pwm_duty"], onom["duty"], None, ""),
        ("555 high time at Rx = 5 k", "ms", None, Drows[0]["th"] * 1e3, 0.4106,
         "Measured value is the student's LTspice cursor reading (M19), not a bench measurement."),
        ("555 output high", "V", op_pwm_voh_calc(c), onom["voh"], 4.6,
         "M17 (4.6 V) was taken before the drivers were connected (no load, VBAT ~6.4 V)."),
        ("Motor current, on-phase", "A", c["motor_i_on"], of["motor_i_on"], None,
         "Calc ignores the D8/TIP31C drops' current dependence and the current that keeps flowing "
         "through D5 after turn-off; see the speed row."),
        ("Motor current, average", "A", c["motor_i_avg"], of["motor_i"], None, ""),
        ("Motor back-EMF (speed), nominal", "V", c["motor_emf"], of["speed"], None,
         "1N4007 model drop at 0.5 A is ~0.85 V vs 0.7 V in the calc, so VM is lower in the sim."),
        ("Speed at nominal duty vs 100 %", "%", c["speed_rel_100"], RESULTS["speed_at_nominal_duty_pct"]["value"], None, ""),
        ("Motor start peak current", "A", c["motor_i_start"], RESULTS["motor_start_peak_i"]["value"], None,
         "Sim start is from switch-on with VL still rising and the 555 chopping the first pulses."),
        ("TIP31C base current", "mA", c["q5_ib"] * 1e3, of["q5_ib"] * 1e3, None,
         "VL sags during the on-phase in the sim, lowering VOH and hence the base drive."),
        ("TIP31C VCE(sat)", "V", L_vce(), of["tip31_vce"], None,
         "Calc uses a round datasheet-typical 0.1 V; the model at forced beta ~5 gives 0.07 V. Both are "
         "deep saturation (todo T06 will settle it)."),
        ("Q3 dissipation, average", "mW", c["q3_p_avg"] * 1e3, of["q3_p"] * 1e3, None, ""),
        ("Flyback clamp peak", "V", c["flyback_clamp"], RESULTS["flyback_peak_v"]["value"], None,
         "Calc uses 0.7 V for D5; the model drop at the switched current is higher."),
        ("Battery current, average (running)", "A", c["ibat_avg"], of["ibat"], None, ""),
        ("VREF ripple from PWM", "V", c["c9_atten_pwm"] * c["vref_ratio"] * of["vl_pp"], of["vref_pp"], None,
         "Calc = first-harmonic attenuation x VREF/VL x simulated VL p-p; the ripple is not sinusoidal."),
        ("Pack resistance matching 5.3 V running", "ohm", c["rbat_for_5p3_avg"], cal["rcal"], None,
         "Upper bounding case (fit), far above a fresh 4xAA pack (~1 ohm, the lower bounding case). With the "
         "unvalidated motor model this lumps pack, holder, switch and wiring resistance together with any "
         "motor current the model misses; T04 decides between the cases."),
        ("VL implied by old VREF range (0.50 V end)", "V", c["hist_vl_from_vref_min"], None, 5.5,
         "Historical cross-check vs M04."),
        ("VL implied by old VREF range (3.08 V end)", "V", c["hist_vl_from_vref_max"], None, 5.5,
         "Historical cross-check vs M04; 2.7 % high is within 5 % resistor tolerance."),
    ]
    out = []
    for q, u, a, s, m_, ex in rows:
        ref_ = a if a is not None else m_
        cmp_ = s if s is not None else m_
        pct = None
        if ref_ not in (None, 0) and cmp_ is not None:
            pct = 100 * (cmp_ - ref_) / ref_
        out.append(dict(quantity=q, calc=a, sim=s, measured=m_, unit=u, pct_diff=pct, explanation=ex))
    with open(os.path.join(RES, "calc_vs_sim.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["quantity", "calc", "sim", "measured", "unit", "pct_diff", "explanation"])
        for o in out:
            w.writerow([o["quantity"]] + ["" if o[k] is None else "%.4g" % o[k] for k in ("calc", "sim", "measured")]
                       + [o["unit"], "" if o["pct_diff"] is None else "%.1f" % o["pct_diff"], o["explanation"]])
    md = ["# Hand calculation vs simulation vs measurement", "",
          "> Generated by `simulation/scripts/run_all.py`. Hand calculations: [calculations.md](calculations.md) "
          "(`analysis/calculations.py`). Simulation: ngspice 42, full Rev C robot unless noted, fresh cells "
          "(EMF 6.44 V, 1 Ω), speed pot at 59 k. Measured: `data/measurements.csv`. "
          "`% diff` is (sim − calc)/calc, or against the measurement when there is no calculation.", "",
          "| Quantity | Calc | Sim | Measured | Unit | % diff | Note |", "|---|---:|---:|---:|---|---:|---|"]
    for o in out:
        flag = ""
        if o["pct_diff"] is not None and abs(o["pct_diff"]) > 10:
            flag = " ⚠"
        md.append("| %s | %s | %s | %s | %s | %s%s | %s |" % (
            o["quantity"], fmt(o["calc"]), fmt(o["sim"]), fmt(o["measured"]), o["unit"],
            "" if o["pct_diff"] is None else "%+.1f" % o["pct_diff"], flag, o["explanation"]))
    md += ["", "⚠ = more than 10 % apart; the note explains why.", ""]
    with open(os.path.join(DOCS, "calc_vs_sim.md"), "w") as fh:
        fh.write("\n".join(md))


def fmt(x):
    if x is None:
        return "—"
    if abs(x) >= 100:
        return "%.0f" % x
    if abs(x) >= 0.01:
        return "%.3g" % x
    return "%.2e" % x


def op_pwm_voh_calc(c):
    return c["vbat_on"] - v("ne555_voh_drop")


def L_vce():
    import calculations as CALC
    return CALC.L("vce_sat_tip31")


if __name__ == "__main__":
    main()
