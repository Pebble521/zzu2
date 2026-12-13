#!/usr/bin/env python3
"""Render a source-bound data chart from chart_spec.json + source data.

The figure is drawn by matplotlib but every glyph (bar, point, line marker,
error bar, cell annotation, legend handle) is tagged with a stable `gid` that
points into provenance.json, which records the exact source column, row index,
row label and value the glyph came from. The SVG keeps text as real <text>
elements (editable); the PDF embeds selectable TrueType fonts; the PNG is
rasterised at the style's dpi. This is the data-chart counterpart of
make_schematic.py.

Supported chart_type: bar, line, scatter, box, heatmap, multi.

Exit codes: 0 ok, 1 data/spec error (refuse to draw), 2 usage error.
"""
import argparse
import copy
import json
import math
import sys
from pathlib import Path

import numpy as np

from fig_common import (absolutize_data_paths, esc, load_style, numeric,
                        palette_for, raw_of, sanitize_gid, setup_matplotlib, sha256)

CHART_TYPES = {"bar", "line", "scatter", "box", "heatmap", "band", "multi"}


# ---------------------------------------------------------------------------
# data loading
# ---------------------------------------------------------------------------

def _read_table(path, spec):
    """Return (list_of_row_dicts, raw_text_sha256). Rows are dicts keyed by the
    source header names (string keys)."""
    path = Path(path)
    raw = path.read_bytes()
    h = sha256(path)
    suffix = path.suffix.lower()
    delim = spec.get("delimiter")
    if suffix in (".csv", ".tsv", ".txt", ".tab"):
        import csv
        import io
        if delim is None:
            delim = "\t" if suffix in (".tsv", ".tab") else ","
        text = raw.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text), delimiter=delim)
        return [dict(r) for r in reader], h
    if suffix == ".json":
        obj = json.loads(raw.decode("utf-8-sig", errors="replace"))
        if isinstance(obj, list):
            return obj, h
        if isinstance(obj, dict):
            # {"rows": [...]} or column-oriented {"col": [...], ...}
            if isinstance(obj.get("rows"), list):
                return obj["rows"], h
            keys = list(obj.keys())
            if keys and all(isinstance(obj[k], list) for k in keys):
                n = max(len(obj[k]) for k in keys)
                rows = []
                for i in range(n):
                    rows.append({k: (obj[k][i] if i < len(obj[k]) else None)
                                 for k in keys})
                return rows, h
        raise ValueError(f"cannot parse JSON table shape in {path}")
    if suffix in (".xlsx", ".xls"):
        try:
            import openpyxl  # noqa: PLC0415
            wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
            ws = wb[spec.get("sheet")] if spec.get("sheet") else wb.worksheets[0]
            rows_iter = ws.iter_rows(values_only=True)
            header = [str(c) if c is not None else f"col{i}" for i, c in enumerate(next(rows_iter))]
            rows = []
            for r in rows_iter:
                if all(v is None for v in r):
                    continue
                rows.append({header[i]: (r[i] if i < len(r) else None)
                             for i in range(len(header))})
            return rows, h
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"cannot read xlsx {path}: {exc}")
    raise ValueError(f"unsupported data file type: {suffix or '(no extension)'}")


def _annotate_source(records, src):
    """Stamp every record with its source identity for bidirectional mapping."""
    for r in records:
        r["source_label"] = src.get("source_label")
        r["source_path"] = src.get("path")
        r["source_sha256"] = src.get("sha256")


def _col(columns, name):
    if not columns:
        return None
    return columns.get(name) or None


