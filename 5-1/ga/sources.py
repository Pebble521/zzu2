#!/usr/bin/env python3
"""Material ingestion: turn the case's real files into a locator-indexed
inventory, resolve verbatim quotes to locators, and (only as a last resort)
derive a conservative extractive spec from those same sentences.

Nothing here invents content: every string this module returns is either a
verbatim slice of a source file or a mechanical concatenation of verbatim
cells (e.g. "Group=Control; Mean=3.3"). Locators always point back to the
file + page/paragraph/row the text came from.
"""
import csv
import hashlib
import io
import json
import re
import subprocess
import unicodedata
from pathlib import Path

TEXT_EXT = {".txt", ".md", ".markdown", ".text", ".json", ".yaml", ".yml", ".tex"}
TABLE_EXT = {".csv", ".tsv"}
OFFICE_EXT = {".docx", ".pptx", ".xlsx"}
PDF_EXT = {".pdf"}
SVG_EXT = {".svg"}


# --------------------------------------------------------------------------- #
# text helpers
# --------------------------------------------------------------------------- #
def norm(s):
    """Normalise for matching: NFKC, unify dashes/quotes, collapse whitespace."""
    s = unicodedata.normalize("NFKC", str(s))
    s = (s.replace("\u2010", "-").replace("\u2011", "-").replace("\u2012", "-")
         .replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
         .replace("\u2018", "'").replace("\u2019", "'")
         .replace("\u201c", '"').replace("\u201d", '"')
         .replace("\u00a0", " "))
    s = re.sub(r"-\s*\n\s*", "", s)          # de-hyphenate PDF line breaks
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def split_sentences(text):
    """Sentence splitter that keeps the original text (no rewriting)."""
    text = norm(text)
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\[\u2018\"])", text)
    out = []
    for p in parts:
        p = p.strip()
        if len(p) >= 3:
            out.append(p)
    return out


# --------------------------------------------------------------------------- #
# per-format readers (best effort, each with a stdlib fallback)
# --------------------------------------------------------------------------- #
def _pdf_text(path):
    try:
        r = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                           capture_output=True, timeout=120)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.decode("utf-8", errors="replace"), "pdftotext"
    except Exception:  # noqa: BLE001
        pass
    for mod in ("pymupdf", "fitz"):
        try:
            pkg = __import__(mod)
            doc = pkg.open(str(path))
            text = "\n\f\n".join(pg.get_text() for pg in doc)
            if text.strip():
                return text, mod
        except Exception:  # noqa: BLE001
            continue
    for mod in ("pypdf", "PyPDF2"):
        try:
            pkg = __import__(mod)
            reader = pkg.PdfReader(str(path))
            text = "\n\f\n".join((pg.extract_text() or "") for pg in reader.pages)
            if text.strip():
                return text, mod
        except Exception:  # noqa: BLE001
            continue
    return _pdf_text_stdlib(path)


