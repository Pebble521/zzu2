#!/usr/bin/env python3
"""Report the runtime environment the chart/schematic pipeline depends on.

Checks Python version, numpy/matplotlib/PIL, PDF/text extractors and CJK font
availability. Used at the start of a case so the Agent can choose the right
fallback and report honest limits instead of silently producing broken output.

Exit codes: 0 ok (report written; missing optional deps are noted, not fatal),
2 usage error.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="env_report.json")
    args = ap.parse_args(argv)

    report = {"python": sys.version.split()[0], "deps": {}, "fonts": {}, "notes": []}

    for mod in ("numpy", "matplotlib"):
        try:
            m = __import__(mod)
            report["deps"][mod] = getattr(m, "__version__", "unknown")
        except Exception as exc:  # noqa: BLE001
            report["deps"][mod] = None
            report["notes"].append(f"{mod} not importable: {exc}")

    for mod in ("PIL", "cairosvg"):
        try:
            m = __import__(mod)
            report["deps"][mod] = getattr(m, "__version__", "unknown")
        except Exception:  # noqa: BLE001
            report["deps"][mod] = None

    # text/PDF extractors
    for mod in ("pypdf", "PyPDF2", "fitz", "openpyxl"):
        try:
            __import__(mod)
            report["deps"][mod] = "available"
        except Exception:  # noqa: BLE001
            report["deps"][mod] = None

    # CJK font detection (best effort; imports fig_common which needs matplotlib)
    try:
        from fig_common import find_cjk_font
        report["fonts"]["cjk_font"] = find_cjk_font()
    except Exception as exc:  # noqa: BLE001
        report["fonts"]["cjk_font"] = None
        report["notes"].append(f"font detection failed: {exc}")

    if report["deps"].get("matplotlib") is None:
        report["notes"].append("matplotlib missing: make_chart.py cannot run")
    if not report["fonts"].get("cjk_font"):
        report["notes"].append("no CJK font found: Chinese labels may render as boxes")

    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                              encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