def load_records(data_spec):
    """Load records from data_spec and return (records, source_info).

    Each record carries x, series, y, err, err_lo, err_hi, n and provenance
    fields (row_index, row_id). format: long | wide | matrix.
    """
    fmt = data_spec.get("format", "long")
    if "inline" in data_spec:
        rows = data_spec["inline"]
        src = {"path": None, "sha256": None, "source_label": data_spec.get("source_label", "inline")}
    else:
        path = data_spec.get("path")
        if not path:
            raise ValueError("data.path is required (or data.inline)")
        rows, h = _read_table(path, data_spec)
        src = {"path": str(path), "sha256": h,
               "source_label": data_spec.get("source_label", Path(path).name)}

    cols = data_spec.get("columns") or {}
    xcol = _col(cols, "x")
    seriescol = _col(cols, "series")
    ycol = _col(cols, "y")
    errcol = _col(cols, "err")
    errlo = _col(cols, "err_lower")
    errhi = _col(cols, "err_upper")
    ylowcol = _col(cols, "y_low")
    yhicol = _col(cols, "y_high")
    ncol = _col(cols, "n")
    rowidcol = _col(cols, "row_id")

    # optional row filter: keep only rows whose columns equal the exact literal
    # values (used before any plotting; matches on the raw string form).
    where = data_spec.get("where")
    if where:
        def _match(row):
            for k, v in where.items():
                rv = row.get(k)
                if rv is None or str(rv).strip() != str(v).strip():
                    return False
            return True
        rows = [r for r in rows if _match(r)]

    if fmt == "matrix":
        return load_matrix(rows, data_spec, src)

    if not ycol:
        raise ValueError("data.columns.y is required for long/wide format")

    if fmt == "wide":
        # first column = x; every other numeric-ish column = a series value.
        # error columns are matched by "<series>_err" / "_sd" / "_sem" suffix.
        header = list(rows[0].keys()) if rows else []
        x_key = xcol or header[0]
        series_cols = [c for c in header if c != x_key]
        err_map = {}
        val_cols = []
        for c in series_cols:
            base = c
            err_src = None
            for suffix in ("_err", "_sd", "_sem", "_se", "_ci", "_error"):
                if c.endswith(suffix):
                    base = c[: -len(suffix)]
                    err_src = c
                    break
            if err_src is not None:
                err_map[base] = err_src
            else:
                val_cols.append(c)
        val_cols = [c for c in val_cols if c not in err_map.values()]
        records = []
        for ri, row in enumerate(rows):
            x = str(row.get(x_key, "")).strip() if row.get(x_key) is not None else ""
            row_id = str(row.get(rowidcol, "")) if rowidcol and row.get(rowidcol) is not None else f"row{ri + 2}"
            for c in val_cols:
                y = numeric(row.get(c))
                err = numeric(row.get(err_map[c])) if c in err_map else None
                n = numeric(row.get(ncol)) if ncol else None
                if y is None:
                    continue
                records.append({
                    "x": x, "series": c, "y": y,
                    "err": err, "err_lo": None, "err_hi": None,
                    "n": int(n) if n is not None else None,
                    "row_index": ri, "row_id": row_id,
                    "source_column": c, "err_source_column": err_map.get(c),
                    "raw": raw_of(row.get(c)),
                    "err_raw": raw_of(row.get(err_map[c])) if c in err_map else None,
                    "err_lo_raw": None, "err_hi_raw": None,
                })
        _annotate_source(records, src)
        return records, src

    # long format
    records = []
    for ri, row in enumerate(rows):
        x = row.get(xcol, "")
        x = "" if x is None else str(x).strip()
        series = row.get(seriescol) if seriescol else data_spec.get("default_series", "value")
        series = "" if series is None else str(series).strip()
        y = numeric(row.get(ycol))
        err = numeric(row.get(errcol)) if errcol else None
        lo = numeric(row.get(errlo)) if errlo else None
        hi = numeric(row.get(errhi)) if errhi else None
        ylow = numeric(row.get(ylowcol)) if ylowcol else None
        yhi = numeric(row.get(yhicol)) if yhicol else None
        n = numeric(row.get(ncol)) if ncol else None
        row_id = str(row.get(rowidcol, "")) if rowidcol and row.get(rowidcol) is not None else f"row{ri + 2}"
        if y is None:
            continue
        if err is not None and (lo is None or hi is None):
            lo, hi = err, err
        records.append({
            "x": x, "series": series, "y": y,
            "err": err, "err_lo": lo, "err_hi": hi,
            "y_low": ylow, "y_high": yhi,
            "n": int(n) if n is not None else None,
            "row_index": ri, "row_id": row_id,
            "source_column": ycol, "err_source_column": errcol or errlo,
            "raw": raw_of(row.get(ycol)),
            "err_raw": raw_of(row.get(errcol)) if errcol else None,
            "err_lo_raw": raw_of(row.get(errlo)) if errlo else None,
            "err_hi_raw": raw_of(row.get(errhi)) if errhi else None,
            "y_low_raw": raw_of(row.get(ylowcol)) if ylowcol else None,
            "y_high_raw": raw_of(row.get(yhicol)) if yhicol else None,
        })
    _annotate_source(records, src)
    return records, src


def load_matrix(rows, data_spec, src):
    """matrix format: row-label column + one column per column category."""
    cols = data_spec.get("columns") or {}
    rowlab = cols.get("row_label") or cols.get("x") or "row"
    header = list(rows[0].keys()) if rows else []
    col_labels = [c for c in header if c != rowlab]
    row_labels = []
    matrix = []
    cell_map = {}
    for ri, row in enumerate(rows):
        rl = str(row.get(rowlab, "")).strip()
        row_labels.append(rl)
        vals = [numeric(row.get(c)) for c in col_labels]
        matrix.append(vals)
        for ci, c in enumerate(col_labels):
            v = numeric(row.get(c))
            if v is not None:
                cell_map[(ri, ci)] = {
                    "row_label": rl, "col_label": c, "value": v,
                    "raw": raw_of(row.get(c)),
                    "row_index": ri, "col_index": ci,
                    "source_column": c, "row_id": f"row{ri + 2}",
                    "source_label": src.get("source_label"),
                    "source_path": src.get("path"),
                    "source_sha256": src.get("sha256"),
                }
    return {"matrix": matrix, "row_labels": row_labels, "col_labels": col_labels,
            "cell_map": cell_map}, src


def ordered_levels(records, key):
    seen = []
    for r in records:
        v = r.get(key)
        if v not in seen:
            seen.append(v)
    return seen


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------

def _spine_style(ax, cfg):
    style = cfg.get("spine_style", "top_right_off")
    if style in ("none",):
        for s in ax.spines.values():
            s.set_visible(False)
    elif style == "all":
        pass
    else:  # top_right_off
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
    if cfg.get("grid"):
        ax.grid(True, linestyle=":", linewidth=0.5, color="#cccccc", zorder=0)


def _apply_ticks(ax, cfg):
    ax.tick_params(labelsize=cfg.get("tick_label_size", 8))
    ax.xaxis.label.set_size(cfg.get("axis_label_size", 9))
    ax.yaxis.label.set_size(cfg.get("axis_label_size", 9))


