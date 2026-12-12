#!/usr/bin/env python3
"""Validate a chart_spec.json before rendering (the chart analogue of
model_check.py).

Errors are structural problems that would produce a wrong or untraceable chart
and refuse to draw. Warnings are legitimate states that must be reported
honestly (missing error column, missing sample size, missing units, ...).

Exit codes: 0 clean (warnings allowed), 1 fatal error, 2 usage/read error.
"""
import json
import sys
from pathlib import Path

from fig_common import absolutize_data_paths, numeric

CHART_TYPES = {"bar", "line", "scatter", "box", "heatmap", "band", "multi"}
ERROR_KINDS = {"sd", "sem", "ci", "range", "iqr", "none"}


def main(argv=None):
    ap_argv = sys.argv[1:] if argv is None else argv
    if len(ap_argv) != 1:
        print("usage: chart_check.py <chart_spec.json>", file=sys.stderr)
        return 2
    path = Path(ap_argv[0])
    try:
        spec = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read spec {path}: {exc}", file=sys.stderr)
        return 2
    if not isinstance(spec, dict):
        print("error: spec must be a JSON object", file=sys.stderr)
        return 1

    spec = absolutize_data_paths(spec, path.resolve().parent)

    errors = []
    warns = []

    ctype = spec.get("chart_type", "bar")
    if ctype not in CHART_TYPES:
        errors.append(f"unknown_chart_type: {ctype!r}")

    data = spec.get("data") or {}
    if not isinstance(data, dict):
        errors.append("data_must_be_object")
    else:
        if "inline" not in data and not data.get("path"):
            errors.append("data_missing_path: data.path or data.inline required")
        if data.get("path"):
            if not Path(data["path"]).exists():
                errors.append(f"data_file_missing: {data['path']}")
        cols = data.get("columns") or {}
        if not isinstance(cols, dict):
            errors.append("data.columns must be an object")
        else:
            fmt = data.get("format", "long")
            if fmt in ("long", "wide"):
                if not cols.get("y"):
                    errors.append("data.columns.y is required for long/wide format")
                if ctype == "band" and not (cols.get("y_low") and cols.get("y_high")):
                    warns.append("band: y_low/y_high columns not mapped; envelope will not be drawn")
            if fmt == "matrix":
                if not cols.get("row_label") and not cols.get("x"):
                    warns.append("matrix: no explicit row-label column; assuming first column")
            where = data.get("where")
            if where is not None and not isinstance(where, dict):
                errors.append("data.where must be an object of column->exact-value")

    axes = spec.get("axes") or {}
    if axes:
        if axes.get("y_scale") not in (None, "linear", "log"):
            errors.append(f"invalid_y_scale: {axes.get('y_scale')!r}")

    # significance references must point at real x categories if data is
    # readable (best-effort; a full check happens after load in verify_chart).
    sigs = spec.get("significance") or []
    for s in sigs:
        if not isinstance(s, dict):
            errors.append("significance entries must be objects")
            continue
        if s.get("x1") is None or s.get("x2") is None:
            errors.append(f"significance_missing_x: {s}")

    if ctype == "multi":
        panels = spec.get("panels") or []
        if not isinstance(panels, list) or not panels:
            errors.append("multi_requires_panels")
        for i, p in enumerate(panels):
            if p is None:
                continue
            if not isinstance(p, dict):
                errors.append(f"panel[{i}] must be an object")
            elif p.get("chart_type", "bar") not in CHART_TYPES:
                errors.append(f"panel[{i}] unknown chart_type {p.get('chart_type')!r}")
            elif not (p.get("data") or {}).get("path") and "inline" not in (p.get("data") or {}):
                errors.append(f"panel[{i}] missing data")

    # error semantics + sample size (warnings, not errors)
    if data and data.get("columns"):
        cols = data["columns"]
        has_err = any(cols.get(k) for k in ("err", "err_lower", "err_upper"))
        ek = spec.get("error_kind")
        if ek and ek not in ERROR_KINDS:
            warns.append(f"error_kind {ek!r} not in {sorted(ERROR_KINDS)}")
        if not has_err and spec.get("significance"):
            warns.append("significance bars present but no error column mapped")
        if not cols.get("n") and spec.get("show_sample_size"):
            warns.append("show_sample_size requested but data.columns.n is not mapped")

    if axes:
        if not axes.get("y_label"):
            warns.append("y axis label missing (units may be unspecified)")
        if not axes.get("x_label") and ctype not in ("heatmap",):
            warns.append("x axis label missing")

    if not spec.get("title") and not spec.get("figure_label"):
        warns.append("no title or figure label")

    for e in errors:
        print(f"ERROR {e}")
    for w in warns:
        print(f"WARN  {w}")
    print(f"summary: chart_type={ctype} errors={len(errors)} warns={len(warns)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
