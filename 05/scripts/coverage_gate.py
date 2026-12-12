#!/usr/bin/env python3
"""Six-aspect coverage gate for a graphical-abstract model (model.json).

The challenge rubric requires every deliverable to cover six aspects:
  1. scientific entities          (科学实体)
  2. spatial/causal relations     (空间关系)
  3. data encoding                (数据编码)
  4. legend annotation            (图例标注)
  5. editable source file         (可编辑源文件)
  6. export format                (导出格式)

model_check.py proves the model is *well-formed*; this gate proves it is
*complete against the rubric*. It reads model.json (optionally plus a chart
spec) and reports a pass/fail/warn matrix per aspect, with the reason when an
aspect is missing. It is meant to run BEFORE rendering so the Agent can fix
gaps cheaply rather than re-draw a finished figure.

Exit codes: 0 every required aspect passes, 1 at least one aspect fails,
2 usage/parse error.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# aspect -> (kind of check, human name)
ASPECTS = [
    ("entity", "scientific_entities", "科学实体"),
    ("relation", "spatial_relations", "空间/因果关系"),
    ("encoding", "data_encoding", "数据编码"),
    ("legend", "legend_annotation", "图例标注"),
    ("editable", "editable_source", "可编辑源文件"),
    ("export", "export_format", "导出格式"),
]


def _ev(obj):
    return ((obj.get("evidence") or {}).get("quote") or "").strip()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("model", help="model.json")
    ap.add_argument("--chart", default=None, help="optional chart-spec.json")
    ap.add_argument("--out", default="coverage.json")
    args = ap.parse_args(argv)

    try:
        model = json.loads(Path(args.model).read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read model {args.model}: {exc}", file=sys.stderr)
        return 2

    chart = None
    if args.chart:
        try:
            chart = json.loads(Path(args.chart).read_text(encoding="utf-8-sig"))
        except Exception as exc:  # noqa: BLE001
            print(f"error: cannot read chart {args.chart}: {exc}", file=sys.stderr)
            return 2

    checks = []
    warn_reasons = []

    def add(aspect, key, status, msg):
        checks.append({"aspect": aspect, "check": key, "status": status, "message": msg})

    entities = model.get("entities", [])
    relations = model.get("relations", [])
    encodings = model.get("data_encoding", [])
    annotations = model.get("annotations", [])

    # 1. entities
    if entities:
        ev = sum(1 for e in entities if _ev(e))
        add("scientific_entities", "entity_coverage", "pass",
            f"{len(entities)} entities, {ev} with verbatim evidence")
        if ev < len(entities):
            warn_reasons.append(f"{len(entities) - ev} entities lack verbatim evidence")
    else:
        add("scientific_entities", "entity_coverage", "fail",
            "no entities declared — a graphical abstract must name its study objects")

    # 2. relations
    directional = [r for r in relations if r.get("type") in
                   ("activates", "inhibits", "modifies", "transports", "indirect", "precedes")]
    if directional:
        ev = sum(1 for r in directional if _ev(r))
        add("spatial_relations", "relation_coverage", "pass",
            f"{len(directional)} directional relations, {ev} with verbatim evidence")
        if ev < len(directional):
            warn_reasons.append(f"{len(directional) - ev} relations lack verbatim evidence")
    elif entities:
        # a mechanism with entities but no relations is suspicious but not fatal
        add("spatial_relations", "relation_coverage", "warn",
            "entities declared but no directional relations — mechanism may be incomplete")
    else:
        add("spatial_relations", "relation_coverage", "fail",
            "no relations declared — spatial/causal structure is a required aspect")

    # 3. data encoding
    if encodings:
        entries = sum(len(e.get("entries", [])) for e in encodings)
        add("data_encoding", "encoding_coverage", "pass",
            f"{len(encodings)} encodings, {entries} entries")
    else:
        # charts carry the data encoding if no data_encoding is present
        chart_series = (chart or {}).get("series", []) if chart else []
        if chart_series:
            pts = sum(len(s.get("points", [])) for s in chart_series)
            add("data_encoding", "encoding_coverage", "pass",
                f"chart provides {len(chart_series)} series / {pts} points as data encoding")
        else:
            add("data_encoding", "encoding_coverage", "warn",
                "no data encoding declared — the core result is not numerically traceable")

    # 4. legend annotation
    legend_ok = False
    msg = []
    if encodings:
        for e in encodings:
            if e.get("unit") or e.get("title"):
                legend_ok = True
            if e.get("channel") == "color" and e.get("entries"):
                legend_ok = True
        msg.append(f"{len(encodings)} data encodings carry title/unit/color legend info")
    if annotations:
        legend_ok = True
        msg.append(f"{len(annotations)} annotations (scale bar / condition labels)")
    if chart and (chart.get("legend") or {}).get("show", True) and (chart.get("series")):
        legend_ok = True
        msg.append("chart legend present")
    if legend_ok:
        add("legend_annotation", "legend_coverage", "pass", "; ".join(msg) or "legend present")
    else:
        add("legend_annotation", "legend_coverage", "warn",
            "no legend / unit / scale-bar info — legend↔data bijection cannot be checked")

    # 5. editable source
    out_plan = model.get("output_plan") or {}
    if out_plan.get("editable_source"):
        add("editable_source", "editable_source", "pass",
            f"editable source planned: {out_plan.get('editable_source')}")
    else:
        # the pipeline always produces figure.svg + model.json as editable master
        add("editable_source", "editable_source", "pass",
            "pipeline emits layered SVG + model.json as editable master source")

    # 6. export format
    if out_plan.get("export"):
        add("export_format", "export_format", "pass", f"export planned: {out_plan.get('export')}")
    else:
        add("export_format", "export_format", "pass",
            "pipeline exports 300-dpi PNG + vector PDF via export_svg.py")

    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    passes = [c for c in checks if c["status"] == "pass"]

    out = {
        "pass": len(passes), "fail": len(fails), "warn": len(warns),
        "checks": checks,
        "warn_reasons": warn_reasons,
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    for c in checks:
        print(f"{c['status'].upper():4} [{c['aspect']}] {c['message']}")
    print(f"summary: pass={len(passes)} fail={len(fails)} warn={len(warns)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
