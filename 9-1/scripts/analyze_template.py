# -*- coding: utf-8 -*-
"""analyze_template.py — stdlib template capability manifest.

Read-only. Never modifies the pptx. Outputs a manifest JSON consumed by
build_deck.py. Uses ONLY the standard library so it runs in the evaluation
sandbox (no python-pptx / lxml).

Usage:
    python analyze_template.py <template.pptx> [--out manifest.json]
Exit codes: 0 ok, 2 unreadable file.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
from xml.etree import ElementTree as ET

from stdlib_pptx import (
    A_NS, P_NS, R_NS, parse_layouts, parse_xml, q, read_pptx, suggest_layouts,
    write_json,
)

DEFAULT_FLOORS = {"title": 18.0, "body": 12.0, "caption": 10.0}


def _emu_to_in(emu):
    try:
        return float(emu) / 914400.0
    except (TypeError, ValueError):
        return None


def _slide_size(parts):
    data = parts.get("ppt/presentation.xml")
    if data is None:
        return None
    try:
        root = parse_xml(data)
        sz = root.find(q(P_NS, "sldSz"))
        if sz is not None:
            w = sz.attrib.get("cx")
            h = sz.attrib.get("cy")
            return {
                "width_emu": int(w) if w else None,
                "height_emu": int(h) if h else None,
                "width_in": round(_emu_to_in(w), 2) if w else None,
                "height_in": round(_emu_to_in(h), 2) if h else None,
            }
    except ET.ParseError:
        pass
    return None


def _theme_fonts(parts):
    for name, data in parts.items():
        if re.match(r"ppt/theme/theme\d+\.xml$", name):
            try:
                root = parse_xml(data)
                out = {"major": {}, "minor": {}}
                for scheme in root.iter(q(A_NS, "fontScheme")):
                    for key in ("majorFont", "minorFont"):
                        f = scheme.find(q(A_NS, key))
                        if f is None:
                            continue
                        latin = f.find(q(A_NS, "latin"))
                        ea = f.find(q(A_NS, "ea"))
                        d = out["major" if key == "majorFont" else "minor"]
                        if latin is not None:
                            d["latin"] = latin.attrib.get("typeface")
                        if ea is not None:
                            d["ea"] = ea.attrib.get("typeface")
                return out
            except ET.ParseError:
                pass
    return None


def analyze(path):
    if not os.path.isfile(path):
        raise ValueError("TEMPLATE_NOT_FOUND:%s" % path)
    try:
        parts = read_pptx(path)
    except zipfile.BadZipFile as exc:
        raise ValueError("TEMPLATE_BAD_ZIP:%s" % exc)

    layouts = parse_layouts(parts)
    masters = []
    if layouts:
        masters.append({
            "name": "Slide Master",
            "text_style_ladders_pt": {},
            "layout_count": len(layouts),
            "layouts": [
                {"index": l["index"], "name": l["name"],
                 "used_by_slides": [], "capabilities": {},
                 "placeholders": [
                     {"idx": p["idx"], "type": (p["type"] or "").upper() or "BODY",
                      "name": p["name"], "cloneable": True,
                      "x_in": None, "y_in": None, "w_in": None, "h_in": None,
                      "area_in2": None, "prompt_text": "", "prompt_sizes_pt": []}
                     for p in l["placeholders"]]
                }
                for l in layouts
            ],
        })

    anomalies = []
    return {
        "file": path,
        "slide_count": 0,
        "slide_size": _slide_size(parts) or {"width_emu": 12191695, "height_emu": 6858000,
                                            "width_in": 13.33, "height_in": 7.5},
        "themes": {"theme1": {"fonts": _theme_fonts(parts) or {}}},
        "masters": masters,
        "suggested_role_mapping": suggest_layouts(layouts),
        "readability_floors_pt": DEFAULT_FLOORS,
        "anomalies": anomalies,
        "notes": "stdlib manifest: placeholder geometry is inherited from the "
                 "layout (empty spPr), so per-placeholder x/y/w/h are not needed.",
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="stdlib template capability analyzer")
    ap.add_argument("pptx")
    ap.add_argument("--out", default=None, help="write manifest JSON here")
    args = ap.parse_args(argv)
    try:
        manifest = analyze(args.pptx)
    except ValueError as exc:
        print(json.dumps({"status": "failed", "reason": str(exc)}, ensure_ascii=False))
        return 2
    if args.out:
        write_json(args.out, manifest)
    print(json.dumps({"status": "ok", "manifest": manifest}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
