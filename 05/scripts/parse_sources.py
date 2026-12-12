#!/usr/bin/env python3
"""Parse case materials into a locator-indexed inventory.

For each input file (PDF/text/markdown/JSON/CSV) produce: sha256, status,
per-page or per-section text split into indexed paragraphs, a list of detected
figure/table captions, and formula-like lines. The Agent copies verbatim
quotes from this inventory so every relation/entity carries a real locator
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

FIG_RE = re.compile(r"(?i)\b(?:fig(?:ure)?\.?\s*\d+|table\s*\d+|supplementary\s+(?:fig|table)[^\n]*)")
FORMULA_RE = re.compile(r"(?i)(?:^|[=\u2248<>]\s*)[^\n]*(?:[=<>]\s*[^\n]*(?:\d|\[|\()|[\u2192\u2212\u03b1\u03b2\u03b3])")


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


def docx_text(path):
    """Extract paragraphs and table rows from a .docx as plain text.

    Uses python-docx when available, else falls back to reading the ZIP's
    word/document.xml directly (docx is a ZIP of XML) with only the stdlib.
    """
    try:
        import docx  # noqa: PLC0415
        document = docx.Document(str(path))
        parts = []
        for para in document.paragraphs:
            if para.text.strip():
                parts.append(para.text.strip())
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    parts.append("\t".join(cells))
        return "\n\n".join(parts)
    except Exception:  # noqa: BLE001
        return _zip_xml_text(path, "word/document.xml", "w:t")


def pptx_text(path):
    """Extract slide text from a .pptx (per-slide, shape order preserved)."""
    try:
        import pptx  # noqa: PLC0415
        prs = pptx.Presentation(str(path))
        slides = []
        for si, slide in enumerate(prs.slides, 1):
            texts = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for para in shape.text_frame.paragraphs:
                        line = "".join(run.text for run in para.runs)
                        if line.strip():
                            texts.append(line.strip())
            if texts:
                slides.append(f"--- slide {si} ---\n" + "\n".join(texts))
        return "\n\n".join(slides)
    except Exception:  # noqa: BLE001
        return _zip_slides_text(path)


def _zip_xml_text(path, member, text_tag):
    """Stdlib fallback: read <text_tag> text from one ZIP member."""
    import zipfile
    import re
    from xml.etree import ElementTree as _ET
    try:
        with zipfile.ZipFile(str(path)) as zf:
            if member not in zf.namelist():
                return ""
            xml = zf.read(member)
    except Exception:  # noqa: BLE001
        return ""
    try:
        root = _ET.fromstring(xml)
        texts = [t.text or "" for t in root.iter() if t.tag.rsplit("}", 1)[-1] == text_tag]
        return "\n".join(s.strip() for s in texts if s.strip())
    except Exception:  # noqa: BLE001
        # last resort: strip tags with regex
        body = re.sub(r"</w:p>", "\n", xml.decode("utf-8", errors="replace"))
        body = re.sub(r"<[^>]+>", "", body)
        return "\n".join(s.strip() for s in body.splitlines() if s.strip())


def _zip_slides_text(path):
    """Stdlib fallback: read <a:t> text from ppt/slides/slide*.xml."""
    import zipfile
    from xml.etree import ElementTree as _ET
    try:
        with zipfile.ZipFile(str(path)) as zf:
            names = sorted(n for n in zf.namelist()
                           if n.startswith("ppt/slides/slide") and n.endswith(".xml"))
            out = []
            for i, n in enumerate(names, 1):
                root = _ET.fromstring(zf.read(n))
                texts = [t.text or "" for t in root.iter()
                         if t.tag.rsplit("}", 1)[-1] == "t"]
                joined = "\n".join(s.strip() for s in texts if s.strip())
                if joined:
                    out.append(f"--- slide {i} ---\n{joined}")
            return "\n\n".join(out)
    except Exception:  # noqa: BLE001
        return ""


def xlsx_rows(path):
    """Return a dict sheet -> list of rows (lists of cell strings) for .xlsx."""
    try:
        import openpyxl  # noqa: PLC0415
        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        sheets = {}
        for ws in wb.worksheets:
            rows = []
            for row in ws.iter_rows(values_only=True):
                cells = ["" if c is None else str(c) for c in row]
                if any(cells):
                    rows.append(cells)
            sheets[ws.title] = rows
        return sheets
    except Exception:  # noqa: BLE001
        return _xlsx_rows_stdlib(path)


def _xlsx_rows_stdlib(path):
    """Minimal stdlib xlsx reader: shared strings + inline cells."""
    import zipfile
    import re
    from xml.etree import ElementTree as _ET
    try:
        with zipfile.ZipFile(str(path)) as zf:
            shared = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = _ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in root.iter():
                    if si.tag.rsplit("}", 1)[-1] == "si":
                        shared.append("".join(t.text or "" for t in si.iter()
                                              if t.tag.rsplit("}", 1)[-1] == "t"))
            sheets = {}
            for n in sorted(x for x in zf.namelist()
                            if re.match(r"xl/worksheets/sheet\d+\.xml", x)):
                root = _ET.fromstring(zf.read(n))
                rows = []
                for r in root.iter():
                    if r.tag.rsplit("}", 1)[-1] != "row":
                        continue
                    cells = []
                    for c in r.iter():
                        if c.tag.rsplit("}", 1)[-1] != "c":
                            continue
                        t = c.get("t")
                        v = ""
                        for child in c.iter():
                            if child.tag.rsplit("}", 1)[-1] == "v":
                                v = child.text or ""
                                break
                        if t == "s" and v.isdigit() and int(v) < len(shared):
                            v = shared[int(v)]
                        cells.append(v)
                    if any(cells):
                        rows.append(cells)
                sheets[n.split("/")[-1].replace(".xml", "")] = rows
            return sheets
    except Exception:  # noqa: BLE001
        return {}


def parse_file(path):
    ext = path.suffix.lower()
    rec = {"path": str(path), "sha256": sha256(path), "status": "ok",
           "kind": ext.lstrip(".") or "unknown", "sections": [], "figures_tables": [],
           "formulas": [], "backend": None}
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
        elif ext in (".txt", ".md", ".markdown", ".text", ".csv", ".tsv", ".json", ".yaml", ".yml"):
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            if ext in (".csv", ".tsv"):
                rows = list(csv.reader(io.StringIO(text)))
                rec["table_rows"] = rows
            paras = split_paragraphs(text)
            rec["sections"].append({"page": None, "paragraphs": paras})
            _scan_figures_formulas(rec, text, by="line")
        elif ext == ".docx":
            try:
                text = docx_text(path)
            except Exception as exc:  # noqa: BLE001
                rec["status"] = "error"
                rec["note"] = f"docx parse failed: {exc}"
                return rec
            rec["backend"] = "python-docx"
            paras = split_paragraphs(text)
            rec["sections"].append({"page": None, "paragraphs": paras})
            _scan_figures_formulas(rec, text, by="line")
        elif ext == ".pptx":
            try:
                text = pptx_text(path)
            except Exception as exc:  # noqa: BLE001
                rec["status"] = "error"
                rec["note"] = f"pptx parse failed: {exc}"
                return rec
            rec["backend"] = "python-pptx"
            paras = split_paragraphs(text)
            rec["sections"].append({"page": None, "paragraphs": paras})
            _scan_figures_formulas(rec, text, by="line")
        elif ext == ".xlsx":
            try:
                rec["sheets"] = xlsx_rows(path)
            except Exception as exc:  # noqa: BLE001
                rec["status"] = "error"
                rec["note"] = f"xlsx parse failed: {exc}"
                return rec
            rec["backend"] = "openpyxl"
            text = "\n".join(
                "\t".join(row) for rows in rec["sheets"].values() for row in rows)
            paras = split_paragraphs(text)
            rec["sections"].append({"page": None, "paragraphs": paras})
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
            rec["figures_tables"].append({"locator": f"line {li}", "text": line.strip()})
        if FORMULA_RE.search(line) and len(line.strip()) < 300:
            rec["formulas"].append({"locator": f"line {li}", "text": line.strip()})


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
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = sum(1 for r in records if r["status"] == "ok")
    print(f"summary: files={len(records)} ok={ok} output={args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
