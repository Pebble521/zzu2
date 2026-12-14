#!/usr/bin/env python3
"""Renderers: layered, traceable SVG for (a) the Q/M/R/C graphical abstract and
(b) a data chart bound to real source data, plus (c) source-preserving edits.

Design rules that matter for the rubric:

* geometry is explicit, never delegated to SVG markers — arrowheads and
  inhibition bars are drawn as ordinary polygons/lines, so every consumer
  (cairosvg, MuPDF, Inkscape, PowerPoint's importer) shows the same direction;
* nothing is clipped — the canvas grows vertically, and node rows wrap;
* every semantic element carries data-* attributes with the verbatim quote,
  locator and source id, so the figure is self-describing and editable;
* text stays real <text> (no raster, no outlines).
"""
import math
import re
from collections import defaultdict, deque

INK = "#1f2937"
BG = "#ffffff"
PANEL_FILL = "#f8fafc"
PANEL_STROKE = "#94a3b8"
MUTED = "#4b5563"
GRID = "#e5e7eb"

NODE_FONT = 13
TYPE_FONT = 10
TITLE_FONT = 16
PANEL_TITLE_FONT = 15
KEYPOINT_FONT = 13
LEGEND_FONT = 11
LINE_H = 17
PAD_X = 12
PAD_Y = 9
TYPE_GAP = 14
NODE_GAP_X = 26
NODE_GAP_Y = 30
KP_GAP = 6
SECTION_GAP = 12
ARC_H = 30          # band above a node row reserved for edges that jump a node
ISO_GAP = 16        # gap between the connected chain and the notes below it
ISO_CAPTION_H = 16  # room for the small "named only" caption
ARC_LIFT = 16       # clearance of the innermost arc above the node row
ARC_STEP = 14       # extra clearance per additional nested arc lane
HOP_PX = 5.0        # half-width of the break where one detour crosses another
PANEL_PAD = 16
PANEL_GAP = 30
MARGIN = 40
KP_WRAP = 92
EDGE_TYPES = {"activates", "inhibits", "binds", "modifies", "transports",
              "indirect", "precedes", "split", "merge", "recycle",
              "contains", "parallels"}
ARROW_TYPES = {"activates", "modifies", "transports", "indirect", "precedes",
               "split", "merge", "recycle"}
DIRECTED = {"activates", "inhibits", "modifies", "transports", "indirect", "precedes",
            "split", "merge", "recycle"}


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def sanitize_id(s):
    return re.sub(r"[^A-Za-z0-9_\-]", "_", str(s)) or "x"


def wrap_text(text, max_chars):
    text = str(text or "")
    if not text:
        return [""]
    words = text.split()
    lines, cur = [], ""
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


def ev_attrs(ev):
    ev = ev or {}
    return (f'data-evidence-quote="{esc(ev.get("quote", ""))}" '
            f'data-evidence-locator="{esc(ev.get("locator", ""))}" '
            f'data-evidence-source="{esc(ev.get("source", ""))}"'
            + (f' data-evidence-inferred="true"' if ev.get("inferred") else "")
            + (f' data-evidence-basis="{esc(ev.get("basis", ""))}"' if ev.get("basis") else ""))


# --------------------------------------------------------------------------- #
# node sizing / layout
# --------------------------------------------------------------------------- #
def pick_fill(entity, palette, type_palette):
    """Same role word -> same fill colour, across figures and runs."""
    if entity.get("color"):
        return entity["color"]
    etype = (entity.get("type") or "").strip().lower()
    for key, color in (type_palette or {}).items():
        if key and key in etype:
            return color
    seed = sum(ord(c) for c in (etype or entity.get("id", "")))
    return palette[seed % len(palette)]


def node_size(entity):
    lines = wrap_text(entity.get("label", ""), 20)
    longest = max(len(x) for x in lines)
    w = max(74.0, 2 * PAD_X + longest * NODE_FONT * 0.60)
    etype = entity.get("type") or ""
    if etype:
        w = max(w, 2 * PAD_X + len(etype) * TYPE_FONT * 0.58)
    h = 2 * PAD_Y + len(lines) * LINE_H + (TYPE_GAP if etype else 0)
    return w, max(34.0, h), lines


def rank_entities(entities, relations):
    """Order nodes so an edge usually joins neighbours in the row.

    A longest-path rank alone is not enough: an entity with no relation keeps
    rank 0 and lands *between* two linked partners, so the edge runs behind its
    box and the picture reads as a false pathway. Walking the relation graph and
    appending the isolated entities last removes that artefact.
    """
    ids = [e["id"] for e in entities]
    by_id = {e["id"]: e for e in entities}
    adj = {i: [] for i in ids}
    indeg = {i: 0 for i in ids}
    for r in relations:
        frm, to, d = r.get("from"), r.get("to"), r.get("direction", "A_to_B")
        if frm not in adj or to not in adj:
            continue
        if r.get("type") not in DIRECTED or d == "unknown":
            adj[frm].append(to)          # undirected: touching either end
            adj[to].append(frm)
            continue
        if d == "B_to_A":
            frm, to = to, frm
        elif d != "A_to_B":
            adj[frm].append(to)
            adj[to].append(frm)
            continue
        adj[frm].append(to)
        indeg[to] += 1

    order, seen = [], set()

    def walk(start):
        queue = [start]
        while queue:
            cur = queue.pop(0)
            if cur in seen:
                continue
            seen.add(cur)
            order.append(cur)
            queue.extend(nb for nb in adj[cur] if nb not in seen)

    for i in ids:                     # sources first, then anything reachable
        if indeg[i] == 0 and adj[i]:
            walk(i)
    for i in ids:                     # cycles, then relation-less entities
        if i not in seen:
            walk(i)
    return [by_id[i] for i in order if i in by_id]


def layout_nodes(entities, sizes, x0, y0, avail_w):
    """Place nodes in ranked rows, wrapping when a row exceeds avail_w."""
    ordered = entities  # caller passes an already-ranked list
    rows, cur, cur_w = [], [], 0.0
    for e in ordered:
        w = sizes[e["id"]][0]
        if cur and cur_w + w > avail_w:
            rows.append(cur)
            cur, cur_w = [], 0.0
        cur.append(e)
        cur_w += w + NODE_GAP_X
    if cur:
        rows.append(cur)
    boxes = {}
    y = y0
    for row in rows:
        row_w = sum(sizes[e["id"]][0] for e in row) + NODE_GAP_X * (len(row) - 1)
        h = max(sizes[e["id"]][1] for e in row)
        x = x0 + max(0.0, (avail_w - row_w) / 2)
        cy = y + h / 2
        for e in row:
            w, hh, _ = sizes[e["id"]]
            boxes[e["id"]] = (x + w / 2, cy, w, hh)
            x += w + NODE_GAP_X
        y += h + NODE_GAP_Y
    return boxes, (y - NODE_GAP_Y - y0 if rows else 0.0)


def _skipped_boxes(boxes, a, b):
    """Nodes sitting between two same-row boxes: an edge over them would be read
    as passing *through* an unrelated entity, so it is routed above the row."""
    if a not in boxes or b not in boxes:
        return []
    ax, ay, aw, ah = boxes[a]
    bx, by, bw, bh = boxes[b]
    if abs(ay - by) > 6:
        return []
    lo, hi = min(ax, bx), max(ax, bx)
    return [k for k, (cx, cy, cw, ch) in boxes.items()
            if k not in (a, b) and abs(cy - ay) < 6 and lo < cx < hi]


def _arc_lanes(boxes, relations):
    """Assign every edge that has to jump a node its own lane.

    Two detours at the same height braid over each other, which reads as a
    connection between the wrong pair. The wider jump takes the outer lane, so
    nested detours stay nested instead of crossing.

    Returns (lanes, band, risers): `lanes` maps relation id to lane index
    (0 = outermost), `band` is the vertical room the lanes need above the row,
    and `risers` gives the x where each detour leaves its source and enters its
    target, so the horizontal runs can break at those crossings.
    """
    arcs = []
    for r in relations:
        frm, to = r.get("from"), r.get("to")
        if r.get("direction", "A_to_B") == "B_to_A":
            frm, to = to, frm
        if not _skipped_boxes(boxes, frm, to):
            continue
        span = abs(boxes[frm][0] - boxes[to][0])
        arcs.append((span, r.get("id") or f"{frm}->{to}",
                     boxes[frm][0], boxes[to][0]))
    arcs.sort(key=lambda x: -x[0])          # widest first => outer lane
    lanes = {rid: i for i, (_span, rid, _a, _b) in enumerate(arcs)}
    risers = {rid: (a, b) for _span, rid, a, b in arcs}
    band = ARC_LIFT + ARC_STEP * max(0, len(arcs) - 1) + 14 if arcs else 0.0
    return lanes, band, risers


