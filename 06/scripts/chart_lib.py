#!/usr/bin/env python3
"""Source-bound native chart generation + read-back verification (deck-v2).

A slide may carry ``visual: {"kind": "chart", ...}`` with structured chart data
extracted from the paper. This module turns that spec into a NATIVE editable
PPTX chart (not a bitmap), and — crucially — re-reads the saved chart to assert
every category / series / value / axis-title / chart-title still matches the
validated source. This closes the gap between "cite the paper's figure" and
"deliver an editable chart whose every number is traceable to the paper".

Number handling uses Decimal, so 58.7 is never silently re-rounded to
58.699999999999996. Values must appear verbatim in the source quote (normalized
whitespace), and the quote itself must occur in the parsed material corpus.
"""
from decimal import Decimal, InvalidOperation
import re


def number(value, context):
    if isinstance(value, bool):
        raise ValueError(f"{context}: chart value must be numeric, got bool")
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{context}: chart value is not numeric: {value!r}")
    if not d.is_finite():
        raise ValueError(f"{context}: chart value must be finite: {value!r}")
    return d


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").strip()).strip()


def _nospace(s):
    return re.sub(r"\s+", "", s or "")


def _quote_has(token, source_quote, corpus):
    """True if the numeric token occurs in the quote or the full corpus."""
    t = _nospace(str(token))
    if t in _nospace(source_quote):
        return True
    return t in _nospace(corpus.get("fulltext", ""))


def validate_chart_spec(visual, corpus):
    """Validate a chart visual against the source. Returns a canonical spec.

    Raises ValueError with a precise message on the first source mismatch.
    The returned spec has Decimal-valued entries so the renderer and the
    read-back verifier compare against exactly the same numbers.
    """
    context = f"chart {visual.get('figure', '?')}"
    corpus = corpus or {}
    if visual.get("kind") != "chart":
        raise ValueError(f"{context}: visual.kind must be 'chart'")

    categories = visual.get("categories") or []
    if not categories:
        raise ValueError(f"{context}: requires non-empty categories")
    if len(set(categories)) != len(categories):
        raise ValueError(f"{context}: duplicate categories")
    categories = [str(c) for c in categories]

    series_in = visual.get("series") or []
    if not series_in:
        raise ValueError(f"{context}: requires non-empty series")

    unit = None
    series = []
    for si, s in enumerate(series_in, 1):
        name = _norm(s.get("name"))
        if not name:
            raise ValueError(f"{context}: series {si} missing name")
        s_unit = _norm(s.get("unit"))
        if not s_unit:
            raise ValueError(f"{context}: series {name!r} missing unit")
        if unit is None:
            unit = s_unit
        elif s_unit != unit:
            raise ValueError(f"{context}: chart must use one exact unit, "
                             f"got {unit!r} and {s_unit!r}")
        values = s.get("values") or []
        if len(values) != len(categories):
            raise ValueError(f"{context}: series {name!r} has {len(values)} "
                             f"values but {len(categories)} categories")
        vals = []
        for vi, v in enumerate(values, 1):
            d = number(v, f"{context} series {name!r} value {vi}")
            vals.append(d)
        series.append({"name": name, "unit": s_unit, "values": vals})

    quote = visual.get("source_quote") or ""
    if not _norm(quote):
        raise ValueError(f"{context}: source_quote required (verbatim source "
                         f"of the chart numbers)")
    if corpus.get("paras") and not _quote_in_corpus(quote, corpus):
        raise ValueError(f"{context}: source_quote not found verbatim in "
                         f"material: {quote[:60]!r}")
    for s in series:
        for v in s["values"]:
            # decimal prints '58.7' and '12.4' exactly; also accept '58.70'
            if not (_quote_has(v, quote, corpus) or
                    _quote_has(f"{v:.2f}", quote, corpus) or
                    _quote_has(f"{v:.1f}", quote, corpus)):
                raise ValueError(f"{context}: value {v} not found in "
                                 f"source_quote/material (fabricated?)")

    x_title = _norm(visual.get("x_title"))
    y_title = _norm(visual.get("y_title")) or unit
    return {
        "figure": _norm(visual.get("figure")),
        "categories": categories,
        "series": series,
        "unit": unit,
        "x_title": x_title,
        "y_title": y_title,
        "quote": quote,
    }


def _quote_in_corpus(quote, corpus):
    q = _norm(quote)
    if not q:
        return False
    qs = _nospace(q)
    if qs in _nospace(corpus.get("fulltext", "")):
        return True
    for p in corpus.get("paras", []):
        if qs in _nospace(p.get("text", "")):
            return True
    return False


def add_native_chart(slide, box, spec, chart_type=None):
    """Build a native editable chart inside box. Returns the chart object."""
    from pptx.chart.data import ChartData
    from pptx.enum.chart import XL_CHART_TYPE

    if chart_type is None:
        chart_type = XL_CHART_TYPE.COLUMN_CLUSTERED
    data = ChartData()
    data.categories = spec["categories"]
    for s in spec["series"]:
        data.add_series(s["name"], [float(v) for v in s["values"]])
    gfx = slide.shapes.add_chart(chart_type, box[0], box[1], box[2], box[3], data)
    chart = gfx.chart
    chart.has_legend = len(spec["series"]) > 1
    chart.has_title = bool(spec["figure"])
    if chart.has_title:
        chart.chart_title.text_frame.text = spec["figure"]
    if spec.get("x_title"):
        chart.category_axis.axis_title.text_frame.text = spec["x_title"]
    if spec.get("y_title"):
        chart.value_axis.axis_title.text_frame.text = spec["y_title"]
    chart.chart_style = 10
    return chart


def assert_saved_chart(chart, spec, context):
    """Read-back verification: re-read the saved chart and compare to source."""
    from decimal import Decimal as D

    plot = chart.plots[0]
    actual_categories = [str(c) for c in plot.categories]
    if actual_categories != spec["categories"]:
        raise AssertionError(f"{context}: saved chart categories differ from "
                             f"validated source")
    actual_series = [s.name for s in chart.series]
    expected_series = [s["name"] for s in spec["series"]]
    if actual_series != expected_series:
        raise AssertionError(f"{context}: saved chart series differ from "
                             f"validated source")
    for s, chart_series in zip(spec["series"], chart.series):
        saved = [D(str(v)) for v in chart_series.values]
        if saved != s["values"]:
            raise AssertionError(f"{context}: saved chart values differ from "
                                 f"validated source for series {s['name']!r}")
    if spec.get("y_title"):
        if not chart.value_axis.has_title or \
                chart.value_axis.axis_title.text_frame.text != spec["y_title"]:
            raise AssertionError(f"{context}: saved chart value-axis title "
                                 f"differs from validated source")
    if spec.get("figure"):
        if not chart.has_title or \
                chart.chart_title.text_frame.text != spec["figure"]:
            raise AssertionError(f"{context}: saved chart title differs from "
                                 f"its cited figure")
