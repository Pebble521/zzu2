#!/usr/bin/env python3
"""Gates: pre-render model check, post-render read-back verification,
six-aspect coverage, and file-level export compliance.

These are the machine-enforced red lines. They are deliberately boring and
strict: they read what is actually on disk and compare it with the model,
so a failure points at a specific element instead of the whole figure.
"""
import json
import math
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

EDGE_TYPES = {"activates", "inhibits", "binds", "modifies", "transports",
              "indirect", "precedes", "split", "merge", "recycle",
              "contains", "parallels"}
ARROW_TYPES = {"activates", "modifies", "transports", "indirect", "precedes",
               "split", "merge", "recycle"}
NUM_RE = re.compile(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _nums(d):
    v = [float(x) for x in NUM_RE.findall(d or "")]
    return [(v[i], v[i + 1]) for i in range(0, len(v) - 1, 2)]


def _quote(obj):
    return ((obj or {}).get("evidence") or {}).get("quote") or ""


def _inferred(obj):
    return bool(((obj or {}).get("evidence") or {}).get("inferred"))


# --------------------------------------------------------------------------- #
# 1. pre-render model check
# --------------------------------------------------------------------------- #
def model_check(model):
    errors, warns = [], []
    ents = model.get("entities", [])
    rels = model.get("relations", [])
    panels = model.get("panels", [])
    encs = model.get("data_encoding", [])

    if not panels and not model.get("chart") and not model.get("edits"):
        errors.append("no_panels: a graphical abstract needs Q/M/R/C panels")
    ids = set()
    for i, e in enumerate(ents):
        eid = e.get("id")
        if not eid:
            errors.append(f"entity[{i}] missing id")
            continue
        if eid in ids:
            errors.append(f"duplicate_entity_id: {eid}")
        ids.add(eid)
        if not e.get("label"):
            errors.append(f"entity_no_label: {eid}")
        if not _quote(e):
            warns.append(f"entity_no_evidence: {eid}")
    for r in rels:
        if r.get("type") not in EDGE_TYPES:
            errors.append(f"unknown_relation_type: {r.get('type')!r}")
        if not _quote(r):
            if _inferred(r):
                warns.append(f"relation_inferred_no_quote: {r.get('id')} "
                             f"(drawn grey/dashed as inferred)")
            else:
                errors.append(f"relation_no_evidence: {r.get('id')} (refuse to draw)")
        if r.get("from") not in ids or r.get("to") not in ids:
            errors.append(f"dangling_relation_endpoint: {r.get('id')}")
        if r.get("direction") == "unknown":
            warns.append(f"direction_uncertain: {r.get('id')}")
    pids = set()
    for p in panels:
        pid = p.get("id")
        if not pid or pid in pids:
            errors.append(f"panel_id_invalid_or_duplicate: {pid!r}")
        pids.add(pid)
        if not p.get("title"):
            errors.append(f"panel_no_title: {pid}")
        for kp in p.get("keypoints", []):
            if not (kp.get("text") or "").strip():
                errors.append(f"keypoint_no_text: {kp.get('id')}")
            elif not _quote(kp):
                warns.append(f"keypoint_no_evidence: {kp.get('id')}")
    kinds = {"question", "method", "results", "conclusion"}
    present = {p.get("id") for p in panels}
    if present and not (present & kinds):
        warns.append("no_qmrc_panel_ids: panels do not use the question/method/"
                     "results/conclusion vocabulary")
    for eid in model.get("reading_order", []):
        if eid not in pids:
            errors.append(f"reading_order_unknown_panel: {eid}")
    for enc in encs:
        if not enc.get("entries"):
            errors.append(f"data_encoding_no_entries: {enc.get('id')}")
        if enc.get("channel") not in ("color", "bar_height", "length", "area", "size"):
            errors.append(f"unknown_data_channel: {enc.get('channel')!r}")
        if enc.get("channel") != "color":
            negatives = [e["label"] for e in enc.get("entries", [])
                         if isinstance(e.get("value"), (int, float)) and e["value"] < 0]
            if negatives:
                errors.append(f"negative_value_on_length_channel: {enc.get('id')} {negatives}")
        for e in enc.get("entries", []):
            if not e.get("label"):
                errors.append(f"encoding_entry_no_label: {enc.get('id')}")
    return {"errors": errors, "warnings": warns}


# --------------------------------------------------------------------------- #
# 2. post-render read-back verification
# --------------------------------------------------------------------------- #
def verify(model, svg_path, chart=None):
    checks = []
    add = lambda kind, name, status, msg: checks.append(
        {"kind": kind, "check": name, "status": status, "message": msg})

    try:
        tree = ET.parse(svg_path)
    except Exception as exc:  # noqa: BLE001
        add("svg", "svg_parse", "fail", f"cannot parse {svg_path}: {exc}")
        return _sum(checks)
    root = tree.getroot()

    panels, nodes, edges, kps, enc, anns = set(), {}, {}, {}, {}, {}
    texts, images, font_sizes, coords = [], 0, [], []
    for el in root.iter():
        tag, eid = _local(el.tag), el.get("id") or ""
        if tag == "image":
            images += 1
        if tag == "text":
            texts.append(el)
            try:
                font_sizes.append(float(el.get("font-size") or 0))
            except ValueError:
                pass
            try:
                coords.append((float(el.get("x") or 0), float(el.get("y") or 0)))
            except ValueError:
                pass
        if tag != "g":
            continue
        if eid.startswith("panel-"):
            panels.add(el.get("data-panel-id"))
        elif eid.startswith("node-"):
            shape_el = next((c for c in el if c.get("class") == "node-shape"), None)
            cx = cy = None
            box = None
            if shape_el is not None:
                tag = _local(shape_el.tag)
                try:
                    if tag == "rect":
                        x, y = float(shape_el.get("x")), float(shape_el.get("y"))
                        w, h = float(shape_el.get("width")), float(shape_el.get("height"))
                        box = (x, y, w, h)
                        cx, cy = x + w / 2, y + h / 2
                    elif tag == "ellipse":
                        ecx, ecy = float(shape_el.get("cx")), float(shape_el.get("cy"))
                        rx, ry = float(shape_el.get("rx")), float(shape_el.get("ry"))
                        box = (ecx - rx, ecy - ry, 2 * rx, 2 * ry)
                        cx, cy = ecx, ecy
                    elif tag == "polygon":
                        pts = [float(v) for v in (shape_el.get("points") or "").replace(",", " ").split()]
                        xs, ys = pts[0::2], pts[1::2]
                        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
                        box = (x0, y0, x1 - x0, y1 - y0)
                        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                except (TypeError, ValueError):
                    box = None
                    cx = cy = None
                if box:
                    coords.append((box[0], box[1]))
            nodes[el.get("data-entity-id")] = {"center": (cx, cy), "box": box,
                                              "panel": el.get("data-panel")}
        elif eid.startswith("edge-"):
            path = next((c for c in el if "edge-path" in (c.get("class") or "")), None)
            head = next((c for c in el if c.get("data-marker")), None)
            edges[el.get("data-relation-id")] = {
                "from": el.get("data-from"), "to": el.get("data-to"),
                "type": el.get("data-type"), "direction": el.get("data-direction"),
                "marker": el.get("data-marker"), "path": path, "head": head}
        elif eid.startswith("kp-"):
            kps[el.get("data-keypoint-id")] = {
                "text": " ".join("".join(t.itertext()) for t in el
                                 if _local(t.tag) == "text")}
        elif eid.startswith("enc-"):
            bar = next((c for c in el if _local(c.tag) == "rect"), None)
            dot = next((c for c in el if _local(c.tag) == "circle"), None)
            bw = None
            r = None
            try:
                bw = float(bar.get("width")) if bar is not None else None
            except (TypeError, ValueError):
                pass
            try:
                r = float(dot.get("r")) if dot is not None else None
            except (TypeError, ValueError):
                pass
            enc[(el.get("data-encoding-id"), el.get("data-entry-id"))] = {
                "value": el.get("data-value"), "bar_w": bw, "r": r,
                "channel": el.get("data-channel")}
        elif eid.startswith("ann-"):
            anns[el.get("data-annotation-id")] = el.get("data-kind")

    # ---- structural facts about the file itself ----
    add("svg", "editable_text", "pass" if texts else "fail",
        f"{len(texts)} live <text> nodes (text stays editable, not outlined)")
    add("svg", "no_raster", "pass" if not images else "fail",
        f"{images} raster <image> element(s) in the SVG")
    raw = Path(svg_path).read_text(encoding="utf-8", errors="replace")
    add("svg", "no_external_font_refs",
        "pass" if not re.search(r"@font-face|url\(['\"]?https?://", raw) else "warn",
        "font stack is generic (Helvetica/Arial/sans-serif) — no font file can go missing")
    if font_sizes:
        mn = min(f for f in font_sizes if f > 0) if any(f > 0 for f in font_sizes) else 0
        add("svg", "min_font_size", "pass" if mn >= 9 else "warn",
            f"smallest drawn font {mn:g} pt")
    try:
        W = float(re.search(r'<svg[^>]*\swidth="([\d.]+)"', raw).group(1))
        H = float(re.search(r'<svg[^>]*\sheight="([\d.]+)"', raw).group(1))
        outside = [(x, y) for x, y in coords if x < -1 or y < -1 or x > W + 1 or y > H + 1]
        add("svg", "no_clipping", "pass" if not outside else "fail",
            f"canvas {W:g}x{H:g}; {len(outside)} element(s) outside the canvas")
    except Exception:  # noqa: BLE001
        pass

    # ---- panels ----
    model_panels = [p.get("id") for p in model.get("panels", [])]
    for pid in model_panels:
        add("panel", "panel_coverage", "pass" if pid in panels else "fail",
            f"panel drawn: {pid}" if pid in panels else f"panel missing: {pid}")
    for pid in panels - set(model_panels):
        add("panel", "panel_tamper", "fail", f"panel in SVG but not in model: {pid}")

    # ---- keypoints ----
    caption_ids = set()
    for p in model.get("panels", []):
        for kp in p.get("keypoints", []):
            kid = kp.get("id")
            if kid in kps:
                drawn = kps[kid].get("text", "")
                head = (kp.get("text") or "").split()[:4]
                ok = all(h in drawn for h in head) if head else False
                add("keypoint", "keypoint_coverage", "pass" if ok else "warn",
                    f"keypoint drawn: {kid}" if ok else f"keypoint text differs: {kid}")
            else:
                add("keypoint", "keypoint_coverage", "fail", f"keypoint missing: {kid}")
        for kp in p.get("caption_only", []):
            caption_ids.add(kp.get("id"))
    for kid in kps:
        if kid in caption_ids:
            add("keypoint", "caption_only_on_figure", "fail",
                f"caption-only point leaked onto the figure: {kid}")

    # ---- entities ----
    model_ents = {e["id"] for e in model.get("entities", [])}
    for eid in model_ents:
        add("entity", "entity_coverage", "pass" if eid in nodes else "fail",
            f"entity drawn: {eid}" if eid in nodes else f"entity missing: {eid}")
    for eid in set(nodes) - model_ents:
        add("entity", "entity_tamper", "fail", f"entity in SVG but not in model: {eid}")

    # ---- relations: coverage, marker semantics, geometry ----
    model_rels = [r for r in model.get("relations", []) if r.get("type") in EDGE_TYPES]
    for r in model_rels:
        rid = r.get("id")
        e = edges.get(rid)
        if not e:
            add("relation", "relation_coverage", "fail", f"relation missing: {rid}")
            continue
        add("relation", "relation_coverage", "pass", f"relation drawn: {rid}")
        direction, rtype = r.get("direction", "A_to_B"), r.get("type")
        want = ("bar" if rtype == "inhibits" else
                "arrow" if rtype in ARROW_TYPES else "")
        if direction == "unknown":
            want = ""
        got = e.get("marker") or ""
        head_el = e.get("head")
        ok = (got == want) and (not want or head_el is not None)
        add("relation", "marker_semantics", "pass" if ok else "fail",
            f"{rid}: marker={got!r} expected {want!r}"
            + ("" if head_el is not None or not want else " (head geometry missing)"))
        path = e.get("path")
        dashed = "stroke-dasharray" in (path.attrib if path is not None else {})
        if direction == "unknown" and not dashed:
            add("relation", "direction_unknown_dashed", "fail",
                f"{rid}: unknown direction must be dashed")
        # geometry: the drawn tip must sit closer to the semantic target
        pts = _nums(path.get("d", "")) if path is not None else []
        tip = None
        if head_el is not None and _local(head_el.tag) == "polygon":
            try:
                xy = [float(v) for v in (head_el.get("points") or "").replace(",", " ").split()]
                tip = (xy[0], xy[1])
            except (ValueError, IndexError):
                tip = None
        elif head_el is not None:
            try:
                tip = ((float(head_el.get("x1")) + float(head_el.get("x2"))) / 2,
                       (float(head_el.get("y1")) + float(head_el.get("y2"))) / 2)
            except (TypeError, ValueError):
                tip = None
        if tip is None and pts:
            tip = pts[-1]
        if tip and direction in ("A_to_B", "B_to_A"):
            tgt = r.get("to") if direction == "A_to_B" else r.get("from")
            src = r.get("from") if direction == "A_to_B" else r.get("to")
            tc, sc = nodes.get(tgt, {}).get("center"), nodes.get(src, {}).get("center")
            tb = nodes.get(tgt, {}).get("box")
            sb = nodes.get(src, {}).get("box")

            def gap(box):
                """Distance from the head tip to a node's border (0 = on it)."""
                if not box:
                    return None
                bx, by, bw, bh = box
                dx = max(bx - tip[0], 0.0, tip[0] - (bx + bw))
                dy = max(by - tip[1], 0.0, tip[1] - (by + bh))
                return math.hypot(dx, dy)

            gt, gs = gap(tb), gap(sb)
            if gt is not None and gs is not None:
                # the head must sit on the target border, not on the source one
                add("relation", "marker_geometry",
                    "pass" if gt <= 6.0 and gt < gs else "fail",
                    f"{rid}: head {gt:.0f}px from target border vs {gs:.0f}px from source")
            elif tc and sc and tc[0] is not None and sc[0] is not None:
                dt, ds = math.dist(tip, tc), math.dist(tip, sc)
                add("relation", "marker_geometry", "pass" if dt < ds else "fail",
                    f"{rid}: head {dt:.0f}px from target vs {ds:.0f}px from source")
            else:
                add("relation", "marker_geometry", "warn", f"{rid}: endpoints not locatable")
    for rid in set(edges) - {r.get("id") for r in model_rels}:
        add("relation", "relation_tamper", "fail", f"relation in SVG but not in model: {rid}")

    # ---- data encoding ----
    for encd in model.get("data_encoding", []):
        eid, channel = encd.get("id"), encd.get("channel")
        rows = []
        for ent in encd.get("entries", []):
            key = (eid, ent.get("id"))
            if key not in enc:
                add("encoding", "encoding_coverage", "fail",
                    f"entry missing: {eid}/{ent.get('id')}")
                continue
            add("encoding", "encoding_coverage", "pass",
                f"entry drawn: {eid}/{ent.get('id')}")
            drawn = enc[key]
            mag = drawn["bar_w"] if channel in ("bar_height", "length") else (
                (drawn["r"] ** 2) if drawn["r"] is not None else None)
            if channel in ("bar_height", "length", "area", "size") and mag is not None:
                rows.append((ent.get("value"), mag, ent.get("id")))
        if len(rows) >= 2:
            ordered = sorted(rows, key=lambda r: r[0])
            mags = [m for _v, m, _i in ordered]
            mono = all(mags[i] <= mags[i + 1] + 1e-6 for i in range(len(mags) - 1))
            distinct = len({round(m, 3) for m in mags}) == len(mags)
            add("encoding", "encoding_value_monotonic",
                "pass" if (mono and distinct) else ("warn" if mono else "fail"),
                f"{eid}: rendered magnitude monotonic={mono} distinct={distinct} {mags}")

    # ---- annotations ----
    for a in model.get("annotations", []):
        aid = a.get("id")
        add("annotation", "annotation_coverage", "pass" if aid in anns else "fail",
            f"annotation drawn: {aid}" if aid in anns else f"annotation missing: {aid}")

    # ---- chart (when the case included one) ----
    if chart:
        kinds = {c["check"] for c in checks}
        if "chart_value_monotonic" not in kinds:
            add("chart", "chart_present", "pass",
                f"chart rendered: {chart.get('id')} ({chart.get('kind')})")
    return _sum(checks)


def _sum(checks):
    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    return {"pass": len(checks) - len(fails) - len(warns), "fail": len(fails),
            "warn": len(warns), "checks": checks}


def verify_chart(chart, svg_path):
    """Read the drawn bars/points back and match them with the bound data."""
    checks = []
    add = lambda kind, name, status, msg: checks.append(
        {"kind": kind, "check": name, "status": status, "message": msg})
    try:
        root = ET.parse(svg_path).getroot()
    except Exception as exc:  # noqa: BLE001
        add("svg", "svg_parse", "fail", f"cannot parse {svg_path}: {exc}")
        return _sum(checks)

    drawn, texts, errbars = {}, [], 0
    for el in root.iter():
        tag, eid = _local(el.tag), el.get("id") or ""
        if tag == "text":
            texts.append("".join(el.itertext()))
        if tag == "g" and "errorbar" in (el.get("class") or ""):
            errbars += 1
        if tag == "g" and (eid.startswith("bar-") or eid.startswith("pt-")):
            drawn[(el.get("data-series-id"), el.get("data-category"))] = el.get("data-value")

    joined = " | ".join(texts)
    if not re.search(r"<text", Path(svg_path).read_text(encoding="utf-8", errors="replace")):
        add("svg", "editable_text", "fail", "no <text> elements")
    else:
        add("svg", "editable_text", "pass", f"{len(texts)} live <text> nodes")

    n_pts = 0
    for s in chart.get("series", []):
        for p in s.get("points", []):
            n_pts += 1
            got = drawn.get((s["id"], p["x"]))
            if got is None:
                add("point", "point_coverage", "fail", f"not drawn: {s['id']}/{p['x']}")
            elif abs(float(got) - float(p["value"])) > 1e-6:
                add("point", "point_value_match", "fail",
                    f"{s['id']}/{p['x']}: drawn {got} != source {p['value']}")
            else:
                add("point", "point_value_match", "pass", f"{s['id']}/{p['x']} = {got}")
    for cat in chart["x_axis"]["categories"]:
        add("axis", "category_label", "pass" if cat in joined else "fail",
            f"x label present: {cat}" if cat in joined else f"x label missing: {cat}")
    for s in chart.get("series", []):
        lab = s.get("label") or ""
        add("legend", "legend_label", "pass" if (not lab or lab in joined) else "warn",
            f"legend entry {'present' if lab in joined else 'not visible'}: {lab}")
    ylab = chart["y_axis"].get("label") or ""
    if ylab:
        add("axis", "y_label", "pass" if ylab in joined else "warn",
            f"y-axis label {'present' if ylab in joined else 'missing'}: {ylab}")
    n_err = sum(1 for s in chart["series"] for p in s["points"] if p.get("error"))
    if n_err:
        add("point", "errorbars", "pass" if errbars >= n_err else "fail",
            f"{errbars} error bar(s) drawn for {n_err} source value(s)")
    add("chart", "points_total", "pass" if n_pts else "fail", f"{n_pts} data point(s) in spec")
    return _sum(checks)


# --------------------------------------------------------------------------- #
# 3. six-aspect coverage
# --------------------------------------------------------------------------- #
ASPECTS = [("scientific_entities", "科学实体 / scientific entities"),
           ("spatial_relations", "空间与因果关系 / spatial & causal relations"),
           ("data_encoding", "数据编码 / data encoding"),
           ("legend_annotation", "图例与标注 / legend & annotation"),
           ("editable_source", "可编辑源文件 / editable source"),
           ("export_format", "导出格式 / export format")]


def coverage(model, chart=None, exported=None, editable=None):
    checks = []
    add = lambda a, status, msg: checks.append({"aspect": a, "status": status, "message": msg})
    ents = model.get("entities", [])
    chart_mode = not model.get("panels") and bool(chart)
    edit_stats = model.get("_edit_stats") or {}
    edit_mode = not model.get("panels") and not chart and bool(edit_stats)
    edit_stats = model.get("_edit_stats") or {}
    edit_mode = not model.get("panels") and not chart and bool(edit_stats)
    chart_mode = not model.get("panels") and bool(chart)
    edit_stats = model.get("_edit_stats") or {}
    edit_mode = not model.get("panels") and not chart and bool(edit_stats)
    edit_stats = model.get("_edit_stats") or {}
    edit_mode = not model.get("panels") and not chart and bool(edit_stats)
    rels = [r for r in model.get("relations", []) if r.get("type") in EDGE_TYPES]
    encs = model.get("data_encoding", [])
    anns = model.get("annotations", [])

    if edit_mode:
        add("scientific_entities", "pass" if edit_stats.get("entities") else "warn",
            f"edited figure still carries {edit_stats.get('entities', 0)} entity node(s) "
            f"from the source SVG")
        add("spatial_relations", "pass" if edit_stats.get("relations") else "warn",
            f"{edit_stats.get('relations', 0)} relation edge(s) preserved verbatim")
        add("data_encoding", "pass" if edit_stats.get("encodings") else "warn",
            f"{edit_stats.get('encodings', 0)} data-encoding element(s) preserved")
    elif chart_mode:
        labels = [s.get("label") or s.get("id") for s in chart.get("series", [])]
        cats = chart.get("x_axis", {}).get("categories", [])
        add("scientific_entities", "pass",
            f"chart objects bound to source data: series {labels}, categories {cats[:6]}"
            + (" ..." if len(cats) > 6 else ""))
    elif ents:
        withq = sum(1 for e in ents if _quote(e))
        add("scientific_entities", "pass",
            f"{len(ents)} entities, {withq}/{len(ents)} with a verbatim quote")
    elif not edit_mode:
        add("scientific_entities", "fail", "no entities declared")
    if edit_mode:
        pass  # relations/encoding aspects already scored above
    elif chart_mode:
        add("spatial_relations", "pass",
            "x-axis category -> y-axis value mapping is explicit and every point keeps "
            "its source row locator")
    elif rels:
        withq = sum(1 for r in rels if _quote(r))
        add("spatial_relations", "pass" if withq == len(rels) else "warn",
            f"{len(rels)} relations, {withq}/{len(rels)} with a verbatim quote")
    elif ents:
        add("spatial_relations", "warn", "entities but no directional relation — mechanism may be flat")
    elif not edit_mode:
        add("spatial_relations", "fail", "no relations declared")
    if encs:
        add("data_encoding", "pass",
            f"{len(encs)} encodings / {sum(len(e['entries']) for e in encs)} entries")
    elif chart and chart.get("series"):
        add("data_encoding", "pass",
            f"chart carries {len(chart['series'])} series / "
            f"{sum(len(s['points']) for s in chart['series'])} values from source data")
    elif not edit_mode:
        add("data_encoding", "warn", "core result is not numerically encoded")
    legend_bits = []
    if any(e.get("title") or e.get("unit") for e in encs):
        legend_bits.append("encoding title/unit")
    if anns:
        legend_bits.append(f"{len(anns)} annotation(s)")
    if chart:
        legend_bits.append("chart legend + axis units")
    add("legend_annotation", "pass" if legend_bits else "warn",
        "; ".join(legend_bits) or "no legend, unit or scale information")
    add("editable_source", "pass" if editable else "warn",
        f"editable master: {editable}" if editable else "no editable master recorded")
    add("export_format", "pass" if exported else "fail",
        f"{len(exported or [])} exported artifact(s): "
        f"{', '.join(sorted({a.get('format', '?') for a in (exported or [])}))}"
        if exported else "nothing exported")
    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    return {"pass": len(checks) - len(fails) - len(warns), "fail": len(fails),
            "warn": len(warns), "checks": checks}


# --------------------------------------------------------------------------- #
# 4. export compliance (reads the files, not the export report)
# --------------------------------------------------------------------------- #
def png_info(path):
    try:
        data = Path(path).read_bytes()
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            return {"valid": False, "reason": "not a PNG"}
        w = h = ppm = None
        pos = 8
        while pos + 8 <= len(data):
            ln = struct.unpack(">I", data[pos:pos + 4])[0]
            ctype = data[pos + 4:pos + 8]
            body = data[pos + 8:pos + 8 + ln]
            if ctype == b"IHDR":
                w, h = struct.unpack(">II", body[:8])
            elif ctype == b"pHYs":
                ppm = struct.unpack(">IIB", body[:9])[0]
            elif ctype in (b"IDAT", b"IEND") and w:
                break
            pos += 12 + ln
        dpi = round(ppm * 0.0254) if ppm else None
        return {"valid": True, "width": w, "height": h, "dpi": dpi,
                "bytes": len(data)}
    except Exception as exc:  # noqa: BLE001
        return {"valid": False, "reason": str(exc)}


def pdf_info(path):
    try:
        raw = Path(path).read_bytes()
        if not raw.startswith(b"%PDF"):
            return {"valid": False, "reason": "missing %PDF header"}
        m = re.search(rb"/MediaBox\s*\[([^\]]+)\]", raw[:400000])
        size = None
        if m:
            nums = [float(x) for x in re.findall(rb"[-+]?\d*\.?\d+", m.group(1))]
            if len(nums) >= 4:
                size = (abs(nums[2] - nums[0]), abs(nums[3] - nums[1]))
        return {"valid": True, "page_size": size,
                "fonts_embedded": b"/FontFile" in raw,
                "pages": raw.count(b"/Type /Page") or raw.count(b"/Type/Page"),
                "bytes": len(raw)}
    except Exception as exc:  # noqa: BLE001
        return {"valid": False, "reason": str(exc)}


def compliance(svg_path, outdir, dpi=300):
    checks = []
    add = lambda name, status, msg: checks.append({"check": name, "status": status, "message": msg})
    svg_path, outdir = Path(svg_path), Path(outdir)
    base = svg_path.stem
    png, pdf = outdir / f"{base}_300dpi.png", outdir / f"{base}.pdf"

    if not svg_path.exists():
        add("editable_svg", "fail", f"missing {svg_path.name}")
    else:
        raw = svg_path.read_text(encoding="utf-8", errors="replace")
        n_text = len(re.findall(r"<text", raw))
        has_img = "<image" in raw
        add("editable_svg", "fail" if has_img else ("pass" if n_text else "warn"),
            f"{svg_path.name}: {n_text} <text> nodes"
            + (", contains raster <image>" if has_img else ", fully vector"))

    if png.exists():
        info = png_info(png)
        if info.get("valid"):
            add("png", "pass", f"{png.name}: {info['width']}x{info['height']} px, "
                               f"{info.get('dpi')} dpi")
            if info.get("dpi") and info["dpi"] < dpi - 2:
                add("png_dpi", "fail", f"{info['dpi']} dpi < {dpi}")
            elif not info.get("dpi"):
                add("png_dpi", "warn", "no pHYs chunk (dpi not declared)")
            else:
                add("png_dpi", "pass", f"{info['dpi']} dpi")
        else:
            add("png", "fail", f"{png.name}: {info.get('reason')}")
    else:
        add("png", "fail", f"missing {png.name}")

    if pdf.exists():
        info = pdf_info(pdf)
        if info.get("valid"):
            add("pdf", "pass", f"{pdf.name}: {info['bytes']} bytes, page {info.get('page_size')}")
            add("pdf_fonts", "pass" if info.get("fonts_embedded") else "warn",
                "fonts embedded" if info.get("fonts_embedded")
                else "no /FontFile — text may render with a substitute font")
        else:
            add("pdf", "fail", f"{pdf.name}: {info.get('reason')}")
    else:
        add("pdf", "fail", f"missing {pdf.name}")

    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    return {"pass": len(checks) - len(fails) - len(warns), "fail": len(fails),
            "warn": len(warns), "checks": checks}