def _arc_lift(n_lanes, lane):
    """Vertical clearance for a lane: the widest jump sits highest."""
    return ARC_LIFT + ARC_STEP * max(0, n_lanes - 1 - lane)


# --------------------------------------------------------------------------- #
# edge geometry
# --------------------------------------------------------------------------- #
def _clip_halfplane(cx, cy, w, h, x1, y1, x2, y2):
    xmin, xmax = cx - w / 2, cx + w / 2
    ymin, ymax = cy - h / 2, cy + h / 2
    t0, t1 = 0.0, 1.0
    dx, dy = x2 - x1, y2 - y1
    for p, q in ((-dx, x1 - xmin), (dx, xmax - x1), (-dy, y1 - ymin), (dy, ymax - y1)):
        if abs(p) < 1e-9:
            if q < 0:
                return None
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return None
                t0 = max(t0, t)
            else:
                if t < t0:
                    return None
                t1 = min(t1, t)
    if t1 <= t0:
        return None
    return (x1 + t0 * dx, y1 + t0 * dy, x1 + t1 * dx, y1 + t1 * dy)


def edge_path(src, dst, inset=0.0):
    """Return (path_d, tip, tip_direction) clipped to the node borders.

    `inset` pulls the tip back along the path, so an inhibition bar sits just
    clear of the target box instead of merging with its border.
    """
    sx, sy, sw, sh = src
    tx, ty, tw, th = dst
    if abs(ty - sy) < 6:
        a = _clip_halfplane(sx, sy, sw, sh, sx, sy, tx, ty)
        b = _clip_halfplane(tx, ty, tw, th, sx, sy, tx, ty)
        x1, y1 = (a[2], a[3]) if a else (sx, sy)
        x2, y2 = (b[0], b[1]) if b else (tx, ty)
        ang = math.atan2(y2 - y1, x2 - x1)
        if inset:
            x2, y2 = x2 - inset * math.cos(ang), y2 - inset * math.sin(ang)
        return f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}", (x2, y2), ang
    # vertical / diagonal: single quadratic bow
    mx, my = (sx + tx) / 2, (sy + ty) / 2
    ctrl = (mx + (28 if tx >= sx else -28), my)
    a = _clip_halfplane(sx, sy, sw + 6, sh + 6, sx, sy, ctrl[0], ctrl[1])
    b = _clip_halfplane(tx, ty, tw + 2, th + 2, ctrl[0], ctrl[1], tx, ty)
    x1, y1 = (a[2], a[3]) if a else (sx, sy)
    x2, y2 = (b[0], b[1]) if b else (tx, ty)
    if b:
        x2, y2 = b[0], b[1]
    ang = math.atan2(ty - ctrl[1], tx - ctrl[0])
    if inset:
        x2, y2 = x2 - inset * math.cos(ang), y2 - inset * math.sin(ang)
    d = (f"M {x1:.1f} {y1:.1f} Q {ctrl[0]:.1f} {ctrl[1]:.1f} {x2:.1f} {y2:.1f}")
    return d, (x2, y2), ang


def head_geometry(tip, ang, kind, size=9.0, color=INK):
    """Explicit arrowhead polygon / inhibition bar (no SVG markers)."""
    if kind == "arrow":
        b1 = (tip[0] - size * math.cos(ang - 0.42), tip[1] - size * math.sin(ang - 0.42))
        b2 = (tip[0] - size * math.cos(ang + 0.42), tip[1] - size * math.sin(ang + 0.42))
        pts = f"{tip[0]:.1f},{tip[1]:.1f} {b1[0]:.1f},{b1[1]:.1f} {b2[0]:.1f},{b2[1]:.1f}"
        return f'<polygon class="edge-head" data-marker="arrow" points="{pts}" fill="{color}"/>'
    if kind == "bar":
        px, py = -math.sin(ang), math.cos(ang)
        h = 6.0
        p1 = (tip[0] - px * h, tip[1] - py * h)
        p2 = (tip[0] + px * h, tip[1] + py * h)
        return (f'<line class="edge-bar" data-marker="bar" x1="{p1[0]:.1f}" y1="{p1[1]:.1f}" '
                f'x2="{p2[0]:.1f}" y2="{p2[1]:.1f}" stroke="{color}" stroke-width="2.6"/>')
    return ""


def node_shape_element(x, y, w, h, shape, fill, ink=INK):
    """Node body as one SVG element; the geometry stays on the same bbox."""
    if shape == "ellipse":
        return (f'<ellipse class="node-shape" cx="{x + w / 2:.1f}" cy="{y + h / 2:.1f}" '
                f'rx="{w / 2:.1f}" ry="{h / 2:.1f}" fill="{fill}" stroke="{ink}" stroke-width="1.4"/>')
    if shape == "diamond":
        cx, cy = x + w / 2, y + h / 2
        pts = f"{cx:.1f},{y:.1f} {x + w:.1f},{cy:.1f} {cx:.1f},{y + h:.1f} {x:.1f},{cy:.1f}"
        return (f'<polygon class="node-shape" points="{pts}" fill="{fill}" stroke="{ink}" stroke-width="1.4"/>')
    if shape == "hexagon":
        cx, cy = x + w / 2, y + h / 2
        d = w * 0.22
        pts = (f"{x + d:.1f},{y:.1f} {x + w - d:.1f},{y:.1f} {x + w:.1f},{cy:.1f} "
               f"{x + w - d:.1f},{y + h:.1f} {x + d:.1f},{y + h:.1f} {x:.1f},{cy:.1f}")
        return (f'<polygon class="node-shape" points="{pts}" fill="{fill}" stroke="{ink}" stroke-width="1.4"/>')
    if shape == "parallelogram":
        d = min(14.0, h * 0.5)
        pts = (f"{x + d:.1f},{y:.1f} {x + w:.1f},{y:.1f} "
               f"{x + w - d:.1f},{y + h:.1f} {x:.1f},{y + h:.1f}")
        return (f'<polygon class="node-shape" points="{pts}" fill="{fill}" stroke="{ink}" stroke-width="1.4"/>')
    rx = 16 if shape == "rounded" else 6
    return (f'<rect class="node-shape" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" '
            f'height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{ink}" stroke-width="1.4"/>')


# --------------------------------------------------------------------------- #
# abstract renderer
# --------------------------------------------------------------------------- #
def _enc_scale(enc):
    vals = [e["value"] for e in enc.get("entries", []) if isinstance(e.get("value"), (int, float))]
    baseline = enc.get("baseline", 0) or 0
    mag = max((abs(v - baseline) for v in vals), default=0.0) or 1.0
    return baseline, mag


def _enc_row_h(channel, value, baseline, mag):
    if channel in ("area", "size"):
        r = max(4.0, math.sqrt(max(0.0, min(1.0, (value - baseline) / mag))) * 20 + 3)
        return max(26.0, 2 * r + 10)
    return 25.0


def _kp_height(keypoints):
    return sum(len(wrap_text(k.get("text", ""), KP_WRAP)) * LINE_H + KP_GAP
               for k in keypoints)


def _enc_height(enc):
    channel = enc.get("channel", "color")
    baseline, mag = _enc_scale(enc)
    h = 22.0 if enc.get("title") else 0.0
    for e in enc.get("entries", []):
        h += _enc_row_h(channel, e.get("value") or 0, baseline, mag)
    return h


