#!/usr/bin/env python3
"""Verify a data table's categories against a figure legend, and produce an
editable legend-strip SVG whose colour/marker mapping is bijective with the
data. This is the in-scope part of a statistical-chart case: the figure's
legend and the source data table must correspond item-by-item. Numerical
computation and statistical method choice stay out of scope.

Inputs:
  --data CSV/JSON     the data table (categories are read from --category-col)
  --legend JSON       optional legend spec:
                      {"entries": [{"category","color","marker"}...]}
                      or a flat list of category names (colours auto-assigned)
  --category-col      CSV header name or JSON key; default = first column

Outputs:
  legend_mapping.json  verified mapping + item-by-item diff + status
  --svg-out            editable legend strip (swatch/marker + label)

Exit codes: 0 ok (including honest mismatch=partial), 2 usage/read error.
"""
import argparse
import csv
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYMBOLS_PATH = HERE.parent / "symbols" / "symbols.json"

MARKERS = {"square", "circle", "triangle", "diamond", "line", "bar"}


def load_palette():
    try:
        return json.loads(SYMBOLS_PATH.read_text(encoding="utf-8")).get("palette", [])
    except Exception:  # noqa: BLE001
        return ["#dbeafe", "#dcfce7", "#fef9c3", "#fee2e2", "#f3e8ff",
                "#cffafe", "#ffe4e6", "#e2e8f0", "#fef3c7", "#e0f2fe"]


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def read_data_categories(path, category_col):
    path = Path(path)
    if path.suffix.lower() in (".csv", ".tsv"):
        delim = "\t" if path.suffix.lower() == ".tsv" else ","
        rows = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig", errors="replace")),
                                   delimiter=delim))
        if not rows:
            return [], None
        if category_col is None:
            category_col = list(rows[0].keys())[0]
        if category_col not in rows[0]:
            return [], f"column {category_col!r} not in CSV header {list(rows[0])}"
        return [r.get(category_col, "").strip() for r in rows], None
    # JSON: list of objects, {"categories":[...]}, or {"category": [...], ...}
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(obj, list):
        if category_col is None:
            if obj and isinstance(obj[0], dict):
                category_col = list(obj[0].keys())[0]
            else:
                return [str(x) for x in obj], None
        return [str(x.get(category_col, "")).strip() for x in obj], None
    if isinstance(obj, dict):
        if category_col is not None and category_col in obj:
            return [str(x).strip() for x in obj[category_col]], None
        if "categories" in obj:
            return [str(x).strip() for x in obj["categories"]], None
        # single-column tables {"A": 1, "B": 2, ...}
        if all(isinstance(v, (int, float)) for v in obj.values()):
            return [str(k) for k in obj], None
    return [], "cannot infer category column from JSON; pass --category-col"