def _pdf_text_stdlib(path):
    """Last-ditch PDF text reader with no third-party imports.

    Many real PDFs put their body text in Flate-compressed content streams as
    `(string) Tj` / `[(a) -20 (b)] TJ`. Reading those directly keeps a paper
    usable when neither pdftotext nor a PDF library is installed. It cannot
    decode CID/identity-encoded fonts, so the result is checked for looking like
    prose before it is returned — a page of mojibake is worse than honesty.
    """
    import re as _re
    import zlib as _zlib

    try:
        raw = Path(path).read_bytes()
    except OSError:
        return "", "none"

    chunks = []
    for m in _re.finditer(rb"stream\r?\n(.*?)endstream", raw, _re.S):
        blob = m.group(1)
        try:
            blob = _zlib.decompress(blob)
        except Exception:  # noqa: BLE001
            continue                      # image or unfiltered stream: skip
        chunks.append(blob)
    if not chunks:
        return "", "none"

    def unescape(b):
        out, i = bytearray(), 0
        while i < len(b):
            c = b[i]
            if c == 0x5C and i + 1 < len(b):      # backslash
                n = b[i + 1]
                mapping = {0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12,
                           0x28: 40, 0x29: 41, 0x5C: 92}
                if n in mapping:
                    out.append(mapping[n]); i += 2; continue
                if 0x30 <= n <= 0x37:             # octal \ddd
                    j, val = i + 1, 0
                    while j < len(b) and j < i + 4 and 0x30 <= b[j] <= 0x37:
                        val = val * 8 + (b[j] - 0x30); j += 1
                    out.append(val & 0xFF); i = j; continue
                i += 2; continue
            out.append(c); i += 1
        return out.decode("latin-1", errors="replace")

    lines = []
    for blob in chunks:
        txt = blob.decode("latin-1", errors="replace")
        for block in _re.findall(r"BT(.*?)ET", txt, _re.S):
            line = []
            # every positioning operator starts a new visual line
            for part in _re.split(r"(?=\bTd\b|\bTD\b|\bT\*)|'|\"", block):
                if not part.strip():
                    continue
                def lit(tok):
                    """A PDF string operand: (literal) or <hex>."""
                    body = tok[1:-1]
                    if tok.startswith("<"):
                        if len(body) % 2:
                            body += "0"
                        try:
                            return bytes.fromhex(body).decode("latin-1", errors="replace")
                        except ValueError:
                            return ""
                    return unescape(body.encode("latin-1", errors="replace"))

                buf = []
                for sm in _re.finditer(r"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]*>|\[(.*?)\]\s*TJ|"
                                       r"(-?\d+\.?\d*)\s*(?=\])", part, _re.S):
                    tok = sm.group(0)
                    if tok.startswith("["):
                        for em in _re.finditer(r"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]*>|(-?\d+\.?\d*)",
                                               sm.group(1) or "", _re.S):
                            etok = em.group(0)
                            if etok.startswith(("(", "<")):
                                buf.append(lit(etok))
                            elif em.group(1) and float(em.group(1)) < -120:
                                buf.append(" ")   # kerning gap = word break
                    elif tok.startswith(("(", "<")):
                        buf.append(lit(tok))
                if buf:
                    line.append("".join(buf))
            if line:
                lines.append("".join(line))
    text = "\n".join(l.strip() for l in lines if l.strip())

    # reject CID mojibake: real prose is mostly letters, spaces and punctuation
    if len(text) < 40:
        return "", "none"
    letters = sum(1 for ch in text if ch.isalpha() or ch.isspace())
    if letters / max(1, len(text)) < 0.75:
        return "", "none"
    return text, "stdlib"


def _zip_text(path, member_prefix, text_tag):
    import zipfile
    import xml.etree.ElementTree as ET
    try:
        with zipfile.ZipFile(str(path)) as zf:
            names = sorted(n for n in zf.namelist()
                           if n.startswith(member_prefix) and n.endswith(".xml"))
            chunks = []
            for n in names:
                root = ET.fromstring(zf.read(n))
                texts = [t.text or "" for t in root.iter()
                         if t.tag.rsplit("}", 1)[-1] == text_tag]
                joined = "\n".join(s.strip() for s in texts if s.strip())
                if joined:
                    chunks.append(joined)
            return "\n\n".join(chunks)
    except Exception:  # noqa: BLE001
        return ""


def _docx_text(path):
    try:
        import docx
        document = docx.Document(str(path))
        parts = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    parts.append("\t".join(cells))
        return "\n\n".join(parts), "python-docx"
    except Exception:  # noqa: BLE001
        return _zip_text(path, "word/document", "t"), "zip-xml"


def _pptx_text(path):
    try:
        import pptx
        prs = pptx.Presentation(str(path))
        slides = []
        for i, slide in enumerate(prs.slides, 1):
            texts = []
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    for para in shape.text_frame.paragraphs:
                        line = "".join(run.text for run in para.runs).strip()
                        if line:
                            texts.append(line)
            if texts:
                slides.append(f"--- slide {i} ---\n" + "\n".join(texts))
        return "\n\n".join(slides), "python-pptx"
    except Exception:  # noqa: BLE001
        return _zip_text(path, "ppt/slides/slide", "t"), "zip-xml"