def render_abstract(model, palette, out_path, report_path=None, type_palette=None,
                    entity_shapes=None):
    entities = model.get("entities", [])
    relations = model.get("relations", [])
    shape_by_role = entity_shapes or {}
    used_shapes = {}
    for e in entities:
        role = (e.get("type") or "").strip().lower()
        shp = shape_by_role.get(role, shape_by_role.get("_default", "rect"))
        used_shapes.setdefault(shp, set()).add(role or "node")
    # step numbers over precedes chains (rubric: steps numbered in text order)
    step_num = {}
    step_order = []
    try:
        succ = defaultdict(list)
        pred_cnt = defaultdict(int)
        chain_nodes = set()
        for r in relations:
            if r.get("type") == "precedes" and r.get("from") and r.get("to"):
                succ[r["from"]].append(r["to"])
                pred_cnt[r["to"]] += 1
                chain_nodes.update((r["from"], r["to"]))
        if chain_nodes:
            q = deque(sorted(n for n in chain_nodes if pred_cnt[n] == 0))
            order = []
            while q:
                n = q.popleft()
                order.append(n)
                for m in sorted(succ[n]):
                    pred_cnt[m] -= 1
                    if pred_cnt[m] == 0:
                        q.append(m)
            if len(order) == len(chain_nodes):
                step_num = {n: i + 1 for i, n in enumerate(order)}
                step_order = order
    except Exception:
        step_num = {}
        step_order = []
    # stage band: explicit stages, else one stage per precedes step
    stages = model.get("stages") or []
    if not stages and step_order:
        id2label = {e["id"]: e.get("label") or e["id"] for e in entities}
        stages = [{"id": f"stage{i}", "label": id2label.get(nid, nid),
                   "entities": [nid]} for i, nid in enumerate(step_order, 1)]
    panels = model.get("panels", [])
    encodings = model.get("data_encoding", [])
    annotations = model.get("annotations", [])
    warnings = []

    panel_by_id = {p["id"]: p for p in panels}
    order = [pid for pid in (model.get("reading_order") or []) if pid in panel_by_id]
    order += [p["id"] for p in panels if p["id"] not in order]
    panels = [panel_by_id[pid] for pid in order]

    def bucket(items, default):
        out = {p["id"]: [] for p in panels}
        loose = []
        for it in items:
            pid = it.get("panel")
            if pid in out:
                out[pid].append(it)
            elif default in out:
                out[default].append(it)
            else:
                loose.append(it)
        return out, loose

    ent_b, loose_e = bucket(entities, panels[0]["id"] if panels else "mechanism")
    enc_b, loose_x = bucket(encodings, "results" if "results" in panel_by_id else panels[-1]["id"])
    ann_b, _ = bucket(annotations, "results" if "results" in panel_by_id else panels[-1]["id"])
    if loose_e:
        warnings.append(f"entities_not_placed: {[e['id'] for e in loose_e]}")
    if loose_x:
        warnings.append(f"encodings_not_placed: {[e['id'] for e in loose_x]}")

    sizes = {e["id"]: node_size(e) for e in entities}
    canvas_w = int(model.get("canvas_width") or 1200)
    content_w = canvas_w - 2 * MARGIN

    title = model.get("title") or ""
    label = model.get("figure_label") or ""
    title_lines = wrap_text(title, 62) if title else []
    head_h = (TITLE_FONT + 8) * len(title_lines) + (TITLE_FONT + 6 if label else 0)

    # ---- pass 1: measure every panel ----
    layouts = []
    y = MARGIN + head_h + 12
    for p in panels:
        pid = p["id"]
        kps = p.get("keypoints", [])
        ents = ent_b.get(pid, [])
        encs = enc_b.get(pid, [])
        anns = ann_b.get(pid, [])
        header_h = PANEL_TITLE_FONT + 12
        body_y = y + header_h + PANEL_PAD

        kp_h = _kp_height(kps)
        nodes_y = body_y + (kp_h + SECTION_GAP if kp_h else 0)
        ranked = rank_entities(ents, relations)
        nodes_h = 0.0
        boxes = {}
        iso_y, iso_ids = None, []
        x0 = MARGIN + PANEL_PAD
        avail = content_w - 2 * PANEL_PAD
        if ranked:
            touched = {r.get("from") for r in relations} | {r.get("to") for r in relations}
            linked = [e for e in ranked if e["id"] in touched]
            isolated = [e for e in ranked if e["id"] not in touched]
            if linked:
                boxes, h1 = layout_nodes(linked, sizes, x0, nodes_y, avail)
                _lanes, arc, _risers = _arc_lanes(boxes, relations)
                if arc:      # re-lay the row lower, leaving the arcs their own band
                    boxes, h1 = layout_nodes(linked, sizes, x0, nodes_y + arc, avail)
                    h1 += arc
                if isolated:
                    # a lone box in the chain reads as a step in the pathway;
                    # keep it, but say plainly that no relation was drawn for it
                    iso_ids = [e["id"] for e in isolated]
                    iso_y = nodes_y + h1 + ISO_GAP + ISO_CAPTION_H
                    boxes2, h2 = layout_nodes(isolated, sizes, x0, iso_y, avail)
                    boxes.update(boxes2)
                    nodes_h = h1 + ISO_GAP + ISO_CAPTION_H + h2
                else:
                    nodes_h = h1
            else:
                boxes, nodes_h = layout_nodes(ranked, sizes, x0, nodes_y, avail)
        enc_h = sum(_enc_height(e) + 8 for e in encs)
        ann_h = 26.0 * len(anns)

        sections = [v for v in (kp_h, nodes_h, enc_h, ann_h) if v > 0]
        body_h = sum(sections) + SECTION_GAP * max(0, len(sections) - 1)

        # absolute offsets, computed from the same numbers used to draw
        off = body_y
        kp_y = off
        if kp_h:
            off += kp_h + (SECTION_GAP if (nodes_h or enc_h or ann_h) else 0)
        if nodes_h:
            off += nodes_h + (SECTION_GAP if (enc_h or ann_h) else 0)
        enc_y = off
        if enc_h:
            off += enc_h + (SECTION_GAP if ann_h else 0)
        ann_y = off

        panel_h = header_h + PANEL_PAD + max(body_h, 22) + PANEL_PAD
        layouts.append({"panel": p, "y": y, "h": panel_h, "header_h": header_h,
                        "kp_y": kp_y, "kp_h": kp_h, "nodes_y": nodes_y,
                        "nodes_h": nodes_h, "boxes": boxes, "enc_y": enc_y,
                        "ann_y": ann_y, "encs": encs, "anns": anns,
                        "keypoints": kps, "entities": ranked,
                        "iso_y": iso_y, "iso_ids": iso_ids})
        y += panel_h + PANEL_GAP

    canvas_h = int(y - PANEL_GAP + MARGIN + 34 + (20 if used_shapes else 0)
                   + (22 if stages else 0))  # + legend strip(s) + stage band

    # ---- pass 2: emit ----
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas_w}" '
           f'height="{canvas_h}" viewBox="0 0 {canvas_w} {canvas_h}" '
           f'font-family="Helvetica, Arial, sans-serif">',
           f'<title>{esc(title or "Graphical abstract")}</title>',
           f'<desc>Layered graphical abstract: panels Q/M/R/C, entities, relations, '
           f'data encoding. Every element carries data-evidence-* provenance.</desc>',
           f'<rect class="canvas-bg" x="0" y="0" width="{canvas_w}" height="{canvas_h}" fill="{BG}"/>']

    ty = MARGIN
    if label:
        out.append(f'<text class="figure-label" x="{MARGIN}" y="{ty + TITLE_FONT}" '
                   f'font-size="{TITLE_FONT}" font-weight="bold" fill="{INK}">{esc(label)}</text>')
        ty += TITLE_FONT + 6
    for i, ln in enumerate(title_lines):
        out.append(f'<text class="figure-title" x="{MARGIN}" y="{ty + TITLE_FONT + i * (TITLE_FONT + 8)}" '
                   f'font-size="{TITLE_FONT}" font-weight="bold" fill="{INK}">{esc(ln)}</text>')

    out.append('<g class="layer" id="layer-panels">')
    for pl in layouts:
        p = pl["panel"]
        out.append(f'<g class="panel" id="panel-{sanitize_id(p["id"])}" '
                   f'data-panel-id="{esc(p["id"])}" data-reading-index="{layouts.index(pl)+1}">')
        out.append(f'<rect x="{MARGIN}" y="{pl["y"]:.1f}" width="{content_w}" height="{pl["h"]:.1f}" '
                   f'rx="10" fill="{PANEL_FILL}" stroke="{PANEL_STROKE}" stroke-width="1.4"/>')
        idx = layouts.index(pl) + 1
        out.append(f'<circle class="panel-index" cx="{MARGIN + PANEL_PAD + 8:.1f}" '
                   f'cy="{pl["y"] + PANEL_TITLE_FONT - 5:.1f}" r="8.5" fill="{INK}"/>')
        out.append(f'<text class="panel-index-text" x="{MARGIN + PANEL_PAD + 8:.1f}" '
                   f'y="{pl["y"] + PANEL_TITLE_FONT - 1:.1f}" font-size="11" fill="{BG}" '
                   f'text-anchor="middle" font-weight="bold">{idx}</text>')
        out.append(f'<text class="panel-title" x="{MARGIN + PANEL_PAD + 24}" '
                   f'y="{pl["y"] + PANEL_TITLE_FONT:.1f}" font-size="{PANEL_TITLE_FONT}" '
                   f'font-weight="bold" fill="{INK}">{esc(p.get("title", ""))}</text>')
        if pl.get("iso_ids"):
            out.append(f'<text class="node-note" x="{MARGIN + PANEL_PAD}" '
                       f'y="{pl["iso_y"] - ISO_CAPTION_H + 2:.1f}" font-size="11" '
                       f'fill="{MUTED}" font-style="italic">'
                       f'named in the source; no relation drawn</text>')
        out.append('</g>')
    out.append('</g>')

    out.append('<g class="layer" id="layer-flow">')
    for i in range(len(layouts) - 1):
        cur, nxt = layouts[i], layouts[i + 1]
        ax = MARGIN + content_w - 34
        y1, y2 = cur["y"] + cur["h"], nxt["y"]
        out.append(f'<line class="flow-arrow" x1="{ax}" y1="{y1 + 2:.1f}" x2="{ax}" y2="{y2 - 9:.1f}" '
                   f'stroke="{INK}" stroke-width="2"/>')
        out.append(head_geometry((ax, y2 - 8), math.pi / 2, "arrow", 8))
    out.append('</g>')

    # ---- nodes ----
    out.append('<g class="layer" id="layer-nodes">')
    all_boxes = {}
    for pl in layouts:
        pid = pl["panel"]["id"]
        for e in pl["entities"]:
            cx, cy, w, h = pl["boxes"][e["id"]]
            all_boxes[e["id"]] = (cx, cy, w, h)
            _w, _h, lines = sizes[e["id"]]
            fill = pick_fill(e, palette, type_palette)
            shape = "rect"
            if entity_shapes:
                shape = entity_shapes.get((e.get("type") or "").strip().lower(),
                                          entity_shapes.get("_default", "rect"))
            out.append(f'<g class="node" id="node-{sanitize_id(e["id"])}" '
                       f'data-entity-id="{esc(e["id"])}" data-label="{esc(e.get("label", ""))}" '
                       f'data-type="{esc(e.get("type", ""))}" data-shape="{esc(shape)}" '
                       f'data-panel="{esc(pid)}" data-cx="{cx:.1f}" data-cy="{cy:.1f}" '
                       f'data-w="{w:.1f}" data-h="{h:.1f}" {ev_attrs(e.get("evidence"))}>')
            out.append(node_shape_element(cx - w / 2, cy - h / 2, w, h, shape, fill))
            if e["id"] in step_num:
                nx, ny = cx - w / 2 + 11, cy - h / 2 + 11
                out.append(f'<circle class="step-number" cx="{nx:.1f}" cy="{ny:.1f}" r="9" fill="{INK}"/>')
                out.append(f'<text class="step-number-text" x="{nx:.1f}" y="{ny + 3.5:.1f}" '
                           f'font-size="11" fill="{BG}" text-anchor="middle" font-weight="bold">'
                           f'{step_num[e["id"]]}</text>')
            block = len(lines) * LINE_H
            start_y = cy - block / 2 + LINE_H - 5
            if e.get("type"):
                start_y -= TYPE_GAP / 2
            for li, ln in enumerate(lines):
                out.append(f'<text class="node-label" x="{cx:.1f}" y="{start_y + li * LINE_H:.1f}" '
                           f'font-size="{NODE_FONT}" fill="{INK}" text-anchor="middle">{esc(ln)}</text>')
            if e.get("type"):
                out.append(f'<text class="node-type" x="{cx:.1f}" '
                           f'y="{cy + block / 2 + TYPE_GAP / 2 - 2:.1f}" font-size="{TYPE_FONT}" '
                           f'fill="{MUTED}" text-anchor="middle" font-style="italic">'
                           f'{esc(e["type"])}</text>')
            out.append('</g>')
    out.append('</g>')

    # ---- edges ----
    arc_lanes, _arc_band, arc_risers = _arc_lanes(all_boxes, relations)
    out.append('<g class="layer" id="layer-edges">')
    for r in relations:
        rtype = r.get("type")
        if rtype not in EDGE_TYPES:
            continue
        direction = r.get("direction", "A_to_B")
        frm, to = r.get("from"), r.get("to")
        src_id, dst_id = (to, frm) if direction == "B_to_A" else (frm, to)
        if src_id not in all_boxes or dst_id not in all_boxes:
            warnings.append(f"edge_endpoint_missing: {r.get('id')}")
            continue
        marker = ("arrow" if rtype in ARROW_TYPES else
                  "bar" if rtype == "inhibits" else "")
        if direction == "unknown":
            marker = ""
        ev = r.get("evidence") or {}
        inferred = bool(ev.get("inferred"))
        skip = _skipped_boxes(all_boxes, src_id, dst_id)
        if skip:
            # Orthogonal detour above the row, not a curve: two curves of similar
            # span braid over each other and readers pair up the wrong boxes.
            # Up out of the source, across in its own lane, down into the target
            # is unambiguous, and a bar on a vertical approach stays horizontal.
            sx0, sy0, _sw, sh = all_boxes[src_id]
            tx0, ty0, _tw, th = all_boxes[dst_id]
            lane = arc_lanes.get(r.get("id") or f"{frm}->{to}", 0)
            lane_y = min(sy0 - sh / 2, ty0 - th / 2) - _arc_lift(len(arc_lanes), lane)
            x1, y1 = sx0, sy0 - sh / 2
            x2, y2 = tx0, ty0 - th / 2
            end_y = y2 - 6.0 if marker == "bar" else y2
            # A crossing with no break reads as a junction, and a reader would
            # pair Wnt3a with the wrong box. Break the lower run around every
            # riser of a higher lane, the usual convention for "not connected".
            lo, hi = min(x1, x2), max(x1, x2)
            crossings = []
            for rid, other_lane in arc_lanes.items():
                if other_lane >= lane:
                    continue
                for cx in arc_risers.get(rid, ()):
                    if lo + 9 < cx < hi - 9 and all(abs(cx - c) > 2 * HOP_PX
                                                    for c in crossings):
                        crossings.append(cx)
            crossings.sort()
            segs, prev = [], x1
            for cx in crossings:
                segs.append((prev, cx - HOP_PX))
                prev = cx + HOP_PX
            segs.append((prev, x2))
            d = f"M {x1:.1f} {y1:.1f} L {x1:.1f} {lane_y:.1f}"
            for a, b in segs:
                d += f" M {a:.1f} {lane_y:.1f} L {b:.1f} {lane_y:.1f}"
            d += f" M {x2:.1f} {lane_y:.1f} L {x2:.1f} {end_y:.1f}"
            tip, ang = (x2, end_y), math.pi / 2
        else:
            d, tip, ang = edge_path(all_boxes[src_id], all_boxes[dst_id],
                                    inset=5.0 if marker == "bar" else 0.0)
        dashed = (direction == "unknown" or rtype in ("indirect", "recycle", "parallels")
                  or r.get("direct") is False or inferred)
        dash = (' stroke-dasharray="4 4"' if inferred else
                (' stroke-dasharray="7 5"' if dashed else ""))
        edge_ink = "#9ca3af" if inferred else INK
        label = r.get("label") or ""
        if direction == "unknown" and not label:
            label = "?"
        out.append(f'<g class="edge" id="edge-{sanitize_id(r.get("id", ""))}" '
                   f'data-relation-id="{esc(r.get("id", ""))}" data-from="{esc(frm)}" '
                   f'data-to="{esc(to)}" data-type="{esc(rtype)}" data-direction="{esc(direction)}" '
                   f'data-marker="{marker}" {ev_attrs(r.get("evidence"))}>')
        out.append(f'<path class="edge-path" d="{d}" fill="none" stroke="{edge_ink}" '
                   f'stroke-width="1.9"{dash}/>')
        if marker:
            out.append(head_geometry(tip, ang, marker))
        if direction == "bidirectional":
            s0 = all_boxes[src_id]
            t0 = all_boxes[dst_id]
            d2, tip2, ang2 = edge_path(t0, s0)
            out.append(head_geometry(tip2, ang2, "arrow"))
        if label:
            lx = (all_boxes[src_id][0] + all_boxes[dst_id][0]) / 2
            ly = (all_boxes[src_id][1] + all_boxes[dst_id][1]) / 2 - 9
            inside = any(abs(lx - b[0]) < b[2] / 2 + 6 and abs(ly - b[1]) < b[3] / 2 + 6
                         for b in all_boxes.values())
            if not inside:
                out.append(f'<text class="edge-label" x="{lx:.1f}" y="{ly:.1f}" '
                           f'font-size="{LEGEND_FONT}" fill="{INK}" text-anchor="middle">'
                           f'{esc(label)}</text>')
        out.append('</g>')
    out.append('</g>')

    # ---- keypoints ----
    out.append('<g class="layer" id="layer-keypoints">')
    for pl in layouts:
        pid = pl["panel"]["id"]
        y2 = pl["kp_y"]
        for kp in pl["keypoints"]:
            kid = kp.get("id") or f"{pid}_kp"
            lines = wrap_text(kp.get("text", ""), KP_WRAP)
            out.append(f'<g class="keypoint" id="kp-{sanitize_id(kid)}" '
                       f'data-keypoint-id="{esc(kid)}" data-panel="{esc(pid)}" '
                       f'{ev_attrs(kp.get("evidence"))}>')
            out.append(f'<circle cx="{MARGIN + PANEL_PAD + 3:.1f}" cy="{y2 - 5:.1f}" r="2.6" fill="{INK}"/>')
            for li, ln in enumerate(lines):
                out.append(f'<text class="keypoint-text" x="{MARGIN + PANEL_PAD + 13:.1f}" '
                           f'y="{y2 + li * LINE_H:.1f}" font-size="{KEYPOINT_FONT}" '
                           f'fill="{INK}">{esc(ln)}</text>')
            out.append('</g>')
            y2 += len(lines) * LINE_H + KP_GAP
    out.append('</g>')

    # ---- data encoding ----
    out.append('<g class="layer" id="layer-encoding">')
    for pl in layouts:
        x = MARGIN + PANEL_PAD + 78
        y2 = pl["enc_y"]
        plot_w = content_w - 2 * PANEL_PAD - 160
        for enc in pl["encs"]:
            out.extend(_draw_encoding(enc, palette, MARGIN + PANEL_PAD, x, y2, plot_w))
            y2 += _enc_height(enc) + 8
    out.append('</g>')

    # ---- annotations ----
    out.append('<g class="layer" id="layer-annotations">')
    for pl in layouts:
        pid = pl["panel"]["id"]
        y2 = pl["ann_y"]
        for a in pl["anns"]:
            aid = a.get("id") or f"{pid}_ann"
            out.append(f'<g class="annotation" id="ann-{sanitize_id(aid)}" '
                       f'data-annotation-id="{esc(aid)}" data-panel="{esc(pid)}" '
                       f'data-kind="{esc(a.get("kind"))}" {ev_attrs(a.get("evidence"))}>')
            if a.get("kind") == "scale_bar":
                ln = float(a.get("length") or 80)
                ax0 = MARGIN + PANEL_PAD
                out.append(f'<line x1="{ax0}" y1="{y2:.1f}" x2="{ax0 + ln:.1f}" y2="{y2:.1f}" '
                           f'stroke="{INK}" stroke-width="2.6"/>')
                for xx in (ax0, ax0 + ln):
                    out.append(f'<line x1="{xx:.1f}" y1="{y2 - 4:.1f}" x2="{xx:.1f}" y2="{y2 + 5:.1f}" '
                               f'stroke="{INK}" stroke-width="1.4"/>')
                out.append(f'<text class="annotation-label" x="{ax0 + ln / 2:.1f}" y="{y2 + 16:.1f}" '
                           f'font-size="{LEGEND_FONT}" fill="{INK}" text-anchor="middle">'
                           f'{esc(a.get("label", ""))}</text>')
            else:
                out.append(f'<text class="annotation-label" x="{MARGIN + PANEL_PAD}" y="{y2 + 2:.1f}" '
                           f'font-size="{LEGEND_FONT}" fill="{MUTED}" font-style="italic">'
                           f'{esc(a.get("text", ""))}</text>')
            out.append('</g>')
            y2 += 26
    out.append('</g>')

    # ---- legend ----
    drawn = sorted({r.get("type") for r in relations if r.get("type") in EDGE_TYPES})
    names = {"activates": "activates", "inhibits": "inhibits", "binds": "binds (no direction)",
             "modifies": "modifies", "transports": "transports",
             "indirect": "indirect / inferred", "precedes": "precedes (order)",
             "split": "splits / divides", "merge": "merges / combines",
             "recycle": "feedback / recycle", "contains": "contains",
             "parallels": "parallel"}
    any_inferred = any((r.get("evidence") or {}).get("inferred") for r in relations)
    if drawn or any_inferred:
        out.append('<g class="layer" id="layer-legend">')
        cy = canvas_h - 16
        cx = MARGIN
        for t in drawn:
            dsh = ' stroke-dasharray="7 5"' if t in ("indirect", "recycle", "parallels") else ""
            out.append(f'<line x1="{cx}" y1="{cy}" x2="{cx + 30}" y2="{cy}" stroke="{INK}" '
                       f'stroke-width="1.9"{dsh}/>')
            kind = "bar" if t == "inhibits" else ("arrow" if t in ARROW_TYPES else "")
            if kind:
                out.append(head_geometry((cx + 30, cy), 0.0, kind))
            out.append(f'<text x="{cx + 36}" y="{cy + 4}" font-size="{LEGEND_FONT}" fill="{INK}">'
                       f'{esc(names.get(t, t))}</text>')
            cx += 36 + len(names.get(t, t)) * 6.2 + 30
        if any_inferred:
            out.append(f'<line x1="{cx}" y1="{cy}" x2="{cx + 30}" y2="{cy}" stroke="#9ca3af" '
                       f'stroke-width="1.9" stroke-dasharray="4 4"/>')
            out.append(head_geometry((cx + 30, cy), 0.0, "arrow", color="#9ca3af"))
            out.append(f'<text x="{cx + 36}" y="{cy + 4}" font-size="{LEGEND_FONT}" fill="#9ca3af">'
                       f'inferred (weak evidence)</text>')
        out.append('</g>')

    if used_shapes:
        out.append('<g class="layer" id="layer-shape-legend">')
        sy = canvas_h - 34
        sx = MARGIN
        out.append(f'<text x="{sx}" y="{sy + 4}" font-size="{LEGEND_FONT}" fill="{MUTED}">node shapes:</text>')
        sx += 6.2 * len("node shapes:") + 14
        for shp in sorted(used_shapes):
            roles = ", ".join(sorted(used_shapes[shp]))[:30]
            out.append(node_shape_element(sx, sy - 7, 14, 10, shp, "#e5e7eb"))
            out.append(f'<text x="{sx + 20}" y="{sy + 4}" font-size="{LEGEND_FONT}" fill="{INK}">'
                       f'{esc(shp)}: {esc(roles)}</text>')
            sx += 20 + 6.2 * len(shp) + 6.2 * len(roles) + 34
        out.append('</g>')

    if stages:
        out.append('<g class="layer" id="layer-stage-band">')
        sy = canvas_h - 34 - (22 if used_shapes else 0)
        sx = MARGIN
        out.append(f'<text x="{sx}" y="{sy + 4}" font-size="{LEGEND_FONT}" fill="{MUTED}">stages:</text>')
        sx += 6.2 * len("stages:") + 14
        for i, st in enumerate(stages):
            lab = st.get("label") or ""
            box_w = max(42.0, 6.5 * len(lab) + 16)
            out.append(f'<rect class="stage-box" x="{sx}" y="{sy - 8}" width="{box_w:.1f}" '
                       f'height="16" rx="4" fill="#eef2ff" stroke="{PANEL_STROKE}" stroke-width="1"/>')
            out.append(f'<text class="stage-label" x="{sx + 8}" y="{sy + 3}" '
                       f'font-size="{LEGEND_FONT}" fill="{INK}">{esc(lab)}</text>')
            sx += box_w
            if i < len(stages) - 1:
                out.append(f'<line x1="{sx + 3:.1f}" y1="{sy}" x2="{sx + 15:.1f}" y2="{sy}" '
                           f'stroke="{INK}" stroke-width="1.6"/>')
                out.append(head_geometry((sx + 15, sy), 0.0, "arrow", 7))
                sx += 22
        out.append('</g>')

    out.append('</svg>')
    svg = "\n".join(out)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(svg)

    report = {"canvas": {"width": canvas_w, "height": canvas_h},
              "panels": [{"id": pl["panel"]["id"], "y": round(pl["y"], 1),
                          "h": round(pl["h"], 1)} for pl in layouts],
              "nodes": {k: [round(x, 1) for x in v] for k, v in all_boxes.items()},
              "warnings": warnings}
    if report_path:
        import json
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    if canvas_h > 1700:
        warnings.append(f"canvas_tall: {canvas_w}x{canvas_h} (kept, never clipped)")
    return report


