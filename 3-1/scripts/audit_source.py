#!/usr/bin/env python3
"""Reread the actual source cells behind a rendered chart and verify them.

This closes the source->cell->mark loop: make_chart.py froze provenance with
raw/value/unit and a source SHA-256; this script rereads the real source file,
recomputes the hash, and checks that every plotted data glyph still matches the
exact cell it claims to come from. It does not judge scientific meaning.

Exit codes: 0 pass (fails=0), 1 at least one fail, 2 usage/parse error.
"""
import argparse
import json
import sys
from pathlib import Path

from fig_common import numeric, raw_of, sha256
from make_chart import _read_table


def _cells_from_source(path, spec):
    """Return (hash, list_of_row_dicts) using the same reader as make_chart."""
    h = sha256(path)
    rows, _ = _read_table(path, spec)
    return h, rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--provenance", required=True)
    ap.add_argument("--out", default="source_audit.json")
    args = ap.parse_args(argv)

    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        prov = json.loads(Path(args.provenance).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read inputs: {exc}", file=sys.stderr)
        return 2

    checks = []

    def add(status, msg):
        checks.append({"status": status, "message": msg})

    glyphs = prov.get("glyphs", [])
    data_glyphs = [g for g in glyphs if g.get("kind") in
                   ("bar", "point", "scatter", "heatmap_cell")
                   and g.get("source_column")]

    # group data glyphs by source path
    by_source = {}
    for g in data_glyphs:
        p = g.get("source_path")
        if p:
            by_source.setdefault(p, []).append(g)

    data_spec = spec.get("data") or {}
    if spec.get("chart_type") == "multi":
        panels = spec.get("panels") or []
        panel_data = [p.get("data") or {} for p in panels if isinstance(p, dict)]

    audited = 0
    for path, gs in by_source.items():
        p = Path(path)
        if not p.exists():
            add("fail", f"source file missing: {path}")
            continue
        ds = data_spec
        if spec.get("chart_type") == "multi":
            # pick the panel whose data.path matches this source
            for pd in panel_data:
                if pd.get("path") and str(Path(pd["path"])) == str(p):
                    ds = pd
                    break
        try:
            h, rows = _cells_from_source(p, ds)
        except Exception as exc:  # noqa: BLE001
            add("fail", f"cannot reread source {path}: {exc}")
            continue
        # hash check
        claimed = {g.get("source_sha256") for g in gs}
        claimed.discard(None)
        if claimed and h not in claimed:
            add("fail", f"source hash changed for {Path(path).name}: {h}")
        else:
            add("pass", f"source hash verified for {Path(path).name}")
        # cell-by-cell
        for g in gs:
            ri = g.get("row_index")
            col = g.get("source_column")
            if ri is None or col is None or not (0 <= ri < len(rows)):
                add("warn", f"cell locator unusable for {g['gid']} ({col}@{ri})")
                continue
            cell = rows[ri].get(col)
            v = numeric(cell)
            raw = raw_of(cell)
            gv = g.get("value")
            ok = True
            if isinstance(gv, (int, float)):
                if v is None or abs(v - float(gv)) > 1e-6 * max(1.0, abs(float(gv))):
                    ok = False
            if g.get("raw") is not None and raw != g.get("raw"):
                ok = False
            audited += 1
            if ok:
                add("pass", f"{g['gid']} <- {Path(path).name}[{col}@{ri}] = {gv}")
            else:
                add("fail", f"{g['gid']} source cell {col}@{ri} = {raw!r} != frozen {gv!r}/{g.get('raw')!r}")

    if not by_source:
        add("warn", "no data glyphs carry a source file (inline data not auditable against bytes)")

    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    passes = [c for c in checks if c["status"] == "pass"]
    out = {"pass": len(passes), "fail": len(fails), "warn": len(warns),
           "audited_cells": audited, "checks": checks}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    for c in checks:
        print(f"{c['status'].upper():4} {c['message']}")
    print(f"summary: pass={len(passes)} fail={len(fails)} warn={len(warns)} audited={audited}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