def read_table(path):
    """Read a CSV/TSV/XLSX into {"sheets": {name: {"header": [...], "rows": [[..]]}}}.

    Cell values are kept as the strings that appear in the file, so a value
    label can be reproduced verbatim in the figure.
    """
    path = Path(path)
    ext = path.suffix.lower()
    sheets = {}
    if ext in TABLE_EXT:
        delim = "\t" if ext == ".tsv" else ","
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        rows = list(csv.reader(io.StringIO(raw), delimiter=delim))
        rows = [r for r in rows if any(c.strip() for c in r)]
        if rows:
            header, body = rows[0], rows[1:]
            sheets[path.stem] = {"header": [c.strip() for c in header],
                                 "rows": [[c.strip() for c in r] for r in body]}
        return sheets
    if ext == ".xlsx":
        try:
            import openpyxl
            wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
            for ws in wb.worksheets:
                grid = []
                for row in ws.iter_rows(values_only=True):
                    cells = ["" if c is None else str(c) for c in row]
                    if any(c.strip() for c in cells):
                        grid.append(cells)
                if grid:
                    sheets[ws.title] = {"header": grid[0], "rows": grid[1:]}
        except Exception:  # noqa: BLE001
            pass
    return sheets


# --------------------------------------------------------------------------- #
# index
# --------------------------------------------------------------------------- #
def parse_file(path):
    path = Path(path)
    ext = path.suffix.lower()
    rec = {"path": str(path), "name": path.name, "kind": ext.lstrip("."),
           "sha256": sha256_file(path), "status": "ok", "backend": None,
           "paragraphs": [], "figures_tables": [], "table": None, "note": None}
    try:
        if ext in PDF_EXT:
            text, backend = _pdf_text(path)
            rec["backend"] = backend
            if not text.strip():
                rec["status"] = "no_text"
                rec["note"] = "no extractable text (scanned PDF or missing PDF tool)"
                return rec
            for page_no, page_text in enumerate(text.split("\f"), 1):
                for para in re.split(r"\n\s*\n", page_text):
                    para = norm(para)
                    if len(para) >= 20:
                        rec["paragraphs"].append({"locator": f"{path.name} p.{page_no}",
                                                  "page": page_no, "text": para})
            _scan_captions(rec, text)
        elif ext in TEXT_EXT:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            rec["backend"] = "text"
            for i, para in enumerate(re.split(r"\n\s*\n", text), 1):
                para = norm(para)
                if len(para) >= 3:
                    rec["paragraphs"].append({"locator": f"{path.name} \u00b6{i}",
                                              "page": None, "text": para})
            _scan_captions(rec, text)
        elif ext in TABLE_EXT or ext == ".xlsx":
            rec["backend"] = "table"
            rec["table"] = read_table(path)
            for sheet, data in rec["table"].items():
                for i, row in enumerate(data["rows"], 1):
                    cells = "; ".join(f"{h}={v}" for h, v in zip(data["header"], row) if str(v).strip())
                    rec["paragraphs"].append({"locator": f"{path.name}[{sheet}] row {i}",
                                              "page": None, "text": norm(cells)})
        elif ext == ".docx":
            text, backend = _docx_text(path)
            rec["backend"] = backend
            for i, para in enumerate(re.split(r"\n\s*\n", text), 1):
                para = norm(para)
                if len(para) >= 3:
                    rec["paragraphs"].append({"locator": f"{path.name} \u00b6{i}",
                                              "page": None, "text": para})
        elif ext == ".pptx":
            text, backend = _pptx_text(path)
            rec["backend"] = backend
            for i, para in enumerate(re.split(r"\n\s*\n", text), 1):
                para = norm(para)
                if len(para) >= 3:
                    rec["paragraphs"].append({"locator": f"{path.name} \u00b6{i}",
                                              "page": None, "text": para})
        elif ext in SVG_EXT:
            rec["backend"] = "svg"
            raw = path.read_text(encoding="utf-8", errors="replace")
            texts = re.findall(r">([^<>]{2,200})</text>", raw)
            rec["paragraphs"].append({"locator": f"{path.name} (svg text nodes)",
                                      "page": None,
                                      "text": norm(" | ".join(t.strip() for t in texts if t.strip()))})
            rec["is_svg_master"] = bool(re.search(r'id="(node|edge|panel)-', raw))
        else:
            rec["status"] = "unsupported"
            rec["note"] = f"extension {ext!r} not parsed"
    except Exception as exc:  # noqa: BLE001
        rec["status"] = "error"
        rec["note"] = f"{type(exc).__name__}: {exc}"
    return rec