def _label(axes_spec, which, unit_key):
    axes_spec = axes_spec or {}
    label = axes_spec.get(f"{which}_label", "")
    unit = axes_spec.get(f"{which}_{unit_key}", "") if unit_key else ""
    if unit:
        label = f"{label} ({unit})" if label else unit
    return label


def _set_labels(ax, axes_spec, chart_type, heatmap=False):
    axes_spec = axes_spec or {}
    xl = _label(axes_spec, "x", "unit")
    yl = _label(axes_spec, "y", "unit")
    if not heatmap:
        ax.set_xlabel(xl)
        ax.set_ylabel(yl)
    return {"x_label": xl, "y_label": yl}


def _legend(ax, series, style, chart_type, palette, heatmap=False):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    cfg = style
    if not series or len(series) <= 1 or heatmap:
        return
    handles = []
    for i, s in enumerate(series):
        color = palette[i % len(palette)]
        if chart_type in ("bar", "box"):
            handles.append(Patch(facecolor=color, edgecolor="none", label=str(s)))
        elif chart_type == "line":
            handles.append(Line2D([0], [0], color=color, marker="o",
                                  markersize=cfg.get("marker_size", 4), label=str(s)))
        else:
            handles.append(Line2D([0], [0], marker="o", color="none",
                                  markerfacecolor=color,
                                  markersize=cfg.get("marker_size", 4), label=str(s)))
    leg = ax.legend(handles=handles, fontsize=cfg.get("legend_size", 8),
                    frameon=cfg.get("legend_frame", False), loc=cfg.get("legend_loc", "best"))
    # keep legend handles traceable too (series -> palette colour mapping)
    for h, s in zip(leg.legend_handles, series):
        h.set_gid(f"legend_{sanitize_gid(s)}")


def _significance(ax, spec, x_positions, x_levels, series_map, ymax, style,
                  panel="p0", glyphs=None):
    """Draw significance brackets; each bracket carries a gid + provenance."""
    for i, s in enumerate(spec.get("significance", [])):
        x1, x2 = s.get("x1"), s.get("x2")
        if x1 not in x_positions or x2 not in x_positions:
            print(f"WARN  significance references missing x {x1!r} or {x2!r}", file=sys.stderr)
            continue
        v1 = x_positions[x1]
        v2 = x_positions[x2]
        px1 = float(v1) if np.isscalar(v1) else float(np.asarray(v1)[0])
        px2 = float(v2) if np.isscalar(v2) else float(np.asarray(v2)[-1])
        y = float(s.get("y", ymax * 1.06))
        label = s.get("label", "*")
        gid = sanitize_gid(f"{panel}_sig_{x1}_{x2}_{label}")
        ax.plot([px1, px1, px2, px2], [y - 0.02 * ymax, y, y, y - 0.02 * ymax],
                color="#1f2937", linewidth=0.8, clip_on=False, gid=gid)
        ax.text((px1 + px2) / 2, y + 0.02 * ymax, label, ha="center", va="bottom",
                fontsize=style.get("legend_size", 8), color="#1f2937",
                gid=f"{gid}_label")
        if glyphs is not None:
            glyphs.append({"gid": gid, "kind": "significance", "x1": x1, "x2": x2,
                           "label": label, "y": y,
                           "source_column": None, "row_index": None, "row_id": None})


def _render_bar(ax, records, spec, style, panel, glyphs):
    x_levels = ordered_levels(records, "x")
    series = ordered_levels(records, "series")
    palette = palette_for(style)
    if spec.get("palette"):
        palette = spec["palette"]
    n_series = max(1, len(series))
    x_positions = {}
    xi = np.arange(len(x_levels))
    width = 0.8 / n_series
    series_idx = {s: i for i, s in enumerate(series)}
    for i, s in enumerate(series):
        x_positions[s] = xi + (i - (n_series - 1) / 2) * width
    # single-series: x positions are just category indices
    if n_series == 1:
        x_positions = {s: xi for s in series}

    ymax = max((r["y"] + (r["err_hi"] or 0) for r in records), default=1.0)
    for r in records:
        s = r["series"]
        xpos = x_positions.get(s)
        if xpos is None:
            continue
        idx = x_levels.index(r["x"]) if r["x"] in x_levels else 0
        px = xpos[idx]
        color = palette[series_idx.get(s, 0) % len(palette)]
        gid = sanitize_gid(f"{panel}_bar_{s}_{r['x']}")
        b = ax.bar(px, r["y"], width * 0.9, color=color, edgecolor="none",
                   linewidth=0, zorder=3, gid=gid)
        for patch in b.patches:
            patch.set_gid(gid)
        if r.get("err_lo") is not None and r.get("err_hi") is not None:
            egid = f"{gid}_err"
            ax.plot([px, px], [r["y"] - r["err_lo"], r["y"] + r["err_hi"]],
                    color="#1f2937", linewidth=style.get("errorbar_linewidth", 0.8),
                    zorder=4, gid=egid)
            cap = style.get("errorbar_capsize", 3) * 0.01
            ax.plot([px - cap, px + cap], [r["y"] - r["err_lo"], r["y"] - r["err_lo"]],
                    color="#1f2937", linewidth=style.get("errorbar_linewidth", 0.8),
                    zorder=4, gid=f"{egid}_cap_lo")
            ax.plot([px - cap, px + cap], [r["y"] + r["err_hi"], r["y"] + r["err_hi"]],
                    color="#1f2937", linewidth=style.get("errorbar_linewidth", 0.8),
                    zorder=4, gid=f"{egid}_cap_hi")
        glyphs.append({
            "gid": gid, "kind": "bar", "series": s, "x": r["x"], "value": r["y"],
            "raw": r.get("raw"), "err_lo": r.get("err_lo"), "err_hi": r.get("err_hi"),
            "err": r.get("err"), "err_raw": r.get("err_raw"),
            "n": r.get("n"), "source_column": r.get("source_column"),
            "row_index": r.get("row_index"), "row_id": r.get("row_id"),
            "source_label": r.get("source_label"), "source_path": r.get("source_path"),
            "source_sha256": r.get("source_sha256"),
        })

    ax.set_xticks(xi)
    ax.set_xticklabels(x_levels)
    ax.set_xlim(-0.6, len(x_levels) - 0.4)
    return {"x_positions": {xl: xi[i] for i, xl in enumerate(x_levels)},
            "x_levels": x_levels, "series": series, "ymax": ymax}


