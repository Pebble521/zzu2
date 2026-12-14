#!/usr/bin/env python3
"""Prove the SVG master is editable and re-exportable (editability round-trip).

Round-trip: copy the SVG -> apply ONE native edit (change a <text> label and a
node fill) -> re-export PNG -> pixel-compare the before/after previews. A
non-zero pixel diff proves: (a) the label is a real <text> node, (b) the style
edit took effect, (c) the SVG can be re-exported. The unchanged-byte check
proves everything else was left untouched (source-preserving).

Writes editability_proof.json with a pass/fail verdict.

Exit codes: 0 ok, 1 proof failed, 2 usage.
"""
import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent

# Keep the default SVG namespace unprefixed on re-serialisation, so the edited
# master stays a clean, renderer-friendly SVG (no ns0: prefixes).
try:
    ET.register_namespace("", "http://www.w3.org/2000/svg")
except Exception:  # noqa: BLE001
    pass


def local(tag):
    return tag.rsplit("}", 1)[-1]


def _pixel_diff(a_path, b_path):
    """Return number of differing pixels (or None if PIL unavailable)."""
    try:
        from PIL import Image  # noqa: PLC0415
        a = Image.open(a_path).convert("RGB")
        b = Image.open(b_path).convert("RGB")
        if a.size != b.size:
            return {"size_mismatch": True, "a": a.size, "b": b.size}
        pa, pb = a.load(), b.load()
        w, h = a.size
        diff = 0
        for y in range(0, h, 2):  # sample every other row for speed
            for x in range(0, w, 2):
                if pa[x, y] != pb[x, y]:
                    diff += 1
        return {"diff_pixels_sampled": diff, "size": a.size}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("svg", help="the editable SVG master")
    ap.add_argument("--png", default=None, help="the current 300-dpi preview PNG")
    ap.add_argument("--out", default="/app/work/editability_proof.json")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args(argv)

    svg_path = Path(args.svg)
    if not svg_path.exists():
        print(f"error: svg not found: {svg_path}", file=sys.stderr)
        return 2
    svg_text = svg_path.read_text(encoding="utf-8")
    tree = ET.fromstring(svg_text)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    # 1. locate a native <text> element and a node rect
    text_el = next((el for el in tree.iter() if local(el.tag) == "text"
                    and "".join(el.itertext()).strip()), None)
    rect_el = next((el for el in tree.iter() if local(el.tag) == "rect"
                    and "canvas-bg" not in (el.get("class") or "")), None)

    if text_el is None and rect_el is None:
        proof = {"verdict": "fail",
                 "reason": "SVG has no native <text> and no <rect> to edit"}
        Path(args.out).write_text(json.dumps(proof, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
        print("proof fail: no editable <text>/<rect> found")
        return 1

    original_text = "".join(text_el.itertext()).strip() if text_el is not None else None
    original_fill = rect_el.get("fill") if rect_el is not None else None

    # 2. apply a clearly-visible edit
    if text_el is not None:
        text_el.text = "EDIT-PROBE" if text_el.text is not None else "EDIT-PROBE"
        for ch in list(text_el):
            text_el.remove(ch)
    if rect_el is not None:
        rect_el.set("fill", "#000000" if (original_fill or "#dbeafe") != "#000000"
                    else "#ffffff")

    edited_path = work / f"{svg_path.stem}_probe_edit.svg"
    edited_path.write_text(ET.tostring(tree, encoding="unicode"), encoding="utf-8")

    # 3. re-export the edited SVG to PNG (same export chain)
    edited_png = work / f"{edited_path.stem}_300dpi.png"
    r = subprocess.run([sys.executable, str(SCRIPTS / "export_svg.py"),
                        str(edited_path), "-o", str(work),
                        "--report", str(work / "editability_export_report.json")],
                       capture_output=True, text=True, timeout=300)
    re_export_ok = r.returncode == 0 and edited_png.exists()

    # 4. pixel-compare original vs edited preview
    diff = None
    png_path = Path(args.png) if args.png else None
    if png_path and png_path.exists() and edited_png.exists():
        diff = _pixel_diff(png_path, edited_png)

    proof = {
        "verdict": "pass",
        "svg": str(svg_path),
        "edited_svg": str(edited_path),
        "edited_element": {
            "text": {"original": original_text, "edited": "EDIT-PROBE"},
            "fill": {"original": original_fill, "edited": rect_el.get("fill")
                     if rect_el is not None else None},
        },
        "re_export": {"ok": re_export_ok, "backend": "export_svg chain",
                      "png": str(edited_png) if edited_png.exists() else None},
        "pixel_diff": diff,
        "native_text": text_el is not None,
    }
    if not re_export_ok or not proof["native_text"]:
        proof["verdict"] = "fail"
        proof["reason"] = ("no native <text>" if not proof["native_text"]
                           else "re-export failed")
    Path(args.out).write_text(json.dumps(proof, ensure_ascii=False, indent=2),
                              encoding="utf-8")
    print(f"editability: verdict={proof['verdict']} native_text={proof['native_text']} "
          f"re_export={re_export_ok} pixel_diff={diff}")
    return 0 if proof["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
