#!/usr/bin/env python3
"""Structural self-check for a BUILT academic deck (the real .pptx, not JSON).

Reads the actual .pptx and reports what the rubric asks about but a quick
glance at the preview misses: page count, template inheritance (master/layout
counts), text running outside the canvas, type below a readable floor, pictures
stretched away from their native aspect ratio, missing title slots and missing
page numbers. Writes deck-audit.json and exits non-zero on a hard defect.

This is a STRUCTURAL check. It cannot judge whether a number matches the paper;
that still needs a read against the source (verify_deck.py does the model-level
part). Run it AFTER make_deck.py and fix hard defects before delivering.

Exit codes: 0 ok, 1 hard defect present, 2 usage/read error.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.enum.shapes import PP_PLACEHOLDER, MSO_SHAPE_TYPE
    from pptx.util import Emu
    PPTX_OK = True
except ImportError:  # pragma: no cover - only when python-pptx is missing
    Presentation = None
    PP_PLACEHOLDER = None
    MSO_SHAPE_TYPE = None
    Emu = None
    PPTX_OK = False

EMU_PER_INCH = 914400
MIN_TYPE_PT = 8.0
MAX_PICTURE_DISTORTION = 0.05
TOLERANCE_EMU = 9525  # 1/100 inch


def page_numbers_present(slides):
    found = 0
    for slide in slides:
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            text = shape.text_frame.text.strip()
            if text.isdigit() and len(text) <= 3:
                found += 1
                break
    return found


def audit(deck_path, report_dir):
    deck_path = Path(deck_path)
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)

    if not PPTX_OK:
        report = {"deck": str(deck_path), "checked_at":
                  datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "slides": 0, "ok": False,
                  "hard_defects": ["python-pptx unavailable: cannot audit pptx"],
                  "warnings": []}
        (report_dir / "deck-audit.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return report

    presentation = Presentation(str(deck_path))
    width, height = presentation.slide_width, presentation.slide_height
    slides = list(presentation.slides)
    hard, soft, pages = [], [], []

    for number, slide in enumerate(slides, 1):
        overflow, pictures, texts = [], [], []
        smallest = None
        has_title = False
        for shape in slide.shapes:
            left = shape.left or 0
            top = shape.top or 0
            box_w = shape.width or 0
            box_h = shape.height or 0
            if (left < -TOLERANCE_EMU or top < -TOLERANCE_EMU or
                    left + box_w > width + TOLERANCE_EMU or
                    top + box_h > height + TOLERANCE_EMU):
                overflow.append(shape.name)
            if shape.has_text_frame and shape.text_frame.text.strip():
                sizes = [run.font.size.pt for para in shape.text_frame.paragraphs
                         for run in para.runs if run.font.size is not None]
                if sizes:
                    smallest = min(sizes) if smallest is None else \
                        min(smallest, min(sizes))
                texts.append({"name": shape.name,
                              "chars": len(shape.text_frame.text.strip()),
                              "min_pt": min(sizes) if sizes else None})
            if shape.is_placeholder and PP_PLACEHOLDER is not None:
                try:
                    if shape.placeholder_format.type in (
                            PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE):
                        has_title = True
                except (KeyError, ValueError):
                    pass
            if (MSO_SHAPE_TYPE is not None and
                    shape.shape_type == MSO_SHAPE_TYPE.PICTURE):
                try:
                    native_w, native_h = shape.image.size
                    if native_h and shape.height:
                        native = native_w / native_h
                        shown = shape.width / shape.height
                        distortion = abs(shown - native) / native
                        pictures.append({"name": shape.name,
                                         "distortion": round(distortion, 4)})
                        if distortion > MAX_PICTURE_DISTORTION:
                            hard.append(f"slide {number}: picture {shape.name!r} "
                                        f"stretched {distortion:.1%}")
                except (AttributeError, ValueError):
                    pass
        if overflow:
            hard.append(f"slide {number}: {len(overflow)} shape(s) outside "
                        f"canvas: {overflow[:4]}")
        if smallest is not None and smallest < MIN_TYPE_PT:
            hard.append(f"slide {number}: smallest type {smallest} pt "
                        f"(floor {MIN_TYPE_PT})")
        if not has_title:
            soft.append(f"slide {number}: no title placeholder")
        pages.append({"page": number, "shapes": len(slide.shapes),
                      "text_runs": len(texts), "min_pt": smallest,
                      "title_slot": has_title, "overflow": overflow,
                      "pictures": pictures})

    notes = page_numbers_present(slides)
    if len(slides) >= 3 and notes < len(slides) - 1:
        soft.append(f"page numbers found on {notes}/{len(slides)} slides")
    if len(slides) == 0:
        hard.append("deck has no slides")

    report = {
        "deck": str(deck_path),
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "slides": len(slides),
        "size_inch": [round(width / EMU_PER_INCH, 2),
                      round(height / EMU_PER_INCH, 2)],
        "masters": len(presentation.slide_masters),
        "layout_count": sum(len(m.slide_layouts)
                            for m in presentation.slide_masters),
        "page_number_slides": notes,
        "hard_defects": hard,
        "warnings": soft,
        "ok": not hard,
        "pages": pages,
    }
    (report_dir / "deck-audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": report["ok"], "slides": len(slides),
                      "hard_defects": hard, "warnings": soft},
                     ensure_ascii=False, indent=2))
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx", help="built .pptx path")
    ap.add_argument("report_dir", help="directory for deck-audit.json")
    args = ap.parse_args(argv)
    if not Path(args.pptx).exists():
        print(f"error: pptx not found: {args.pptx}", file=sys.stderr)
        return 2
    report = audit(args.pptx, args.report_dir)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