def _render_line(ax, records, spec, style, panel, glyphs):
    x_levels = ordered_levels(records, "x")
    series = ordered_levels(records, "series")
    palette = palette_for(style)
    if spec.get("palette"):
        palette = spec["palette"]
    xi = np.arange(len(x_levels))
    x_positions = {xl: xi[i] for i, xl in enumerate(x_levels)}
    series_idx = {s: i for i, s in enumerate(series)}
    ymax = max((r["y"] + (r["err_hi"] or 0) for r in records), default=1.0)
    for s in series:
        pts = [r for r in records if r["series"] == s]
        if not pts:
            continue
        xs = [x_positions[r["x"]] for r in pts if r["x"] in x_positions]
        ys = [r["y"] for r in pts if r["x"] in x_positions]
        color = palette[series_idx.get(s, 0) % len(palette)]
        gid = sanitize_gid(f"{panel}_line_{s}")
        ax.plot(xs, ys, color=color, linewidth=style.get("line_width", 1.0),
                zorder=3, gid=gid)
        glyphs.append({"gid": gid, "kind": "line", "series": s, "value": ys,
                       "source_column": None, "row_index": None, "row_id": None})
        for r in pts:
            if r["x"] not in x_positions:
                continue
            px = x_positions[r["x"]]
            pgid = sanitize_gid(f"{panel}_pt_{s}_{r['x']}")
            ax.plot([px], [r["y"]], marker="o", markersize=style.get("marker_size", 4),
                    color=color, linestyle="none", zorder=4, gid=pgid)
            glyphs.append({"gid": pgid, "kind": "point", "series": s, "x": r["x"],
                           "value": r["y"], "raw": r.get("raw"),
                           "err": r.get("err"), "err_lo": r.get("err_lo"),
                           "err_hi": r.get("err_hi"), "err_raw": r.get("err_raw"),
                           "n": r.get("n"),
                           "source_column": r.get("source_column"),
                           "row_index": r.get("row_index"), "row_id": r.get("row_id"),
                           "source_label": r.get("source_label"),
                           "source_path": r.get("source_path"),
                           "source_sha256": r.get("source_sha256")})
            if r.get("err_lo") is not None and r.get("err_hi") is not None:
                egid = f"{pgid}_err"
                ax.plot([px, px], [r["y"] - r["err_lo"], r["y"] + r["err_hi"]],
                        color=color, linewidth=style.get("errorbar_linewidth", 0.8),
                        zorder=4, gid=egid)
    ax.set_xticks(xi)
    ax.set_xticklabels(x_levels)
    ax.set_xlim(-0.3, len(x_levels) - 0.7)
    return {"x_positions": x_positions, "x_levels": x_levels, "series": series, "ymax": ymax}


def _render_scatter(ax, records, spec, style, panel, glyphs):
    series = ordered_levels(records, "series")
    palette = palette_for(style)
    if spec.get("palette"):
        palette = spec["palette"]
    series_idx = {s: i for i, s in enumerate(series)}
    ymax = max((r["y"] for r in records), default=1.0)
    for r in records:
        s = r["series"]
        color = palette[series_idx.get(s, 0) % len(palette)]
        gid = sanitize_gid(f"{panel}_scatter_{s}_{r['row_id']}")
        ax.plot([r["x"]], [r["y"]], marker="o", markersize=style.get("marker_size", 4),
                color=color, linestyle="none", zorder=3, gid=gid)
        glyphs.append({"gid": gid, "kind": "scatter", "series": s, "x": r["x"],
                       "value": r["y"], "raw": r.get("raw"),
                       "err": r.get("err"), "err_lo": r.get("err_lo"),
                       "err_hi": r.get("err_hi"), "err_raw": r.get("err_raw"),
                       "n": r.get("n"),
                       "source_column": r.get("source_column"),
                       "row_index": r.get("row_index"), "row_id": r.get("row_id"),
                       "source_label": r.get("source_label"),
                       "source_path": r.get("source_path"),
                       "source_sha256": r.get("source_sha256")})
        if r.get("err_lo") is not None and r.get("err_hi") is not None:
            egid = f"{gid}_err"
            ax.plot([r["x"], r["x"]], [r["y"] - r["err_lo"], r["y"] + r["err_hi"]],
                    color=color, linewidth=style.get("errorbar_linewidth", 0.8),
                    zorder=3, gid=egid)
    return {"x_levels": ordered_levels(records, "x"), "series": series, "ymax": ymax}


