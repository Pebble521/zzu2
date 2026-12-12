#!/usr/bin/env python3
"""Self-test for the graphical-abstract skill pipeline.

Runs the two canonical routes end-to-end on the shipped examples and asserts
the gates pass, so a reviewer (or the Agent itself) can prove the Skill is not
broken before a run:

  route A (schematic): model_check -> coverage_gate -> make_abstract ->
                       verify_abstract  on examples/wnt-abstract/model.json
  route B (data chart): render_data_chart -> monotonicity self-check
                       on examples/data-chart/chart-spec.json

Exit code 0 = all assertions passed, 1 = at least one step failed. A
selftest-report.json is always written with per-step exit codes and stderr
tails. This script runs the real pipeline files (no reimplementation), so a
pass here is evidence the shipped scripts actually execute in this runtime.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"


def run_step(name, argv):
    cmd = [sys.executable, str(SCRIPTS / argv[0]), *argv[1:]]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return {"step": name, "argv": argv, "exit": -1,
                "stdout_tail": "", "stderr_tail": "TIMEOUT", "ok": False}
    return {
        "step": name,
        "argv": argv,
        "exit": r.returncode,
        "stdout_tail": (r.stdout or "").strip().splitlines()[-3:],
        "stderr_tail": (r.stderr or "").strip().splitlines()[-3:],
        "ok": r.returncode == 0,
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=None, help="scratch dir (default: _selftest under skill)")
    ap.add_argument("--out", default=None, help="report path (default: selftest-report.json)")
    args = ap.parse_args(argv)

    work = Path(args.work) if args.work else SKILL / "_selftest"
    work.mkdir(parents=True, exist_ok=True)

    example_schematic = SKILL / "examples" / "wnt-abstract"
    example_chart = SKILL / "examples" / "data-chart"

    steps = []

    steps.append(run_step("model_check_schematic",
                          ["model_check.py", str(example_schematic / "model.json")]))
    steps.append(run_step("coverage_gate_schematic",
                          ["coverage_gate.py", str(example_schematic / "model.json"),
                           "--out", str(work / "coverage_schematic.json")]))
    steps.append(run_step("make_abstract_schematic",
                          ["make_abstract.py", str(example_schematic / "model.json"),
                           "-o", str(work / "figure.svg"),
                           "--report", str(work / "layout.json")]))
    steps.append(run_step("verify_abstract_schematic",
                          ["verify_abstract.py", str(example_schematic / "model.json"),
                           str(work / "figure.svg"), "--out", str(work / "verify.json")]))
    steps.append(run_step("render_data_chart",
                          ["render_data_chart.py", str(example_chart / "chart-spec.json"),
                           "-o", str(work / "chart.svg"),
                           "--report", str(work / "chart_report.json")]))
    steps.append(run_step("coverage_gate_chart",
                          ["coverage_gate.py", str(example_schematic / "model.json"),
                           "--chart", str(example_chart / "chart-spec.json"),
                           "--out", str(work / "coverage_chart.json")]))

    ok = all(s["ok"] for s in steps)
    report = {
        "skill": "graphical-abstract",
        "ok": ok,
        "steps": steps,
        "summary": f"{sum(1 for s in steps if s['ok'])}/{len(steps)} steps passed",
    }
    out = Path(args.out) if args.out else SKILL / "tests" / "selftest-report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    for s in steps:
        mark = "PASS" if s["ok"] else "FAIL"
        print(f"{mark}  {s['step']}  (exit {s['exit']})")
        if not s["ok"]:
            for line in s["stderr_tail"]:
                print(f"      {line}")
            for line in s["stdout_tail"]:
                print(f"      {line}")
    print(f"summary: {report['summary']}")
    print(f"report: {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
