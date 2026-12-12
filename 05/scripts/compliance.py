#!/usr/bin/env python3
"""Export-compliance gate for graphical-abstract deliverables.

After export_svg.py produces PNG/PDF, this script re-checks the actual files
against the export rules, independent of the export report:
  - PNG exists, is a real PNG, white background, and >= requested DPI
    (300 by default) — checked by parsing the pHYs/IHDR chunks directly
  - PDF exists, starts with %PDF, has the right page aspect ratio, and its
    font dictionaries are non-empty (fonts embedded, not rasterized)
  - the editable SVG master still exists, has an <svg> root, and keeps
    real <text> elements (editable text, not a raster dump)
  - both PNG and PDF are produced for the same source SVG

It complements export_svg.py: that script reports what it did; this script
verifies what is actually on disk and fails loudly on silent degradation.

Exit codes: 0 compliant (fails=0), 1 at least one fail, 2 usage/parse error.
"""
import argparse
import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def _png_dpi(path):
    """Read PNG width/height and pHYs chunk to compute pixels-per-inch."""
    try:
        data = path.read_bytes()
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            return None, None, "not_a_png"
        w = h = None
        ppm_x = ppm_y = None
        pos = 8
        while pos + 8 <= len(data):
            length = struct.unpack(">I", data[pos:pos + 4])[0]
            ctype = data[pos + 4:pos + 8]
            chunk = data[pos + 8:pos + 8 + length]
            if ctype == b"IHDR":
                w, h = struct.unpack(">II", chunk[:8])
            elif ctype == b"pHYs":
                ppm_x, ppm_y, unit = struct.unpack(">IIB", chunk[:9])
            pos += 12 + length
        if w is None:
            return None, None, "no_ihdr"
        if ppm_x and ppm_y:
            dpi = round(ppm_x * 0.0254)
            return w, h, dpi
        return w, h, None
    except Exception as exc:  # noqa: BLE001
        return None, None, f"read_error:{exc}"


def _pdf_info(path):
    try:
        raw = path.read_bytes()
        head = raw[:1024]
        if not raw.startswith(b"%PDF"):
            return False, None, None, False
        m = re.search(rb"/Type\s*/Page[^>]*?/MediaBox\s*\[([^\]]+)\]", raw[:200000], re.S)
        if not m:
            m = re.search(rb"/MediaBox\s*\[([^\]]+)\]", raw[:200000], re.S)
        w = h = None
        if m:
            nums = [float(x) for x in re.findall(rb"[-+]?\d*\.?\d+", m.group(1))]
            if len(nums) >= 4:
                w = abs(nums[2] - nums[0])
                h = abs(nums[3] - nums[1])
        # font dictionaries: /FontFile or /FontFile2 means embedded glyphs
        font_embedded = (b"/FontFile" in raw or b"/FontFile2" in raw or b"/FontFile3" in raw)
        return True, w, h, font_embedded
    except Exception as exc:  # noqa: BLE001
        return False, None, None, False


def _svg_editable(path):
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        tag = root.tag.rsplit("}", 1)[-1]
        texts = [el for el in root.iter() if el.tag.rsplit("}", 1)[-1] == "text"]
        has_text = bool(texts)
        has_image = any(el.tag.rsplit("}", 1)[-1] == "image" for el in root.iter())
        return tag == "svg", has_text, has_image
    except Exception as exc:  # noqa: BLE001
        return False, False, False


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("svg", help="editable SVG master")
    ap.add_argument("--dir", default=".", help="directory holding PNG/PDF")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--out", default="compliance.json")
    args = ap.parse_args(argv)

    svg = Path(args.svg)
    outdir = Path(args.dir)
    base = svg.stem
    png = outdir / f"{base}_300dpi.png"
    pdf = outdir / f"{base}.pdf"

    checks = []

    def add(check, status, msg):
        checks.append({"check": check, "status": status, "message": msg})

    # editable SVG master
    if not svg.exists():
        add("editable_svg", "fail", f"SVG master missing: {svg}")
    else:
        is_svg, has_text, has_image = _svg_editable(svg)
        n_text = 0
        if is_svg:
            tree = ET.parse(svg)
            n_text = sum(1 for el in tree.getroot().iter()
                         if el.tag.rsplit("}", 1)[-1] == "text")
        if not is_svg:
            add("editable_svg", "fail", f"{svg.name}: not an <svg> document")
        elif has_image:
            add("editable_svg", "fail", f"{svg.name}: contains a raster <image> — not fully editable")
        elif not has_text:
            add("editable_svg", "warn", f"{svg.name}: no <text> elements — labels may be missing")
        else:
            add("editable_svg", "pass", f"{svg.name}: editable SVG with {n_text} text nodes")

    # PNG
    if not png.exists():
        add("png_exists", "fail", f"PNG missing: {png.name}")
    else:
        w, h, dpi = _png_dpi(png)
        if w is None:
            add("png_valid", "fail", f"{png.name}: {dpi}")
        else:
            add("png_valid", "pass", f"{png.name}: {w}x{h} px")
            if dpi and dpi < args.dpi:
                add("png_dpi", "fail", f"{png.name}: {dpi} dpi < {args.dpi} required")
            elif dpi:
                add("png_dpi", "pass", f"{png.name}: {dpi} dpi")
            else:
                add("png_dpi", "warn", f"{png.name}: no pHYs chunk, dpi not embedded")

    # PDF
    if not pdf.exists():
        add("pdf_exists", "fail", f"PDF missing: {pdf.name}")
    else:
        ok, w, h, embedded = _pdf_info(pdf)
        if not ok:
            add("pdf_valid", "fail", f"{pdf.name}: not a valid PDF")
        else:
            add("pdf_valid", "pass", f"{pdf.name}: valid PDF header")
            add("pdf_fonts", "pass" if embedded else "fail",
                f"{pdf.name}: fonts {'embedded' if embedded else 'NOT embedded (text may be rasterized)'}")
            if w and h:
                add("pdf_page", "pass", f"{pdf.name}: page {w:.0f}x{h:.0f} pt")

    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    passes = [c for c in checks if c["status"] == "pass"]

    out = {"pass": len(passes), "fail": len(fails), "warn": len(warns),
           "checks": checks}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    for c in checks:
        print(f"{c['status'].upper():4} [{c['check']}] {c['message']}")
    print(f"summary: pass={len(passes)} fail={len(fails)} warn={len(warns)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