def _render_band(ax, records, spec, style, panel, glyphs):
    """Line + filled confidence/envelope band (y_low..y_high), band chart type."""
    x_levels = ordered_levels(records, "x")
    series = ordered_levels(records, "series")
    palette = palette_for(style)
    if spec.get("palette"):
        palette = spec["palette"]
    series_idx = {s: i for i, s in enumerate(series)}
    x_positions = {xl: i for i, xl in enumerate(x_levels)}
    numeric_x = all(numeric(x) is not None for x in x_levels)
    ymax = max((r.get("y_high") or r["y"] for r in records), default=1.0)
    for s in series:
        pts = [r for r in records if r["series"] == s]
        if not pts:
            continue
        px = [numeric(r["x"]) if numeric_x else x_positions.get(r["x"], 0) for r in pts]
        ys = [r["y"] for r in pts]
        ylows = [r.get("y_low") for r in pts]
        yhighs = [r.get("y_high") for r in pts]
        color = palette[series_idx.get(s, 0) % len(palette)]
        gid = sanitize_gid(f"{panel}_band_{s}")
        has_env = all(v is not None for v in ylows) and all(v is not None for v in yhighs)
        if has_env:
            ax.fill_between(px, ylows, yhighs, color=color, alpha=0.2, zorder=2,
                            gid=f"{gid}_env")
            glyphs.append({"gid": f"{gid}_env", "kind": "band_envelope", "series": s,
                           "value": ys, "y_low": ylows, "y_high": yhighs,
                           "source_column": pts[0].get("source_column"),
                           "row_index": None, "row_id": None,
                           "source_label": pts[0].get("source_label"),
                           "source_path": pts[0].get("source_path"),
                           "source_sha256": pts[0].get("source_sha256")})
        ax.plot(px, ys, color=color, linewidth=style.get("line_width", 1.0),
                zorder=3, gid=gid)
        glyphs.append({"gid": gid, "kind": "band", "series": s, "value": ys,
                       "source_column": pts[0].get("source_column"),
                       "row_index": None, "row_id": None,
                       "source_label": pts[0].get("source_label"),
                       "source_path": pts[0].get("source_path"),
                       "source_sha256": pts[0].get("source_sha256")})
        for r in pts:
            if r.get("x") not in x_positions and not numeric_x:
                continue
            pxi = numeric(r["x"]) if numeric_x else x_positions[r["x"]]
            pgid = sanitize_gid(f"{panel}_bandpt_{s}_{r['x']}")
            ax.plot([pxi], [r["y"]], marker="o", markersize=style.get("marker_size", 4),
                    color=color, linestyle="none", zorder=4, gid=pgid)
            glyphs.append({"gid": pgid, "kind": "band_point", "series": s, "x": r["x"],
                           "value": r["y"], "raw": r.get("raw"),
                           "y_low": r.get("y_low"), "y_high": r.get("y_high"),
                           "source_column": r.get("source_column"),
                           "row_index": r.get("row_index"), "row_id": r.get("row_id"),
                           "source_label": r.get("source_label"),
                           "source_path": r.get("source_path"),
                           "source_sha256": r.get("source_sha256")})
    if numeric_x:
        ax.set_xlabel(spec.get("axes", {}).get("x_label", ""))
        ax.autoscale_view()
    else:
        ax.set_xticks(list(range(len(x_levels))))
        ax.set_xticklabels(x_levels)
    return {"x_positions": x_positions, "x_levels": x_levels, "series": series, "ymax": ymax}


def _render_box(ax, records, spec, style, panel, glyphs):
    series = ordered_levels(records, "series")
    palette = palette_for(style)
    if spec.get("palette"):
        palette = spec["palette"]
    series_idx = {s: i for i, s in enumerate(series)}
    x_levels = ordered_levels(records, "x")
    n_series = len(series) if len(series) > 1 else 1
    # group by (series, x) for box; without series column, group by x. Keep the
    # full record so each overlaid point still carries its source row mapping.
    groups = {}
    for r in records:
        key = (r["series"], r["x"]) if len(series) > 1 else (None, r["x"])
        groups.setdefault(key, []).append(r)
    ymax = max((r["y"] for r in records), default=1.0)
    # grouped layout: each x is a group of n_series adjacent boxes, with a gap
    # between groups; x tick sits at the group centre (single-line label).
    def _pos(s, x):
        xi = x_levels.index(x) if x in x_levels else 0
        si = series_idx.get(s, 0) if s is not None else 0
        return xi * (n_series + 1) + si

    tick_pos = [xi * (n_series + 1) + (n_series - 1) / 2.0
                for xi in range(len(x_levels))]
    for xi, x in enumerate(x_levels):
        for si in range(n_series):
            s = series[si] if len(series) > 1 else None
            recs = groups.get((s, x), [])
            if not recs:
                continue
            vals = [rec["y"] for rec in recs]
            color = palette[series_idx.get(s, 0) % len(palette)] if s is not None else palette[0]
            gid = sanitize_gid(f"{panel}_box_{s}_{x}")
            pos = _pos(s, x)
            bp = ax.boxplot([vals], positions=[pos], widths=0.6, patch_artist=True,
                            showfliers=False, zorder=3,
                            medianprops=dict(color="#1f2937", linewidth=1.2))
            box = bp["boxes"][0]
            box.set_facecolor(color)
            box.set_edgecolor("#1f2937")
            box.set_gid(gid)
            # overlay jittered points for per-point provenance
            jitter = 0
            for rec in recs:
                pgid = sanitize_gid(f"{panel}_boxpt_{s}_{x}_{jitter}")
                jx = pos + (np.random.default_rng(jitter).uniform(-0.12, 0.12))
                ax.plot([jx], [rec["y"]], marker="o", markersize=2.5, color="#1f2937",
                        alpha=0.7, linestyle="none", zorder=4, gid=pgid)
                glyphs.append({"gid": pgid, "kind": "box_point", "series": s, "x": x,
                               "value": rec["y"], "raw": rec.get("raw"),
                               "source_column": rec.get("source_column"),
                               "row_index": rec.get("row_index"), "row_id": rec.get("row_id"),
                               "source_label": rec.get("source_label"),
                               "source_path": rec.get("source_path"),
                               "source_sha256": rec.get("source_sha256")})
                jitter += 1
            glyphs.append({"gid": gid, "kind": "box", "series": s, "x": x,
                           "value": vals, "source_column": None,
                           "row_index": None, "row_id": None})
    ax.set_xticks(tick_pos)
    ax.set_xticklabels(x_levels, fontsize=style.get("tick_label_size", 8))
    return {"x_levels": x_levels, "series": series, "ymax": ymax}


