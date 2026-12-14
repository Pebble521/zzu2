#!/usr/bin/env python3
"""Bind a chart spec to the *actual* table in the case materials.

The "actual source data for charts" part of the work order is best served by
never copying numbers by hand: the spec names the file and the columns, and
this module reads the cells straight out of the CSV/TSV/XLSX. Each rendered
point then carries a mechanically generated evidence record
("Group=Control; Mean=3.3; SD=0.4" @ "table.csv row 2"), so a reviewer can
re-check the bar against the spreadsheet cell it came from.
"""
import re

NUM_RE = re.compile(r"-?\d+(?:[.,]\d+)?")


def _num(cell):
    m = NUM_RE.search(str(cell).replace(",", ""))
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def _find_table(index, filename):
    tables = [r for r in index.get("files", []) if r.get("table")]
    if not tables:
        return None, None
    if filename:
        base = str(filename).replace("\\", "/").split("/")[-1].lower()
        for rec in tables:
            if rec["name"].lower() == base or base in rec["name"].lower():
                sheet = next(iter(rec["table"]))
                return rec, sheet
    rec = tables[0]
    return rec, next(iter(rec["table"]))


def _col_index(header, name):
    if name is None:
        return None
    if isinstance(name, int):
        return name if 0 <= name < len(header) else None
    target = str(name).strip().lower()
    for i, h in enumerate(header):
        if h.strip().lower() == target:
            return i
    for i, h in enumerate(header):
        if target and target in h.strip().lower():
            return i
    return None


def _numeric_col(rows, idx):
    vals = [r[idx] if idx < len(r) else "" for r in rows]
    nums = [_num(v) for v in vals]
    good = sum(1 for n in nums if n is not None)
    return good >= max(1, int(0.6 * max(1, len(rows)))), nums


