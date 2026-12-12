#!/usr/bin/env python3
"""Render a single-page graphical abstract from a figure model (model.json).

A graphical abstract is NOT a generic illustration: it compresses the research
question, method, core results and conclusion into ONE page with a fixed
reading order (question -> method -> results -> conclusion). This renderer
draws that page as a layered, traceable SVG:

  - panels            question / method / results / conclusion, stacked in
                      reading order with flow arrows between them
  - keypoints         the verbatim "要点" that must be on the figure, each
                      traceable to the source sentence (caption-only points
                      are NOT drawn — they are reported, never mixed in)
  - entities/relations the mechanism or workflow inside a panel (node boxes +
                      semantically-correct edges: bar=inhibit, triangle=activate,
                      dashed=indirect/unknown)
  - data_encoding     values mapped to a visual channel (colour / bar length /
                      area) with a legend that is bijective with the data
  - annotations       scale bars and condition labels (units kept verbatim)

Every drawn element carries data-evidence-quote/-locator/-source so a reviewer
can recover the exact source sentence. The SVG is the editable master source;
nothing is clipped — the canvas grows when content needs room.

Exit codes: 0 ok, 1 model/usage error, 2 could not load symbols.
"""
import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYMBOLS_PATH = HERE.parent / "symbols" / "symbols.json"

INK = "#1f2937"
BG = "#ffffff"
PANEL_FILL = "#f8fafc"
PANEL_STROKE = "#94a3b8"
NODE_FONT = 13
TYPE_FONT = 10
TITLE_FONT = 15
PANEL_TITLE_FONT = 15
KEYPOINT_FONT = 13
LEGEND_FONT = 11
LINE_HEIGHT = 18
PAD_X = 12
PAD_Y = 9
TYPE_GAP = 15
NODE_GAP_X = 40
KEYPOINT_GAP = 8
SECTION_GAP = 14
PANEL_PAD = 16
PANEL_GAP = 34
MARGIN = 40
MAX_LINE_CHARS = 22
TITLE_MAX_CHARS = 56
MIN_NODE_W = 70
MIN_NODE_H = 30

EDGE_TYPES = {"activates", "inhibits", "binds", "modifies", "transports",
              "indirect", "precedes"}
ARROW_TYPES = {"activates", "modifies", "transports", "indirect", "precedes"}
DIRECTED = {"activates", "inhibits", "modifies", "transports", "indirect", "precedes"}


def load_symbols():
    try:
        return json.loads(SYMBOLS_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot load {SYMBOLS_PATH}: {exc}", file=sys.stderr)
        sys.exit(2)


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def sanitize_id(s):
    return re.sub(r"[^A-Za-z0-9_\-]", "_", str(s))


def wrap_text(text, max_chars):
    text = str(text)
    if not text:
        return [""]
    words = text.split()
    if not words:
        return [text]
    lines = []
    cur = ""
    for w in words:
        while len(w) > max_chars:
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(w[:max_chars])
            w = w[max_chars:]
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w) if cur else w
    if cur:
        lines.append(cur)
    return lines or [""]


def color_for_type(etype, palette):
    if not palette:
        return "#e2e8f0"
    h = hashlib.md5(str(etype).encode("utf-8")).digest()
    idx = h[0] % len(palette)
    return palette[idx]


def node_size(entity):
    label_lines = wrap_text(entity.get("label", ""), MAX_LINE_CHARS)
    n_lines = max(1, len(label_lines))
    longest = max(len(ln) for ln in label_lines)
    w = max(MIN_NODE_W, 2 * PAD_X + longest * (NODE_FONT * 0.62))
    etype = entity.get("type") or ""
    if etype:
        type_w = 2 * PAD_X + len(etype) * (TYPE_FONT * 0.60)
        w = max(w, type_w)
    h = 2 * PAD_Y + n_lines * LINE_HEIGHT
    if etype:
        h += TYPE_GAP
    h = max(MIN_NODE_H, h)
    return w, h, label_lines


