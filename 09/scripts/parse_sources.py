#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""parse_sources.py — build a verifiable inventory of source materials.

Reads every material file the case provides (PDF / Markdown / plain text /
DOCX / PPTX / images), extracts text and structure, and writes a JSON
inventory that the agent uses to design the page-level outline.

Design rules:
  * Never fabricate content: whatever cannot be parsed is recorded as a gap.
  * Every extracted piece keeps a locator (file, page/section, line range).
  * Pure parsing only — all content decisions stay with the agent.

Usage:
  python parse_sources.py --input <file-or-dir> --out materials_index.json
"""
import argparse
import hashlib
import json
import os
import re
import sys

CAPTION_RE = re.compile(
    r"^\s*((?:Figure|Fig\.|Table|图|表|Algorithm|算法)\s*[A-Za-z0-9.:\-]+)[:：.。，,]?\s*(.{0,200})",
    re.MULTILINE | re.IGNORECASE)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _pdf_text_pdftotext(path):
    import subprocess
    import shutil
    if not shutil.which("pdftotext"):
        return None
    try:
        r = subprocess.run(["pdftotext", "-layout", path, "-"],
                           capture_output=True, text=True, timeout=120)
    except Exception:  # noqa: BLE001
        return None
    if r.returncode != 0:
        return None
    return r.stdout


def _pdf_pages_pypdf(path):
    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
        pages = []
        for i, pg in enumerate(reader.pages, start=1):
            try:
                txt = pg.extract_text() or ""
            except Exception:  # noqa: BLE001
                txt = ""
            pages.append({"page": i, "text": txt})
        return pages, len(reader.pages)
    except Exception:  # noqa: BLE001
        return None, None


def parse_pdf(path):
    """Return {'status','pages':[{page,text}],'page_count','figures_tables','formulas'}."""
    full = _pdf_text_pdftotext(path)
    pages = None
    page_count = None
    if full is not None:
        # split by form feed
        chunks = full.split("\f")
        pages = [{"page": i + 1, "text": c} for i, c in enumerate(chunks)]
        page_count = len(chunks)
    else:
        pages, page_count = _pdf_pages_pypdf(path)
    if pages is None:
        return {"status": "error", "reason": "no PDF text backend available"}
    figures_tables = []
    formulas = []
    for pg in pages:
        text = pg.get("text", "")
        for m in CAPTION_RE.finditer(text):
            figures_tables.append({
                "locator": "%s p.%d" % (os.path.basename(path), pg["page"]),
                "id": m.group(1).strip(),
                "caption": (m.group(2) or "").strip()[:200],
            })
        for line in text.splitlines():
            if re.search(r"(?<![A-Za-z0-9])[A-Za-z]\(|=\s*[A-Za-z0-9\\]", line) and \
                    len(line.strip()) < 200:
                formulas.append({"locator": "%s p.%d" % (os.path.basename(path), pg["page"]),
                                 "line": line.strip()[:200]})
    return {"status": "ok", "pages": pages, "page_count": page_count,
            "figures_tables": figures_tables, "formulas": formulas}


def parse_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    lines = text.splitlines()
    figures_tables = []
    for i, line in enumerate(lines):
        m = CAPTION_RE.match(line)
        if m:
            figures_tables.append({"locator": "%s line %d" % (os.path.basename(path), i + 1),
                                   "id": m.group(1).strip(),
                                   "caption": (m.group(2) or "").strip()[:200]})
    return {"status": "ok", "text": text, "lines": lines,
            "figures_tables": figures_tables, "formulas": []}


def parse_docx(path):
    try:
        from docx import Document
    except ImportError:
        return {"status": "error", "reason": "python-docx not installed"}
    try:
        doc = Document(path)
        paras = [p.text for p in doc.paragraphs]
        text = "\n".join(paras)
        figures_tables = []
        for i, p in enumerate(paras):
            m = CAPTION_RE.match(p)
            if m:
                figures_tables.append({"locator": "%s para %d" % (os.path.basename(path), i + 1),
                                       "id": m.group(1).strip(),
                                       "caption": (m.group(2) or "").strip()[:200]})
        return {"status": "ok", "text": text, "figures_tables": figures_tables,
                "formulas": [], "tables_count": len(doc.tables)}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "reason": "docx parse failed: %s" % type(exc).__name__}


def parse_pptx(path):
    try:
        from pptx import Presentation
        prs = Presentation(path)
        slides = []
        figures_tables = []
        for i, s in enumerate(prs.slides, start=1):
            texts = []
            notes = ""
            for sh in s.shapes:
                if sh.has_text_frame:
                    t = sh.text_frame.text.strip()
                    if t:
                        texts.append(t)
            if s.has_notes_slide:
                notes = s.notes_slide.notes_text_frame.text or ""
            full = "\n".join(texts)
            slides.append({"slide": i, "layout": s.slide_layout.name,
                           "text": full, "notes": notes})
            for t in texts:
                m = CAPTION_RE.match(t)
                if m:
                    figures_tables.append({"locator": "%s slide %d" % (os.path.basename(path), i),
                                           "id": m.group(1).strip(),
                                           "caption": (m.group(2) or "").strip()[:200]})
        return {"status": "ok", "slide_count": len(slides), "slides": slides,
                "figures_tables": figures_tables, "formulas": []}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "reason": "pptx parse failed: %s" % type(exc).__name__}


def parse_image(path):
    return {"status": "ok", "note": "image file (no text extraction)",
            "figures_tables": [], "formulas": []}


EXT_HANDLERS = {
    ".pdf": parse_pdf,
    ".md": parse_text, ".txt": parse_text, ".markdown": parse_text, ".text": parse_text,
    ".docx": parse_docx,
    ".pptx": parse_pptx, ".ppt": parse_pptx,
    ".png": parse_image, ".jpg": parse_image, ".jpeg": parse_image,
    ".gif": parse_image, ".webp": parse_image, ".svg": parse_image, ".bmp": parse_image,
}


def parse_file(path):
    ext = os.path.splitext(path)[1].lower()
    handler = EXT_HANDLERS.get(ext)
    entry = {"path": path, "name": os.path.basename(path),
             "ext": ext, "sha256": sha256_file(path), "kind": ext.lstrip(".")}
    if handler is None:
        entry["parse"] = {"status": "error", "reason": "unsupported extension %s" % ext}
    else:
        try:
            entry["parse"] = handler(path)
        except Exception as exc:  # noqa: BLE001
            entry["parse"] = {"status": "error", "reason": "%s: %s" % (type(exc).__name__, exc)}
    return entry


def main():
    ap = argparse.ArgumentParser(description="Build a verifiable inventory of source materials")
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    files = []
    if os.path.isdir(args.input):
        for root, _dirs, names in os.walk(args.input):
            for n in sorted(names):
                files.append(os.path.join(root, n))
    else:
        files = [args.input]
    entries = [parse_file(f) for f in files]
    index = {
        "input": args.input,
        "files": entries,
        "summary": {
            "total": len(entries),
            "errors": sum(1 for e in entries if e["parse"].get("status") == "error"),
        },
        "notes": "All text is extracted verbatim; locators are file + page/line/slide. "
                 "Content decisions (narrative, claims, figure selection) stay with the agent.",
    }
    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": "ok", "out": args.out, "summary": index["summary"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
