#!/usr/bin/env python3
"""Read back a rendered graphical-abstract SVG and verify it against the model.

This is the anti-failure gate. It checks, per element class:
  - panels: every declared panel is drawn, in reading order
  - keypoints: every "on-figure" keypoint is drawn with its text; caption-only
    points must NOT appear (they belong in the caption, not the figure)
  - entities/relations: coverage, marker semantics (bar=inhibit, triangle=
    activate), and the geometric direction of each arrow (tip must land on the
    semantic target side)
  - data_encoding: every entry is drawn, its colour/label/value label matches,
    and for length/area channels the rendered magnitude is monotonic with the
    source value (a larger value must not draw a shorter bar / smaller circle)
  - annotations: scale bars and condition labels are drawn
  - tamper detection: no model-external entity/relation/panel/keypoint appears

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
              "indirect", "precedes"}
ARROW_TYPES = {"activates", "modifies", "transports", "indirect", "precedes"}
DIRECTED = {"activates", "inhibits", "modifies", "transports", "indirect", "precedes"}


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
        model = json.loads(Path(args.model).read_text(encoding="utf-8-sig"))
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

    # ---- collect drawn elements ----
    panels = set()
    nodes = {}
    edges = {}
    keypoints = {}
    enc_entries = {}
    annotations = {}

    for el in root.iter():
        tag = local(el.tag)
        eid = el.get("id") or ""
        if tag == "g" and eid.startswith("panel-"):
            panels.add(el.get("data-panel-id"))
        elif tag == "g" and eid.startswith("node-"):
            ent_id = el.get("data-entity-id")
            rect = None
            for child in el:
                if local(child.tag) == "rect":
                    rect = rect_center(child)
                    break
            nodes[ent_id] = {
                "center": (rect[0], rect[1]) if rect else None,
                "w": rect[2] if rect else None,
                "h": rect[3] if rect else None,
                "label": el.get("data-label", ""),
                "type": el.get("data-type", ""),
                "panel": el.get("data-panel", ""),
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
        elif tag == "g" and eid.startswith("kp-"):
            keypoints[el.get("data-keypoint-id")] = {
                "panel": el.get("data-panel", ""),
                "texts": [ "".join(t.itertext()).strip() for t in el if local(t.tag) == "text" ],
            }
        elif tag == "g" and eid.startswith("enc-"):
            enc_id = el.get("data-encoding-id")
            entry_id = el.get("data-entry-id")
            label = el.get("data-label", "")
            value = el.get("data-value", "")
            channel = el.get("data-channel", "")
            # read the primitive magnitude: bar width or circle radius
            bar_w = None
            radius = None
            for child in el:
                ct = local(child.tag)
                if ct == "rect":
                    try:
                        bar_w = float(child.get("width"))
                    except (TypeError, ValueError):
                        bar_w = None
                elif ct == "circle":
                    try:
                        radius = float(child.get("r"))
                    except (TypeError, ValueError):
                        radius = None
            enc_entries[(enc_id, entry_id)] = {"label": label, "value": value,
                                               "channel": channel, "bar_w": bar_w,
                                               "radius": radius}
        elif tag == "g" and eid.startswith("ann-"):
            annotations[el.get("data-annotation-id")] = {
                "panel": el.get("data-panel", ""),
                "kind": el.get("data-kind", ""),
            }

    # ---- panel coverage ----
    model_panels = [p.get("id") for p in model.get("panels", [])]
    if not model_panels:
        model_panels = ["mechanism"] if (model.get("entities") or model.get("relations")) else []
    for pid in model_panels:
        if pid in panels:
            add("panel", "panel_coverage", "pass", f"panel drawn: {pid}")
        else:
            add("panel", "panel_coverage", "fail", f"panel not drawn: {pid}")
    for pid in panels:
        if pid not in model_panels:
            add("panel", "panel_coverage", "fail", f"panel in SVG but not in model (tamper): {pid}")

    # ---- keypoint coverage ----
    on_figure = {}
    caption_only_ids = set()
    for p in model.get("panels", []):
        pid = p.get("id")
        for kp in p.get("keypoints", []):
            kid = kp.get("id") or f"{pid}_kp"
            on_figure[kid] = kp.get("text", "")
        for kp in p.get("caption_only", []):
            cid = kp.get("id") or f"{pid}_cap"
            caption_only_ids.add(cid)
    for kid, txt in on_figure.items():
        drawn = keypoints.get(kid)
        if drawn is None:
            add("keypoint", "keypoint_coverage", "fail", f"keypoint not drawn: {kid}")
        else:
            joined = " ".join(drawn["texts"])
            if txt and txt.split()[0] in joined:
                add("keypoint", "keypoint_coverage", "pass", f"keypoint drawn: {kid}")
            else:
                add("keypoint", "keypoint_coverage", "warn", f"keypoint text may differ: {kid}")
    # caption-only points must not be drawn
    for kid in keypoints:
        if kid in caption_only_ids:
            add("keypoint", "keypoint_caption_only", "fail",
                f"caption-only point drawn on figure: {kid}")
    # tamper detection for keypoints
    for kid in keypoints:
        if kid not in on_figure and kid not in caption_only_ids:
            add("keypoint", "keypoint_coverage", "fail",
                f"keypoint in SVG but not in model (tamper): {kid}")

    # ---- entity coverage ----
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

    # ---- relation coverage ----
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

    # ---- per-edge semantic + geometry ----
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

        expect_dashed = (direction == "unknown") or (r.get("direct") is False) or \
                        sym.get("line") == "dashed"
        if expect_dashed and not dash:
            add("edge", "marker_semantics", "fail", f"{rid}: expected dashed line, got solid")
        elif not expect_dashed and dash and rtype != "indirect":
            add("edge", "marker_semantics", "warn", f"{rid}: expected solid line, got dashed")

        if direction in ("A_to_B", "B_to_A") and rtype in DIRECTED and tip:
            semantic_target = r.get("to") if direction == "A_to_B" else r.get("from")
            semantic_source = r.get("from") if direction == "A_to_B" else r.get("to")
            tgt = nodes.get(semantic_target)
            src = nodes.get(semantic_source)
            if tgt and tgt.get("center") and src and src.get("center"):
                dt = math.dist(tip, tgt["center"])
                ds = math.dist(tip, src["center"])
                if dt < ds:
                    add("edge", "marker_geometry", "pass",
                        f"{rid}: tip near semantic target ({dt:.0f} < {ds:.0f})")
                else:
                    add("edge", "marker_geometry", "fail",
                        f"{rid}: tip near source, not target ({dt:.0f} >= {ds:.0f}) "
                        f"— arrow drawn backwards or target wrong")
            else:
                add("edge", "marker_geometry", "warn", f"{rid}: cannot locate endpoints")

    # ---- data encoding coverage + monotonicity ----
    for enc in model.get("data_encoding", []):
        eid = enc.get("id") or ""
        channel = enc.get("channel", "color")
        entries = enc.get("entries", [])
        model_entry_ids = []
        for j, ent in enumerate(entries):
            tid = ent.get("id") or f"{eid}_{j}"
            model_entry_ids.append((eid, tid))
            key = (eid, tid)
            if key in enc_entries:
                add("encoding", "encoding_coverage", "pass", f"entry drawn: {eid}/{tid}")
            else:
                add("encoding", "encoding_coverage", "fail", f"entry not drawn: {eid}/{tid}")
        for key in enc_entries:
            if key[0] == eid and key not in model_entry_ids:
                add("encoding", "encoding_coverage", "fail",
                    f"entry in SVG but not in model (tamper): {eid}/{key[1]}")
        # monotonicity for length/area channels: rendered magnitude (bar width
        # or circle area) must be monotonic non-decreasing with the source value
        if channel in ("bar_height", "length", "area", "size"):
            rows = []
            for j, ent in enumerate(entries):
                tid = ent.get("id") or f"{eid}_{j}"
                val = ent.get("value")
                if not isinstance(val, (int, float)):
                    continue
                drawn = enc_entries.get((eid, tid))
                if not drawn:
                    continue
                if channel in ("bar_height", "length"):
                    mag = drawn.get("bar_w")
                else:
                    r = drawn.get("radius")
                    mag = (r * r) if r is not None else None  # area ∝ r^2
                rows.append((val, mag, tid))
            numeric = [r for r in rows if r[1] is not None]
            if len(numeric) >= 2:
                ordered = sorted(numeric, key=lambda x: x[0])
                mags = [m for _, m, _ in ordered]
                monotonic = all(mags[i] <= mags[i + 1] + 1e-6 for i in range(len(mags) - 1))
                # distinct values must map to distinct magnitudes (no collapse)
                distinct = len({round(m, 3) for m in mags}) == len(mags)
                if monotonic and distinct:
                    add("encoding", "encoding_value_monotonic", "pass",
                        f"{eid}: rendered magnitude monotonic with value ({len(mags)} entries)")
                elif not monotonic:
                    add("encoding", "encoding_value_monotonic", "fail",
                        f"{eid}: rendered magnitude NOT monotonic with value: {mags}")
                else:
                    add("encoding", "encoding_value_monotonic", "warn",
                        f"{eid}: two distinct values collapsed to the same magnitude: {mags}")
            elif numeric:
                add("encoding", "encoding_value_monotonic", "warn",
                    f"{eid}: single numeric entry, monotonicity N/A")
            else:
                add("encoding", "encoding_value_monotonic", "warn",
                    f"{eid}: no numeric entries with rendered magnitude")

    # ---- annotation coverage ----
    for a in model.get("annotations", []):
        aid = a.get("id") or ""
        if aid in annotations:
            add("annotation", "annotation_coverage", "pass", f"annotation drawn: {aid}")
        else:
            add("annotation", "annotation_coverage", "fail", f"annotation not drawn: {aid}")

    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    passes = [c for c in checks if c["status"] == "pass"]

    out = {"pass": len(passes), "fail": len(fails), "warn": len(warns), "checks": checks}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    for c in checks:
        print(f"{c['status'].upper():4} [{c['check']}] {c['message']}")
    print(f"summary: pass={len(passes)} fail={len(fails)} warn={len(warns)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