def _scan_captions(rec, text):
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if 4 <= len(s) <= 300 and re.match(r"(?i)^(fig(ure)?\.?\s*\d+|table\s*\d+|scheme\s*\d+)", s):
            rec["figures_tables"].append({"locator": f"{rec['name']} line {i}", "text": s})


def index_materials(paths):
    """Parse every material path (file or directory) into one inventory."""
    files = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            files.extend(sorted(f for f in p.rglob("*") if f.is_file()))
        elif p.is_file():
            files.append(p)
    records = [parse_file(f) for f in files]
    return {"files": records,
            "ok": sum(1 for r in records if r["status"] == "ok"),
            "count": len(records)}


# --------------------------------------------------------------------------- #
# quote -> locator resolution
# --------------------------------------------------------------------------- #
def _tokens(s):
    return set(re.findall(r"[a-z0-9%\.\-]+", norm(s).lower()))


def resolve_quote(index, quote):
    """Find where a verbatim quote lives. Returns evidence dict (always)."""
    quote = (quote or "").strip()
    ev = {"quote": quote, "locator": "", "source": "", "resolved": False,
          "match": "none"}
    if not quote:
        return ev
    qn = norm(quote).lower()
    qtok = _tokens(quote)
    best = (0.0, None)
    for rec in index.get("files", []):
        for para in rec.get("paragraphs", []):
            pt = norm(para["text"]).lower()
            if qn and qn in pt:
                ev.update({"locator": para["locator"], "source": rec["name"],
                           "sha256": rec["sha256"][:16], "resolved": True,
                           "match": "exact"})
                return ev
            if para.get("page") is not None:
                page_loc = f"{rec['name']} p.{para['page']}"
            else:
                page_loc = para["locator"]
            for sent in split_sentences(para["text"]):
                st = _tokens(sent)
                if not st or not qtok:
                    continue
                overlap = len(qtok & st) / len(qtok)
                if overlap > best[0]:
                    best = (overlap, (f"{page_loc} (sentence match {overlap:.2f})",
                                      rec["name"], rec["sha256"][:16]))
    if best[1] and best[0] >= 0.72:
        ev.update({"locator": best[1][0], "source": best[1][1],
                   "sha256": best[1][2], "resolved": True,
                   "match": f"fuzzy {best[0]:.2f}"})
    else:
        ev["source"] = index.get("files", [{}])[0].get("name", "") if index.get("files") else ""
        ev["match"] = f"unresolved (best {best[0]:.2f})"
    return ev


def all_sentences(index):
    """[(sentence, locator, source_name)] in document order."""
    out = []
    for rec in index.get("files", []):
        for para in rec.get("paragraphs", []):
            for sent in split_sentences(para["text"]):
                out.append((sent, para["locator"], rec["name"]))
    return out


# --------------------------------------------------------------------------- #
# extractive fallback spec (used only when the agent supplied no usable spec)
# --------------------------------------------------------------------------- #
SECTION_CUES = {
    "question": r"(?i)\b(we (asked|hypothesi[sz]ed|investigated|tested)|research question|"
                r"the (aim|objective|purpose) of|does |whether |remains? (un)?clear|"
                r"little is known|study (question|aim)|we set out)",
    "method": r"(?i)\b(method|we (treated|measured|collected|analy[sz]ed|used|performed|"
              r"constructed|extracted|sequenced|assayed|simulated|stained|imaged)|"
              r"were (measured|treated|collected|obtained|cultured|stained)|"
              r"data (were|was) |samples? (were|from)|protocol|in vitro|in vivo)",
    "results": r"(?i)\b(results?|we (found|observed|detected|identified)|increased|decreased|"
               r"was (higher|lower|reduced|enhanced)|showed|compared with|relative to|"
               r"reduced the|raised the|declined)",
    "conclusion": r"(?i)\b(in conclusion|taken together|conclusions?|these (results|findings|data)|"
                  r"we conclude|demonstrat|indicat|suggest|support the)",
}

VERB_MAP = [
    (r"inhibit|suppress|repress|block|downregulat|attenuat|reduce|decrease|arrest", "inhibits"),
    (r"activat|promot|induc|upregulat|enhanc|driv|stimulat|increase|maintain", "activates"),
    (r"bind|interact|associat|complex", "binds"),
    (r"phosphorylat|methylat|acetyl|cleav|modif|ubiquitinat|stabilis|stabiliz", "modifies"),
    (r"transport|translocat|secrete|import|export|deliver|release", "transports"),
]