def _draw_encoding(enc, palette, x0, x_val, y0, plot_w):
    parts = []
    channel = enc.get("channel", "color")
    unit = enc.get("unit", "")
    eid = enc.get("id", "")
    baseline, mag = _enc_scale(enc)
    y = float(y0)
    if enc.get("title"):
        parts.append(f'<text class="enc-title" x="{x0:.1f}" y="{y + 12:.1f}" font-size="{LEGEND_FONT}" '
                     f'font-weight="bold" fill="{INK}" data-encoding-id="{esc(eid)}">'
                     f'{esc(enc["title"])}</text>')
        y += 22
    for ent in enc.get("entries", []):
        val = ent.get("value")
        frac = max(0.0, min(1.0, ((val or 0) - baseline) / mag)) if isinstance(val, (int, float)) else 0.0
        color = ent.get("color") or palette[0]
        disp = ent.get("value_label") or (f"{val:g} {unit}".strip() if val is not None else "")
        row_h = _enc_row_h(channel, val or 0, baseline, mag)
        parts.append(f'<g class="enc-entry" id="enc-{sanitize_id(eid)}_{sanitize_id(ent["id"])}" '
                     f'data-encoding-id="{esc(eid)}" data-entry-id="{esc(ent["id"])}" '
                     f'data-label="{esc(ent["label"])}" data-value="{esc(str(val))}" '
                     f'data-value-label="{esc(disp)}" data-channel="{esc(channel)}" '
                     f'{ev_attrs(ent.get("evidence"))}>')
        if channel == "color":
            parts.append(f'<rect x="{x0:.1f}" y="{y - 1:.1f}" width="14" height="14" fill="{esc(color)}" '
                         f'stroke="{INK}" stroke-width="0.8"/>')
            parts.append(f'<text class="enc-label" x="{x0 + 20:.1f}" y="{y + 11:.1f}" '
                         f'font-size="{LEGEND_FONT}" fill="{INK}">{esc(ent["label"])}'
                         + (f' \u2014 {esc(disp)}' if disp else '') + '</text>')
        elif channel in ("bar_height", "length"):
            bar_w = max(3.0, frac * plot_w)
            parts.append(f'<text class="enc-label" x="{x_val - 6:.1f}" y="{y + 11:.1f}" '
                         f'font-size="{LEGEND_FONT}" fill="{INK}" text-anchor="end">'
                         f'{esc(ent["label"])}</text>')
            parts.append(f'<rect x="{x_val:.1f}" y="{y + 1:.1f}" width="{bar_w:.1f}" height="13" '
                         f'fill="{esc(color)}" stroke="{INK}" stroke-width="0.6"/>')
            # a full-length bar would push its own label past the plot edge:
            # keep that one inside the bar instead of looking clipped
            est = len(disp) * LEGEND_FONT * 0.58 + 10
            if bar_w + 6 + est > plot_w:
                parts.append(f'<text class="enc-value" x="{x_val + bar_w - 6:.1f}" y="{y + 11:.1f}" '
                             f'font-size="{LEGEND_FONT}" fill="{INK}" text-anchor="end">'
                             f'{esc(disp)}</text>')
            else:
                parts.append(f'<text class="enc-value" x="{x_val + bar_w + 6:.1f}" y="{y + 11:.1f}" '
                             f'font-size="{LEGEND_FONT}" fill="{INK}">{esc(disp)}</text>')
        else:
            r = max(4.0, math.sqrt(frac) * 20 + 3)
            parts.append(f'<circle cx="{x_val + 22:.1f}" cy="{y + 8:.1f}" r="{r:.1f}" '
                         f'fill="{esc(color)}" stroke="{INK}" stroke-width="0.8"/>')
            parts.append(f'<text class="enc-label" x="{x_val + 50:.1f}" y="{y + 11:.1f}" '
                         f'font-size="{LEGEND_FONT}" fill="{INK}">{esc(ent["label"])}'
                         + (f' \u2014 {esc(disp)}' if disp else '') + '</text>')
        parts.append('</g>')
        y += row_h
    return parts


