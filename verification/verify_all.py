#!/usr/bin/env python3
"""
verify_all.py - one command that proves the repository is self-consistent.

Checks
  1. Canonical design: every pin of every part is on exactly one net.
  2. KiCad: the KiCad netlist (exported by kicad-cli) matches the canonical
     netlist pin-for-pin.  Independent parser, not the generator's own check.
  3. LTspice: the generator's structural + simulation verifier passes, and the
     model library shipped with the LTspice files is identical to the master.
  4. BOM: every canonical part appears exactly once; quantities sum to 52.
  5. Simulation: results exist and the headline behaviours hold (left channel
     switches exactly twice on the line crossing, right channel never).
  6. Hand calcs vs simulation: every compared quantity is within tolerance or
     carries a written explanation.
  7. Documents: no unresolved {{placeholders}}, every relative link/image
     target exists, and every number in the report's key-results table equals
     the value in results.json.

Exit status 0 only if everything passes.  Writes verification/VERIFICATION.md.
"""
import csv
import filecmp
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "design"))
import circuit  # noqa: E402

results = []  # (name, ok, detail)


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print("%-58s %s  %s" % (name, "PASS" if ok else "FAIL", detail))


def rel(*p):
    return os.path.join(ROOT, *p)


# ---------------------------------------------------------------- 1. design
probs = circuit.check()
check("Canonical netlist complete (circuit.py)", not probs,
      "%d parts, %d nets, %d pins" % (len(circuit.PARTS), len(circuit.NETS),
                                       sum(len(v) for v in circuit.NETS.values())) if not probs else "; ".join(probs[:5]))
want_nets = {n: set(map(tuple, v)) for n, v in circuit.NETS.items()}
pin2net = circuit.pin_to_net()

