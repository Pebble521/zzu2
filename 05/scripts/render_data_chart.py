#!/usr/bin/env python3
"""Render a scientific data chart from a chart specification (chart-spec.json).

The graphical-abstract challenge has a fixed "actual source data for charts"
case: the material is a data table (CSV/TSV/JSON) and the task is to draw a
bar / line / scatter chart whose every value, axis, unit, legend item and
significance mark traces back to the source rows. This renderer turns the
Agent-extracted chart-spec into a layered, editable SVG with the SAME
traceability conventions as make_abstract.py (data-evidence-* attributes,
layers, zero baseline, no clipping).

Chart spec shape (see templates/chart-spec.template.json):

    {
      "id": "chart1",
      "kind": "bar" | "line" | "scatter",
      "title": "...",
      "source": {"file": "table.csv", "sha256": "..."},
      "x_axis": {"label": "...", "categories": ["ctrl", "treated"]},
      "y_axis": {"label": "...", "unit": "...", "baseline": 0},
      "series": [
        {"id": "s1", "label": "Group A", "color": "#dbeafe",
         "points": [
           {"x": "ctrl", "value": 3.3, "value_label": "3.3%",
            "error": 0.4, "evidence": {"quote": "...", "locator": "...", "source": "..."}},
           ...
         ]},
        ...
      ],
      "legend": {"show": true},
      "significance": [
        {"x0": "ctrl", "x1": "treated", "series": "s1", "label": "p<0.01",
         "evidence": {...}}
      ]
    }

Exit codes: 0 ok, 1 spec/validation error, 2 usage error.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYMBOLS_PATH = HERE.parent / "symbols" / "symbols.json"

INK = "#1f2937"
BG = "#ffffff"
TITLE_FONT = 16
AXIS_FONT = 12
TICK_FONT = 11
LEGEND_FONT = 12
MARGIN = 56
PLOT_PAD = 24
BAR_MIN_W = 6
MIN_PLOT_W = 360
MIN_PLOT_H = 240
PLOT_H = 320
X_LABEL_GAP = 44
Y_LABEL_GAP = 60

KINDS = {"bar", "line", "scatter"}


def load_symbols():
    try:
        return json.loads(SYMBOLS_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"warn: cannot load {SYMBOLS_PATH}: {exc}", file=sys.stderr)
        return {}


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def sanitize_id(s):
    return re.sub(r"[^A-Za-z0-9_\-]", "_", str(s))


def evidence_attrs(ev):
    ev = ev or {}
    return (f'data-evidence-quote="{esc(ev.get("quote", ""))}" '
            f'data-evidence-locator="{esc(ev.get("locator", ""))}" '
            f'data-evidence-source="{esc(ev.get("source", ""))}"')


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def validate_spec(spec):
    """Return (errors, normalized spec)."""
    errors = []
    if not isinstance(spec, dict):
        return ["chart_spec_not_object"], spec
    if not spec.get("id"):
        errors.append("chart_missing_id")
    kind = spec.get("kind", "bar")
    if kind not in KINDS:
        errors.append(f"unknown_chart_kind: {kind!r}")
        kind = "bar"
    xa = spec.get("x_axis") or {}
    categories = xa.get("categories") or []
    if not categories:
        errors.append("chart_no_x_categories")
    series = spec.get("series") or []
    if not isinstance(series, list) or not series:
        errors.append("chart_no_series")
        series = []
    seen_series = set()
    for i, s in enumerate(series):
        if not isinstance(s, dict):
            errors.append(f"series[{i}] not object")
            continue
        sid = s.get("id") or f"s{i}"
        if sid in seen_series:
            errors.append(f"duplicate_series_id: {sid}")
        seen_series.add(sid)
        if not s.get("label"):
            errors.append(f"series_no_label: {sid}")
        points = s.get("points") or []
        if not isinstance(points, list) or not points:
            errors.append(f"series_no_points: {sid}")
            continue
        for j, p in enumerate(points):
            if not isinstance(p, dict):
                errors.append(f"point[{sid}][{j}] not object")
                continue
            if p.get("x") not in categories:
                errors.append(f"point_unknown_category: {sid}/{p.get('x')!r}")
            if _num(p.get("value")) is None:
                errors.append(f"point_no_numeric_value: {sid}/{p.get('x')!r}")
            if not p.get("value_label"):
                errors.append(f"point_no_value_label: {sid}/{p.get('x')!r}")
            if not ((p.get("evidence") or {}).get("quote") or "").strip():
                errors.append(f"point_no_evidence: {sid}/{p.get('x')!r}")
    for sig in (spec.get("significance") or []):
        if sig.get("x0") not in categories or sig.get("x1") not in categories:
            errors.append(f"significance_unknown_category: {sig.get('x0')!r}/{sig.get('x1')!r}")
    return errors, spec


def _y_range(spec):
    ymin = None
    ymax = None
    for s in spec.get("series", []):
        for p in s.get("points", []):
            v = _num(p.get("value"))
            err = _num(p.get("error"))
            if v is None:
                continue
            lo = v - err if err is not None else v
            hi = v + err if err is not None else v
            ymin = lo if ymin is None else min(ymin, lo)
            ymax = hi if ymax is None else max(ymax, hi)
    baseline = _num((spec.get("y_axis") or {}).get("baseline"))
    if baseline is None:
        baseline = 0.0
    if ymin is None:
        ymin, ymax = 0.0, 1.0
    if ymax <= ymin:
        ymax = ymin + 1.0
    if baseline < ymin:
        ymin = baseline
    return ymin, ymax, baseline


def _ticks(ymin, ymax):
    span = ymax - ymin
    if span <= 0:
        return [ymin, ymax]
    raw = span / 5.0
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            step = m * mag
            break
    else:
        step = raw
    start = math.ceil(ymin / step) * step
    out = []
    t = start
    while t <= ymax + 1e-9:
        out.append(t)
        t += step
    if not out:
        out = [ymin, ymax]
    return out


def _fmt(v):
    if abs(v) >= 1000 or (0 < abs(v) < 0.001):
        return f"{v:.2e}"
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v))}"
    return f"{v:.3g}"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("spec", help="chart-spec.json")
    ap.add_argument("-o", "--out", default="chart.svg")
    ap.add_argument("--report", default="chart_report.json")
    args = ap.parse_args(argv)

    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read chart spec {args.spec}: {exc}", file=sys.stderr)
        return 2

    errors, spec = validate_spec(spec)
    if errors:
        for e in errors:
            print(f"ERROR {e}")
        print(f"summary: spec_errors={len(errors)}")
        return 1

    symbols = load_symbols()
    palette = symbols.get("palette") or ["#dbeafe", "#dcfce7", "#fef9c3", "#fee2e2",
                                         "#f3e8ff", "#cffafe"]

    kind = spec.get("kind", "bar")
    cid = spec.get("id", "chart")
    title = spec.get("title", "")
    xa = spec.get("x_axis") or {}
    ya = spec.get("y_axis") or {}
    categories = xa.get("categories", [])
    x_label = xa.get("label", "")
    y_label = ya.get("label", "")
    y_unit = ya.get("unit", "")
    series = spec.get("series", [])
    legend = spec.get("legend") or {}
    significance = spec.get("significance", [])
    source = spec.get("source") or {}

    # fill default series colours from palette
    for i, s in enumerate(series):
        if not s.get("color"):
            s["color"] = palette[i % len(palette)]

    ymin, ymax, baseline = _y_range(spec)
    ticks = _ticks(ymin, ymax)

    n_cat = len(categories)
    n_series = len(series)
    plot_w = max(MIN_PLOT_W, n_cat * max(70, 40 * n_series) + 60)
    plot_h = PLOT_H
    # plot origin (bottom-left of the plot area)
    px0 = MARGIN + Y_LABEL_GAP
    py0 = MARGIN + (TITLE_FONT + 26 if title else 0)
    canvas_w = int(px0 + plot_w + MARGIN + 40)
    canvas_h = int(py0 + plot_h + MARGIN + (X_LABEL_GAP if x_label else 0))
    plot_right = px0 + plot_w
    plot_top = py0
    plot_bottom = py0 + plot_h

    def y_px(v):
        return plot_bottom - (v - ymin) / (ymax - ymin) * plot_h

    def x_px(idx):
        return px0 + (idx + 0.5) * (plot_w / n_cat)

    parts = []
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas_w}" '
                 f'height="{canvas_h}" viewBox="0 0 {canvas_w} {canvas_h}" '
                 f'font-family="Arial, Helvetica, sans-serif">')
    parts.append(f'<rect class="canvas-bg" x="0" y="0" width="{canvas_w}" '
                 f'height="{canvas_h}" fill="{BG}"/>')

    if title:
        parts.append(f'<text class="chart-title" x="{px0:.1f}" y="{py0 - 14:.1f}" '
                     f'font-size="{TITLE_FONT}" font-weight="bold" fill="{INK}" '
                     f'data-chart-id="{esc(cid)}">{esc(title)}</text>')

    # ---- axes ----
    parts.append('<g class="layer" id="layer-axes">')
    parts.append(f'<line class="x-axis" x1="{px0}" y1="{plot_bottom:.1f}" '
                 f'x2="{plot_right}" y2="{plot_bottom:.1f}" stroke="{INK}" stroke-width="1.6"/>')
    parts.append(f'<line class="y-axis" x1="{px0}" y1="{plot_top:.1f}" '
                 f'x2="{px0}" y2="{plot_bottom:.1f}" stroke="{INK}" stroke-width="1.6"/>')
    # y ticks + gridlines + labels
    for t in ticks:
        yp = y_px(t)
        parts.append(f'<line class="gridline" x1="{px0}" y1="{yp:.1f}" '
                     f'x2="{plot_right}" y2="{yp:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
        parts.append(f'<line class="ytick" x1="{px0 - 5}" y1="{yp:.1f}" '
                     f'x2="{px0}" y2="{yp:.1f}" stroke="{INK}" stroke-width="1.2"/>')
        parts.append(f'<text class="ytick-label" x="{px0 - 9:.1f}" y="{yp + 4:.1f}" '
                     f'font-size="{TICK_FONT}" fill="{INK}" text-anchor="end">{_fmt(t)}</text>')
    # x category labels
    for i, c in enumerate(categories):
        xp = x_px(i)
        parts.append(f'<text class="xtick-label" x="{xp:.1f}" y="{plot_bottom + 18:.1f}" '
                     f'font-size="{TICK_FONT}" fill="{INK}" text-anchor="middle">{esc(c)}</text>')
    if y_label:
        ly = plot_top - 16
        parts.append(f'<text class="y-axis-label" x="{px0 - Y_LABEL_GAP + 6:.1f}" '
                     f'y="{ly:.1f}" font-size="{AXIS_FONT}" fill="{INK}" '
                     f'text-anchor="middle" transform="rotate(-90 {px0 - Y_LABEL_GAP + 6:.1f} {ly:.1f})">'
                     f'{esc(y_label + (f" ({y_unit})" if y_unit else ""))}</text>')
    if x_label:
        lx = (px0 + plot_right) / 2
        parts.append(f'<text class="x-axis-label" x="{lx:.1f}" '
                     f'y="{plot_bottom + 38:.1f}" font-size="{AXIS_FONT}" fill="{INK}" '
                     f'text-anchor="middle">{esc(x_label)}</text>')
    parts.append('</g>')

    # ---- series ----
    parts.append('<g class="layer" id="layer-series">')
    geometry = []  # per-point rendered geometry for the report/self-check
    group_w = plot_w / n_cat
    bar_w = max(BAR_MIN_W, min(46, (group_w - 16) / max(1, n_series)))
    for si, s in enumerate(series):
        sid = s.get("id") or f"s{si}"
        color = s.get("color") or palette[si % len(palette)]
        points = s.get("points", [])
        prev_xy = None
        for j, p in enumerate(points):
            x = p.get("x")
            cat_i = categories.index(x) if x in categories else j
            v = _num(p.get("value"))
            vlabel = p.get("value_label")
            err = _num(p.get("error"))
            ev = evidence_attrs(p.get("evidence"))
            pid = p.get("id") or f"{sid}_{cat_i}"
            xp = x_px(cat_i)
            yp = y_px(v)
            ybase = y_px(baseline)
            # offset within the category group for bars
            off = (si - (n_series - 1) / 2) * bar_w
            if kind == "bar":
                bx = xp - bar_w / 2 + off
                by = min(yp, ybase)
                bh = abs(ybase - yp)
                parts.append(f'<g class="bar" id="bar-{sanitize_id(pid)}" '
                             f'data-series-id="{esc(sid)}" data-category="{esc(x)}" '
                             f'data-value="{esc(str(v))}" data-value-label="{esc(str(vlabel))}" {ev}>')
                parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" '
                             f'height="{max(bh, 0.5):.1f}" fill="{esc(color)}" '
                             f'stroke="{INK}" stroke-width="0.7"/>')
                if err is not None:
                    etop = y_px(v + err)
                    ebot = y_px(v - err)
                    parts.append(f'<line class="errorbar" x1="{xp + off:.1f}" y1="{etop:.1f}" '
                                 f'x2="{xp + off:.1f}" y2="{ebot:.1f}" stroke="{INK}" stroke-width="1.1"/>')
                    parts.append(f'<line class="errorcap" x1="{xp + off - 4:.1f}" y1="{etop:.1f}" '
                                 f'x2="{xp + off + 4:.1f}" y2="{etop:.1f}" stroke="{INK}" stroke-width="1.1"/>')
                    parts.append(f'<line class="errorcap" x1="{xp + off - 4:.1f}" y1="{ebot:.1f}" '
                                 f'x2="{xp + off + 4:.1f}" y2="{ebot:.1f}" stroke="{INK}" stroke-width="1.1"/>')
                parts.append('</g>')
                geometry.append({"series": sid, "category": x, "value": v,
                                 "rendered": "bar_height", "pixels": round(bh, 2)})
            else:  # line / scatter
                r = 4.0
                marker = (f'<circle class="point-marker" cx="{xp:.1f}" cy="{yp:.1f}" r="{r}" '
                          f'fill="{esc(color)}" stroke="{INK}" stroke-width="1"/>')
                if kind == "line" and prev_xy:
                    parts.append(f'<line class="line-segment" x1="{prev_xy[0]:.1f}" '
                                 f'y1="{prev_xy[1]:.1f}" x2="{xp:.1f}" y2="{yp:.1f}" '
                                 f'stroke="{esc(color)}" stroke-width="2"/>')
                parts.append(f'<g class="point" id="pt-{sanitize_id(pid)}" '
                             f'data-series-id="{esc(sid)}" data-category="{esc(x)}" '
                             f'data-value="{esc(str(v))}" data-value-label="{esc(str(vlabel))}" {ev}>')
                parts.append(marker)
                parts.append('</g>')
                if err is not None:
                    parts.append(f'<line class="errorbar" x1="{xp:.1f}" y1="{y_px(v + err):.1f}" '
                                 f'x2="{xp:.1f}" y2="{y_px(v - err):.1f}" stroke="{INK}" stroke-width="1.1"/>')
                prev_xy = (xp, yp)
                geometry.append({"series": sid, "category": x, "value": v,
                                 "rendered": "point_y", "pixels": round(yp, 2)})
    parts.append('</g>')

    # ---- significance ----
    if significance:
        parts.append('<g class="layer" id="layer-significance">')
        y_hi = plot_top - 6
        for k, sig in enumerate(significance):
            i0 = categories.index(sig["x0"])
            i1 = categories.index(sig["x1"])
            x0 = x_px(i0)
            x1 = x_px(i1)
            yb = y_hi - k * 16
            parts.append(f'<line class="sig-bracket" x1="{x0:.1f}" y1="{yb:.1f}" '
                         f'x2="{x1:.1f}" y2="{yb:.1f}" stroke="{INK}" stroke-width="1.1"/>')
            parts.append(f'<line x1="{x0:.1f}" y1="{yb:.1f}" x2="{x0:.1f}" y2="{yb + 5:.1f}" '
                         f'stroke="{INK}" stroke-width="1.1"/>')
            parts.append(f'<line x1="{x1:.1f}" y1="{yb:.1f}" x2="{x1:.1f}" y2="{yb + 5:.1f}" '
                         f'stroke="{INK}" stroke-width="1.1"/>')
            parts.append(f'<text class="sig-label" x="{(x0 + x1) / 2:.1f}" y="{yb - 3:.1f}" '
                         f'font-size="{TICK_FONT}" fill="{INK}" text-anchor="middle" '
                         f'{evidence_attrs(sig.get("evidence"))}>{esc(sig.get("label", ""))}</text>')
        parts.append('</g>')

    # ---- legend ----
    if legend.get("show", True) and n_series > 0:
        parts.append('<g class="layer" id="layer-legend">')
        lx = plot_right - 20
        ly = plot_top + 8
        for si, s in enumerate(series):
            color = s.get("color") or palette[si % len(palette)]
            label = s.get("label", "")
            parts.append(f'<rect x="{lx - 160:.1f}" y="{ly - 9:.1f}" width="13" height="13" '
                         f'fill="{esc(color)}" stroke="{INK}" stroke-width="0.8"/>')
            parts.append(f'<text class="legend-label" x="{lx - 142:.1f}" y="{ly + 2:.1f}" '
                         f'font-size="{LEGEND_FONT}" fill="{INK}">{esc(label)}</text>')
            ly += 20
        parts.append('</g>')

    parts.append('</svg>')
    svg = "\n".join(parts)
    Path(args.out).write_text(svg, encoding="utf-8")

    # ---- self-check: bar heights monotonic with value per series ----
    checks = []
    for si, s in enumerate(series):
        sid = s.get("id") or f"s{si}"
        rows = [(g["value"], g["pixels"]) for g in geometry
                if g["series"] == sid and g["rendered"] == "bar_height"]
        if len(rows) >= 2:
            ordered = sorted(rows, key=lambda r: r[0])
            mags = [r[1] for r in ordered]
            mono = all(mags[i] <= mags[i + 1] + 1e-6 for i in range(len(mags) - 1))
            distinct = len({round(m, 3) for m in mags}) == len(mags)
            status = "pass" if (mono and distinct) else ("warn" if mono else "fail")
            checks.append({"check": "chart_value_monotonic", "series": sid,
                           "status": status, "message":
                           f"rendered bar heights monotonic={mono} distinct={distinct}: {mags}"})

    report = {
        "id": cid,
        "kind": kind,
        "canvas": {"width": canvas_w, "height": canvas_h},
        "source": source,
        "x_axis": {"categories": categories, "label": x_label},
        "y_axis": {"label": y_label, "unit": y_unit, "min": ymin, "max": ymax,
                   "baseline": baseline, "ticks": ticks},
        "series": [{"id": s.get("id") or f"s{si}", "label": s.get("label"),
                    "n_points": len(s.get("points", []))}
                   for si, s in enumerate(series)],
        "geometry": geometry,
        "checks": checks,
    }
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    fails = [c for c in checks if c["status"] == "fail"]
    print(f"rendered: {args.out} canvas={canvas_w}x{canvas_h} kind={kind} "
          f"series={n_series} categories={n_cat}")
    print(f"report: {args.report} checks={len(checks)} fails={len(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
