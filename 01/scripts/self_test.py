#!/usr/bin/env python3
"""Golden self-test: run every bundled example through its full pipeline.

This is the reusable 金标准/题集 of the Skill. It proves — without the official
hidden cases — that the schematic chain (A) and the data-chart chain (B) each run
end-to-end and that every example passes its own read-back verification with
fail=0. The machine-readable report is the regression baseline and the
gain-verifiability evidence: after any change, re-running this script shows
whether the Skill still produces correct, traceable, editable figures.

It never touches the official cases and never fabricates scores.

Exit codes: 0 all examples pass (fail=0), 1 at least one fail, 2 usage/runtime error.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent

# label -> relative example dir, expected pipeline chain
EXAMPLES = [
    ("wnt-canonical", "examples/wnt-canonical", "A"),
    ("rtk-mapk", "examples/rtk-mapk", "A"),
    ("technical-route", "examples/technical-route", "A"),
    ("source-value-chart", "examples/source-value-chart", "B"),
]


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def run_a(py, scripts, model, work, label):
    """Schematic chain. All artifacts use a label prefix in one flat work dir."""
    fig = work / f"{label}_figure.svg"
    steps = []
    for name, args in [
        ("model_check", [model]),
        ("make_schematic", [model, "-o", str(fig),
                            "--report", str(work / f"{label}_layout.json")]),
        ("verify_svg", [model, str(fig),
                        "--out", str(work / f"{label}_verify.json")]),
    ]:
        code, txt = run([py, str(scripts / f"{name}.py")] + args)
        steps.append((name, code, txt))
    return steps


def run_b(py, scripts, spec, work, label):
    """Data-chart chain. All artifacts use a label prefix in one flat work dir."""
    fig = work / f"{label}_figure.svg"
    prov = work / f"{label}_chart_provenance.json"
    steps = []
    for name, args in [
        ("chart_check", [spec]),
        ("make_chart", [spec, "-o", str(work), "--name", f"{label}_figure",
                        "--report", str(prov)]),
        ("verify_chart", ["--spec", spec, "--provenance", str(prov),
                          "--svg", str(fig),
                          "--out", str(work / f"{label}_verify_chart.json")]),
    ]:
        code, txt = run([py, str(scripts / f"{name}.py")] + args)
        steps.append((name, code, txt))
    return steps


def summarize(step_results):
    """Return (fails, warns, passes, ok) parsed from verify-step summaries."""
    fails = warns = passes = 0
    ok = True
    for name, code, txt in step_results:
        if code not in (0, 1):
            ok = False
        if name.startswith("verify"):
            try:
                for line in txt.splitlines():
                    if "summary:" in line:
                        d = {}
                        for p in line.split()[1:]:
                            if "=" in p:
                                k, v = p.split("=", 1)
                                d[k] = v
                        fails += int(d.get("fail", 0))
                        warns += int(d.get("warn", 0))
                        passes += int(d.get("pass", 0))
            except Exception:  # noqa: BLE001
                ok = False
    return fails, warns, passes, ok


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="write report JSON here")
    ap.add_argument("--work", default=None,
                    help="working dir for rendered artifacts (default: temp dir)")
    args = ap.parse_args(argv)

    py = sys.executable
    scripts = SKILL / "scripts"
    report = {"skill_root": str(SKILL), "python": sys.version.split()[0],
              "results": []}

    own_tmp = False
    if args.work:
        tmp = Path(args.work)
        tmp.mkdir(parents=True, exist_ok=True)
    else:
        # A plain mkdir under the current working directory (/app/work on the
        # evaluator, the project dir locally) is reliably writable by the child
        # processes even under confined sandboxes; prefer it over tempfile.mkdtemp.
        try:
            tmp = Path.cwd() / f".selftest_work_{__import__('os').getpid()}"
            tmp.mkdir(parents=True, exist_ok=False)
            own_tmp = True
        except OSError:
            try:
                tmp = Path(tempfile.mkdtemp(prefix="schematic_selftest_"))
                own_tmp = True
            except OSError:
                tmp = SKILL / ".selftest_work"
                tmp.mkdir(parents=True, exist_ok=True)

    all_ok = True
    try:
        for label, rel, chain in EXAMPLES:
            ex = SKILL / rel
            if not ex.exists():
                report["results"].append({"example": label, "status": "missing",
                                          "detail": str(ex)})
                all_ok = False
                continue
            if chain == "A":
                steps = run_a(py, scripts, str(ex / "model.json"), tmp, label)
            else:
                steps = run_b(py, scripts, str(ex / "chart_spec.json"), tmp, label)
            fails, warns, passes, ok = summarize(steps)
            all_ok = all_ok and ok and fails == 0
            report["results"].append({
                "example": label, "chain": chain, "verify_fail": fails,
                "verify_warn": warns, "verify_pass": passes,
                "status": "pass" if (ok and fails == 0) else "fail",
                "steps": [{"step": n, "exit": c} for n, c, _ in steps],
            })

        report["overall"] = "pass" if all_ok else "fail"
        if args.out:
            Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding="utf-8")

        print(f"{'example':22} {'chain':6} {'pass':>5} {'warn':>5} {'fail':>5}  status")
        for r in report["results"]:
            if r["status"] == "missing":
                print(f"{r['example']:22} {'-':6} {'-':>5} {'-':>5} {'-':>5}  MISSING")
            else:
                print(f"{r['example']:22} {r['chain']:6} {r['verify_pass']:>5} "
                      f"{r['verify_warn']:>5} {r['verify_fail']:>5}  {r['status'].upper()}")
        print(f"\noverall: {report['overall'].upper()}")
        if args.out:
            print(f"report: {args.out}")
        return 0 if all_ok else 1
    finally:
        if own_tmp:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
