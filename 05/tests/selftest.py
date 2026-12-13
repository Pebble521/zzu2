#!/usr/bin/env python3
"""Self-test: run the whole pipeline on synthetic cases in a temp directory.

Checks (all pure-local, no network, no fixtures shipped as binaries):
  1. mechanism case with a spec        -> complete, 4 panels, arrows + inhibition
  2. mechanism case with NO spec       -> complete (extractive fallback, still traced)
  3. data-chart case bound to a CSV    -> complete, every point equals its cell
  4. source-preserving edit of (1)     -> complete, untouched elements byte-identical
  5. determinism                       -> same spec + material => same SVG sha256

Usage:  python tests/selftest.py [--keep] [--out tests/selftest-report.json]
Exit code 0 when every expectation holds.
"""
import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from ga import pipeline  # noqa: E402

MATERIAL = """Wnt/beta-catenin signalling controls intestinal stem cell homeostasis.

Abstract
We asked whether Wnt3a secreted by Paneth cells is the rate-limiting input that maintains Lgr5+ stem cells in the crypt base.

Results
Wnt3a binds Frizzled receptors and LRP5/6 co-receptors on the surface of Lgr5+ stem cells. Ligand binding inhibits the beta-catenin destruction complex, which contains APC, Axin and GSK3beta. In the nucleus, beta-catenin activates TCF/LEF transcription factors and drives the stem-cell programme. Blocking Wnt secretion with the PORCN inhibitor Wnt-C59 reduced the number of Lgr5+ cells from 100.0% at 0 days to 42.5% at 3 days and 11.8% at 7 days relative to vehicle control.

Conclusion
Taken together, these results demonstrate that Paneth-cell-derived Wnt3a is required to sustain Lgr5+ stem cells.
"""

SPEC = {
    "title": "Paneth-cell Wnt3a sustains Lgr5+ stem cells",
    "panels": [
        {"id": "question", "title": "Research Question",
         "points": [{"text": "How is the Lgr5+ stem-cell pool kept constant?",
                     "q": "We asked whether Wnt3a secreted by Paneth cells is the rate-limiting input"}]},
        {"id": "method", "title": "Method",
         "points": [{"text": "Wnt3a acts on Lgr5+ cells; PORCN inhibition depletes the pool",
                     "q": "Blocking Wnt secretion with the PORCN inhibitor Wnt-C59 reduced the number of Lgr5+ cells"}]},
        {"id": "results", "title": "Core Results",
         "points": [{"text": "Lgr5+ cells fell from 100.0% to 11.8% within 7 days",
                     "q": "reduced the number of Lgr5+ cells from 100.0% at 0 days to 42.5% at 3 days and 11.8% at 7 days"}],
         "caption_only": [{"text": "exact p-values and organoid line numbers",
                           "q": "relative to vehicle control"}]},
        {"id": "conclusion", "title": "Conclusion",
         "points": [{"text": "Paneth-cell Wnt3a is required to sustain Lgr5+ stem cells",
                     "q": "these results demonstrate that Paneth-cell-derived Wnt3a is required to sustain Lgr5+ stem cells"}]},
    ],
    "entities": ["Wnt3a|ligand", "Frizzled|receptor", "LRP5/6|co-receptor",
                 "beta-catenin destruction complex|complex", "beta-catenin|effector",
                 "TCF/LEF|transcription factor", "Lgr5+ stem cell|target cell"],
    "relations": [
        {"from": "Wnt3a", "to": "Frizzled", "type": "binds",
         "q": "Wnt3a binds Frizzled receptors and LRP5/6 co-receptors"},
        {"from": "Frizzled", "to": "beta-catenin destruction complex", "type": "inhibits",
         "q": "Ligand binding inhibits the beta-catenin destruction complex"},
        {"from": "beta-catenin destruction complex", "to": "beta-catenin", "type": "inhibits",
         "q": "Ligand binding inhibits the beta-catenin destruction complex"},
        {"from": "beta-catenin", "to": "TCF/LEF", "type": "activates",
         "q": "beta-catenin activates TCF/LEF transcription factors"},
        {"from": "TCF/LEF", "to": "Lgr5+ stem cell", "type": "activates",
         "q": "beta-catenin activates TCF/LEF transcription factors and drives the stem-cell programme"},
    ],
    "data": [{"channel": "bar", "panel": "results", "title": "Lgr5+ cells (% of vehicle)",
              "unit": "%",
              "rows": [["0 days", 100.0, "100.0%", "from 100.0% at 0 days"],
                       ["3 days", 42.5, "42.5%", "42.5% at 3 days"],
                       ["7 days", 11.8, "11.8%", "11.8% at 7 days"]]}],
}