def draw_marker_defs():
    return (
        '<marker id="mk-arrow" viewBox="0 0 10 10" refX="9.5" refY="5" '
        'markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
        f'<path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker>\n'
        '<marker id="mk-bar" viewBox="0 0 10 10" refX="8.5" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto">'
        f'<path d="M8.5,0 L8.5,10" stroke="{INK}" stroke-width="2.6"/></marker>\n'
        '<marker id="mk-dot" viewBox="0 0 10 10" refX="5" refY="5" '
        'markerWidth="6" markerHeight="6" orient="auto">'
        f'<circle cx="5" cy="5" r="3" fill="{INK}"/></marker>'
    )


def point_in_rect(px, py, cx, cy, w, h):
    return abs(px - cx) <= w / 2 + 1e-6 and abs(py - cy) <= h / 2 + 1e-6


def trim_segment_to_rect(cx, cy, w, h, x1, y1, x2, y2):
    xmin, xmax = cx - w / 2, cx + w / 2
    ymin, ymax = cy - h / 2, cy + h / 2
    t0, t1 = 0.0, 1.0
    dx, dy = x2 - x1, y2 - y1
    p = [-dx, dx, -dy, dy]
    q = [x1 - xmin, xmax - x1, y1 - ymin, ymax - y1]
    for i in range(4):
        if abs(p[i]) < 1e-9:
            if q[i] < 0:
                return None
        else:
            t = q[i] / p[i]
            if p[i] < 0:
                if t > t1:
                    return None
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    return None
                if t < t1:
                    t1 = t
    if t1 <= t0:
        return None
    return (x1 + t0 * dx, y1 + t0 * dy, x1 + t1 * dx, y1 + t1 * dy)


def trim_quad(p0, ctrl, p2, src_rect, dst_rect):
    N = 96

    def pt(t):
        u = 1 - t
        return (u * u * p0[0] + 2 * u * t * ctrl[0] + t * t * p2[0],
                u * u * p0[1] + 2 * u * t * ctrl[1] + t * t * p2[1])

    pts = [pt(i / N) for i in range(N + 1)]
    start = pts[0]
    for p in pts:
        if not point_in_rect(p[0], p[1], *src_rect):
            start = p
            break
    end = pts[-1]
    prev = end
    for p in pts:
        if point_in_rect(p[0], p[1], *dst_rect):
            end = p
            break
        prev = p
    if point_in_rect(end[0], end[1], *dst_rect) and prev is not None:
        end = prev
    return start, end


def evidence_attrs(ev):
    ev = ev or {}
    return (f'data-evidence-quote="{esc(ev.get("quote", ""))}" '
            f'data-evidence-locator="{esc(ev.get("locator", ""))}" '
            f'data-evidence-source="{esc(ev.get("source", ""))}"')


def keypoints_height(keypoints):
    h = 0
    for kp in keypoints:
        lines = wrap_text(kp.get("text", ""), int(MAX_LINE_CHARS * 1.6))
        h += len(lines) * LINE_HEIGHT + KEYPOINT_GAP
    return h


def entities_height(ents, sizes):
    return max((sizes[e["id"]][1] for e in ents), default=0) + 8 if ents else 0


def enc_scale(enc):
    """Return (baseline, max_magnitude) for a data encoding.

    Length/area channels encode the magnitude of each value against a true
    zero (or an explicitly declared baseline). Using (value - min)/range would
    collapse the smallest value to a zero-length bar, which misrepresents the
    data — so the scale is value / max_abs_value by default.
    """
    entries = enc.get("entries", [])
    vals = [ent.get("value") for ent in entries if isinstance(ent.get("value"), (int, float))]
    baseline = enc.get("baseline", 0)
    if not isinstance(baseline, (int, float)):
        baseline = 0
    mag = max((abs(v - baseline) for v in vals), default=0.0)
    return baseline, (mag if mag > 0 else 1.0)


def enc_frac(value, baseline, maxmag):
    if not isinstance(value, (int, float)):
        return 0.5
    frac = (value - baseline) / maxmag
    return max(0.0, min(1.0, frac))


def enc_entry_row_height(channel, value, baseline, maxmag):
    if channel in ("area", "size"):
        r = max(4.0, math.sqrt(max(enc_frac(value, baseline, maxmag), 0.0)) * 22 + 3.0)
        return max(24.0, 2 * r + 8)
    return 24.0


