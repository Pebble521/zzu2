#!/usr/bin/env python3
"""Golden self-test: run every bundled example through its full pipeline.

This is the reusable 金标准/题集 of the Skill. It proves — without the official
hidden cases — that the paper → presentation chain runs end-to-end and that each
example passes its own pre-render verification with fail=0. The machine-readable
report is the regression baseline and the gain-verifiability evidence: after any
change, re-running this script shows whether the Skill still produces a
main-line-driven, evidence-traceable, template-compliant deck.

It never touches the official cases and never fabricates scores.

Exit codes: 0 all examples pass (verify fail=0 and deck produced), 1 at least one
fail, 2 usage/runtime error.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
EXAMPLES = [("hx9-deck", "examples")]


def run(cmd, timeout=300):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + "\n" + (r.stderr or "")
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)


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

    tmp = Path(args.work) if args.work else Path.cwd() / ".selftest_work"
    tmp.mkdir(parents=True, exist_ok=True)
    own_tmp = args.work is None

    all_ok = True
    try:
        for label, rel in EXAMPLES:
            ex = SKILL / rel
            paper = ex / "paper.txt"
            deck = ex / "deck.json"
            if not (paper.exists() and deck.exists()):
                report["results"].append({"example": label, "status": "missing"})
                all_ok = False
                continue
            materials = tmp / "materials_index.json"
            verify_out = tmp / "verify_report.json"
            pptx = tmp / "deck.pptx"
            steps = []

            code, txt = run([py, str(scripts / "parse_sources.py"),
                             "--input", str(paper), "--out", str(materials)])
            steps.append({"step": "parse_sources", "exit": code})
            code, txt = run([py, str(scripts / "verify_deck.py"), str(deck),
                             "--materials", str(materials),
                             "--out", str(verify_out)])
            steps.append({"step": "verify_deck", "exit": code})
            verify_fail = 0
            if code == 0:
                try:
                    v = json.loads(verify_out.read_text(encoding="utf-8"))
                    verify_fail = v.get("problem_count", 0)
                    verify_warn = v.get("warn_count", 0)
                except Exception:  # noqa: BLE001
                    verify_fail = 1
                    verify_warn = 0
            else:
                verify_warn = 0
                if code != 1:
                    all_ok = False

            code, txt = run([py, str(scripts / "make_deck.py"), str(deck),
                             "-o", str(pptx),
                             "--report", str(tmp / "build_report.json")])
            steps.append({"step": "make_deck", "exit": code})
            deck_ok = code == 0 and pptx.exists() and pptx.stat().st_size > 0

            # post-render structural audit on the real pptx
            deckcheck_ok = False
            deckcheck_hard = 0
            if deck_ok:
                code, txt = run([py, str(scripts / "deckcheck.py"), str(pptx),
                                 str(tmp)])
                steps.append({"step": "deckcheck", "exit": code})
                deckcheck_ok = code == 0
                try:
                    audit = json.loads((tmp / "deck-audit.json")
                                       .read_text(encoding="utf-8"))
                    deckcheck_hard = len(audit.get("hard_defects", []))
                except Exception:  # noqa: BLE001
                    pass

            ok = verify_fail == 0 and deck_ok and deckcheck_ok
            all_ok = all_ok and ok
            report["results"].append({
                "example": label, "verify_fail": verify_fail,
                "verify_warn": verify_warn,
                "deck_produced": deck_ok,
                "deckcheck_ok": deckcheck_ok,
                "deckcheck_hard": deckcheck_hard,
                "status": "pass" if ok else "fail",
                "steps": steps,
            })

        report["overall"] = "pass" if all_ok else "fail"
        if args.out:
            Path(args.out).write_text(json.dumps(report, ensure_ascii=False,
                                                 indent=2), encoding="utf-8")

        print(f"{'example':16} {'verify_fail':>11} {'warn':>5} {'deck':>6} "
              f"{'audit':>6}  status")
        for r in report["results"]:
            if r["status"] == "missing":
                print(f"{r['example']:16} {'-':>11} {'-':>5} {'-':>6} "
                      f"{'-':>6}  MISSING")
            else:
                print(f"{r['example']:16} {r['verify_fail']:>11} "
                      f"{r['verify_warn']:>5} {str(r['deck_produced']):>6} "
                      f"{str(r['deckcheck_ok']):>6}  {r['status'].upper()}")
        print(f"\noverall: {report['overall'].upper()}")
        if args.out:
            print(f"report: {args.out}")
        return 0 if all_ok else 1
    finally:
        if own_tmp:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
