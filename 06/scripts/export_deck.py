#!/usr/bin/env python3
"""Render the final PPTX and audit it by reading the rendered PDF back.

This replaces the old "convert + header check" with a real render audit that
catches the failure modes a text-only exporter cannot see:

  - PPTX -> PDF via LibreOffice using an isolated user profile
  - page count and aspect ratio must match the PPTX
  - every visible slide text (title / body / evidence footer) must reappear in
    the rendered PDF text -- this catches text clipped by overflow and CJK
    characters that fell back to tofu boxes
  - rendered text spans must stay inside the page media box (no off-slide text)
  - source pictures must not be cropped (crop_left/right/top/bottom offsets)
  - per-page PNG + a 2-column contact sheet + per-page resolved font list

Honest failure: if the renderer or an audit dependency is missing, the script
exits non-zero and writes render_report.json with status "not-passed"; it never
invents a PDF or page PNG.

Exit codes: 0 clean, 1 issues found, 2 PDF render failed, 3 missing dependency,
4 usage error.
"""
import argparse
import json
import math
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path


def which(name):
    return shutil.which(name)


def _norm(s):
    return re.sub(r"\s+", "", s or "")


def render_pptx_to_pdf(pptx, outdir, soffice=None):
    """Return (pdf_path, version, error). Isolated profile avoids font/config
    pollution from the ambient environment."""
    office = soffice or which("soffice") or which("libreoffice")
    if not office:
        return None, None, "LibreOffice/soffice unavailable"
    try:
        v = subprocess.run([office, "--version"], text=True,
                           capture_output=True, timeout=60).stdout.strip()
    except Exception as exc:  # noqa: BLE001
        v = f"version query failed: {exc}"
    profile = (Path(outdir) / ".lo-profile").resolve()
    cmd = [office, "--headless", f"-env:UserInstallation={profile.as_uri()}",
           "--convert-to", "pdf", "--outdir", str(outdir), str(pptx)]
    try:
        proc = subprocess.run(cmd, text=True, capture_output=True, timeout=180)
    except Exception as exc:  # noqa: BLE001
        return None, v, f"soffice failed: {exc}"
    pdf = Path(outdir) / (Path(pptx).stem + ".pdf")
    if proc.returncode or not pdf.is_file() or pdf.stat().st_size == 0:
        return None, v, f"soffice exit {proc.returncode}: {proc.stderr[:300]}"
    return pdf, v, None


def audit(pptx, pdf, outdir, report):
    """Read the rendered PDF back and compare it to the PPTX geometry/text."""
    prs = Presentation(str(pptx))
    doc = fitz.open(str(pdf))
    if len(prs.slides) != len(doc):
        report["issues"].append(
            f"page count mismatch: pptx {len(prs.slides)} != pdf {len(doc)}")
    report["pptx_pages"] = len(prs.slides)
    report["pdf_pages"] = len(doc)
    report["pages"] = []
    thumbs = []
    for idx, page in enumerate(doc):
        width, height = page.rect.width, page.rect.height
        expected = prs.slide_width / prs.slide_height
        if expected > 0 and abs(width / height - expected) > 0.02:
            report["issues"].append(f"page {idx + 1}: aspect ratio mismatch "
                                    f"({width / height:.3f} vs {expected:.3f})")
        page_text = _norm(page.get_text())
        if idx < len(prs.slides):
            for shape in prs.slides[idx].shapes:
                if shape.has_text_frame:
                    for para in shape.text_frame.paragraphs:
                        token = _norm(para.text)
                        if len(token) > 3 and token not in page_text:
                            report["issues"].append(
                                f"page {idx + 1}: text absent/clipped in "
                                f"rendered PDF: {para.text[:60]!r}")
                if shape.shape_type == 13:  # MSO_SHAPE_TYPE.PICTURE
                    for side in ("left", "right", "top", "bottom"):
                        if abs(getattr(shape, f"crop_{side}", 0)) > 0.001:
                            report["issues"].append(
                                f"page {idx + 1}: cropped source picture "
                                f"needs authorization + visual review")
                            break
        spans = [b for blk in page.get_text("dict")["blocks"] if "lines" in blk
                 for line in blk["lines"] for b in line["spans"]]
        for span in spans:
            x0, y0, x1, y1 = span["bbox"]
            if x0 < -1 or y0 < -1 or x1 > width + 1 or y1 > height + 1:
                report["issues"].append(
                    f"page {idx + 1}: rendered text exceeds media box")
        png = outdir / f"page-{idx + 1:02d}.png"
        page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False).save(str(png))
        im = Image.open(png).convert("RGB")
        im.thumbnail((480, 270))
        canvas = Image.new("RGB", (500, 300), "white")
        canvas.paste(im, ((500 - im.width) // 2, 15))
        ImageDraw.Draw(canvas).text((10, 282),
                                    f"Final PPTX / PDF page {idx + 1}",
                                    fill="black")
        thumbs.append(canvas)
        report["pages"].append({
            "page": idx + 1, "png": str(png),
            "fonts": sorted({f[3] for f in page.get_fonts()}),
            "text_bbox_count": len(spans), "size": im.size,
        })
    cols, rows = 2, max(1, math.ceil(len(thumbs) / 2))
    contact = Image.new("RGB", (cols * 500, rows * 300), "#dddddd")
    for n, im in enumerate(thumbs):
        contact.paste(im, ((n % cols) * 500, (n // cols) * 300))
    contact_path = outdir / "contact-sheet.png"
    contact.save(contact_path)
    report["contact_sheet"] = str(contact_path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx", help="editable .pptx path")
    ap.add_argument("-o", "--outdir", default=".")
    ap.add_argument("--report", default=None, help="render_report.json path")
    ap.add_argument("--soffice", default=None)
    args = ap.parse_args(argv)

    pptx = Path(args.pptx)
    if not pptx.exists():
        print(f"error: pptx not found: {pptx}", file=sys.stderr)
        return 4
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    report = {"status": "not-passed", "source_pptx": str(pptx),
              "visual_review": "required", "issues": [],
              "preview_pdf": None, "preview_pngs": [], "backends": {}}

    global fitz, Image, ImageOps, ImageDraw, Presentation
    try:
        import fitz  # noqa: F401
        from PIL import Image, ImageOps, ImageDraw
        from pptx import Presentation
    except ImportError as exc:
        report["issues"].append(f"missing audit dependency: {exc.name}")
        (outdir / "render_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("render-not-passed: install PyMuPDF and Pillow", file=sys.stderr)
        return 3

    pdf, version, err = render_pptx_to_pdf(pptx, outdir, args.soffice)
    report["backends"]["pdf"] = "libreoffice" if pdf else None
    report["renderer"] = version
    if pdf is None:
        report["issues"].append(f"PDF render failed: {err}")
        (outdir / "render_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"render-not-passed: {err}", file=sys.stderr)
        return 2

    report["preview_pdf"] = str(pdf)
    report["python"] = platform.python_version()
    report["PyMuPDF"] = getattr(fitz, "VersionBind", "?")
    audit(pptx, pdf, outdir, report)
    report["preview_pngs"] = [p["png"] for p in report["pages"]]
    report["status"] = ("automated-render-passed-visual-required"
                        if not report["issues"] else "render-check-failed")
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False,
                                                indent=2), encoding="utf-8")
    print(json.dumps({"status": report["status"], "pages": report["pdf_pages"],
                      "issues": len(report["issues"])}, ensure_ascii=False))
    return 0 if not report["issues"] else 1


if __name__ == "__main__":
    sys.exit(main())