# ---------------------------------------------------------------- 2. KiCad
KICAD_NET = rel("hardware", "kicad", "LineFollower.net")
KICAD_SCH = rel("hardware", "kicad", "LineFollower.kicad_sch")
KICAD_FRESH = False
if os.path.exists(KICAD_SCH):
    tmpnet = "/tmp/_verify_%d.net" % os.getpid()
    if os.path.exists(tmpnet):
        os.remove(tmpnet)
    try:
        r = subprocess.run(["kicad-cli", "sch", "export", "netlist", "-o", tmpnet, KICAD_SCH],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        KICAD_FRESH = r.returncode == 0 and os.path.exists(tmpnet)
    except FileNotFoundError:
        pass
    check("KiCad netlist exported fresh by kicad-cli", KICAD_FRESH,
          "" if KICAD_FRESH else "kicad-cli missing or export failed")
    if KICAD_FRESH:
        KICAD_NET = tmpnet


def kicad_pinmap():
    """symbol pin number -> canonical pin name, per ref (from the generator)."""
    sys.path.insert(0, rel("hardware", "kicad"))
    try:
        import generate_kicad as g  # noqa
        if hasattr(g, "canonical_pin_map"):
            return g.canonical_pin_map()
    except Exception as e:  # pragma: no cover
        print("  (generator import failed: %s)" % e)
    return None


if os.path.exists(KICAD_NET):
    txt = open(KICAD_NET).read()
    got = {}
    for m in re.finditer(r'\(net \(code "?\d+"?\) \(name "([^"]*)"\)(.*?)\)\s*(?=\(net |\)\s*\)\s*$)', txt, re.S):
        nodes = re.findall(r'\(node \(ref "([^"]+)"\) \(pin "([^"]+)"', m.group(2))
        nodes = [(r, p) for r, p in nodes if not r.startswith("#")]
        if nodes:
            got[m.group(1)] = nodes
    pmap = kicad_pinmap()
    if pmap is None:
        check("KiCad netlist == canonical", False, "generator does not expose canonical_pin_map()")
    else:
        # translate (ref, number) -> (ref, canonical)
        groups = []
        bad = []
        for name, nodes in got.items():
            g = set()
            for r, p in nodes:
                c = pmap.get(r, {}).get(p)
                if c is None:
                    bad.append("%s.%s" % (r, p))
                else:
                    g.add((r, c))
            if g:
                groups.append(g)
        want = [set(v) for v in want_nets.values()]
        missing = [w for w in want if w not in groups]
        nc = {tuple(x) for x in circuit.NO_CONNECT}
        extra = [g for g in groups if g not in want and not g <= nc]
        parts = {r for g in groups for r, _ in g}
        ok = not missing and not extra and not bad and len(parts) == len(circuit.PARTS)
        check("KiCad netlist == canonical (independent parse)", ok,
              "%d parts, %d nets, %d missing, %d extra, %d unmapped pins" % (
                  len(parts), len([g for g in groups if not g <= nc]), len(missing), len(extra), len(bad)))
else:
    check("KiCad netlist present", False, "hardware/kicad/LineFollower.net not found")

# ---------------------------------------------------------------- 3. LTspice
lt_lib = rel("hardware", "ltspice", "robot_models.lib")
master = rel("simulation", "models", "robot_models.lib")
if os.path.exists(lt_lib):
    same = filecmp.cmp(lt_lib, master, shallow=False)
    check("LTspice model library identical to master", same,
          "" if same else "differs - see hardware/ltspice/README.md")
vlt = rel("hardware", "ltspice", "verify_ltspice.py")
if os.path.exists(vlt):
    r = subprocess.run([sys.executable, vlt], cwd=rel("hardware", "ltspice"),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=900)
    tail = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    check("LTspice schematics: topology + re-simulation", r.returncode == 0, tail[:200])
else:
    check("LTspice verifier present", False)

# ---------------------------------------------------------------- 4. BOM
bom = rel("docs", "build", "bom.csv")
if os.path.exists(bom):
    rows = list(csv.DictReader(open(bom)))
    refcol = next((k for k in rows[0] if "ref" in k.lower()), None) if rows else None
    qtycol = next((k for k in rows[0] if k.lower().startswith("q")), None) if rows else None
    refs = []
    qty = 0
    for row in rows:
        rr = [x.strip() for x in re.split(r"[,\s]+", row.get(refcol, "") or "") if x.strip()]
        refs += rr
        try:
            qty += int(row.get(qtycol) or 0) if rr else 0
        except ValueError:
            pass
    ok = sorted(refs) == sorted(circuit.PARTS) and qty == len(circuit.PARTS)
    check("BOM covers every part exactly once", ok, "%d refs, qty %d" % (len(refs), qty))
else:
    check("BOM present", False)

# ---------------------------------------------------------------- 5/6. sim
RJ = rel("simulation", "results", "results.json")
R = {}
if os.path.exists(RJ):
    R = json.load(open(RJ))
    check("Simulation results present", True, "%d values" % len(R))

    def val(k):
        v = R.get(k)
        return v.get("value") if isinstance(v, dict) else v
    for k, exp in (("line_fresh_left_transitions", 2), ("line_fresh_right_transitions", 0)):
        if k in R:
            check("Line crossing: %s == %d" % (k, exp), val(k) == exp, "got %s" % val(k))
else:
    check("Simulation results present", False)

cvs = rel("simulation", "results", "calc_vs_sim.csv")
if os.path.exists(cvs):
    rows = list(csv.DictReader(open(cvs)))
    unexplained = []
    for row in rows:
        d = row.get("pct_diff") or row.get("% difference") or row.get("diff_pct") or ""
        try:
            d = abs(float(str(d).strip("% ")))
        except ValueError:
            continue
        expl = (row.get("explanation") or row.get("note") or "").strip()
        if d > 10 and not expl:
            unexplained.append(row.get("quantity", "?"))
    check("Hand calcs vs simulation (>10 % gaps explained)", not unexplained,
          "%d rows%s" % (len(rows), (", unexplained: " + ", ".join(unexplained)) if unexplained else ""))

# ---------------------------------------------------------------- 7. docs
md_files = []
for base, dirs, files in os.walk(ROOT):
    if any(s in base for s in ("/.git", "/archive", "/node_modules")):
        continue
    md_files += [os.path.join(base, f) for f in files if f.endswith(".md") and "template" not in f.lower()]
ph, broken = [], []
for f in md_files:
    t = open(f, encoding="utf-8").read()
    if re.search(r"\{\{[^}]+\}\}", t) and "VERIFICATION.md" not in f:
        ph.append(os.path.relpath(f, ROOT))
    for m in re.finditer(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", t):
        tgt = m.group(1)
        if re.match(r"^[a-z]+://|^mailto:", tgt):
            continue
        if not os.path.exists(os.path.normpath(os.path.join(os.path.dirname(f), tgt))):
            broken.append("%s -> %s" % (os.path.relpath(f, ROOT), tgt))
    for m in re.finditer(r'<img[^>]+src="([^"]+)"', t):
        tgt = m.group(1)
        if not re.match(r"^[a-z]+://", tgt) and not os.path.exists(os.path.normpath(os.path.join(os.path.dirname(f), tgt))):
            broken.append("%s -> %s" % (os.path.relpath(f, ROOT), tgt))
check("Docs: no unresolved {{placeholders}}", not ph, ", ".join(ph))
check("Docs: all relative links and images resolve", not broken, "; ".join(broken[:6]))

# Key-results table in the report must equal results.json (written by render_docs)
kr = rel("docs", "report", "key_results.json")
CJ = rel("analysis", "calculations.json")
CALC = json.load(open(CJ)) if os.path.exists(CJ) else {}
if os.path.exists(kr) and R:
    KK = json.load(open(kr))
    K = {("R", k): v for k, v in KK.get("results", {}).items()}
    K.update({("C", k): v for k, v in KK.get("calculations", {}).items()})
    mism = []
    for (src_name, k), shown in K.items():
        src = (R if src_name == "R" else CALC).get(k)
        src = src.get("value") if isinstance(src, dict) else src
        if src is None:
            continue
        try:
            if abs(float(shown) - float(src)) > 1e-9 + 1e-6 * abs(float(src)):
                mism.append("%s.%s" % (src_name, k))
        except (TypeError, ValueError):
            if str(shown) != str(src):
                mism.append("%s.%s" % (src_name, k))
    check("Published numbers current with results.json / calculations.json", not mism, "%d checked%s" % (
        len(K), (", mismatched: " + ", ".join(mism)) if mism else ""))

# ---------------------------------------------------------------- summary
n_fail = sum(1 for _, ok, _ in results if not ok)
with open(rel("verification", "VERIFICATION.md"), "w") as f:
    f.write("# Verification report\n\nGenerated by `python3 verification/verify_all.py`.\n\n")
    f.write("| Check | Result | Detail |\n|---|---|---|\n")
    for name, ok, d in results:
        f.write("| %s | %s | %s |\n" % (name, "✅ pass" if ok else "❌ FAIL", d.replace("|", "/")))
    f.write("\n**%d of %d checks passed.**\n" % (len(results) - n_fail, len(results)))
print("\n%d/%d checks passed" % (len(results) - n_fail, len(results)))
sys.exit(1 if n_fail else 0)