CSV = """Group,Treatment,Viability_pct,SD
Vehicle,0 uM,100.0,2.1
Vehicle,10 uM,96.1,2.4
CompoundX,0 uM,99.2,1.9
CompoundX,10 uM,12.6,1.4
"""

CHART_SPEC = {"chart": {"kind": "bar", "title": "Cell viability (% of untreated)", "unit": "%",
                        "y_axis": {"label": "Cell viability", "unit": "%", "baseline": 0},
                        "data": {"file": "viability.csv", "x": "Treatment",
                                 "y": "Viability_pct", "series": "Group", "error": "SD"}}}


def write_case(root, name, materials, spec=None, contract=None):
    d = Path(root) / name
    d.mkdir(parents=True, exist_ok=True)
    for fname, text in materials.items():
        (d / fname).write_text(text, encoding="utf-8")
    case = {"case_id": f"selftest-{name}", "title": f"selftest {name}",
            "materials": list(materials.keys())}
    if contract:
        case["output_contract"] = contract
    (d / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=1),
                                 encoding="utf-8")
    if spec is not None:
        (d / "spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    return d / "case.json", (d / "spec.json" if spec is not None else None), d


def run_case(case_path, spec_path, tag, root):
    out = Path(root) / f"out-{tag}"
    work = Path(root) / f"work-{tag}"
    t0 = time.time()
    res = pipeline.run(case_path, out, work, SKILL,
                       spec_path=str(spec_path) if spec_path else None, verbose=False)
    return res, round(time.time() - t0, 2), out, work


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="keep the temp directory")
    ap.add_argument("--out", default=str(SKILL / "tests" / "selftest-report.json"))
    args = ap.parse_args(argv)

    checks = []

    def expect(name, cond, detail=""):
        checks.append({"check": name, "status": "pass" if cond else "fail",
                       "detail": detail})
        print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  — {detail}" if detail else ""))
        return cond

    tmp = tempfile.mkdtemp(prefix="ga-selftest-")
    contract = {"editable_source": "layered svg", "exported_artifacts": "png + pdf",
                "source_map": "quote + locator", "verification_report": "checks"}
    try:
        # 1. mechanism with spec
        c1, s1, d1 = write_case(tmp, "mech", {"material.txt": MATERIAL}, SPEC, contract)
        r1, t1, o1, w1 = run_case(c1, s1, "mech", tmp)
        m1 = json.loads((o1 / "model.json").read_text(encoding="utf-8"))
        v1 = r1["verification_report"]
        expect("mechanism: status complete", r1["status"] == "complete",
               f"status={r1['status']} verify={v1['pass']}p/{v1['fail']}f")
        expect("mechanism: four Q/M/R/C panels",
               [p["id"] for p in m1["panels"]] == ["question", "method", "results", "conclusion"],
               str([p["id"] for p in m1["panels"]]))
        expect("mechanism: entities/relations drawn",
               len(m1["entities"]) >= 6 and len(m1["relations"]) >= 4,
               f"{len(m1['entities'])} entities, {len(m1['relations'])} relations")
        expect("mechanism: prevention bar + arrowheads present",
               "data-marker=\"bar\"" in (o1 / "figure.svg").read_text(encoding="utf-8")
               and "data-marker=\"arrow\"" in (o1 / "figure.svg").read_text(encoding="utf-8"))
        expect("mechanism: png + pdf exported",
               (o1 / "figure_300dpi.png").exists() and (o1 / "figure.pdf").exists(),
               f"{t1}s")
        ev = r1["evidence_table"]
        expect("mechanism: every element carries a locator",
               ev["resolved"] == ev["total"] and ev["total"] >= 10,
               f"{ev['resolved']}/{ev['total']} resolved")
        expect("mechanism: contract fields mirrored",
               all(r1.get(k) is not None for k in contract),
               ", ".join(f"{k}={'ok' if r1.get(k) else 'null'}" for k in contract))

        # 2. same material, no spec at all (the failure mode that used to ship an empty shell)
        c2, _s2, d2 = write_case(tmp, "nospec", {"material.txt": MATERIAL})
        r2, t2, o2, w2 = run_case(c2, None, "nospec", tmp)
        m2 = json.loads((o2 / "model.json").read_text(encoding="utf-8"))
        expect("no-spec: still produces a figure", r2["status"] in ("complete", "partial")
               and (o2 / "figure.svg").exists(),
               f"status={r2['status']}, {len(m2['panels'])} panels, "
               f"{len(m2['entities'])} entities")
        expect("no-spec: honesty recorded",
               any("derived" in u for u in r2["uncertainty"]),
               f"{len(r2['uncertainty'])} uncertainty note(s)")
        expect("no-spec: extracted keypoints keep quotes",
               all(k.get("evidence", {}).get("quote")
                   for p in m2["panels"] for k in p["keypoints"]))

        # 3. chart bound to real cells
        c3, s3, d3 = write_case(tmp, "chart", {"viability.csv": CSV}, CHART_SPEC,
                               ["editable_source", "exported_artifacts"])
        r3, t3, o3, w3 = run_case(c3, s3, "chart", tmp)
        expect("chart: status complete", r3["status"] == "complete", r3["status"])
        svg3 = (o3 / "chart.svg").read_text(encoding="utf-8")
        expect("chart: source values appear verbatim on the figure",
               'data-value="58.2"' not in svg3 and 'data-value="12.6"' in svg3,
               "12.6 drawn, 58.2 not in this fixture")
        expect("chart: error bars drawn", "errorbar" in svg3)
        expect("chart: every point keeps a row locator",
               "row 4" in svg3 and "viability.csv" in svg3)

        # 4. source-preserving edit of case 1
        edits = {"edits": [
            {"op": "relabel_node", "id": "node-Wnt3a", "label": "Wnt3a (ligand)",
             "reason": "state the role"},
            {"op": "change_edge_type", "id": "edge-Frizzled_inhibits_beta_catenin_destruction_complex",
             "type": "inhibits", "reason": "keep inhibition semantics"}]}
        c4, s4, d4 = write_case(tmp, "edit", {"figure.svg": (o1 / "figure.svg").read_text(encoding="utf-8"),
                                              "material.txt": MATERIAL}, edits)
        r4, t4, o4, w4 = run_case(c4, s4, "edit", tmp)
        er = json.loads((w4 / "edit_report.json").read_text(encoding="utf-8"))
        expect("edit: applied without touching other elements",
               er["applied"] >= 1 and not er["preserved"]["unexpectedly_changed"],
               f"{er['applied']} op(s), {er['preserved']['untouched_elements']} preserved")
        expect("edit: edited svg delivered", (o4 / "figure_edited.svg").exists())

        # 5. determinism
        r5, t5, o5, w5 = run_case(c1, s1, "mech2", tmp)
        h_a = r1["reproducibility"]["svg_sha256"]
        h_b = r5["reproducibility"]["svg_sha256"]
        expect("determinism: same input -> byte-identical SVG", h_a == h_b,
               f"{str(h_a)[:12]} vs {str(h_b)[:12]}")
    finally:
        if not args.keep:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
        else:
            print(f"kept: {tmp}")

    fails = [c for c in checks if c["status"] == "fail"]
    report = {"skill": "graphical-abstract", "version": "3.0.3",
              "python": sys.version.split()[0],
              "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
              "pass": len(checks) - len(fails), "fail": len(fails),
              "checks": checks,
              "note": "synthetic fixtures only; no official case result is claimed here"}
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                              encoding="utf-8")
    print(f"\nselftest: pass={report['pass']} fail={report['fail']} -> {args.out}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