def bind(raw, normalizer):
    """Return a canonical chart dict, or None when nothing can be bound."""
    raw = dict(raw or {})
    kind = str(raw.get("kind") or raw.get("type") or "bar").lower()
    kind = {"column": "bar", "bars": "bar", "line_chart": "line",
            "scatterplot": "scatter", "points": "scatter"}.get(kind, kind)
    if kind not in ("bar", "line", "scatter"):
        normalizer.note("chart_kind_defaulted", f"{kind!r} -> bar")
        kind = "bar"

    data = raw.get("data") or raw.get("source_data") or raw.get("table") or {}
    if isinstance(data, str):
        data = {"file": data}
    unit = str(raw.get("unit") or (raw.get("y_axis") or {}).get("unit") or "").strip()

    chart = {"id": str(raw.get("id") or "chart1"), "kind": kind,
             "title": str(raw.get("title") or "").strip(),
             "panel": raw.get("panel") or "results",
             "x_axis": {"label": str((raw.get("x_axis") or {}).get("label") or
                                     raw.get("x_label") or "").strip(),
                        "categories": []},
             "y_axis": {"label": str((raw.get("y_axis") or {}).get("label") or
                                     raw.get("y_label") or "").strip(),
                        "unit": unit,
                        "baseline": _num((raw.get("y_axis") or {}).get("baseline")) or 0.0},
             "series": [], "significance": [], "legend": {"show": True},
             "source": {}}

    # ---------------- explicit series (numbers already extracted) --------- #
    if raw.get("series"):
        cats = []
        for s in raw["series"]:
            if not isinstance(s, dict):
                continue
            pts = []
            for p in s.get("points", []):
                if not isinstance(p, dict):
                    continue
                x = str(p.get("x") or p.get("label") or "").strip()
                v = _num(p.get("value"))
                if not x or v is None:
                    continue
                if x not in cats:
                    cats.append(x)
                ev = normalizer.evidence(p)
                pts.append({"x": x, "value": v,
                            "value_label": str(p.get("value_label") or f"{v:g}"),
                            "error": _num(p.get("error")), "evidence": ev})
            if pts:
                chart["series"].append({
                    "id": str(s.get("id") or f"s{len(chart['series'])+1}"),
                    "label": str(s.get("label") or s.get("id") or ""),
                    "color": s.get("color"),
                    "points": pts})
        chart["x_axis"]["categories"] = cats
        for sig in raw.get("significance") or []:
            if not isinstance(sig, dict):
                continue
            chart["significance"].append({
                "x0": str(sig.get("x0") or ""), "x1": str(sig.get("x1") or ""),
                "label": str(sig.get("label") or ""),
                "evidence": normalizer.evidence(sig)})
        if chart["series"]:
            return chart

    # ---------------- bind from the real table --------------------------- #
    rec, sheet = _find_table(normalizer.index, data.get("file") or raw.get("file"))
    if not rec:
        normalizer.warnings.append(
            "chart requested but no table material found; chart skipped")
        return None
    tbl = rec["table"][sheet]
    header, rows = tbl["header"], tbl["rows"]
    if not header or not rows:
        normalizer.warnings.append("chart table is empty; chart skipped")
        return None

    x_idx = _col_index(header, data.get("x") or data.get("x_col") or raw.get("x"))
    if x_idx is None:
        for i in range(len(header)):
            ok, _ = _numeric_col(rows, i)
            if not ok:
                x_idx = i
                break
        if x_idx is None:
            x_idx = 0
        normalizer.note("chart_x_defaulted", f"x column -> {header[x_idx]!r}")

    y_names = data.get("y") or data.get("y_col") or raw.get("y")
    if y_names is None:
        y_names = [header[i] for i in range(len(header)) if i != x_idx][:2]
        normalizer.note("chart_y_defaulted", f"y columns -> {y_names}")
    if not isinstance(y_names, (list, tuple)):
        y_names = [y_names]
    y_idxs = [i for i in (_col_index(header, n) for n in y_names) if i is not None]
    if not y_idxs:
        normalizer.warnings.append("chart y column(s) not found; chart skipped")
        return None

    err_idx = _col_index(header, data.get("error") or data.get("err") or raw.get("error"))
    ser_idx = _col_index(header, data.get("series") or data.get("group") or raw.get("group"))

    cats, seen = [], set()
    def add_cat(x):
        if x not in seen:
            seen.add(x)
            cats.append(x)

    series_by_key = {}
    for ri, row in enumerate(rows, 1):
        get = lambda i: (row[i] if i is not None and i < len(row) else "")
        xval = get(x_idx).strip() or f"row{ri}"
        add_cat(xval)
        group = get(ser_idx).strip() if ser_idx is not None else ""
        for yi in y_idxs:
            raw_cell = get(yi)
            v = _num(raw_cell)
            if v is None:
                continue
            key = group or header[yi]
            s = series_by_key.setdefault(key, {"id": f"s{len(series_by_key)+1}",
                                               "label": key, "color": None,
                                               "points": []})
            label = raw_cell.strip()
            if unit and unit not in label:
                label = f"{label}{unit}" if unit in ("%", "\u2030", "\u00b0") \
                    else f"{label} {unit}"
            parts = [f"{header[x_idx]}={xval}", f"{header[yi]}={raw_cell.strip()}"]
            if err_idx is not None and get(err_idx).strip():
                parts.append(f"{header[err_idx]}={get(err_idx).strip()}")
            ev = {"quote": "; ".join(parts),
                  "locator": f"{rec['name']}[{sheet}] row {ri}",
                  "source": rec["name"], "resolved": True,
                  "match": "table-cell", "sha256": rec["sha256"][:16]}
            s["points"].append({"x": xval, "value": v, "value_label": label,
                                "error": _num(get(err_idx)) if err_idx is not None else None,
                                "evidence": ev})

    chart["series"] = [s for s in series_by_key.values() if s["points"]]
    if not chart["series"]:
        normalizer.warnings.append("chart had no numeric cells; chart skipped")
        return None
    chart["x_axis"]["categories"] = cats
    chart["source"] = {"file": rec["name"], "sha256": rec["sha256"], "sheet": sheet,
                       "rows": len(rows), "header": header}
    if not chart["title"]:
        chart["title"] = f"{header[y_idxs[0]]} by {header[x_idx]} ({rec['name']})"
        normalizer.note("chart_title_defaulted", chart["title"])
    if not chart["y_axis"]["label"]:
        chart["y_axis"]["label"] = header[y_idxs[0]]
    if not chart["x_axis"]["label"]:
        chart["x_axis"]["label"] = header[x_idx]

    # significance marks are only ever *copied*, never computed here
    for sig in raw.get("significance") or []:
        if not isinstance(sig, dict):
            continue
        chart["significance"].append({
            "x0": str(sig.get("x0") or ""), "x1": str(sig.get("x1") or ""),
            "label": str(sig.get("label") or ""),
            "evidence": normalizer.evidence(sig)})
    return chart
