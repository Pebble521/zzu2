#!/usr/bin/env python3
"""Parse case materials into a locator-indexed inventory.

For each input file (PDF/text/markdown/JSON/CSV/PPTX) produce: sha256, status,
per-page or per-section text split into indexed paragraphs, a list of detected
figure/table captions, formula-like lines, and (for PPTX templates) the slide
count. The Agent copies verbatim quotes from this inventory so every slide
claim / figure reference / speaker-note backup carries a real locator
(file + page + paragraph) and sha256 provenance.

Exit codes: 0 ok (even if some files failed — those are marked status=error),
2 usage error.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

FIG_RE = re.compile(
    r"(?i)\b(?:fig(?:ure)?\.?\s*\d+|table\s*\d+|scheme\s*\d+|"
    r"supplementary\s+(?:fig|table)[^\n]*)")
FORMULA_RE = re.compile(
    r"(?i)(?:^|[=\u2248<>]\s*)[^\n]*(?:[=<>]\s*[^\n]*(?:\d|\[|\()|"
    r"[\u2192\u2212\u03b1\u03b2\u03b3])")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def split_paragraphs(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    paras = [p.strip() for p in re.split(r"\n\s*\n", text)]
    return [p for p in paras if p]


def pdf_text(path):
    """Extract text from a PDF, best effort. Returns (text, backend)."""
    # 1) pdftotext (poppler) — most reliable layout for scientific PDFs
    try:
        r = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                           capture_output=True, timeout=120)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.decode("utf-8", errors="replace"), "pdftotext"
    except Exception:  # noqa: BLE001
        pass
    # 2) pypdf / PyPDF2
    for mod in ("pypdf", "PyPDF2"):
        try:
            pkg = __import__(mod)
            reader = pkg.PdfReader(str(path))
            text = "\n\f\n".join((pg.extract_text() or "") for pg in reader.pages)
            if text.strip():
                return text, mod
        except Exception:  # noqa: BLE001
            continue
    # 3) fitz (PyMuPDF)
    try:
        import fitz  # noqa: PLC0415
        doc = fitz.open(str(path))
        text = "\n\f\n".join(page.get_text() for page in doc)
        if text.strip():
            return text, "pymupdf"
    except Exception:  # noqa: BLE001
        pass
    return "", "none"


def pptx_text(path):
    """Extract slide text + notes from a template/starting deck, best effort."""
    out = []
    try:
        from pptx import Presentation  # noqa: PLC0415
        prs = Presentation(str(path))
        for si, slide in enumerate(prs.slides, 1):
            parts = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    txt = shape.text_frame.text.strip()
                    if txt:
                        parts.append(txt)
            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    parts.append("[NOTES] " + notes)
            if parts:
                out.append({"slide": si, "text": "\n".join(parts)})
        return "\n\n".join(f"[slide {s['slide']}]\n{s['text']}" for s in out), "python-pptx", len(prs.slides)
    except Exception as exc:  # noqa: BLE001
        return "", "none", None


def parse_file(path):
    ext = path.suffix.lower()
    rec = {"path": str(path), "sha256": sha256(path), "status": "ok",
           "kind": ext.lstrip(".") or "unknown", "sections": [],
           "figures_tables": [], "formulas": [], "backend": None}
    try:
        if ext == ".pdf":
            text, backend = pdf_text(path)
            rec["backend"] = backend
            if not text.strip():
                rec["status"] = "scanned_or_binary"
                rec["note"] = "no extractable text (scanned PDF or no PDF tool)"
                return rec
            pages = text.split("\f")
            for pi, page_text in enumerate(pages, 1):
                paras = split_paragraphs(page_text)
                if paras:
                    rec["sections"].append({"page": pi, "paragraphs": paras})
            _scan_figures_formulas(rec, text, by="page")
        elif ext in (".pptx", ".potx"):
            text, backend, nslides = pptx_text(path)
            rec["backend"] = backend
            rec["slide_count"] = nslides
            if text.strip():
                paras = split_paragraphs(text)
                rec["sections"].append({"page": None, "paragraphs": paras})
                _scan_figures_formulas(rec, text, by="line")
            else:
                rec["status"] = "no_text"
                rec["note"] = "pptx opened but no text extracted (python-pptx missing?)"
        elif ext in (".txt", ".md", ".markdown", ".text", ".csv", ".tsv",
                     ".json", ".yaml", ".yml"):
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            if ext in (".csv", ".tsv"):
                rows = list(csv.reader(io.StringIO(text)))
                rec["table_rows"] = rows
            paras = split_paragraphs(text)
            rec["sections"].append({"page": None, "paragraphs": paras})
            _scan_figures_formulas(rec, text, by="line")
        else:
            rec["status"] = "unsupported"
            rec["note"] = f"unsupported extension {ext}"
    except Exception as exc:  # noqa: BLE001
        rec["status"] = "error"
        rec["note"] = str(exc)
    return rec


def _scan_figures_formulas(rec, text, by):
    lines = text.splitlines()
    for li, line in enumerate(lines, 1):
        if FIG_RE.search(line) and len(line.strip()) < 400:
            rec["figures_tables"].append(
                {"locator": f"line {li}", "text": line.strip()})
        if FORMULA_RE.search(line) and len(line.strip()) < 300:
            rec["formulas"].append(
                {"locator": f"line {li}", "text": line.strip()})


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="material file or directory")
    ap.add_argument("--out", default="materials_index.json")
    args = ap.parse_args(argv)

    p = Path(args.input)
    files = []
    if p.is_dir():
        files = sorted(f for f in p.rglob("*") if f.is_file())
    elif p.is_file():
        files = [p]
    else:
        print(f"error: input not found: {p}", file=sys.stderr)
        return 2

    records = []
    for f in files:
        rec = parse_file(f)
        records.append(rec)
        print(f"{rec['status']:18} {rec['kind']:8} {f.name} "
              f"sections={len(rec['sections'])} figs_tables={len(rec['figures_tables'])}")
    out = {"files": records}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2),
                              encoding="utf-8")
    ok = sum(1 for r in records if r["status"] == "ok")
    print(f"summary: files={len(records)} ok={ok} output={args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