# --------------------------------------------------------------------------- #
# chart renderer
# --------------------------------------------------------------------------- #
def render_chart(chart, palette, out_path, report_path=None):
    kind = chart.get("kind", "bar")
    cats = chart["x_axis"]["categories"]
    series = chart["series"]
    n_cat, n_ser = len(cats), len(series)
    x_label = chart["x_axis"].get("label", "")
    y_label = chart["y_axis"].get("label", "")
    unit = chart["y_axis"].get("unit", "")
    baseline = chart["y_axis"].get("baseline", 0) or 0

    for i, s in enumerate(series):
        if not s.get("color"):
            s["color"] = palette[i % len(palette)]

    vals = [p["value"] for s in series for p in s["points"]]
    errs = [p.get("error") or 0 for s in series for p in s["points"]]
    lo = min([v - e for v, e in zip(vals, errs)] + [baseline])
    hi = max([v + e for v, e in zip(vals, errs)] + [baseline + 1e-9])
    if hi <= lo:
        hi = lo + 1
    span = hi - lo
    pad = span * 0.12
    lo_ax, hi_ax = lo - (pad if lo < baseline else 0), hi + pad

    ticks = _nice_ticks(lo_ax, hi_ax)
    lo_ax, hi_ax = min(lo_ax, ticks[0]), max(hi_ax, ticks[-1])

    plot_w = max(360.0, n_cat * max(64.0, 34.0 * n_ser) + 40)
    plot_h = 300.0
    x0 = 56 + 72
    y0 = 56 + 62
    long_labels = max((len(c) for c in cats), default=0) > 9 or n_cat > 7
    xlab_h = 62 if long_labels else 42
    legend_h = 22 * n_ser + 10
    canvas_w = int(x0 + plot_w + 56)
    canvas_h = int(y0 + plot_h + xlab_h + 56 + legend_h)
    bottom, top = y0 + plot_h, y0

    def ypx(v):
        return bottom - (v - lo_ax) / (hi_ax - lo_ax) * plot_h

    def xpx(i):
        return x0 + (i + 0.5) * plot_w / n_cat

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas_w}" height="{canvas_h}" '
           f'viewBox="0 0 {canvas_w} {canvas_h}" font-family="Helvetica, Arial, sans-serif">',
           f'<title>{esc(chart.get("title", "chart"))}</title>',
           f'<rect class="canvas-bg" x="0" y="0" width="{canvas_w}" height="{canvas_h}" fill="{BG}"/>']
    if chart.get("title"):
        out.append(f'<text class="chart-title" x="{x0:.1f}" y="{y0 - 34:.1f}" font-size="16" '
                   f'font-weight="bold" fill="{INK}" data-chart-id="{esc(chart.get("id", ""))}">'
                   f'{esc(chart["title"])}</text>')

    out.append('<g class="layer" id="layer-axes">')
    out.append(f'<line class="x-axis" x1="{x0}" y1="{bottom}" x2="{x0 + plot_w}" y2="{bottom}" '
               f'stroke="{INK}" stroke-width="1.4"/>')
    out.append(f'<line class="y-axis" x1="{x0}" y1="{top}" x2="{x0}" y2="{bottom}" '
               f'stroke="{INK}" stroke-width="1.4"/>')
    for t in ticks:
        yy = ypx(t)
        out.append(f'<line class="gridline" x1="{x0}" y1="{yy:.1f}" x2="{x0 + plot_w}" y2="{yy:.1f}" '
                   f'stroke="{GRID}" stroke-width="1"/>')
        out.append(f'<text class="ytick-label" x="{x0 - 8:.1f}" y="{yy + 4:.1f}" font-size="11" '
                   f'fill="{INK}" text-anchor="end">{_fmt(t)}</text>')
    for i, c in enumerate(cats):
        xx = xpx(i)
        if long_labels:
            out.append(f'<text class="xtick-label" x="{xx:.1f}" y="{bottom + 14:.1f}" font-size="10" '
                       f'fill="{INK}" text-anchor="end" '
                       f'transform="rotate(-32 {xx:.1f} {bottom + 14:.1f})">{esc(c)}</text>')
        else:
            out.append(f'<text class="xtick-label" x="{xx:.1f}" y="{bottom + 17:.1f}" font-size="11" '
                       f'fill="{INK}" text-anchor="middle">{esc(c)}</text>')
    if y_label:
        out.append(f'<text class="y-axis-label" x="{x0 - 60:.1f}" y="{top + plot_h / 2:.1f}" '
                   f'font-size="12" fill="{INK}" text-anchor="middle" '
                   f'transform="rotate(-90 {x0 - 60:.1f} {top + plot_h / 2:.1f})">'
                   f'{esc(y_label + (f" ({unit})" if unit else ""))}</text>')
    if x_label:
        out.append(f'<text class="x-axis-label" x="{x0 + plot_w / 2:.1f}" y="{bottom + xlab_h:.1f}" '
                   f'font-size="12" fill="{INK}" text-anchor="middle">{esc(x_label)}</text>')
    out.append('</g>')

    out.append('<g class="layer" id="layer-series">')
    geom = []
    group_w = plot_w / n_cat
    bar_w = max(6.0, min(52.0, (group_w - 14) / max(1, n_ser)))
    for si, s in enumerate(series):
        prev = None
        for p in s["points"]:
            if p["x"] not in cats:
                continue
            ci = cats.index(p["x"])
            xx, yy = xpx(ci), ypx(p["value"])
            off = (si - (n_ser - 1) / 2) * bar_w
            ev = ev_attrs(p.get("evidence"))
            pid = f"{s['id']}_{ci}"
            if kind == "bar":
                yb = ypx(baseline)
                bh = max(0.8, abs(yb - yy))
                out.append(f'<g class="bar" id="bar-{sanitize_id(pid)}" data-series-id="{esc(s["id"])}" '
                           f'data-category="{esc(p["x"])}" data-value="{p["value"]:g}" '
                           f'data-value-label="{esc(p["value_label"])}" {ev}>')
                out.append(f'<rect x="{xx - bar_w / 2 + off:.1f}" y="{min(yy, yb):.1f}" '
                           f'width="{bar_w:.1f}" height="{bh:.1f}" fill="{esc(s["color"])}" '
                           f'stroke="{INK}" stroke-width="0.7"/>')
                top_y = yy
                if p.get("error"):
                    top_y = ypx(p["value"] + p["error"])
                    out.append(_errorbar(xx + off, top_y, ypx(p["value"] - p["error"])))
                out.append(f'<text class="bar-value" x="{xx + off:.1f}" y="{top_y - 6:.1f}" '
                           f'font-size="10" fill="{INK}" text-anchor="middle">'
                           f'{esc(p["value_label"])}</text>')
                out.append('</g>')
                geom.append({"series": s["id"], "x": p["x"], "value": p["value"],
                             "pixels": round(bh, 2)})
            else:
                if kind == "line" and prev is not None:
                    out.append(f'<line class="line-segment" x1="{prev[0]:.1f}" y1="{prev[1]:.1f}" '
                               f'x2="{xx:.1f}" y2="{yy:.1f}" stroke="{esc(s["color"])}" stroke-width="2"/>')
                out.append(f'<g class="point" id="pt-{sanitize_id(pid)}" data-series-id="{esc(s["id"])}" '
                           f'data-category="{esc(p["x"])}" data-value="{p["value"]:g}" '
                           f'data-value-label="{esc(p["value_label"])}" {ev}>')
                out.append(f'<circle class="point-marker" cx="{xx:.1f}" cy="{yy:.1f}" r="4.2" '
                           f'fill="{esc(s["color"])}" stroke="{INK}" stroke-width="1"/>')
                out.append('</g>')
                if p.get("error"):
                    out.append(_errorbar(xx, ypx(p["value"] + p["error"]), ypx(p["value"] - p["error"])))
                prev = (xx, yy)
                geom.append({"series": s["id"], "x": p["x"], "value": p["value"],
                             "pixels": round(bottom - yy, 2)})
    out.append('</g>')

    sig = [g for g in chart.get("significance", []) if g.get("x0") in cats and g.get("x1") in cats]
    if sig:
        out.append('<g class="layer" id="layer-significance">')
        for k, g in enumerate(sig):
            xa, xb = xpx(cats.index(g["x0"])), xpx(cats.index(g["x1"]))
            yb = top - 4 - k * 17
            out.append(f'<line class="sig-bracket" x1="{xa:.1f}" y1="{yb:.1f}" x2="{xb:.1f}" '
                       f'y2="{yb:.1f}" stroke="{INK}" stroke-width="1.1"/>')
            for xe in (xa, xb):
                out.append(f'<line x1="{xe:.1f}" y1="{yb:.1f}" x2="{xe:.1f}" y2="{yb + 5:.1f}" '
                           f'stroke="{INK}" stroke-width="1.1"/>')
            out.append(f'<text class="sig-label" x="{(xa + xb) / 2:.1f}" y="{yb - 4:.1f}" font-size="10" '
                       f'fill="{INK}" text-anchor="middle" {ev_attrs(g.get("evidence"))}>'
                       f'{esc(g.get("label", ""))}</text>')
        out.append('</g>')

    out.append('<g class="layer" id="layer-legend">')
    ly = canvas_h - 22 - legend_h + 16
    lx = x0
    for s in series:
        out.append(f'<rect x="{lx:.1f}" y="{ly - 10:.1f}" width="12" height="12" fill="{esc(s["color"])}" '
                   f'stroke="{INK}" stroke-width="0.8"/>')
        out.append(f'<text class="legend-label" x="{lx + 17:.1f}" y="{ly:.1f}" font-size="11" '
                   f'fill="{INK}">{esc(s.get("label", ""))}</text>')
        lx += 30 + len(s.get("label", "")) * 6.2
    out.append('</g>')
    out.append('</svg>')
    svg = "\n".join(out)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(svg)

    checks = []
    for s in series:
        rows = [(g["value"], g["pixels"]) for g in geom if g["series"] == s["id"]]
        if len(rows) >= 2:
            ordered = sorted(rows)
            mags = [r[1] for r in ordered]
            mono = all(mags[i] <= mags[i + 1] + 1e-6 for i in range(len(mags) - 1))
            distinct = len({round(m, 3) for m in mags}) == len(mags)
            checks.append({"check": "chart_value_monotonic", "series": s["id"],
                           "status": "pass" if (mono and distinct) else ("warn" if mono else "fail"),
                           "message": f"monotonic={mono} distinct={distinct} {mags}"})
    report = {"id": chart.get("id"), "kind": kind,
              "canvas": {"width": canvas_w, "height": canvas_h},
              "source": chart.get("source", {}),
              "x_axis": chart["x_axis"], "y_axis": chart["y_axis"],
              "series": [{"id": s["id"], "label": s.get("label"),
                          "points": len(s["points"])} for s in series],
              "geometry": geom, "checks": checks}
    if report_path:
        import json
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    return report