def data_encoding_height(enc):
    channel = enc.get("channel", "color")
    baseline, maxmag = enc_scale(enc)
    h = 20 if enc.get("title") else 0
    for ent in enc.get("entries", []):
        h += enc_entry_row_height(channel, ent.get("value"), baseline, maxmag)
    return h


def annotations_height(anns):
    return len(anns) * 26


def render_entities_row(ents, sizes, x_start, y_center):
    boxes = {}
    cursor = x_start
    for e in ents:
        w, h, _ = sizes[e["id"]]
        cx = cursor + w / 2
        boxes[e["id"]] = (cx, y_center, w, h)
        cursor += w + NODE_GAP_X
    return boxes


def render_edge(sx, sy, sw, sh, tx, ty, tw, th):
    src_rect = (sx, sy, sw, sh)
    dst_rect = (tx, ty, tw, th)
    dx, dy = tx - sx, ty - sy
    if abs(dx) >= abs(dy):
        clip_s = trim_segment_to_rect(sx, sy, sw, sh, sx, sy, tx, ty)
        x1, y1 = clip_s[2], clip_s[3] if clip_s else (sx, sy)
        clip_t = trim_segment_to_rect(tx, ty, tw, th, sx, sy, tx, ty)
        x2, y2 = clip_t[0], clip_t[1] if clip_t else (tx, ty)
        return (f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}",
                f"{x1:.1f},{y1:.1f},{x2:.1f},{y2:.1f}")
    ctrl = ((sx + tx) / 2 + (60 if dx >= 0 else -60), (sy + ty) / 2)
    start, end = trim_quad((sx, sy), ctrl, (tx, ty),
                           (sx, sy, sw + 8, sh + 8), (tx, ty, tw, th))
    return (f"M {start[0]:.1f} {start[1]:.1f} Q {ctrl[0]:.1f} {ctrl[1]:.1f} "
            f"{end[0]:.1f} {end[1]:.1f}",
            f"{start[0]:.1f},{start[1]:.1f},{end[0]:.1f},{end[1]:.1f}")