SECTION_WORDS = {
    "abstract", "summary", "introduction", "background", "methods", "method",
    "materials", "results", "result", "discussion", "conclusion", "conclusions",
    "figure", "table", "supplementary", "preprint", "manuscript", "doi",
    "keywords", "significance", "highlights",
}
ENTITY_STOP = SECTION_WORDS | {
    "the", "this", "these", "those", "however", "moreover", "therefore", "thus",
    "we", "our", "they", "their", "which", "with", "from", "using", "were", "was",
    "are", "and", "but", "for", "not", "all", "cells", "data", "study", "group",
    "groups", "levels", "cell", "protein", "proteins", "signalling", "signaling",
    "each", "both", "here", "there", "when", "than", "then", "also", "such",
    "taken", "together", "between", "during", "after", "before",
    "ligand", "ligands", "receptor", "receptors", "complex", "factor",
    "factors", "pathway", "pathways", "gene", "genes", "binding", "inhibitor",
    "treatment", "vehicle", "control", "scale", "bar", "figure", "weeks", "days",
    "that", "it", "its", "there", "here", "much", "many", "more", "some", "any",
}
VERBISH_RE = re.compile(r"(?i)^(inhibit|activate|promot|bind|suppress|block|stimulat|"
                        r"induc|enhanc|reduc|decreas|maintain|driv|modif|transport|"
                        r"translocat|secre|stabilis|stabiliz|prevent|increase|"
                        r"decrease|precede|follow|allow|require)")
LABEL_RE = re.compile(r"(?i)^(?:abstract|summary|introduction|background|methods?|"
                      r"materials and methods|results?|discussion|conclusions?|"
                      r"figure\s*\d+\.?|table\s*\d+\.?|supplementary\s+fig(?:ure)?\s*\d+\.?)"
                      r"\s*[:.\u2014-]?\s*")
TITLEISH_RE = re.compile(r"(?i)(preprint|manuscript|doi|copyright|all rights reserved|"
                         r"biorxiv|medrxiv|running title|correspondence)")
COND_RE = re.compile(r"^\s*(?:at|after|for|on|in|day|week|month|\d)")


def _strip_label(sentence):
    """Drop a leading section label ("Results:", "Figure 3.") from a sentence.

    Only the *displayed* text is trimmed; the evidence quote keeps the full
    verbatim sentence.
    """
    out = LABEL_RE.sub("", sentence, count=1).strip()
    return out if len(out) >= 8 else sentence


def _ok_term(t):
    low = t.lower().strip(".,;:()")
    if len(low) < 3 or len(low) > 28:
        return False
    if low in ENTITY_STOP:
        return False
    if VERBISH_RE.match(low):
        return False
    if (t[:1].islower() and re.search(r"(ing|ed|ly|tion|sion|ment|ness)$", low)
            and not re.search(r"\d", low)):
        return False
    if low.isdigit():
        return False
    return True


def _score_sentence(s, cue):
    return len(re.findall(cue, s))


def _fallback_pick(sents, used):
    """Pick the most method/result-like unused sentence (never the title block)."""
    best, best_score = None, -1
    for i, (s, _l, _n) in enumerate(sents):
        if i in used or TITLEISH_RE.search(s) or len(s) < 30:
            continue
        score = 0
        score += 2 if re.search(r"(?i)\b(we|were|was|measured|treated|cells?|samples?|"
                               r"data|used|collected|assayed)\b", s) else 0
        score += 1 if 40 <= len(s) <= 260 else 0
        if score > best_score:
            best, best_score = i, score
    return [best] if best is not None else []