def read_legend(path, palette):
    if path is None:
        return None, "legend not provided; colours assigned from palette"
    obj = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    entries = []
    if isinstance(obj, dict) and isinstance(obj.get("entries"), list):
        for e in obj["entries"]:
            if isinstance(e, str):
                entries.append({"category": e})
            else:
                entries.append({"category": str(e.get("category", "")).strip(),
                                "color": e.get("color"),
                                "marker": e.get("marker", "square")})
    elif isinstance(obj, list):
        for e in obj:
            if isinstance(e, str):
                entries.append({"category": e})
            elif isinstance(e, dict):
                entries.append({"category": str(e.get("category", "")).strip(),
                                "color": e.get("color"),
                                "marker": e.get("marker", "square")})
    else:
        return None, "legend JSON must be {entries:[...]} or a list"
    return entries, None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--legend")
    ap.add_argument("--category-col")
    ap.add_argument("--out", default="legend_mapping.json")
    ap.add_argument("--svg-out")
    ap.add_argument("--title", default="")
    args = ap.parse_args(argv)

    palette = load_palette()
    data_cats, err = read_data_categories(args.data, args.category_col)
    if err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    data_cats = [c for c in data_cats if c]
    # preserve order, deduplicate
    seen = set()
    ordered = []
    for c in data_cats:
        if c not in seen:
            seen.add(c)
            ordered.append(c)

    legend, legend_note = read_legend(args.legend, palette)
    if legend is None:
        # assign palette colours in order (honest: inferred from data)
        legend = [{"category": c, "color": palette[i % len(palette)], "marker": "square"}
                  for i, c in enumerate(ordered)]
        legend_note = "legend absent; colours/markers assigned deterministically from data"

    checks = []
    mapping = []
    for i, e in enumerate(legend):
        cat = e.get("category", "")
        color = e.get("color") or palette[i % len(palette)]
        marker = e.get("marker") or "square"
        if marker not in MARKERS:
            checks.append({"check": "marker_valid", "status": "warn",
                           "message": f"unknown marker {marker!r} for {cat!r}; defaulting to square"})
            marker = "square"
        mapping.append({"category": cat, "color": color, "marker": marker})

    legend_cats = [m["category"] for m in mapping]
    data_set = set(ordered)
    legend_set = set(legend_cats)

    missing_in_legend = [c for c in ordered if c not in legend_set]
    extra_in_legend = [c for c in legend_cats if c not in data_set]
    # duplicate categories in legend
    dup = sorted({c for c in legend_cats if legend_cats.count(c) > 1})
    # colour collision: one colour used by multiple distinct categories
    color_to_cats = {}
    for m in mapping:
        color_to_cats.setdefault(m["color"], set()).add(m["category"])
    color_collisions = {c: sorted(v) for c, v in color_to_cats.items() if len(v) > 1}

    status = "ok"
    if missing_in_legend or extra_in_legend or dup:
        status = "mismatch"
    if color_collisions:
        status = "color_collision" if status == "ok" else f"{status}+color_collision"
    checks.append({"check": "category_bijection", "status": "pass" if status == "ok" else "fail",
                   "message": f"data={len(data_set)} legend={len(legend_set)}"})
    checks.append({"check": "color_bijection", "status": "pass" if not color_collisions else "fail",
                   "message": f"{len(color_collisions)} colour(s) shared across categories"})

    out = {
        "data_categories": ordered,
        "legend_categories": legend_cats,
        "counts": {"data": len(ordered), "legend": len(legend_cats)},
        "missing_in_legend": missing_in_legend,
        "extra_in_legend": extra_in_legend,
        "duplicate_legend_categories": dup,
        "color_collisions": color_collisions,
        "mapping": mapping,
        "status": status,
        "checks": checks,
        "note": legend_note,
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.svg_out:
        svg = render_legend_svg(mapping, args.title or None)
        Path(args.svg_out).write_text(svg, encoding="utf-8")

    print(f"status={status} data={len(ordered)} legend={len(legend_cats)} "
          f"missing={len(missing_in_legend)} extra={len(extra_in_legend)} "
          f"color_collisions={len(color_collisions)}")
    for c in checks:
        print(f"{c['status'].upper():4} [{c['check']}] {c['message']}")
    return 0


def render_legend_svg(mapping, title):
    n = len(mapping)
    cols = min(n, 4) if n else 1
    rows = (n + cols - 1) // cols
    cell_w, cell_h = 180, 34
    pad = 16
    title_h = 30 if title else 0
    W = cols * cell_w + pad
    H = rows * cell_h + title_h + pad
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}" font-family="Arial, Helvetica, sans-serif">']
    if title:
        parts.append(f'<text x="{pad}" y="22" font-size="14" font-weight="bold" '
                     f'fill="#1f2937">{esc(title)}</text>')
    for i, m in enumerate(mapping):
        r, c = divmod(i, cols)
        x = pad + c * cell_w
        y = title_h + pad + r * cell_h
        color = m["color"]
        marker = m["marker"]
        cx, cy = x + 10, y + cell_h // 2
        if marker == "circle":
            parts.append(f'<circle cx="{cx}" cy="{cy}" r="6" fill="{color}" stroke="#1f2937"/>')
        elif marker == "triangle":
            parts.append(f'<polygon points="{cx-7},{cy+5} {cx},{cy-6} {cx+7},{cy+5}" '
                         f'fill="{color}" stroke="#1f2937"/>')
        elif marker == "diamond":
            parts.append(f'<polygon points="{cx},{cy-7} {cx+7},{cy} {cx},{cy+7} {cx-7},{cy}" '
                         f'fill="{color}" stroke="#1f2937"/>')
        elif marker == "line":
            parts.append(f'<line x1="{cx-8}" y1="{cy}" x2="{cx+8}" y2="{cy}" '
                         f'stroke="{color}" stroke-width="3"/>')
        else:  # square / bar
            parts.append(f'<rect x="{cx-7}" y="{cy-7}" width="14" height="14" '
                         f'fill="{color}" stroke="#1f2937"/>')
        parts.append(f'<text class="legend-label" x="{cx+16}" y="{cy+4}" font-size="13" '
                     f'fill="#1f2937">{esc(m["category"])}</text>')
    parts.append('</svg>')
    return "\n".join(parts)


if __name__ == "__main__":
    sys.exit(main())