def _errorbar(x, ytop, ybot):
    return (f'<g class="errorbar"><line x1="{x:.1f}" y1="{ytop:.1f}" x2="{x:.1f}" y2="{ybot:.1f}" '
            f'stroke="{INK}" stroke-width="1.1"/>'
            f'<line x1="{x - 4:.1f}" y1="{ytop:.1f}" x2="{x + 4:.1f}" y2="{ytop:.1f}" '
            f'stroke="{INK}" stroke-width="1.1"/>'
            f'<line x1="{x - 4:.1f}" y1="{ybot:.1f}" x2="{x + 4:.1f}" y2="{ybot:.1f}" '
            f'stroke="{INK}" stroke-width="1.1"/></g>')


def _nice_ticks(lo, hi):
    span = hi - lo
    if span <= 0:
        return [lo, hi]
    raw = span / 5.0
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    step = next((m * mag for m in (1, 2, 2.5, 5, 10) if raw <= m * mag), raw)
    start = math.ceil(lo / step - 1e-9) * step
    ticks, t = [], start
    while t <= hi + 1e-9:
        ticks.append(round(t, 10))
        t += step
    return ticks or [lo, hi]


def _fmt(v):
    if abs(v) >= 10000 or (0 < abs(v) < 1e-3):
        return f"{v:.2g}"
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v))}"
    return f"{v:.4g}"