def derive_spec(index, case=None):
    """Conservative extractive spec — every element is verbatim source text.

    Sentences become keypoints; repeated capitalised/biomarker tokens and
    explicit verb-phrase endpoints become entities; explicit verb phrases
    become relations; an explicit numeric series with a consistent unit
    becomes the data encoding. The result is marked as auto-derived so the
    caller can tell the reader it needs a human check.
    """
    sents = all_sentences(index)
    case = case or {}
    title = case.get("title") or (case.get("meta") or {}).get("summary") or ""
    spec = {"title": norm(title)[:180] if title else "",
            "panels": [], "entities": [], "relations": [],
            "data_encoding": [], "annotations": [],
            "_derivation": "auto_extractive", "_panel_fallback": []}

    # ---- assign sentences to panels (conclusion before results: its cue is sharper)
    assigned, used = {}, set()
    quota = {"question": 2, "method": 3, "conclusion": 2, "results": 3}
    for pid in ("question", "method", "conclusion", "results"):
        scored = [(_score_sentence(s, SECTION_CUES[pid]), i)
                  for i, (s, _l, _n) in enumerate(sents)
                  if i not in used and not TITLEISH_RE.search(s)]
        scored = [x for x in scored if x[0] > 0]
        scored.sort(key=lambda x: (-x[0], x[1]))
        picked = sorted(i for _sc, i in scored[:quota[pid]])
        if not picked:
            picked = _fallback_pick(sents, used)
            if picked:
                spec["_panel_fallback"].append(pid)
        assigned[pid] = picked
        used.update(picked)

    titles = {"question": "Research Question", "method": "Method",
              "results": "Core Results", "conclusion": "Conclusion"}
    for pid in ("question", "method", "results", "conclusion"):
        kps = []
        for k, i in enumerate(assigned.get(pid, [])):
            s, loc, name = sents[i]
            kps.append({"id": f"{pid[:1]}{k + 1}", "text": _strip_label(s),
                        "evidence": {"quote": s, "locator": loc, "source": name,
                                     "resolved": True}})
        spec["panels"].append({"id": pid, "title": titles[pid], "keypoints": kps})

    # ---- entity candidates: repeated capitalised / gene-like tokens ----
    counts, first_seen = {}, {}
    for i, (s, _l, _n) in enumerate(sents):
        for tok in re.findall(r"[A-Za-z\u0391-\u03c9][A-Za-z0-9\u0391-\u03c9\-/]{2,26}", s):
            if not _ok_term(tok):
                continue
            if not re.search(r"[A-Z\u0391-\u03c9]", tok):
                continue
            counts[tok] = counts.get(tok, 0) + 1
            first_seen.setdefault(tok, i)
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], first_seen[kv[0]]))
    labels = [t for t, c in ranked if c >= 2][:9]

    def declare(label, sent_idx=None):
        if any(e["label"].lower() == label.lower() for e in spec["entities"]):
            return None
        sid = re.sub(r"[^A-Za-z0-9_\-]", "_", label)[:32] or f"e{len(spec['entities'])}"
        idx = sent_idx if sent_idx is not None else first_seen.get(label)
        ev = {"quote": "", "locator": "", "source": "", "resolved": False}
        if idx is not None:
            s, loc, name = sents[idx]
            ev = {"quote": s, "locator": loc, "source": name, "resolved": True}
        spec["entities"].append({"id": sid, "label": label, "type": "", "evidence": ev})
        return sid

    for lab in labels:
        declare(lab)

    by_lower = {e["label"].lower(): e["id"] for e in spec["entities"]}

    # ---- relations: explicit verb phrases between two source terms ----
    corpus_freq = {}
    for s0, _l0, _n0 in sents:
        for tok in re.findall(r"[A-Za-z\u0391-\u03c9][A-Za-z0-9\u0391-\u03c9\-/]{2,26}", s0):
            corpus_freq[tok.lower()] = corpus_freq.get(tok.lower(), 0) + 1

    seen = set()
    for idx, (s, loc, name) in enumerate(sents):
        for verb_re, rtype in VERB_MAP:
            for m in re.finditer(
                    r"(?P<a>[A-Za-z\u0391-\u03c9][\w\u0391-\u03c9/\-]{2,26})\s+"
                    r"(?:(?:the|a|an|of|from|by|to|in|on|and|its|their)\s+){0,2}?"
                    r"(?:" + verb_re + r")\w*\s+"
                    r"(?:(?:the|a|an)\s+)?(?P<b>[A-Za-z\u0391-\u03c9][\w\u0391-\u03c9/\-]{2,26})",
                    s, re.I):
                a, b = m.group("a"), m.group("b")
                if not (_ok_term(a) and _ok_term(b)) or a.lower() == b.lower():
                    continue
                def endpoint_ok(t):
                    low = t.lower()
                    if low in by_lower:
                        return True
                    if "-" in t and corpus_freq.get(low, 0) < 2:
                        return False
                    # a brand-new endpoint must look like a name, or recur
                    return bool(re.search(r"[A-Z0-9\u0391-\u03c9]", t)) or \
                        corpus_freq.get(low, 0) >= 2
                if not (endpoint_ok(a) and endpoint_ok(b)):
                    continue
                a_id = by_lower.get(a.lower()) or declare(a, idx)
                b_id = by_lower.get(b.lower()) or declare(b, idx)
                if not a_id or not b_id:
                    continue
                by_lower.setdefault(a.lower(), a_id)
                by_lower.setdefault(b.lower(), b_id)
                key = (a_id, b_id, rtype)
                if key in seen:
                    continue
                seen.add(key)
                spec["relations"].append({
                    "id": f"rel{len(spec['relations']) + 1}", "from": a_id, "to": b_id,
                    "type": rtype, "direction": "A_to_B",
                    "evidence": {"quote": s, "locator": loc, "source": name,
                                 "resolved": True}})
                if len(spec["relations"]) >= 10:
                    break
            if len(spec["relations"]) >= 10:
                break

    # ---- numeric series: keep one consistent unit, drop non-condition labels ----
    UNITS = r"(?:%|\u2030|fold|mg|g|kg|ml|\u00b5l|mmhg|mm|cm|\u00b5m|um|nm|h|min|s|days?|weeks?)"
    buckets = {}
    for idx, (s, loc, name) in enumerate(sents):
        for m in re.finditer(r"(-?\d+(?:\.\d+)?)\s*(" + UNITS + r")(?![A-Za-z])", s):
            val, unit = float(m.group(1)), m.group(2)
            if val > 100000:
                continue
            tail, head = s[m.end():m.end() + 30], s[max(0, m.start() - 30):m.start()]
            COND = (r"(\d+(?:\.\d+)?\s*(?:days?|weeks?|hours?|h|min|months?|years?)"
                    r"|day\s*\d+|week\s*\d+)")
            mt = (re.match(r"\s*at\s+" + COND, tail)
                  or re.search(r"(?:for|after|in|of)\s+" + COND + r"\s*$", head))
            if not mt:
                continue
            label = mt.group(1).strip()
            if len(label) > 16:
                continue
            buckets.setdefault(unit, []).append({
                "label": label, "value": val, "value_label": m.group(0).strip(),
                "evidence": {"quote": s, "locator": loc, "source": name, "resolved": True}})
    best_unit, best_rows = None, []
    for unit, rows in buckets.items():
        if len(rows) > len(best_rows):
            best_unit, best_rows = unit, rows
    if len(best_rows) >= 2:
        spec["data_encoding"].append({
            "id": "enc1", "channel": "bar_height", "panel": "results",
            "title": f"Reported {best_unit} values (verbatim from the source)",
            "unit": "%" if best_unit == "%" else best_unit,
            "baseline": 0, "entries": best_rows[:6]})
    return spec


def load_case(case_path):
    """Read case.json (tolerant: returns {} + error string when unreadable)."""
    p = Path(case_path)
    if not p.exists():
        return {}, f"case file not found: {p}"
    try:
        return json.loads(p.read_text(encoding="utf-8-sig")), None
    except Exception as exc:  # noqa: BLE001
        return {}, f"case file unreadable: {exc}"


def material_paths_from_case(case, base_dirs):
    """Collect material paths from the case document, tolerating many shapes."""
    found = []
    def walk(node):
        if isinstance(node, str):
            if re.search(r"\.(pdf|txt|md|csv|tsv|xlsx|docx|pptx|svg|json)$", node, re.I):
                found.append(node)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(case)
    out, missing = [], []
    for rel in dict.fromkeys(found):
        cand = Path(rel)
        if cand.is_absolute() and cand.exists():
            out.append(cand)
            continue
        hit = None
        for base in base_dirs:
            for cand2 in (Path(base) / rel, Path(base) / Path(rel).name):
                if cand2.exists():
                    hit = cand2
                    break
            if hit:
                break
        (out if hit else missing).append(hit if hit else rel)
    return out, missing
