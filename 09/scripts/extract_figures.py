#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extract_figures.py — turn a PDF source into usable figure/page images.

Strategy (degradable, honest):
  1. whole-page renders via pdftoppm (preinstalled in the evaluation env) —
     always the primary fallback so a figure can be referenced even when it
     cannot be isolated from the page;
  2. embedded raster images via PyMuPDF (fitz) when available — real vector
     figures are NOT rasterised here; they stay whole-page candidates;
  3. a report mapping pages/images to files with pixel sizes, so downstream
     outline authors can reference concrete paths and captions stay auditable.

Usage:
  python extract_figures.py --pdf paper.pdf --out figures_dir/ \\
      [--dpi 150] [--report figures_report.json]

Exit codes: 0 ok/partial (see report.status), 2 fatal (no input PDF).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

from tmpl_common import force_utf8_stdout, write_json


def _run(cmd):
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return None, b"", b"tool not found"


def render_pages(pdf, out_dir, dpi):
    """Render every PDF page to PNG via pdftoppm. Returns list of dicts."""
    prefix = os.path.join(out_dir, "page")
    rc, _, err = _run(["pdftoppm", "-png", "-r", str(dpi), pdf, prefix])
    if rc != 0:
        return [], (err or b"").decode("utf-8", "replace")
    pages = []
    for fn in sorted(os.listdir(out_dir)):
        if fn.startswith("page-") and fn.endswith(".png"):
            pages.append({"page": fn, "png": os.path.join(out_dir, fn)})
    return pages, None


def _png_size(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return list(im.size)
    except Exception:  # noqa: BLE001
        return None


def extract_embedded(pdf, out_dir):
    """Extract embedded raster images via PyMuPDF. Returns list of dicts, or
    None when fitz is unavailable (graceful degradation)."""
    try:
        import fitz  # PyMuPDF
    except Exception:  # noqa: BLE001
        return None
    items = []
    try:
        doc = fitz.open(pdf)
        for pno in range(doc.page_count):
            page = doc[pno]
            for img in page.get_images(full=True):
                xref = img[0]
                try:
                    info = doc.extract_image(xref)
                except Exception:  # noqa: BLE001
                    continue
                ext = info.get("ext", "png")
                path = os.path.join(out_dir, "img-%03d.%s" % (xref, ext))
                with open(path, "wb") as f:
                    f.write(info.get("image", b""))
                items.append({"xref": xref, "page": pno + 1, "path": path,
                              "size_px": [info.get("width"), info.get("height")],
                              "format": ext})
        doc.close()
    except Exception as exc:  # noqa: BLE001
        return {"error": "%s: %s" % (type(exc).__name__, exc)}
    return items


def main(argv=None):
    force_utf8_stdout()
    ap = argparse.ArgumentParser(description="PDF figure/page extraction")
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    if not os.path.isfile(args.pdf):
        print(json.dumps({"status": "error",
                          "reason": "PDF_NOT_FOUND:%s" % args.pdf}, ensure_ascii=False))
        return 2
    os.makedirs(args.out, exist_ok=True)
    report = {"pdf": args.pdf, "dpi": args.dpi, "pages": [], "embedded": [],
              "render_gap": False, "warnings": []}
    pages, err = render_pages(args.pdf, args.out, args.dpi)
    for p in pages:
        p["size_px"] = _png_size(p["png"])
    report["pages"] = pages
    if err:
        report["render_gap"] = True
        report["warnings"].append("PDPPTOPP_RENDER_FAILED:%s" % err.strip()[:300])
    embedded = extract_embedded(args.pdf, args.out)
    if embedded is None:
        report["warnings"].append("FITZ_UNAVAILABLE: embedded-image extraction skipped "
                                 "(whole-page renders still available)")
    elif isinstance(embedded, dict):
        report["warnings"].append("FITZ_ERROR:%s" % embedded.get("error", "unknown"))
    else:
        report["embedded"] = embedded
    report["status"] = "partial" if report["render_gap"] else "ok"
    if args.report:
        write_json(args.report, report)
    print(json.dumps({"status": report["status"], "pages": len(pages),
                      "embedded": len(report["embedded"]) if isinstance(report["embedded"], list) else 0,
                      "render_gap": report["render_gap"],
                      "out": args.out}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
