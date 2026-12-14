#!/usr/bin/env python3
"""Read back a rendered SVG and verify it against the figure model.

This is the anti-failure gate: it checks that every model entity and relation
is actually drawn, that no element outside the model appeared (tamper
detection), that marker symbols match relation semantics (bar=inhibit,
triangle=activate), that each arrow tip lands geometrically on the semantic
target side, and that containment boxes really enclose their members.

Exit codes: 0 pass (fails=0), 1 at least one fail, 2 usage/parse error.
"""
import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYMBOLS_PATH = HERE.parent / "symbols" / "symbols.json"

EDGE_TYPES = {"activates", "inhibits", "binds", "modifies", "transports",
              "recruits", "indirect", "precedes"}
ARROW_TYPES = {"activates", "modifies", "transports", "recruits", "indirect", "precedes"}
DIRECTED = {"activates", "inhibits", "modifies", "transports", "recruits",
            "indirect", "precedes"}


def local(tag):
    return tag.rsplit("}", 1)[-1]


def num_pairs(d):
    nums = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d)]
    return [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]


def rect_center(el):
    try:
        x = float(el.get("x"))
        y = float(el.get("y"))
        w = float(el.get("width"))
        h = float(el.get("height"))
        return (x + w / 2, y + h / 2, w, h)
    except (TypeError, ValueError):
        return None


def dist_to_rect(pt, box):
    """Minimum Euclidean distance from pt to a box {center:(cx,cy), w, h}.
    0 when pt is inside or on the boundary. Uses rectangle distance, not
    center distance, so a wide target box next to a narrow source box is not
    mistaken for a backwards arrow."""
    cx, cy = box["center"]
    w = box.get("w") or 0
    h = box.get("h") or 0
    dx = max(abs(pt[0] - cx) - w / 2, 0.0)
    dy = max(abs(pt[1] - cy) - h / 2, 0.0)
    return math.hypot(dx, dy)