# --------------------------------------------------------------------------- #
# source-preserving edits
# --------------------------------------------------------------------------- #
EDGE_MARKER = {"activates": "arrow", "modifies": "arrow", "transports": "arrow",
               "indirect": "arrow", "precedes": "arrow", "inhibits": "bar"}


def apply_edits(svg_in, edits, svg_out, report_path=None):
    """Local, source-preserving edits; refuses structural rewrites."""
    import xml.etree.ElementTree as ET

    def local(tag):
        return tag.rsplit("}", 1)[-1]

    tree = ET.parse(svg_in)
    root = tree.getroot()

    def _nkey(x):
        return re.sub(r"[^a-z0-9]+", "", str(x or "").lower())

    def by_id(eid, op=None):
        """Resolve an element id generously: exact, then normalised, then by
        relation semantics, then unambiguous prefix. Ids get sanitised and
        truncated when rendered, so an editor should not have to guess them."""
        if not eid:
            return None
        for el in root.iter():
            if el.get("id") == eid:
                return el
        key = _nkey(eid)
        cands = [el for el in root.iter()
                 if el.get("id") and _nkey(el.get("id")) == key]
        if len(cands) == 1:
            return cands[0]
        if isinstance(op, dict) and (op.get("from") or op.get("to")):
            for el in root.iter():
                e = el.get("id") or ""
                if not e.startswith("edge-"):
                    continue
                if (_nkey(el.get("data-from")) == _nkey(op.get("from"))
                        and _nkey(el.get("data-to")) == _nkey(op.get("to"))
                        and (not op.get("type")
                             or el.get("data-type") == op.get("type"))):
                    return el
        def _base(x):
            return _nkey(re.sub(r"_[0-9a-f]{6}$", "", str(x or "")))
        pref = [el for el in root.iter()
                if el.get("id") and (
                    _nkey(el.get("id")).startswith(key)
                    or (len(key) >= 8 and len(_base(el.get("id"))) >= 8
                        and (key.startswith(_base(el.get("id")))
                             or _base(el.get("id")).startswith(key))))]
        if key and len(pref) == 1:
            return pref[0]
        # visible-text match: a foreign SVG has no node-/edge- ids, but the
        # editor can still name the label it reads on the page
        if len(str(eid)) >= 3:
            for t in root.iter():
                if local(t.tag) != "text":
                    continue
                txt = _nkey("".join(t.itertext()))
                if not txt:
                    continue
                if txt == key or (len(key) >= 4 and key in txt):
                    par = parent_of(t)
                    if local(par.tag) == "g":
                        return par          # the labelled group, any id scheme
                    return t
        # keypoint shorthand: "kp-q1" -> "kp-question1"
        m = re.match(r"^kp-?([a-z])(\d+)$", str(eid).lower())
        if m:
            letter, num = m.group(1), m.group(2)
            cands = [el for el in root.iter()
                     if (el.get("id") or "").startswith("kp-")
                     and _nkey(el.get("id")).startswith("kp" + letter)
                     and _nkey(el.get("id")).endswith(num)]
            if len(cands) == 1:
                return cands[0]
        # last resort: one clearly-similar id
        import difflib
        best, score = None, 0.0
        for el in root.iter():
            e = el.get("id")
            if not e:
                continue
            r = difflib.SequenceMatcher(None, key, _nkey(e)).ratio()
            if r > score:
                best, score = el, r
        return best if score >= 0.86 else None

    def _available(prefix=""):
        return sorted({el.get("id") for el in root.iter()
                       if (el.get("id") or "").startswith(prefix)})[:8]

    def parent_of(el):
        for anc in root.iter():
            if el in list(anc):
                return anc
        return root

    def set_text(group, cls, text):
        """Replace a label. On a foreign SVG the class is missing, so the first
        text node inside the group is used — better than silently doing nothing."""
        def put(t):
            for ch in list(t):
                t.remove(ch)
            t.text = text

        n = 0
        for t in group.iter():
            if local(t.tag) == "text" and cls in (t.get("class") or ""):
                put(t)
                n += 1
        if n == 0:
            for t in group.iter():
                if local(t.tag) == "text":
                    put(t)
                    n += 1
                    break
        return n

    def index_paths(top):
        out = {}

        def walk(el, path):
            out[path] = (el, ET.tostring(el, encoding="unicode"))
            for i, ch in enumerate(el):
                walk(ch, path + (i,))
        walk(top, ())
        return out

    tree_paths = index_paths(root)
    path_of = {id(el): pth for pth, (el, _) in tree_paths.items()}
    snapshot = {pth: blob for pth, (_el, blob) in tree_paths.items()}
    touched, touched_paths, results, refused = set(), set(), [], []
    name_of = {pth: (el.get("id") or local(el.tag)) for pth, (el, _b) in tree_paths.items()}
    for op in edits or []:
        if not isinstance(op, dict):
            refused.append({"op": op, "error": "not an object"})
            continue
        name = op.get("op")
        eid = op.get("id") or op.get("match")   # `match` = the visible text
        el = by_id(eid, op) if eid else None
        try:
            if name == "relabel_node":
                if el is None:
                    raise ValueError(f"no element {eid}")
                el.set("data-label", str(op.get("label", "")))
                set_text(el, "node-label", str(op.get("label", "")))
                touched.add(eid)
            elif name == "set_node_type":
                if el is None:
                    raise ValueError(f"no element {eid}")
                el.set("data-type", str(op.get("type", "")))
                set_text(el, "node-type", str(op.get("type", "")))
                touched.add(eid)
            elif name == "recolor_node":
                if el is None:
                    raise ValueError(f"no element {eid}")
                for r in el.iter():
                    if local(r.tag) == "rect":
                        r.set("fill", str(op.get("color", "#dbeafe")))
                touched.add(eid)
            elif name == "change_edge_type":
                new = EDGE_MARKER.get(str(op.get("type")))
                if el is None:
                    raise ValueError(f"no element {eid}")
                if new is None:
                    raise ValueError(f"type {op.get('type')!r} not editable "
                                     f"(allowed: {sorted(EDGE_MARKER)})")
                el.set("data-type", str(op["type"]))
                el.set("data-marker", new)
                for c in list(el):
                    if local(c.tag) in ("polygon", "line") and c.get("data-marker"):
                        el.remove(c)
                touched.add(eid)
            elif name == "change_edge_label":
                if el is None:
                    raise ValueError(f"no element {eid}")
                set_text(el, "edge-label", str(op.get("label", "")))
                touched.add(eid)
            elif name == "change_title":
                targets = [t for t in root.iter() if local(t.tag) == "text"
                           and "figure-title" in (t.get("class") or "")]
                if not targets:      # foreign SVG: the title is the biggest text
                    sized = [(float(t.get("font-size") or 0), t) for t in root.iter()
                             if local(t.tag) == "text"]
                    if sized:
                        targets = [max(sized, key=lambda x: x[0])[1]]
                if not targets:
                    raise ValueError("no element figure-title")
                for t in targets:
                    for ch in list(t):
                        t.remove(ch)
                    t.text = str(op.get("title", ""))
                    pth = path_of.get(id(t))
                    if pth is not None:
                        touched_paths.update(k for k in tree_paths if k[:len(pth)] == pth)
                touched.add("figure-title")
            elif name == "relabel_keypoint":
                if el is None:
                    raise ValueError(f"no element {eid}")
                set_text(el, "keypoint-text", str(op.get("text", "")))
                touched.add(eid)
            elif name == "change_enc_value":
                if el is None:
                    raise ValueError(f"no element {eid}")
                if op.get("value") is not None:
                    el.set("data-value", str(op["value"]))
                if op.get("value_label") is not None:
                    el.set("data-value-label", str(op["value_label"]))
                    set_text(el, "enc-value", str(op["value_label"]))
                touched.add(eid)
            elif name == "delete_element":
                if el is None:
                    raise ValueError(f"no element {eid}")
                if (eid or "").startswith("node-"):
                    ent = el.get("data-entity-id")
                    for e in root.iter():
                        if local(e.tag) == "g" and (e.get("id") or "").startswith("edge-"):
                            if ent in (e.get("data-from"), e.get("data-to")):
                                raise ValueError(
                                    f"refusing to delete {eid}: node still has edges — "
                                    f"change the model and re-render instead")
                par = parent_of(el)
                pth = path_of.get(id(el))
                if pth is not None:   # removing shifts sibling indexes: be conservative
                    touched_paths.update(k for k in tree_paths if k[:len(pth) - 1] == pth[:-1])
                par.remove(el)
                touched.add(eid)
            else:
                raise ValueError(f"unknown op {name!r}")
            resolved = el.get("id") if el is not None else eid
            if resolved:
                touched.add(resolved)
            if el is not None:
                pth = path_of.get(id(el))
                if pth is not None:      # the element and everything inside it changed
                    touched_paths.update(k for k in tree_paths if k[:len(pth)] == pth)
            results.append({"op": name, "id": eid, "resolved_id": resolved,
                            "status": "applied", "reason": op.get("reason", "")})
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            if "no element" in msg:
                pref = {"node": "node-", "edge": "edge-", "kp": "kp-"}.get(
                    str(eid or "").split("-")[0], "")
                msg += f"; available {pref or ''}ids: {_available(pref)}"
            results.append({"op": name, "id": eid, "status": "refused", "error": msg})
            refused.append({"op": name, "id": eid, "error": msg})

    # an ancestor's serialisation changes whenever a descendant does
    for k in list(touched_paths):
        touched_paths.update(k[:i] for i in range(len(k)))

    tree.write(svg_out, encoding="utf-8", xml_declaration=False)

    after = {pth: blob for pth, (_el, blob) in index_paths(tree.getroot()).items()}
    preserved = sum(1 for k, v in snapshot.items() if k not in touched_paths and after.get(k) == v)
    changed = [v for k, v in name_of.items()
               if k not in touched_paths and k in after and after[k] != snapshot.get(k)]
    report = {"results": results, "refused": refused,
              "preserved": {"untouched_elements": preserved,
                            "unexpectedly_changed": changed[:10]},
              "applied": sum(1 for r in results if r["status"] == "applied")}
    if report_path:
        import json
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    return report
