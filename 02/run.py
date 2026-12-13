#!/usr/bin/env python3
"""Single-command entry for the scientific-figure Skill.

The Agent does the scientific extraction (writing model.json / chart_spec.json);
this wrapper chains the deterministic parse -> check -> render -> read-back ->
audit -> export -> result steps so the Agent runs only two commands per case.

Usage:
  run.py prepare --input /input --case /input/case.json --work /app/work --out /app/output
  run.py build   --model /app/work/model.json --case /input/case.json --work /app/work --out /app/output [--name figure]
  run.py build   --chart /app/work/chart_spec.json --case /input/case.json --work /app/work --out /app/output [--name figure]
  run.py lookup  --provenance /app/output/chart_provenance.json (--mark GID | --cell KEY | --row ROW_ID)
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE / "scripts"
PY = sys.executable


def _run(cmd):
    print("+ " + " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd]).returncode


def _must(cmd, label):
    rc = _run(cmd)
    if rc != 0:
        print(f"[run.py] {label} failed (exit {rc})", file=sys.stderr)
    return rc


def cmd_prepare(args):
    out, work = Path(args.out), Path(args.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    rc = _must([PY, SCRIPTS / "parse_sources.py", "--input", args.input,
                "--out", work / "materials_index.json"], "parse_sources")
    rc2 = _must([PY, SCRIPTS / "init_result.py", "--case", args.case,
                 "--work", work, "--output", out], "init_result")
    return rc or rc2


def _build_schematic(args):
    out, work = Path(args.out), Path(args.work)
    model = Path(args.model)
    name = args.name
    rc = _must([PY, SCRIPTS / "model_check.py", model], "model_check")
    if rc != 0:
        print("[run.py] model_check errors: fix model.json and re-run build", file=sys.stderr)
        return rc
    work_svg = work / f"{name}.svg"
    rc2 = _must([PY, SCRIPTS / "make_schematic.py", model,
                 "-o", work_svg, "--report", work / "layout.json"], "make_schematic")
    if rc2 != 0:
        return rc2
    verify_rc = _run([PY, SCRIPTS / "verify_svg.py", model, work_svg, "--out", work / "verify.json"])
    exp_rc = _run([PY, SCRIPTS / "export_svg.py", work_svg, "-o", out, "--pdf",
                   "--report", work / "export_report.json"])
    for src in (work_svg, model):
        if Path(src).exists():
            dst = out / Path(src).name
            if Path(src).resolve() != dst.resolve():
                shutil.copy2(src, dst)
    chk_rc = _run([PY, SCRIPTS / "check_result.py", "--result", out / "result.json",
                   "--case", args.case])
    print(f"[run.py] verify_svg={verify_rc} export_svg={exp_rc} check_result={chk_rc}", flush=True)
    return max(rc2, verify_rc, exp_rc, chk_rc)


def _build_chart(args):
    out, work = Path(args.out), Path(args.work)
    spec = Path(args.chart)
    name = args.name
    prov = out / "chart_provenance.json"
    rc = _must([PY, SCRIPTS / "chart_check.py", spec], "chart_check")
    if rc != 0:
        return rc
    rc2 = _must([PY, SCRIPTS / "make_chart.py", spec, "-o", out, "--name", name,
                 "--report", prov], "make_chart")
    if rc2 != 0:
        return rc2
    vrc = _run([PY, SCRIPTS / "verify_chart.py", "--spec", spec,
                "--provenance", prov, "--svg", out / f"{name}.svg",
                "--out", work / "verify_chart.json"])
    arc = _run([PY, SCRIPTS / "audit_source.py", "--spec", spec,
                "--provenance", prov, "--out", work / "source_audit.json"])
    chk_rc = _run([PY, SCRIPTS / "check_result.py", "--result", out / "result.json",
                   "--case", args.case])
    print(f"[run.py] verify_chart={vrc} audit_source={arc} check_result={chk_rc}", flush=True)
    return max(rc2, vrc, arc, chk_rc)


def cmd_lookup(args):
    prov = json.loads(Path(args.provenance).read_text(encoding="utf-8"))
    c2m = prov.get("cell_to_marks") or {}
    m2c = prov.get("mark_to_cells") or {}
    glyphs = {g["gid"]: g for g in prov.get("glyphs", [])}
    if args.mark:
        print(json.dumps({"mark": args.mark, "cells": m2c.get(args.mark, [])},
                         ensure_ascii=False, indent=2))
        return 0
    if args.cell:
        print(json.dumps({"cell": args.cell, "marks": c2m.get(args.cell, [])},
                         ensure_ascii=False, indent=2))
        return 0
    if args.row:
        hits = {k: v for k, v in c2m.items() if f"|{args.row}|" in k}
        out = {k: v for k, v in hits.items()}
        print(json.dumps({"row": args.row, "cells": out}, ensure_ascii=False, indent=2))
        return 0
    print("[run.py] lookup needs --mark / --cell / --row", file=sys.stderr)
    return 2


def cmd_build(args):
    out, work = Path(args.out), Path(args.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    # ensure result.json exists (idempotent scaffold) so build is self-sufficient
    if not (out / "result.json").exists():
        _must([PY, SCRIPTS / "init_result.py", "--case", args.case,
               "--work", work, "--output", out], "init_result")
    if args.chart:
        return _build_chart(args)
    if args.model:
        return _build_schematic(args)
    print("[run.py] need --model (schematic) or --chart (chart)", file=sys.stderr)
    return 2


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--input", required=True)
    p.add_argument("--case", required=True)
    p.add_argument("--work", default="/app/work")
    p.add_argument("--out", default="/app/output")
    p.set_defaults(func=cmd_prepare)
    b = sub.add_parser("build")
    b.add_argument("--model")
    b.add_argument("--chart")
    b.add_argument("--case", required=True)
    b.add_argument("--work", default="/app/work")
    b.add_argument("--out", default="/app/output")
    b.add_argument("--name", default="figure")
    b.set_defaults(func=cmd_build)
    lk = sub.add_parser("lookup")
    lk.add_argument("--provenance", required=True)
    lk.add_argument("--mark")
    lk.add_argument("--cell")
    lk.add_argument("--row")
    lk.set_defaults(func=cmd_lookup)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
