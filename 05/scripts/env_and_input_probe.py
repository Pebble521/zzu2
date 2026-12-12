#!/usr/bin/env python3
"""Probe the case input and the runtime environment before extraction.

Graphical-abstract cases may hand the Agent a PDF, plain text, an Office
document (docx/pptx/xlsx), a CSV data table, or an existing SVG to edit.
Choosing the right parser first avoids silently producing an empty inventory.
This script reports, for the input path (file or directory):

  - every file, its extension and a guessed "kind" (pdf / text / office /
    data_table / svg / image / other) and its size + sha256
  - which text-extraction backends are actually importable in this runtime
    (pdf: pdftotext/pypdf/pymupdf; office: python-docx/python-pptx/openpyxl;
    svg: stdlib xml)
  - a recommended route: schematic (Q/M/R/C), data_chart, or edit_existing

It is read-only and never mutates inputs. Exit code 0 on success, 2 on a
missing input path.
"""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

KIND_BY_EXT = {
    ".pdf": "pdf",
    ".txt": "text", ".md": "text", ".markdown": "text", ".text": "text",
    ".csv": "data_table", ".tsv": "data_table", ".xlsx": "data_table",
    ".xls": "data_table", ".json": "data", ".yaml": "data", ".yml": "data",
    ".docx": "office", ".doc": "office", ".pptx": "office", ".ppt": "office",
    ".svg": "svg", ".xml": "svg",
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".tif": "image",
    ".tiff": "image", ".gif": "image", ".webp": "image",
}

BACKENDS = [
    ("pdftotext", lambda: _have_cmd("pdftotext")),
    ("pypdf", lambda: importlib.util.find_spec("pypdf") is not None),
    ("PyPDF2", lambda: importlib.util.find_spec("PyPDF2") is not None),
    ("pymupdf", lambda: importlib.util.find_spec("fitz") is not None),
    ("python-docx", lambda: importlib.util.find_spec("docx") is not None),
    ("python-pptx", lambda: importlib.util.find_spec("pptx") is not None),
    ("openpyxl", lambda: importlib.util.find_spec("openpyxl") is not None),
    ("cairosvg", lambda: importlib.util.find_spec("cairosvg") is not None),
    ("matplotlib", lambda: importlib.util.find_spec("matplotlib") is not None),
    ("PIL", lambda: importlib.util.find_spec("PIL") is not None),
]


def _have_cmd(name):
    import shutil
    return shutil.which(name) is not None


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="material file or directory")
    ap.add_argument("--out", default="probe.json")
    args = ap.parse_args(argv)

    p = Path(args.input)
    if not p.exists():
        print(f"error: input not found: {p}", file=sys.stderr)
        return 2

    files = []
    if p.is_dir():
        files = sorted(f for f in p.rglob("*") if f.is_file())
    else:
        files = [p]

    records = []
    kinds = set()
    for f in files:
        kind = KIND_BY_EXT.get(f.suffix.lower(), "other")
        kinds.add(kind)
        records.append({
            "path": str(f), "kind": kind, "ext": f.suffix.lower(),
            "size": f.stat().st_size, "sha256": sha256(f),
        })

    backends = {name: fn() for name, fn in BACKENDS}

    # recommended route
    has_svg = "svg" in kinds
    has_data = bool(kinds & {"data_table", "data"})
    has_office = "office" in kinds
    if has_svg and len(files) <= 3:
        route = "edit_existing"
    elif has_data and not has_office and "pdf" not in kinds:
        route = "data_chart"
    else:
        route = "schematic"

    out = {
        "input": str(p),
        "files": records,
        "kinds": sorted(kinds),
        "backends": backends,
        "recommended_route": route,
        "notes": _route_notes(route, kinds, backends),
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"input: {p} files={len(files)} kinds={sorted(kinds)}")
    print(f"backends: {', '.join(k for k, v in backends.items() if v) or '(none of the listed backends)'}")
    print(f"recommended_route: {route}")
    return 0


def _route_notes(route, kinds, backends):
    notes = []
    if "office" in kinds:
        ok = backends.get("python-docx") or backends.get("python-pptx")
        notes.append("office files present; docx/pptx parsing "
                     + ("available" if ok else "UNAVAILABLE — install python-docx/python-pptx"))
    if "pdf" in kinds:
        ok = backends.get("pdftotext") or backends.get("pypdf") or backends.get("pymupdf")
        notes.append("PDF present; text extraction " + ("available" if ok else "UNAVAILABLE"))
    if "image" in kinds:
        notes.append("raster image present — OCR may be required if it carries the only content")
    return notes


if __name__ == "__main__":
    sys.exit(main())
