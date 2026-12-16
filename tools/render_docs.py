#!/usr/bin/env python3
"""
render_docs.py - fill every *.template.md with numbers from the results files.

Sources (never typed by hand):
  R  simulation/results/results.json      (ngspice suite)
  C  analysis/calculations.json           (hand calculations)
  P  design/parameters.py                 (inputs, with provenance)
  E  simulation/results/eco_vm_cap.json   (design-review study)
  D  values derived here from the result CSVs (documented below)

Every R key a template reads is logged to docs/report/key_results.json, so
verification/verify_all.py can prove the published numbers equal the data.

  python3 tools/render_docs.py          # render markdown
  python3 tools/render_docs.py --pdf    # also build docs/report/Line_Following_Robot_Report.pdf
"""
import csv
import glob
import json
import os
import subprocess
import sys

import jinja2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "design"))
import circuit  # noqa: E402
from parameters import P as PARAMS  # noqa: E402


class Values:
    """Attribute access to {key: {value, ...}} with a log of what was read."""

    def __init__(self, data, log=None):
        self._d = {k: (v["value"] if isinstance(v, dict) and "value" in v else v) for k, v in data.items()}
        self._log = log

    def __getattr__(self, k):
        if k.startswith("_"):
            raise AttributeError(k)
        if k not in self._d:
            raise KeyError("unknown result key: %s" % k)
        if self._log is not None:
            self._log[k] = self._d[k]
        return self._d[k]

    __getitem__ = __getattr__


def f(x, nd=2):
    """Format a number with nd decimals (no scientific notation)."""
    return ("%." + str(nd) + "f") % x


def rel(*p):
    return os.path.join(ROOT, *p)


def derived(R, C):
    """Quantities computed from result tables (rules stated in the report)."""
    D = {}
    rows = list(csv.DictReader(open(rel("simulation", "results", "battery_sweep.csv"))))
    # Worst-case cell-change rule: below this loaded VBAT, a TIP31C at its
    # minimum datasheet gain (25) no longer gets enough base current to carry
    # the on-phase motor current in saturation.
    need = C.motor_i_on / PARAMS["hfe_tip31_min"]["value"] * 1e3  # mA
    pts = [(float(r["vbat_loaded_avg_V"]), float(r["q5_ib_mA"])) for r in rows]
    thr = None
    for (v1, i1), (v2, i2) in zip(pts, pts[1:]):
        if i1 >= need > i2:
            thr = v2 + (v1 - v2) * (need - i2) / (i1 - i2)
    D["ib_needed_worst_mA"] = need
    D["change_cells_worst_v"] = thr
    D["change_cells_worst_rounded_v"] = round(thr + 0.05, 1) if thr else 0.0  # rounded up to 0.1 V
    # The rule is the stricter of: the typical-part limit from the sweep (every criterion,
    # including the NE555's rated supply) and the worst-case TIP31C-gain drive limit.
    D["change_cells_rec_v"] = max(R.change_cells_v, D["change_cells_worst_rounded_v"])
    D["change_cells_binding"] = ("typical-part limit (every check, including the NE555 supply)"
                                 if R.change_cells_v >= D["change_cells_worst_rounded_v"]
                                 else "worst-case TIP31C gain")
    first_fail = next(r for r in rows if r["status"] != "PASS")
    D["fail_vbat_loaded"] = float(first_fail["vbat_loaded_avg_V"])
    D["fail_reason_text"] = first_fail["status"].replace("FAIL: ", "")
    D["steering_ok_all"] = all(int(r["left_transitions"]) == 2 and int(r["right_transitions"]) == 0 for r in rows)
    D["last_pass_vbat_loaded"] = R.last_pass_vbat_loaded
    D["mc_fail_bound_pct"] = 300.0 / R.mc_runs  # rule of three, 95 % upper bound with 0 failures
    # Usable capacity to the cell-change point (alkaline AA at ~0.3 A): 1.0 Ah (conservative)
    # to 1.5 Ah (the hand calculation's assumption).
    D["runtime_lo_h"] = 1.0 / C.i_total_budget
    D["runtime_hi_h"] = 1.5 / C.i_total_budget
    cv = list(csv.DictReader(open(rel("simulation", "results", "calc_vs_sim.csv"))))
    cmp_rows = [r for r in cv if (r.get("calc") or "").strip() not in ("", "-", "—") and (r.get("sim") or "").strip() not in ("", "-", "—")]
    D["n_calc_rows"] = len(cmp_rows)
    D["n_calc_gaps"] = sum(1 for r in cmp_rows if abs(float(r["pct_diff"])) > 10)
    D["n_parts"] = len(circuit.PARTS)
    D["n_nets"] = len(circuit.NETS)
    D["n_pins"] = sum(len(v) for v in circuit.NETS.values())
    return D


def render(pdf=False):
    log = {}
    R = Values(json.load(open(rel("simulation", "results", "results.json"))), log)
    clog = {}
    C = Values(json.load(open(rel("analysis", "calculations.json"))), clog)
    P = Values(PARAMS)
    E = json.load(open(rel("simulation", "results", "eco_vm_cap.json")))
    D = Values(derived(R, C))
    M = {r["id"]: r for r in csv.DictReader(open(rel("data", "measurements.csv")))}
    ctx = dict(R=R, C=C, P=P, E=E, D=D, M=M, f=f,
               change_cells_v="%.1f V (the NE555 supply limit; see the battery-life simulation in the report)" % D.change_cells_rec_v)
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True,
                             loader=jinja2.FileSystemLoader(ROOT))
    done = []
    for t in sorted(glob.glob(rel("**", "*.template.md"), recursive=True)):
        if "/.git/" in t:
            continue
        out = t.replace(".template.md", ".md")
        text = env.get_template(os.path.relpath(t, ROOT)).render(**ctx)
        open(out, "w", encoding="utf-8").write(text)
        done.append(os.path.relpath(out, ROOT))
    os.makedirs(rel("docs", "report"), exist_ok=True)
    json.dump({"results": log, "calculations": clog}, open(rel("docs", "report", "key_results.json"), "w"),
              indent=1, sort_keys=True)
    print("rendered:", ", ".join(done), "| %d simulation + %d calculation values published" % (len(log), len(clog)))
    if pdf:
        build_pdf()


def build_pdf():
    src = rel("docs", "report", "REPORT.md")
    out = rel("docs", "report", "Line_Following_Robot_Report.pdf")
    cmd = ["pandoc", src, "-o", out, "--pdf-engine=xelatex",
           "--resource-path", rel("docs", "report"),
           "-V", "geometry:margin=2cm", "-V", "mainfont=DejaVu Serif", "-V", "sansfont=DejaVu Sans",
           "-V", "monofont=DejaVu Sans Mono", "-V", "fontsize=10pt", "-V", "colorlinks=true",
           "-V", "linkcolor=blue", "-V", "urlcolor=blue", "--toc", "--toc-depth=2",
           "-H", rel("tools", "report_header.tex"), "--number-sections",
           "--lua-filter", rel("tools", "pdf_links.lua")]
    subprocess.run(cmd, check=True, cwd=rel("docs", "report"))
    print("pdf:", os.path.relpath(out, ROOT))


if __name__ == "__main__":
    render(pdf="--pdf" in sys.argv)