def load_symbols():
    try:
        return json.loads(SYMBOLS_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"warn: cannot load {SYMBOLS_PATH}: {exc}", file=sys.stderr)
        return {"relation_types": {}}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("svg")
    ap.add_argument("--out", default="verify.json")
    args = ap.parse_args(argv)

    try:
        model = json.loads(Path(args.model).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read model {args.model}: {exc}", file=sys.stderr)
        return 2
    try:
        tree = ET.parse(args.svg)
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot parse svg {args.svg}: {exc}", file=sys.stderr)
        return 2
    root = tree.getroot()
    symbols = load_symbols()
    rel_syms = symbols.get("relation_types", {})

    checks = []

    def add(kind, check, status, msg):
        checks.append({"check": check, "status": status, "message": msg})

    # --- collect nodes, edges, groups from SVG ---
    nodes = {}      # entity_id -> dict(center, w, h, data attrs)
    edges = {}      # relation_id -> dict
    groups = {}     # group_id -> dict
    compartments = {}  # compartment_id -> dict(y_top, y_bottom, membrane)
    legend_texts = []

    for el in root.iter():
        tag = local(el.tag)
        eid = el.get("id") or ""
        if tag == "g" and eid.startswith("node-"):
            ent_id = el.get("data-entity-id")
            rect = None
            rect_fill = None
            for child in el:
                if local(child.tag) == "rect":
                    rect = rect_center(child)
                    rect_fill = child.get("fill")
                    break
            nodes[ent_id] = {
                "center": (rect[0], rect[1]) if rect else None,
                "w": rect[2] if rect else None,
                "h": rect[3] if rect else None,
                "label": el.get("data-label", ""),
                "type": el.get("data-type", ""),
                "compartment": el.get("data-compartment", ""),
                "value": el.get("data-value", ""),
                "fill": rect_fill,
            }
        elif tag == "g" and eid.startswith("edge-"):
            rid = el.get("data-relation-id")
            path_el = None
            for child in el:
                if local(child.tag) == "path" and "edge-path" in (child.get("class") or ""):
                    path_el = child
                    break
            edges[rid] = {
                "from": el.get("data-from"),
                "to": el.get("data-to"),
                "type": el.get("data-type"),
                "direction": el.get("data-direction"),
                "path": path_el,
            }
        elif tag == "g" and eid.startswith("group-"):
            gid = el.get("data-group-id")
            rect = None
            for child in el:
                if local(child.tag) == "rect":
                    rect = rect_center(child)
                    break
            groups[gid] = {
                "center": (rect[0], rect[1]) if rect else None,
                "w": rect[2] if rect else None,
                "h": rect[3] if rect else None,
            }
        elif tag == "g" and eid.startswith("compartment-"):
            cid = el.get("data-compartment-id")
            try:
                y_top = float(el.get("data-y-top"))
                y_bottom = float(el.get("data-y-bottom"))
            except (TypeError, ValueError):
                y_top = y_bottom = None
            compartments[cid] = {
                "y_top": y_top,
                "y_bottom": y_bottom,
                "membrane": el.get("data-membrane") == "true",
            }
        elif tag == "text":
            cls = el.get("class") or ""
            txt = "".join(el.itertext()).strip()
            if txt:
                legend_texts.append(txt)

    # --- entity coverage ---
    model_ents = {e["id"] for e in model.get("entities", [])}
    svg_ents = set(nodes.keys())
    for eid in model_ents:
        if eid not in svg_ents:
            add("entity", "entity_coverage", "fail", f"entity not drawn: {eid}")
        else:
            add("entity", "entity_coverage", "pass", f"entity drawn: {eid}")
    for eid in svg_ents:
        if eid not in model_ents:
            add("entity", "entity_coverage", "fail", f"entity in SVG but not in model (tamper): {eid}")

    # --- relation coverage ---
    model_rels = [r for r in model.get("relations", []) if r.get("type") in EDGE_TYPES]
    model_rel_ids = [r.get("id") or f"{r.get('from')}>{r.get('to')}:{r.get('type')}"
                     for r in model_rels]
    svg_rel_ids = list(edges.keys())
    for r, rid in zip(model_rels, model_rel_ids):
        if rid not in edges:
            add("relation", "relation_coverage", "fail", f"relation not drawn: {rid}")
        else:
            add("relation", "relation_coverage", "pass", f"relation drawn: {rid}")
    for rid in svg_rel_ids:
        if rid not in model_rel_ids:
            add("relation", "relation_coverage", "fail",
                f"relation in SVG but not in model (tamper): {rid}")

    # --- per-edge semantic + geometry ---
    for r, rid in zip(model_rels, model_rel_ids):
        edge = edges.get(rid)
        if not edge:
            continue
        rtype = r.get("type")
        direction = r.get("direction", "A_to_B")
        path_el = edge["path"]
        d = path_el.get("d", "") if path_el is not None else ""
        marker_end = (path_el.get("marker-end") or "") if path_el is not None else ""
        marker_start = (path_el.get("marker-start") or "") if path_el is not None else ""
        dash = (path_el.get("stroke-dasharray") or "") if path_el is not None else ""
        pairs = num_pairs(d)
        tip = pairs[-1] if pairs else None
        start_pt = pairs[0] if pairs else None

        # marker semantics
        sym = rel_syms.get(rtype, {})
        if direction == "unknown":
            if marker_end:
                add("edge", "marker_semantics", "fail",
                    f"{rid}: unknown direction must have no end marker, got {marker_end}")
            else:
                add("edge", "marker_semantics", "pass", f"{rid}: unknown drawn without marker")
            if not dash:
                add("edge", "marker_semantics", "fail", f"{rid}: unknown direction must be dashed")
            else:
                add("edge", "marker_semantics", "pass", f"{rid}: unknown drawn dashed")
        elif rtype == "inhibits":
            if "mk-bar" in marker_end:
                add("edge", "marker_semantics", "pass", f"{rid}: inhibition bar present")
            else:
                add("edge", "marker_semantics", "fail",
                    f"{rid}: inhibition must use bar marker, got {marker_end!r}")
        elif rtype in ARROW_TYPES:
            if "mk-arrow" in marker_end:
                add("edge", "marker_semantics", "pass", f"{rid}: arrow present")
            else:
                add("edge", "marker_semantics", "fail",
                    f"{rid}: {rtype} must use arrow marker, got {marker_end!r}")
        elif rtype == "binds":
            if marker_end or marker_start:
                add("edge", "marker_semantics", "fail",
                    f"{rid}: binds must be non-directional (no marker)")
            else:
                add("edge", "marker_semantics", "pass", f"{rid}: binds non-directional")

        # dash semantics
        expect_dashed = (direction == "unknown") or (r.get("direct") is False) or \
                        sym.get("line") == "dashed"
        if expect_dashed and not dash:
            add("edge", "marker_semantics", "fail", f"{rid}: expected dashed line, got solid")
        elif not expect_dashed and dash and rtype != "indirect":
            add("edge", "marker_semantics", "warn", f"{rid}: expected solid line, got dashed")

        # marker geometry
        if direction in ("A_to_B", "B_to_A") and rtype in DIRECTED and tip:
            semantic_target = r.get("to") if direction == "A_to_B" else r.get("from")
            semantic_source = r.get("from") if direction == "A_to_B" else r.get("to")
            tgt = nodes.get(semantic_target) or groups.get(semantic_target)
            src = nodes.get(semantic_source) or groups.get(semantic_source)
            if tgt and tgt.get("center") and src and src.get("center"):
                if semantic_source == semantic_target:
                    # A self-loop has no "backwards" direction; model_check already
                    # flags it as self_loop (warn). Skip the tip-side comparison.
                    add("edge", "marker_geometry", "warn",
                        f"{rid}: self-loop — tip-side geometry check skipped")
                else:
                    dt = dist_to_rect(tip, tgt)
                    ds = dist_to_rect(tip, src)
                    if dt < ds:
                        add("edge", "marker_geometry", "pass",
                            f"{rid}: tip on semantic target side (rect-dist {dt:.0f} < {ds:.0f})")
                    else:
                        add("edge", "marker_geometry", "fail",
                            f"{rid}: tip on source side, not target (rect-dist {dt:.0f} >= {ds:.0f}) "
                            f"— arrow drawn backwards or target wrong")
            else:
                add("edge", "marker_geometry", "warn", f"{rid}: cannot locate endpoints for geometry check")

    # --- containment ---
    for g in model.get("groups", []):
        gid = g.get("id")
        gbox = groups.get(gid)
        if not gbox or not gbox.get("center"):
            add("group", "containment", "fail", f"group not drawn: {gid}")
            continue
        gcx, gcy = gbox["center"]
        gw, gh = gbox["w"] or 0, gbox["h"] or 0
        for m in g.get("members", []):
            mb = nodes.get(m) or groups.get(m)
            if not mb or not mb.get("center"):
                add("group", "containment", "warn", f"member not located: {gid} -> {m}")
                continue
            mc = mb["center"]
            inside = (abs(mc[0] - gcx) <= gw / 2 + 1) and (abs(mc[1] - gcy) <= gh / 2 + 1)
            if inside:
                add("group", "containment", "pass", f"member inside group: {gid} -> {m}")
            else:
                add("group", "containment", "fail", f"member NOT inside group: {gid} -> {m}")

    # --- compartment topology ---
    model_comps = model.get("compartments") or []
    if model_comps:
        for c in model_comps:
            cid = c.get("id")
            if cid not in compartments:
                add("compartment", "compartment_coverage", "fail",
                    f"compartment not drawn: {cid}")
            else:
                add("compartment", "compartment_coverage", "pass",
                    f"compartment drawn: {cid}")
        for cid in compartments:
            if cid not in {c.get("id") for c in model_comps}:
                add("compartment", "compartment_coverage", "fail",
                    f"compartment in SVG but not in model (tamper): {cid}")
        # entity placement within its compartment band
        for e in model.get("entities", []):
            eid = e["id"]
            comp = e.get("compartment")
            nd = nodes.get(eid)
            if not comp or not nd or not nd.get("center"):
                continue
            cb = compartments.get(comp)
            if not cb or cb.get("y_top") is None:
                add("compartment", "compartment_membership", "warn",
                    f"cannot locate compartment {comp!r} for {eid}")
                continue
            cy = nd["center"][1]
            y0, y1 = cb["y_top"], cb["y_bottom"]
            inside = (y0 - 1 <= cy <= y1 + 1)
            if inside:
                add("compartment", "compartment_membership", "pass",
                    f"{eid} inside compartment {comp} ({cy:.0f} in [{y0:.0f},{y1:.0f}])")
            else:
                add("compartment", "compartment_membership", "fail",
                    f"{eid} OUTSIDE compartment {comp} ({cy:.0f} not in [{y0:.0f},{y1:.0f}])")

    # --- text fit (heuristic) ---
    for eid, nd in nodes.items():
        if not nd.get("center") or not nd.get("w"):
            continue
        label = nd["label"]
        if not label:
            continue
        lines = label.split("\n")
        longest = max(len(ln) for ln in lines)
        est_w = longest * 13 * 0.62
        if est_w > nd["w"] - 8:
            add("node", "text_fit", "warn", f"{eid}: label may overflow node ({est_w:.0f} > {nd['w']-8:.0f})")
        else:
            add("node", "text_fit", "pass", f"{eid}: label fits")

    # --- legend coverage ---
    drawn_types = {r.get("type") for r in model_rels}
    legend_lower = " ".join(legend_texts).lower()
    if drawn_types and not legend_texts:
        add("legend", "legend_coverage", "warn", "edges drawn but no legend text found")
    for t in drawn_types:
        key = {"activates": "activates", "inhibits": "inhibits", "binds": "binds",
               "modifies": "modifies", "transports": "transports",
               "recruits": "recruits", "indirect": "indirect",
               "precedes": "precedes"}.get(t, t)
        if key in legend_lower:
            add("legend", "legend_coverage", "pass", f"legend has {t}")
        else:
            add("legend", "legend_coverage", "warn", f"legend may be missing {t}")

    # --- legend_extra coverage (data encoding keys appear in legend) ---
    legend_extra = model.get("legend_extra") or []
    for item in legend_extra:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key", item.get("name", ""))).lower()
        meaning = str(item.get("meaning", "")).lower()
        if key and (key in legend_lower or meaning in legend_lower):
            add("legend", "legend_extra_coverage", "pass",
                f"legend_extra present: {item.get('key', '')}")
        elif key:
            add("legend", "legend_extra_coverage", "warn",
                f"legend_extra item may be missing from legend text: {item.get('key', '')}")

    # --- data encoding consistency (size_value / explicit color) ---
    for e in model.get("entities", []):
        eid = e["id"]
        nd = nodes.get(eid)
        if not nd:
            continue
        if isinstance(e.get("size_value"), (int, float)):
            model_val = str(e.get("size_value"))
            svg_val = (nd.get("value") or "").strip()
            if svg_val and svg_val != model_val and not svg_val.startswith(model_val):
                add("node", "data_encoding_consistency", "fail",
                    f"{eid}: SVG data-value {svg_val!r} != model size_value {model_val!r}")
            else:
                add("node", "data_encoding_consistency", "pass",
                    f"{eid}: size_value {model_val} encoded")
        if e.get("color") and nd.get("fill"):
            if e.get("color").lower() != (nd.get("fill") or "").lower():
                add("node", "data_encoding_consistency", "fail",
                    f"{eid}: SVG fill {nd.get('fill')!r} != model color {e.get('color')!r}")
            else:
                add("node", "data_encoding_consistency", "pass",
                    f"{eid}: explicit color matches")

    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    passes = [c for c in checks if c["status"] == "pass"]

    out = {
        "pass": len(passes),
        "fail": len(fails),
        "warn": len(warns),
        "checks": checks,
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    for c in checks:
        print(f"{c['status'].upper():4} [{c['check']}] {c['message']}")
    print(f"summary: pass={len(passes)} fail={len(fails)} warn={len(warns)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