def render_data_encoding(enc, palette, x, y, width):
    parts = []
    channel = enc.get("channel", "color")
    title = enc.get("title", "")
    unit = enc.get("unit", "")
    entries = enc.get("entries", [])
    eid = enc.get("id", "")
    y0 = y

    baseline, maxmag = enc_scale(enc)
    plot_w = max(120.0, width - 40)

    if title:
        parts.append(f'<text class="enc-title" x="{x:.1f}" y="{y + 13:.1f}" '
                     f'font-size="{LEGEND_FONT}" font-weight="bold" fill="{INK}" '
                     f'data-encoding-id="{esc(eid)}">{esc(title)}</text>')
        y += 20

    for ent in entries:
        label = ent.get("label", "")
        value = ent.get("value")
        value_label = ent.get("value_label")
        color = ent.get("color") or palette[0]
        disp = value_label if value_label is not None else (
            f"{value}" + (f" {unit}" if unit else "") if isinstance(value, (int, float)) else "")
        row_h = enc_entry_row_height(channel, value, baseline, maxmag)
        ev = evidence_attrs(ent.get("evidence"))
        tid = ent.get("id") or f"{eid}_{label}"
        parts.append(f'<g class="enc-entry" id="enc-{sanitize_id(tid)}" '
                     f'data-encoding-id="{esc(eid)}" data-entry-id="{esc(tid)}" '
                     f'data-label="{esc(label)}" data-value="{esc(str(value))}" '
                     f'data-value-label="{esc(str(disp))}" data-channel="{esc(channel)}" {ev}>')
        if channel == "color":
            parts.append(f'<rect x="{x:.1f}" y="{y - 10:.1f}" width="14" height="14" '
                         f'fill="{esc(color)}" stroke="{INK}" stroke-width="1"/>')
            parts.append(f'<text class="enc-label" x="{x + 20:.1f}" y="{y + 2:.1f}" '
                         f'font-size="{LEGEND_FONT}" fill="{INK}">{esc(label)}'
                         + (f' — {esc(disp)}' if disp else '') + '</text>')
            y += row_h
        elif channel in ("bar_height", "length"):
            frac = enc_frac(value, baseline, maxmag)
            bar_w = max(4.0, frac * plot_w)
            parts.append(f'<text class="enc-label" x="{x - 6:.1f}" y="{y + 2:.1f}" '
                         f'font-size="{LEGEND_FONT}" fill="{INK}" text-anchor="end">'
                         f'{esc(label)}</text>')
            parts.append(f'<rect x="{x + 4:.1f}" y="{y - 10:.1f}" width="{bar_w:.1f}" '
                         f'height="14" fill="{esc(color)}" stroke="{INK}" stroke-width="0.6"/>')
            parts.append(f'<text class="enc-value" x="{x + 4 + bar_w + 6:.1f}" y="{y + 2:.1f}" '
                         f'font-size="{LEGEND_FONT}" fill="{INK}">{esc(disp)}</text>')
            y += row_h
        else:
            frac = enc_frac(value, baseline, maxmag)
            r = max(4.0, math.sqrt(max(frac, 0.0)) * 22 + 3.0)
            parts.append(f'<circle cx="{x + 10:.1f}" cy="{y - 2:.1f}" r="{r:.1f}" '
                         f'fill="{esc(color)}" stroke="{INK}" stroke-width="0.8"/>')
            parts.append(f'<text class="enc-label" x="{x + 10 + r + 8:.1f}" y="{y + 2:.1f}" '
                         f'font-size="{LEGEND_FONT}" fill="{INK}">{esc(label)}'
                         + (f' — {esc(disp)}' if disp else '') + '</text>')
            y += row_h
        parts.append('</g>')

    return parts, y - y0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("-o", "--out", default="figure.svg")
    ap.add_argument("--report", default="layout.json")
    args = ap.parse_args(argv)

    symbols = load_symbols()
    rel_syms = symbols.get("relation_types", {})
    palette = symbols.get("palette", [])

    try:
        model = json.loads(Path(args.model).read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read model {args.model}: {exc}", file=sys.stderr)
        return 1

    entities = model.get("entities", [])
    relations = model.get("relations", [])
    panels = model.get("panels", [])
    encodings = model.get("data_encoding", [])
    annotations = model.get("annotations", [])
    reading_order = model.get("reading_order")
    warnings = []

    # ---- resolve panel order ----
    if reading_order:
        panel_by_id = {p.get("id"): p for p in panels}
        ordered = [panel_by_id[oid] for oid in reading_order if oid in panel_by_id]
        ordered += [p for p in panels if p.get("id") not in reading_order]
        panels = ordered
    elif not panels and (entities or relations):
        panels = [{"id": "mechanism", "title": model.get("title") or "Mechanism",
                   "keypoints": []}]
    else:
        panels = list(panels)

    panel_id_set = {p.get("id") for p in panels}

    # ---- assign to panels ----
    def assign(items, default_panel):
        buckets = {pid: [] for pid in panel_id_set}
        loose = []
        for it in items:
            pid = it.get("panel")
            if pid in panel_id_set:
                buckets[pid].append(it)
            elif pid is None and default_panel in panel_id_set:
                buckets[default_panel].append(it)
            else:
                loose.append(it)
        return buckets, loose

    entity_buckets, loose_entities = assign(entities, "mechanism")
    loose_relations = [r for r in relations if r.get("panel") is not None
                       and r.get("panel") not in panel_id_set]
    encoding_buckets, loose_encodings = assign(encodings, "results")
    annotation_buckets, loose_annotations = assign(annotations, "results")
    if loose_entities:
        warnings.append(f"entities_not_placed: {[e.get('id') for e in loose_entities]}")
    if loose_encodings:
        warnings.append(f"encodings_not_placed: {[e.get('id') for e in loose_encodings]}")

    # ---- sizes ----
    sizes = {}
    for e in entities:
        sizes[e["id"]] = node_size(e)

    canvas_w = int(model.get("canvas_width") or 1200)
    content_w = canvas_w - 2 * MARGIN

    title = model.get("title")
    fig_label = model.get("figure_label")
    title_lines = wrap_text(title or "", TITLE_MAX_CHARS)
    title_h = (TITLE_FONT + 8) * len(title_lines)
    if fig_label:
        title_h += TITLE_FONT + 4

    # ---- layout pass: compute exact section offsets per panel ----
    y_cursor = MARGIN + title_h + 10
    panel_layouts = []
    for p in panels:
        pid = p.get("id")
        keypoints = p.get("keypoints", [])
        ents = entity_buckets.get(pid, [])
        encs = encoding_buckets.get(pid, [])
        anns = annotation_buckets.get(pid, [])

        header_h = PANEL_TITLE_FONT + 10
        body_y = y_cursor + header_h + PANEL_PAD

        kp_h = keypoints_height(keypoints)
        ent_h = entities_height(ents, sizes)
        # data encoding start_y and total height
        enc_y = body_y + (kp_h + SECTION_GAP if kp_h else 0) + (ent_h + SECTION_GAP if ent_h else 0)
        enc_total = 0
        for enc in encs:
            enc_total += data_encoding_height(enc) + 8
        ann_y = enc_y + enc_total

        # entity row center
        ent_cy = body_y + (kp_h + SECTION_GAP if kp_h else 0) + (max(sizes[e["id"]][1] for e in ents) / 2 if ents else 0)

        body_h = 0
        if kp_h:
            body_h += kp_h + SECTION_GAP
        if ent_h:
            body_h += ent_h + SECTION_GAP
        body_h += enc_total
        if anns:
            body_h += annotations_height(anns) + SECTION_GAP

        panel_h = header_h + PANEL_PAD + max(body_h, 24) + PANEL_PAD

        panel_layouts.append({
            "panel": p, "y": y_cursor, "h": panel_h, "header_h": header_h,
            "body_y": body_y, "kp_h": kp_h, "ent_h": ent_h, "ent_cy": ent_cy,
            "enc_y": enc_y, "encs": encs, "ann_y": ann_y, "anns": anns,
            "keypoints": keypoints, "entities": ents,
        })
        y_cursor += panel_h + PANEL_GAP

    canvas_h = int(y_cursor - PANEL_GAP + MARGIN)
    if canvas_h > 1400:
        warnings.append(f"canvas_expanded: {canvas_w}x{canvas_h}")

    # ---- emit SVG ----
    parts = []
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas_w}" '
                 f'height="{canvas_h}" viewBox="0 0 {canvas_w} {canvas_h}" '
                 f'font-family="Arial, Helvetica, sans-serif">')
    parts.append('<defs>')
    parts.append(draw_marker_defs())
    parts.append('</defs>')
    parts.append(f'<rect class="canvas-bg" x="0" y="0" width="{canvas_w}" '
                 f'height="{canvas_h}" fill="{BG}"/>')

    # title (wrapped)
    ty = MARGIN
    if fig_label:
        parts.append(f'<text class="figure-label" x="{MARGIN}" y="{ty + TITLE_FONT}" '
                     f'font-size="{TITLE_FONT}" font-weight="bold" fill="{INK}">'
                     f'{esc(fig_label)}</text>')
        ty += TITLE_FONT + 4
    for li, ln in enumerate(title_lines):
        parts.append(f'<text class="figure-title" x="{MARGIN}" y="{ty + TITLE_FONT + li*(TITLE_FONT+8)}" '
                     f'font-size="{TITLE_FONT}" font-weight="bold" fill="{INK}">'
                     f'{esc(ln)}</text>')

    # ---- panels ----
    parts.append('<g class="layer" id="layer-panels">')
    for pl in panel_layouts:
        p = pl["panel"]
        pid = p.get("id")
        y = pl["y"]
        h = pl["h"]
        parts.append(f'<g class="panel" id="panel-{sanitize_id(pid)}" '
                     f'data-panel-id="{esc(pid)}">')
        parts.append(f'<rect x="{MARGIN}" y="{y:.1f}" width="{content_w}" '
                     f'height="{h:.1f}" rx="10" fill="{PANEL_FILL}" '
                     f'stroke="{PANEL_STROKE}" stroke-width="1.6"/>')
        parts.append(f'<text class="panel-title" x="{MARGIN + PANEL_PAD}" '
                     f'y="{y + PANEL_TITLE_FONT:.1f}" font-size="{PANEL_TITLE_FONT}" '
                     f'font-weight="bold" fill="{INK}">{esc(p.get("title", ""))}</text>')
        parts.append('</g>')
    parts.append('</g>')

    # ---- flow arrows ----
    parts.append('<g class="layer" id="layer-flow">')
    for i in range(len(panel_layouts) - 1):
        cur = panel_layouts[i]
        nxt = panel_layouts[i + 1]
        ax = MARGIN + content_w - 60
        y1 = cur["y"] + cur["h"]
        y2 = nxt["y"]
        parts.append(f'<line class="flow-arrow" x1="{ax}" y1="{y1:.1f}" x2="{ax}" '
                     f'y2="{y2 - 8:.1f}" stroke="{INK}" stroke-width="2.2" '
                     f'marker-end="url(#mk-arrow)"/>')
    parts.append('</g>')

    # ---- nodes ----
    all_node_boxes = {}
    parts.append('<g class="layer" id="layer-nodes">')
    for pl in panel_layouts:
        pid = pl["panel"].get("id")
        ents = pl["entities"]
        if not ents:
            continue
        boxes = render_entities_row(ents, sizes, MARGIN + PANEL_PAD, pl["ent_cy"])
        for e in ents:
            eid = e["id"]
            all_node_boxes[eid] = boxes[eid]
            cx, cy, w, h = boxes[eid]
            _, _, lines = sizes[eid]
            ev = e.get("evidence") or {}
            fill = e.get("color") or color_for_type(e.get("type", ""), palette)
            attrs = (f'data-entity-id="{esc(eid)}" data-label="{esc(e.get("label", ""))}" '
                     f'data-type="{esc(e.get("type", ""))}" data-panel="{esc(pid)}" '
                     f'data-cx="{cx:.1f}" data-cy="{cy:.1f}" data-w="{w:.1f}" data-h="{h:.1f}" '
                     + evidence_attrs(ev))
            parts.append(f'<g class="node" id="node-{sanitize_id(eid)}" {attrs}>')
            parts.append(f'<rect x="{cx - w/2:.1f}" y="{cy - h/2:.1f}" width="{w:.1f}" '
                         f'height="{h:.1f}" rx="6" fill="{fill}" stroke="{INK}" '
                         f'stroke-width="1.5"/>')
            text_block_h = len(lines) * LINE_HEIGHT
            start_y = cy - text_block_h / 2 + LINE_HEIGHT - 4
            if e.get("type"):
                start_y -= TYPE_GAP / 2
            for li, ln in enumerate(lines):
                parts.append(f'<text class="node-label" x="{cx:.1f}" y="{start_y + li*LINE_HEIGHT:.1f}" '
                             f'font-size="{NODE_FONT}" fill="{INK}" text-anchor="middle">'
                             f'{esc(ln)}</text>')
            if e.get("type"):
                tyy = cy + text_block_h / 2 + TYPE_GAP / 2 + 2
                parts.append(f'<text class="node-type" x="{cx:.1f}" y="{tyy:.1f}" '
                             f'font-size="{TYPE_FONT}" fill="#4b5563" text-anchor="middle" '
                             f'font-style="italic">{esc(e["type"])}</text>')
            parts.append('</g>')
    parts.append('</g>')

    # ---- edges ----
    parts.append('<g class="layer" id="layer-edges">')
    for r in relations:
        rtype = r.get("type")
        if rtype not in EDGE_TYPES:
            continue
        frm, to = r.get("from"), r.get("to")
        direction = r.get("direction", "A_to_B")
        if direction == "A_to_B":
            src_id, dst_id = frm, to
        elif direction == "B_to_A":
            src_id, dst_id = to, frm
        else:
            src_id, dst_id = frm, to

        src_box = all_node_boxes.get(src_id)
        dst_box = all_node_boxes.get(dst_id)
        if not src_box or not dst_box:
            warnings.append(f"edge_endpoint_missing: {r.get('id')} ({src_id} -> {dst_id})")
            continue

        sym = rel_syms.get(rtype, {})
        line_style = sym.get("line", "solid")
        if r.get("direct") is False:
            line_style = "dashed"
        if direction == "unknown":
            line_style = "dashed"
        dash = ' stroke-dasharray="7 5"' if line_style == "dashed" else ""

        marker_end = ""
        marker_start = ""
        if direction == "unknown":
            pass
        elif rtype == "inhibits":
            marker_end = ' marker-end="url(#mk-bar)"'
        elif rtype in ARROW_TYPES:
            marker_end = ' marker-end="url(#mk-arrow)"'
            if direction == "bidirectional":
                marker_start = ' marker-start="url(#mk-arrow)"'

        sx, sy, sw, sh = src_box
        tx, ty, tw, th = dst_box
        path_d, axis = render_edge(sx, sy, sw, sh, tx, ty, tw, th)

        ev = r.get("evidence") or {}
        label = r.get("label") or sym.get("default_label", "")
        if direction == "unknown":
            label = label or "?"
        attrs = (f'data-relation-id="{esc(r.get("id", ""))}" data-from="{esc(frm)}" '
                 f'data-to="{esc(to)}" data-type="{esc(rtype)}" '
                 f'data-direction="{esc(direction)}" data-axis="{esc(axis)}" '
                 + evidence_attrs(ev))
        parts.append(f'<g class="edge" id="edge-{sanitize_id(r.get("id", ""))}" {attrs}>')
        parts.append(f'<path class="edge-path" d="{path_d}" fill="none" stroke="{INK}" '
                     f'stroke-width="2"{dash}{marker_end}{marker_start}/>')
        parts.append(f'<path class="edge-axis" data-role="edge-axis" d="{path_d}" '
                     f'fill="none" stroke="none"/>')
        if label:
            lx, ly = (sx + tx) / 2, (sy + ty) / 2 - 8
            if " Q " in path_d:
                lx, ly = (sx + tx) / 2, (sy + ty) / 2 - 20
            parts.append(f'<text class="edge-label" x="{lx:.1f}" y="{ly:.1f}" '
                         f'font-size="{LEGEND_FONT}" fill="{INK}" text-anchor="middle">'
                         f'{esc(label)}</text>')
        parts.append('</g>')
    parts.append('</g>')

    # ---- keypoints ----
    parts.append('<g class="layer" id="layer-keypoints">')
    for pl in panel_layouts:
        pid = pl["panel"].get("id")
        y = pl["body_y"]
        for kp in pl["keypoints"]:
            kp_id = kp.get("id") or f"{pid}_kp"
            lines = wrap_text(kp.get("text", ""), int(MAX_LINE_CHARS * 1.6))
            ev = evidence_attrs(kp.get("evidence"))
            parts.append(f'<g class="keypoint" id="kp-{sanitize_id(kp_id)}" '
                         f'data-keypoint-id="{esc(kp_id)}" data-panel="{esc(pid)}" {ev}>')
            parts.append(f'<circle cx="{MARGIN + PANEL_PAD + 4:.1f}" cy="{y - 5:.1f}" r="2.6" '
                         f'fill="{INK}"/>')
            for li, ln in enumerate(lines):
                parts.append(f'<text class="keypoint-text" x="{MARGIN + PANEL_PAD + 14:.1f}" '
                             f'y="{y + li * LINE_HEIGHT:.1f}" font-size="{KEYPOINT_FONT}" '
                             f'fill="{INK}">{esc(ln)}</text>')
            parts.append('</g>')
            y += len(lines) * LINE_HEIGHT + KEYPOINT_GAP
    parts.append('</g>')

    # ---- data encoding ----
    parts.append('<g class="layer" id="layer-encoding">')
    for pl in panel_layouts:
        y = pl["enc_y"]
        for enc in pl["encs"]:
            enc_parts, enc_h = render_data_encoding(enc, palette, MARGIN + PANEL_PAD, y + 6,
                                                    content_w - 2 * PANEL_PAD)
            parts.extend(enc_parts)
            y += enc_h + 8
    parts.append('</g>')

    # ---- annotations ----
    parts.append('<g class="layer" id="layer-annotations">')
    for pl in panel_layouts:
        pid = pl["panel"].get("id")
        y = pl["ann_y"]
        for a in pl["anns"]:
            aid = a.get("id") or f"{pid}_ann"
            ev = evidence_attrs(a.get("evidence"))
            kind = a.get("kind")
            parts.append(f'<g class="annotation" id="ann-{sanitize_id(aid)}" '
                         f'data-annotation-id="{esc(aid)}" data-panel="{esc(pid)}" '
                         f'data-kind="{esc(kind)}" {ev}>')
            if kind == "scale_bar":
                length = float(a.get("length", 80))
                parts.append(f'<line x1="{MARGIN + PANEL_PAD:.1f}" y1="{y + 4:.1f}" '
                             f'x2="{MARGIN + PANEL_PAD + length:.1f}" y2="{y + 4:.1f}" '
                             f'stroke="{INK}" stroke-width="2.5"/>')
                parts.append(f'<line x1="{MARGIN + PANEL_PAD:.1f}" y1="{y - 2:.1f}" '
                             f'x2="{MARGIN + PANEL_PAD:.1f}" y2="{y + 10:.1f}" '
                             f'stroke="{INK}" stroke-width="1.5"/>')
                parts.append(f'<line x1="{MARGIN + PANEL_PAD + length:.1f}" y1="{y - 2:.1f}" '
                             f'x2="{MARGIN + PANEL_PAD + length:.1f}" y2="{y + 10:.1f}" '
                             f'stroke="{INK}" stroke-width="1.5"/>')
                parts.append(f'<text class="annotation-label" x="{MARGIN + PANEL_PAD + length/2:.1f}" '
                             f'y="{y + 20:.1f}" font-size="{LEGEND_FONT}" fill="{INK}" '
                             f'text-anchor="middle">{esc(a.get("label", ""))}</text>')
            else:
                parts.append(f'<text class="annotation-label" x="{MARGIN + PANEL_PAD:.1f}" '
                             f'y="{y + 4:.1f}" font-size="{LEGEND_FONT}" fill="{INK}" '
                             f'font-style="italic">{esc(a.get("text", ""))}</text>')
            parts.append('</g>')
            y += 26
    parts.append('</g>')

    # ---- legend ----
    drawn_types = sorted({r.get("type") for r in relations if r.get("type") in EDGE_TYPES})
    if drawn_types:
        names = {
            "activates": "activates / promotes",
            "inhibits": "inhibits / represses",
            "binds": "binds (non-directional)",
            "modifies": "modifies",
            "transports": "transports",
            "indirect": "indirect / inferred",
            "precedes": "precedes (sequence)",
        }
        cx = MARGIN
        ly = canvas_h - 16
        parts.append('<g class="layer" id="layer-legend">')
        for t in drawn_types:
            label = names.get(t, t)
            text_w = len(label) * LEGEND_FONT * 0.6 + 46
            if t == "inhibits":
                parts.append(f'<line x1="{cx}" y1="{ly}" x2="{cx+28}" y2="{ly}" '
                             f'stroke="{INK}" stroke-width="2" marker-end="url(#mk-bar)"/>')
            elif t in ARROW_TYPES:
                dash = ' stroke-dasharray="7 5"' if rel_syms.get(t, {}).get("line") == "dashed" else ""
                parts.append(f'<line x1="{cx}" y1="{ly}" x2="{cx+28}" y2="{ly}" '
                             f'stroke="{INK}" stroke-width="2"{dash} marker-end="url(#mk-arrow)"/>')
            else:
                parts.append(f'<line x1="{cx}" y1="{ly}" x2="{cx+28}" y2="{ly}" '
                             f'stroke="{INK}" stroke-width="2"/>')
            parts.append(f'<text x="{cx+32}" y="{ly+4}" font-size="{LEGEND_FONT}" '
                         f'fill="{INK}">{esc(label)}</text>')
            cx += text_w
        parts.append('</g>')

    parts.append('</svg>')
    svg = "\n".join(parts)

    Path(args.out).write_text(svg, encoding="utf-8")
    report = {
        "canvas": {"width": canvas_w, "height": canvas_h},
        "panels": [{"id": pl["panel"].get("id"), "y": pl["y"], "h": pl["h"]}
                   for pl in panel_layouts],
        "nodes": {k: {"cx": round(v[0], 1), "cy": round(v[1], 1),
                      "w": round(v[2], 1), "h": round(v[3], 1)}
                  for k, v in all_node_boxes.items()},
        "warnings": warnings,
    }
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    for w in warnings:
        print(f"WARN  {w}")
    print(f"rendered: {args.out} canvas={canvas_w}x{canvas_h} "
          f"panels={len(panel_layouts)} nodes={len(all_node_boxes)} "
          f"edges={len([r for r in relations if r.get('type') in EDGE_TYPES])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