def _render_heatmap(ax, data, spec, style, panel, glyphs):
    matrix = data["matrix"]
    row_labels = data["row_labels"]
    col_labels = data["col_labels"]
    cell_map = data.get("cell_map", {})
    arr = np.array(matrix, dtype=float)
    vmin = spec.get("vmin")
    vmax = spec.get("vmax")
    cmap = spec.get("colormap", "RdBu_r")
    im = ax.imshow(arr, cmap=cmap, aspect="auto", vmin=vmin, vmax=vmax,
                   interpolation="nearest")
    ax.set_xticks(np.arange(len(col_labels)))
    ax.set_xticklabels(col_labels)
    ax.set_yticks(np.arange(len(row_labels)))
    ax.set_yticklabels(row_labels)
    valfmt = spec.get("value_format", ".2g")
    for (ri, ci), info in cell_map.items():
        gid = sanitize_gid(f"{panel}_cell_{info['row_label']}_{info['col_label']}")
        ax.text(ci, ri, format(info["value"], valfmt), ha="center", va="center",
                fontsize=style.get("tick_label_size", 8), color="#1f2937", gid=gid)
        glyphs.append({"gid": gid, "kind": "heatmap_cell", "row_label": info["row_label"],
                       "col_label": info["col_label"], "value": info["value"],
                       "raw": info.get("raw"),
                       "source_column": info.get("source_column"),
                       "row_index": info.get("row_index"), "row_id": info.get("row_id"),
                       "source_label": info.get("source_label"),
                       "source_path": info.get("source_path"),
                       "source_sha256": info.get("source_sha256")})
    cbar = ax.figure.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cb = spec.get("colorbar") or {}
    if isinstance(cb, dict) and cb.get("label"):
        cbar.set_label(cb["label"], fontsize=style.get("axis_label_size", 9))
    return {"x_levels": col_labels, "series": row_labels, "ymax": len(row_labels)}


RENDERERS = {
    "bar": _render_bar,
    "line": _render_line,
    "scatter": _render_scatter,
    "box": _render_box,
    "heatmap": _render_heatmap,
    "band": _render_band,
}


def _capture_limits(ax, info):
    """Record the data-coordinate axis limits used for geometry read-back."""
    try:
        info["x_limits"] = [float(v) for v in ax.get_xlim()]
        info["y_limits"] = [float(v) for v in ax.get_ylim()]
    except Exception:  # noqa: BLE001
        pass


def _render_one(ax, spec, style, panel, glyphs):
    chart_type = spec.get("chart_type", "bar")
    labels = _set_labels(ax, spec.get("axes"), chart_type,
                         heatmap=(chart_type == "heatmap"))
    if chart_type == "heatmap":
        records, src = load_records(spec.get("data", {}))
        info = _render_heatmap(ax, records, spec, style, panel, glyphs)
        _apply_ticks(ax, style)
        _spine_style(ax, style)
        info.update(labels)
        _capture_limits(ax, info)
        return info, src, None
    records, src = load_records(spec.get("data", {}))
    if not records:
        raise ValueError("no numeric records loaded from data")
    renderer = RENDERERS.get(chart_type)
    if renderer is None:
        raise ValueError(f"unknown chart_type {chart_type!r}")
    info = renderer(ax, records, spec, style, panel, glyphs)
    _apply_ticks(ax, style)
    _spine_style(ax, style)
    info.update(labels)
    _capture_limits(ax, info)
    palette = palette_for(style)
    if spec.get("palette"):
        palette = spec["palette"]
    if chart_type in ("bar", "line", "scatter", "box", "band"):
        _legend(ax, info["series"], style, chart_type, palette)
    if chart_type in ("bar", "line"):
        _significance(ax, spec, info["x_positions"], info["x_levels"],
                      info["series"], info["ymax"], style, panel, glyphs)
    # sample-size annotation in axis titles is left to the agent/spec labels;
    # n is carried through provenance for each glyph.
    return info, src, records


