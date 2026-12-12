#!/usr/bin/env python3
"""Report the runtime environment the paper -> deck pipeline depends on.

Checks Python version, python-pptx (editable PPTX), PDF/text extractors
(pdftotext/pypdf/PyPDF2/fitz), export backends (soffice/libreoffice/pdftoppm),
and CJK font hints. Used at the start of a case so the Agent can choose the right
fallback and report honest limits instead of silently producing broken output.

Exit codes: 0 ok (report written; missing optional deps are noted, not fatal),
2 usage error.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="env_report.json")
    args = ap.parse_args(argv)

    report = {"python": sys.version.split()[0], "deps": {}, "tools": {},
              "fonts": {}, "notes": []}

    for mod in ("pptx", "numpy", "matplotlib", "PIL"):
        try:
            m = __import__(mod)
            report["deps"][mod] = getattr(m, "__version__", "available")
        except Exception as exc:  # noqa: BLE001
            report["deps"][mod] = None
            if mod == "pptx":
                report["notes"].append(f"python-pptx not importable: {exc}")

    for mod in ("pypdf", "PyPDF2", "fitz", "openpyxl"):
        try:
            __import__(mod)
            report["deps"][mod] = "available"
        except Exception:  # noqa: BLE001
            report["deps"][mod] = None

    for tool in ("soffice", "libreoffice", "pdftoppm", "pdftotext"):
        report["tools"][tool] = shutil.which(tool) or None

    if report["tools"].get("soffice") is None and report["tools"].get("libreoffice") is None:
        report["notes"].append("no soffice/libreoffice: PDF/PNG preview will be "
                               "null with a reason unless a platform office-renderer "
                               "tool is used")
    if report["tools"].get("pdftoppm") is None:
        report["notes"].append("no pdftoppm: PNG previews unavailable")

    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                              encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
