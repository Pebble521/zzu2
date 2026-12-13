#!/usr/bin/env python3
"""Source-preserving single-cell edit for a rendered chart.

Change one source cell, re-render deterministically, and prove the revision is
localised: the only provenance value that may change is the addressed cell, and
only the marks attached to that cell may move. The original source bytes are
never mutated in place; the edited data is written as a sibling copy.

Exit codes: 0 ok, 1 revision check failed, 2 usage/parse error.
"""
import argparse
import copy
import csv
import io
import json
import sys
from pathlib import Path

from fig_common import numeric, raw_of
from make_chart import absolutize_data_paths, load_records, render


def _find_target(records, source_column, row_id):
    for r in records:
        if r.get("source_column") == source_column and r.get("row_id") == row_id:
            return r
    return None


def _edited_spec(spec, data_spec, target, new_value, out_dir):
    """Return (edited_spec, edited_source_path_or_None).

    For CSV/TSV/TXT sources the cells are rewritten into a sibling file and
    `data.path` is repointed. For inline data the inline list is deep-copied and
    the cell updated in place.
    """
    spec = copy.deepcopy(spec)
    fmt = data_spec.get("format", "long")
    if "inline" in data_spec:
        inline = data_spec["inline"]
        ri = target["row_index"]
        col = target["source_column"]
        if isinstance(inline, list) and ri < len(inline):
            inline[ri][col] = new_value
        return spec, None

    path = Path(data_spec.get("path"))
    if not path:
        raise ValueError("data.path is required (or data.inline)")
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    suffix = path.suffix.lower()
    delim = data_spec.get("delimiter")
    if delim is None:
        delim = "\t" if suffix in (".tsv", ".tab") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    fieldnames = reader.fieldnames
    rows = [dict(r) for r in reader]
    ri = target["row_index"]
    col = target["source_column"]
    if ri >= len(rows):
        raise ValueError(f"row_index {ri} out of range for {path}")
    rows[ri][col] = new_value
    out = Path(out_dir) / f"{path.stem}.edited{path.suffix}"
    out.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames, delimiter=delim, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    out.write_text(buf.getvalue(), encoding="utf-8")
    # repoint the spec's data.path to the edited copy
    def repoint(ds):
        if ds.get("path"):
            ds["path"] = str(out)
    if spec.get("chart_type") == "multi":
        for p in spec.get("panels") or []:
            if isinstance(p, dict) and (p.get("data") or {}).get("path") == str(path):
                repoint(p["data"])
    else:
        repoint(spec.get("data") or {})
    return spec, str(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--provenance", required=True)
    ap.add_argument("--cell", help='JSON: {"source_column": "...", "row_id": "...", "value": "..."}')
    ap.add_argument("--cell-file", help="path to a JSON file with the same cell object")
    ap.add_argument("--out-dir", default=".")
    ap.add_argument("--name", default="figure")
    ap.add_argument("--out", default="revision_check.json")
    args = ap.parse_args(argv)

    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        before = json.loads(Path(args.provenance).read_text(encoding="utf-8"))
        if args.cell_file:
            cell = json.loads(Path(args.cell_file).read_text(encoding="utf-8"))
        elif args.cell:
            cell = json.loads(args.cell)
        else:
            print("error: --cell or --cell-file is required", file=sys.stderr)
            return 2
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read inputs: {exc}", file=sys.stderr)
        return 2

    spec = absolutize_data_paths(spec, Path(args.spec).resolve().parent)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # locate the target cell in the current data
    def find_records():
        if spec.get("chart_type") == "multi":
            recs = []
            for p in spec.get("panels") or []:
                if isinstance(p, dict):
                    recs += load_records(p.get("data") or {})[0]
            return recs
        return load_records(spec.get("data") or {})[0]

    records = find_records()
    target = _find_target(records, cell.get("source_column"), cell.get("row_id"))
    if target is None:
        print(f"error: no cell matches {cell}", file=sys.stderr)
        return 2
    before_raw = target.get("raw")
    before_value = target.get("y")

    try:
        edited_spec, edited_path = _edited_spec(spec, spec.get("data") or {},
                                                 target, cell.get("value"), out_dir)
    except Exception as exc:  # noqa: BLE001
        print(f"error: edit failed: {exc}", file=sys.stderr)
        return 1

    # literal rejection: mechanically reread the edited cell and reject a value
    # whose raw literal differs from the requested raw (even in decimal/scientific
    # formatting), so a spoofed or silently reformatted value cannot slip through.
    try:
        if edited_path:
            raw_text = Path(edited_path).read_text(encoding="utf-8-sig", errors="replace")
            delim = spec.get("data", {}).get("delimiter") or ","
            reader = csv.DictReader(io.StringIO(raw_text), delimiter=delim)
            edited_rows = [dict(r) for r in reader]
            ri = target["row_index"]
            col = target["source_column"]
            reread_raw = edited_rows[ri].get(col) if ri < len(edited_rows) else None
        else:
            inline = spec.get("data", {}).get("inline")
            reread_raw = inline[target["row_index"]].get(target["source_column"]) \
                if isinstance(inline, list) and target["row_index"] < len(inline) else None
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot reread edited cell: {exc}", file=sys.stderr)
        return 1
    requested = cell.get("value")
    if reread_raw != requested:
        print(f"error: literal mismatch after edit: reread {reread_raw!r} != requested "
              f"{requested!r} (raw literal must be preserved exactly)", file=sys.stderr)
        return 1

    new_spec_path = out_dir / "chart_spec.edited.json"
    new_spec_path.write_text(json.dumps(edited_spec, ensure_ascii=False, indent=2), encoding="utf-8")

    # re-render deterministically
    import subprocess
    here = Path(__file__).resolve().parent
    new_prov = out_dir / "chart_provenance.edited.json"
    new_svg = out_dir / f"{args.name}.edited.svg"
    cmd = [sys.executable, str(here / "make_chart.py"), str(new_spec_path),
           "-o", str(out_dir), "--name", f"{args.name}.edited", "--report", str(new_prov)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print("re-render failed:\n" + r.stderr, file=sys.stderr)
        return 1

    after = json.loads(new_prov.read_text(encoding="utf-8"))

    # revision locality check: only the addressed cell's marks may change value
    before_by_gid = {g["gid"]: g for g in before.get("glyphs", [])}
    after_by_gid = {g["gid"]: g for g in after.get("glyphs", [])}
    changed = []
    for gid, g in after_by_gid.items():
        b = before_by_gid.get(gid)
        if b is None:
            changed.append({"gid": gid, "change": "added"})
        elif _num(b.get("value")) != _num(g.get("value")) or b.get("raw") != g.get("raw"):
            changed.append({"gid": gid, "change": "value",
                            "before": b.get("value"), "after": g.get("value")})
    for gid in before_by_gid:
        if gid not in after_by_gid:
            changed.append({"gid": gid, "change": "removed"})

    allowed = {g["gid"] for g in before.get("glyphs", [])
               if g.get("source_column") == cell.get("source_column")
               and g.get("row_id") == cell.get("row_id")}
    bad = [c for c in changed if c["gid"] not in allowed]
    report = {
        "cell": {"source_column": cell.get("source_column"), "row_id": cell.get("row_id"),
                 "before_raw": before_raw, "before_value": before_value,
                 "after_raw": cell.get("value"),
                 "after_value": numeric(cell.get("value"))},
        "edited_source": edited_path,
        "changed_marks": changed,
        "allowed_marks": sorted(allowed),
        "unexpected_changes": bad,
        "localized": len(bad) == 0,
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"updated cell {cell.get('source_column')}@{cell.get('row_id')}: "
          f"{before_value} -> {cell.get('value')}")
    print(f"changed marks: {len(changed)}; unexpected: {len(bad)}; localized={len(bad) == 0}")
    return 0 if not bad else 1


def _num(v):
    if isinstance(v, (int, float)):
        return round(float(v), 9)
    if isinstance(v, list):
        return tuple(round(float(x), 9) for x in v)
    return v


if __name__ == "__main__":
    sys.exit(main())