def _render_multi(spec, style, glyphs, all_srcs):
    import matplotlib.pyplot as plt
    layout = spec.get("layout") or {}
    ncols = int(layout.get("ncols", 1))
    nrows = int(layout.get("nrows", 1))
    panels = spec.get("panels", [])
    n = max(ncols * nrows, 1)
    if len(panels) < n:
        # pad with empty
        panels = panels + [None] * (n - len(panels))
    w = style.get("figure_width_in", 7.0)
    h = style.get("figure_height_in", 4.0)
    fig, axes = plt.subplots(nrows, ncols, figsize=(w, h), dpi=style.get("dpi", 300),
                             squeeze=False)
    fig.patch.set_facecolor(style.get("facecolor", "white"))
    infos = []
    for i, panel_spec in enumerate(panels):
        ax = axes[i // ncols][i % ncols]
        pname = f"p{i}"
        if panel_spec is None:
            ax.axis("off")
            continue
        sub_style = load_style(panel_spec.get("style", style))
        info, src, _ = _render_one(ax, panel_spec, sub_style, pname, glyphs)
        if src and src.get("path") not in [s.get("path") for s in all_srcs]:
            all_srcs.append(src)
        infos.append({"panel": pname, **info})
    if spec.get("shared_y") is not None:
        # simple shared y range by not enforcing; leave as-is for honesty
        pass
    fig.tight_layout()
    if spec.get("title") or spec.get("figure_label"):
        fig.suptitle(spec.get("title", ""), fontsize=style.get("title_size", 11))
    return fig, {"panels": infos}


def render(spec):
    style = load_style(spec.get("style"))
    font_info = setup_matplotlib(style)
    glyphs = []
    all_srcs = []
    import matplotlib.pyplot as plt

    if spec.get("chart_type") == "multi":
        fig, info = _render_multi(spec, style, glyphs, all_srcs)
        return fig, glyphs, all_srcs, info, font_info

    chart_type = spec.get("chart_type", "bar")
    if chart_type not in CHART_TYPES:
        raise ValueError(f"unknown chart_type {chart_type!r}")
    w = style.get("figure_width_in", 7.0)
    h = style.get("figure_height_in", 4.0)
    fig, ax = plt.subplots(figsize=(w, h), dpi=style.get("dpi", 300))
    fig.patch.set_facecolor(style.get("facecolor", "white"))
    info, src, _ = _render_one(ax, spec, style, "p0", glyphs)
    if src:
        all_srcs.append(src)
    if spec.get("title") or spec.get("figure_label"):
        title = spec.get("title", "")
        if spec.get("figure_label"):
            title = f"{spec.get('figure_label')}. {title}".strip()
        ax.set_title(title, fontsize=style.get("title_size", 11), pad=10)
    fig.tight_layout()
    return fig, glyphs, all_srcs, info, font_info


def _finalize_provenance(provenance):
    """Add stable mapping ids and the two bidirectional indexes.

    cell_to_marks keys are `source_label|row_id|source_column`; mark_to_cells
    keys are glyph gids. Both are generated from the glyph list so a hand edit
    cannot silently desynchronise them from the rendered marks.
    """
    glyphs = provenance.get("glyphs", [])
    cell_to_marks = {}
    mark_to_cells = {}
    for i, g in enumerate(glyphs):
        mid = f"MAP_{i + 1:04d}"
        g["mapping_id"] = mid
        mark_to_cells.setdefault(g["gid"], []).append(mid)
        if g.get("source_label") and g.get("row_id") and g.get("source_column"):
            key = f"{g['source_label']}|{g['row_id']}|{g['source_column']}"
            cell_to_marks.setdefault(key, []).append(mid)
    for k in cell_to_marks:
        cell_to_marks[k] = sorted(set(cell_to_marks[k]))
    for k in mark_to_cells:
        mark_to_cells[k] = sorted(set(mark_to_cells[k]))
    provenance["mapping_ids"] = [g["mapping_id"] for g in glyphs]
    provenance["cell_to_marks"] = cell_to_marks
    provenance["mark_to_cells"] = mark_to_cells
    return provenance


def _inject_data_attrs(svg_path, provenance):
    """Stamp traceability attributes onto SVG marks in place.

    Every element whose id matches a glyph gid (exactly or as a prefix) gains
    `data-mapping-ids`, `data-value`, `data-raw`, `data-series-id`,
    `data-row-id` and `data-source-ids`, so the SVG itself carries the
    cell->mark provenance without a side file.
    """
    import xml.etree.ElementTree as ET
    try:
        ET.register_namespace("", "http://www.w3.org/2000/svg")
        ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    except Exception:  # noqa: BLE001
        pass
    tree = ET.parse(svg_path)
    root = tree.getroot()
    # strip matplotlib's <metadata> block (contains a dc:date timestamp) so the
    # delivered SVG is byte-deterministic across rerenders
    for node in list(root):
        if node.tag.rsplit("}", 1)[-1] == "metadata":
            root.remove(node)
    by_gid = {g["gid"]: g for g in provenance.get("glyphs", [])}
    n = 0
    for el in root.iter():
        elid = el.get("id")
        if not elid:
            continue
        g = by_gid.get(elid)
        if g is None:
            for gid, gg in by_gid.items():
                if elid == gid or elid.startswith(gid + "_"):
                    g = gg
                    break
        if g is None:
            continue
        if g.get("mapping_id"):
            el.set("data-mapping-ids", str(g["mapping_id"]))
        if g.get("series") is not None:
            el.set("data-series-id", str(g["series"]))
        if g.get("row_id"):
            el.set("data-row-id", str(g["row_id"]))
        if g.get("source_column"):
            el.set("data-source-ids", str(g["source_column"]))
        if g.get("value") is not None and not isinstance(g.get("value"), (list, dict)):
            el.set("data-value", str(g["value"]))
        if g.get("raw") is not None:
            el.set("data-raw", str(g["raw"]))
        n += 1
    tree.write(svg_path, encoding="utf-8", xml_declaration=True)
    return n


def _write_reproducible_bundle(spec, outdir):
    """Copy a self-contained reproducible bundle into outdir so the chart can be
    rerun from /app/output alone (no skill dir, no /input). Returns the rerun
    command string, or None if the bundle could not be built (non-fatal)."""
    import shutil
    here = Path(__file__).resolve().parent
    try:
        shutil.copy2(here / "make_chart.py", outdir / "plot_chart.py")
        shutil.copy2(here / "fig_common.py", outdir / "fig_common.py")
        bundle_spec = copy.deepcopy(spec)

        def repoint_data(ds):
            if not isinstance(ds, dict) or "inline" in ds:
                return
            p = ds.get("path")
            if not p:
                return
            src = Path(p)
            if not src.exists():
                return
            dst = outdir / src.name
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            ds["path"] = src.name  # relative to the bundled spec's directory

        if spec.get("chart_type") == "multi":
            for panel in spec.get("panels") or []:
                if isinstance(panel, dict):
                    repoint_data(panel.get("data") or {})
        else:
            repoint_data(spec.get("data") or {})
        (outdir / "chart_spec.json").write_text(
            json.dumps(bundle_spec, ensure_ascii=False, indent=2), encoding="utf-8")
        return ("python plot_chart.py chart_spec.json -o . --name figure "
                "--report chart_provenance.json")
    except Exception:  # noqa: BLE001
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("spec", help="chart_spec.json")
    ap.add_argument("-o", "--out-dir", default=".")
    ap.add_argument("--name", default="figure", help="output basename")
    ap.add_argument("--report", default="chart_provenance.json")
    args = ap.parse_args(argv)

    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read spec {args.spec}: {exc}", file=sys.stderr)
        return 2

    spec = absolutize_data_paths(spec, Path(args.spec).resolve().parent)

    outdir = Path(args.out_dir)
    outdir.mkdir(parents=True, exist_ok=True)

    try:
        fig, glyphs, all_srcs, info, font_info = render(spec)
    except Exception as exc:  # noqa: BLE001
        print(f"error: render failed: {exc}", file=sys.stderr)
        return 1

    style = load_style(spec.get("style"))
    dpi = int(style.get("dpi", 300))
    svg_path = outdir / f"{args.name}.svg"
    pdf_path = outdir / f"{args.name}.pdf"
    png_path = outdir / f"{args.name}_{dpi}dpi.png"

    import matplotlib.pyplot as plt
    fig.savefig(svg_path, format="svg", facecolor=style.get("facecolor", "white"))
    fig.savefig(pdf_path, format="pdf", facecolor=style.get("facecolor", "white"))
    fig.savefig(png_path, format="png", dpi=dpi, facecolor=style.get("facecolor", "white"))
    plt.close(fig)

    provenance = {
        "chart_type": spec.get("chart_type", "bar"),
        "title": spec.get("title"),
        "figure_label": spec.get("figure_label"),
        "sources": all_srcs,
        "axes": {"x_label": info.get("x_label"), "y_label": info.get("y_label"),
                 "x_limits": info.get("x_limits"), "y_limits": info.get("y_limits")}
        if not spec.get("chart_type") == "multi" else None,
        "series": info.get("series"),
        "x_levels": info.get("x_levels"),
        "glyphs": glyphs,
        "n_glyphs": len(glyphs),
        "font": font_info,
        "style": {"dpi": dpi, "width_in": style.get("figure_width_in"),
                  "height_in": style.get("figure_height_in")},
        "outputs": {"svg": str(svg_path), "pdf": str(pdf_path), "png": str(png_path)},
        "uncertainties": [],
    }
    _finalize_provenance(provenance)
    n_attrs = _inject_data_attrs(svg_path, provenance)
    provenance["svg_data_attrs_injected"] = n_attrs
    provenance["output_hashes"] = {
        "svg": sha256(svg_path), "pdf": sha256(pdf_path), "png": sha256(png_path),
    }
    rerun_cmd = _write_reproducible_bundle(spec, outdir)
    if rerun_cmd:
        provenance["reproduce"] = rerun_cmd
        provenance["reproducible_bundle"] = ["plot_chart.py", "fig_common.py", "chart_spec.json"]
    Path(args.report).write_text(json.dumps(provenance, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    print(f"rendered chart_type={spec.get('chart_type', 'bar')}")
    print(f"glyphs={len(glyphs)} svg={svg_path} pdf={pdf_path} png={png_path}")
    print(f"cjk_font={font_info.get('cjk_font')} svg_fonttype={font_info.get('svg_fonttype')}")
    print(f"data_attrs={n_attrs} mappings={len(provenance['cell_to_marks'])} cells")
    return 0


if __name__ == "__main__":
    sys.exit(main())
