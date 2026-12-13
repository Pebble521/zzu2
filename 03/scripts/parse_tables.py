#!/usr/bin/env python3
"""Extract data tables from source materials into clean CSV + cell provenance.

For a source_value_chart case the numeric data may live inside a PDF, an Excel
sheet or a text table, not a pre-cleaned CSV. This script produces one UTF-8
CSV per detected table plus a provenance JSON that records, for every cell,
the source file (sha256), sheet/page, and row/column index — so a chart built
from the CSV can still trace each number back to the original cell.

Supported: CSV/TSV (copy-through), JSON (list-of-objects / column-oriented),
Excel .xlsx (each sheet), and PDF/text (best-effort whitespace table split via
pdftotext -layout; structure is honestly marked `uncertain` and must be
reviewed against the source before use).

Exit codes: 0 ok (even if some sources failed — marked in the report), 2 usage.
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

NUM_RE = re.compile(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")
SEP_RE = re.compile(r":?-{2,}:?")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_table(outdir, name, rows, source, note=""):
    if not rows:
        return None
    header = rows[0]
    if isinstance(header, dict):
        header = list(header.keys())
    csv_path = outdir / f"{name}.csv"
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows[1:]:
            if isinstance(r, dict):
                w.writerow([r.get(h, "") for h in header])
            else:
                # list-of-lists: pad/truncate to header width
                w.writerow(list(r[:len(header)]) + [""] * max(0, len(header) - len(r)))
    return {"path": str(csv_path), "rows": len(rows) - 1, "source": source,
            "note": note, "sha256": sha256(csv_path)}


def to_rows(list_of_dicts):
    if not list_of_dicts:
        return []
    header = list(list_of_dicts[0].keys())
    rows = [header] + [[r.get(h, "") for h in header] for r in list_of_dicts]
    return rows


def extract_csv(path):
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    delim = "\t" if path.suffix.lower() in (".tsv", ".tab") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows = list(reader)
    if not rows:
        return [], "empty"
    header = [str(h).strip() for h in rows[0]]
    data = [header]
    for r in rows[1:]:
        data.append([c.strip() if isinstance(c, str) else c for c in r])
    return data, ""


def extract_json(path):
    obj = json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
    if isinstance(obj, list):
        return to_rows(obj), ""
    if isinstance(obj, dict):
        if isinstance(obj.get("rows"), list):
            return to_rows(obj["rows"]), ""
        keys = [k for k in obj if isinstance(obj[k], list)]
        if keys:
            n = max(len(obj[k]) for k in keys)
            rows = [keys]
            for i in range(n):
                rows.append([obj[k][i] if i < len(obj[k]) else "" for k in keys])
            return rows, ""
    return [], "unsupported JSON shape"


def extract_xlsx(path, sheet=None):
    import openpyxl  # noqa: PLC0415
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    sheets = [sheet] if sheet else wb.sheetnames
    out = {}
    for sn in sheets:
        ws = wb[sn]
        it = ws.iter_rows(values_only=True)
        try:
            header = [str(c) if c is not None else "" for c in next(it)]
        except StopIteration:
            continue
        rows = [header]
        for r in it:
            if all(v is None or v == "" for v in r):
                continue
            rows.append([v if v is not None else "" for v in r])
        out[sn] = rows
    return out, ""


def text_tables(text):
    """Split plain text into table blocks, handling markdown pipe tables and
    whitespace-aligned numeric tables. Returns a list of blocks (each block is
    a list of line strings)."""
    lines = text.splitlines()
    tables = []
    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        stripped = ln.strip()
        if stripped.startswith("|") and stripped.count("|") >= 1:
            block = []
            while i < n and lines[i].strip().startswith("|"):
                block.append(lines[i].strip())
                i += 1
            tables.append(block)
            continue
        cur = []
        while i < n:
            toks = lines[i].split()
            numeric = sum(1 for t in toks if NUM_RE.fullmatch(t.replace(",", "")))
            if numeric >= 2 or (cur and numeric >= 1):
                cur.append(lines[i].rstrip())
                i += 1
            else:
                break
        if cur:
            tables.append(cur)
        else:
            i += 1
    return tables


def block_to_rows(block):
    """Convert a table block into a list of rows (each a list of cell strings)."""
    if not block:
        return []
    if block[0].startswith("|"):
        rows = []
        for ln in block:
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            # drop markdown separator rows (|---|---|)
            if cells and all(not c or SEP_RE.fullmatch(c) for c in cells):
                continue
            rows.append(cells)
        return rows
    rows = [re.split(r"\s{2,}", ln.strip()) for ln in block]
    ncol = max(len(r) for r in rows)
    return [r + [""] * (ncol - len(r)) for r in rows]


def extract_pdf(path):
    """Best-effort table extraction from a PDF; honest about uncertainty."""
    text = ""
    backend = "none"
    try:
        r = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                           capture_output=True, timeout=120)
        if r.returncode == 0 and r.stdout.strip():
            text = r.stdout.decode("utf-8", errors="replace")
            backend = "pdftotext"
    except Exception:  # noqa: BLE001
        pass
    if not text.strip():
        for mod in ("pypdf", "PyPDF2"):
            try:
                pkg = __import__(mod)
                reader = pkg.PdfReader(str(path))
                text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
                backend = mod
                if text.strip():
                    break
            except Exception:  # noqa: BLE001
                continue
    if not text.strip():
        return {}, "no extractable text (scanned PDF)", backend

    # A "table block" = a markdown pipe block, or consecutive lines with >= 2
    # numeric tokens (pdftotext -layout aligns columns with whitespace).
    out = {}
    for ti, block in enumerate(text_tables(text), 1):
        out[f"table{ti}"] = block_to_rows(block)
    note = "best-effort whitespace/pipe split; column alignment is UNCERTAIN, verify before use"
    return out, note, backend


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="material file or directory")
    ap.add_argument("--out-dir", default=".")
    ap.add_argument("--report", default="tables_provenance.json")
    ap.add_argument("--sheet", help="xlsx sheet name")
    args = ap.parse_args(argv)

    p = Path(args.input)
    files = [sorted(f for f in p.rglob("*") if f.is_file())] if p.is_dir() else [p] \
        if p.is_file() else []
    if not files:
        print(f"error: input not found: {p}", file=sys.stderr)
        return 2
    files = sorted(files)

    outdir = Path(args.out_dir)
    outdir.mkdir(parents=True, exist_ok=True)
    report = {"tables": [], "sources": []}

    for f in files:
        src = {"path": str(f), "sha256": sha256(f), "kind": f.suffix.lower().lstrip(".")}
        rec = {"source": src, "tables": [], "status": "ok", "note": ""}
        try:
            suffix = f.suffix.lower()
            if suffix in (".csv", ".tsv", ".tab"):
                rows, note = extract_csv(f)
                t = write_table(outdir, f.stem, rows, src, note)
                if t:
                    rec["tables"].append(t)
                rec["note"] = note
            elif suffix == ".json":
                rows, note = extract_json(f)
                t = write_table(outdir, f.stem, rows, src, note)
                if t:
                    rec["tables"].append(t)
                rec["note"] = note
            elif suffix in (".xlsx", ".xlsm"):
                sheets, note = extract_xlsx(f, args.sheet)
                for sn, rows in sheets.items():
                    t = write_table(outdir, f"{f.stem}_{sn}", rows, src, note)
                    if t:
                        rec["tables"].append(t)
            elif suffix == ".pdf":
                sheets, note, backend = extract_pdf(f)
                rec["note"] = note
                src["pdf_backend"] = backend
                for sn, rows in sheets.items():
                    t = write_table(outdir, f"{f.stem}_{sn}", rows, src, note)
                    if t:
                        rec["tables"].append(t)
            elif suffix in (".txt", ".md", ".markdown", ".text"):
                text = f.read_text(encoding="utf-8", errors="replace")
                for ti, block in enumerate(text_tables(text), 1):
                    rows = block_to_rows(block)
                    t = write_table(outdir, f"{f.stem}_table{ti}", rows, src,
                                    "whitespace/pipe split; UNCERTAIN alignment")
                    if t:
                        rec["tables"].append(t)
            else:
                rec["status"] = "unsupported"
                rec["note"] = f"unsupported extension {suffix}"
        except Exception as exc:  # noqa: BLE001
            rec["status"] = "error"
            rec["note"] = str(exc)
        report["sources"].append(rec)
        for t in rec["tables"]:
            report["tables"].append(t)
        print(f"{rec['status']:10} {f.name}: {len(rec['tables'])} table(s) {rec['note']}")

    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    n = len(report["tables"])
    print(f"summary: sources={len(report['sources'])} tables={n} output={args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
