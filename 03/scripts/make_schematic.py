#!/usr/bin/env python3
"""Render a layered, traceable SVG schematic from a figure model (model.json).

The SVG is the editable master source. Every node, edge and group carries
data-* attributes that let a reviewer recover the verbatim source quote,
locator and provenance for that element. Layout is deterministic (topological
layering). The canvas grows when content needs more room; nothing is clipped.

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
GROUP_FILL = "#f3f4f6"
GROUP_STROKE = "#9ca3af"
BG = "#ffffff"
NODE_FONT = 13
TYPE_FONT = 10
VALUE_FONT = 9
TITLE_FONT = 15
LEGEND_FONT = 11
LINE_HEIGHT = 16
PAD_X = 12
PAD_Y = 9
TYPE_GAP = 15
VALUE_GAP = 18
TYPE_ROW_H = TYPE_GAP + TYPE_FONT + 2
VALUE_ROW_H = VALUE_GAP + VALUE_FONT + 2
COL_GAP = 76
ROW_GAP = 26
MARGIN = 60
DEFAULT_COMP_LABELS = {
    "extracellular": "Extracellular space",
    "plasma_membrane": "Plasma membrane",
    "cytoplasm": "Cytoplasm",
    "nucleus": "Nucleus",
    "endosome": "Endosome",
    "lysosome": "Lysosome",
    "mitochondria": "Mitochondrion",
    "er": "Endoplasmic reticulum",
}
MAX_LINE_CHARS = 18
MIN_NODE_W = 70
MIN_NODE_H = 30

EDGE_TYPES = {"activates", "inhibits", "binds", "modifies", "transports",
              "recruits", "indirect", "precedes"}
ARROW_TYPES = {"activates", "modifies", "transports", "recruits", "indirect", "precedes"}
DIRECTED = {"activates", "inhibits", "modifies", "transports", "recruits",
            "indirect", "precedes"}


def load_symbols():
    try:
        return json.loads(SYMBOLS_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot load {SYMBOLS_PATH}: {exc}", file=sys.stderr)
        sys.exit(2)


def norm_type(value):
    """Normalise an entity/compartment type key: lower-case, and collapse
    hyphens, underscores and spaces to a single underscore, so that
    "co-receptor", "co_receptor" and "Co Receptor" all hit the same rule."""
    return re.sub(r"[-_\s]+", "_", str(value or "").strip().lower())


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


def color_for_type(etype, palette, type_colors=None):
    """Stable per-class fill. Explicit semantic colours win (so two different
    classes never share a fill by hash collision); anything unmapped falls back
    to a deterministic palette slot."""
    key = norm_type(etype)
    if type_colors:
        hit = type_colors.get(key)
        if hit:
            return hit
    if not palette:
        return "#e2e8f0"
    h = hashlib.md5(key.encode("utf-8")).digest()
    idx = h[0] % len(palette)
    return palette[idx]


def node_size(entity, scale=1.0):
    label_lines = wrap_text(entity.get("label", ""), MAX_LINE_CHARS)
    n_lines = max(1, len(label_lines))
    longest = max(len(ln) for ln in label_lines)
    w = max(MIN_NODE_W, 2 * PAD_X + longest * (NODE_FONT * 0.62))
    etype = entity.get("type") or ""
    if etype:
        type_w = 2 * PAD_X + len(etype) * (TYPE_FONT * 0.60)
        w = max(w, type_w)
    has_value = entity.get("size_value") is not None
    h = 2 * PAD_Y + n_lines * LINE_HEIGHT
    if etype:
        h += TYPE_ROW_H
    if has_value:
        h += VALUE_ROW_H
    h = max(MIN_NODE_H, h)
    if scale and scale != 1.0:
        w = max(MIN_NODE_W, w * scale)
        h = max(MIN_NODE_H, h * scale)
    return w, h, label_lines


def compute_size_scale(entity, size_encoding, vmin):
    """Map an entity's size_value to a node size factor.

    Default encoding is area-proportional (node area ∝ value), so the linear
    factor is sqrt(value / vmin). `scale:"linear"` maps the linear dimension
    directly. vmin is the smallest value across entities, so the smallest node
    keeps its natural (text-sized) box and larger values only grow it; the
    factor is clamped to [1.0, 2.5] to keep the layout readable.
    Returns 1.0 when the entity carries no value or the encoding is absent."""
    v = entity.get("size_value")
    if v is None or not isinstance(size_encoding, dict):
        return 1.0
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 1.0
    if vmin is None or vmin <= 0:
        vmin = v if v > 0 else 1.0
    if v < vmin:
        v = vmin
    mode = size_encoding.get("scale", "area")
    if mode == "linear":
        factor = v / vmin
    else:
        factor = math.sqrt(v / vmin)
    return max(1.0, min(2.5, factor))


def compute_ranks(entities, relations, groups):
    """Return (rank: id->int, broken: list of warnings).

    Group endpoints are expanded to their member entities for ranking, so an
    edge "Wnt -| complex" ranks Wnt before the complex's members and an edge
    "complex -> beta-catenin" ranks the members before beta-catenin. Drawing
    still emits ONE edge to/from the group box; ranking only decides column
    order."""
    entity_ids = {e["id"] for e in entities}
    entity_order = [e["id"] for e in entities]  # deterministic tie-break order
    group_members = {g["id"]: g.get("members", []) for g in groups}

    def resolve(nid, seen=None):
        if nid in entity_ids:
            return [nid]
        if nid in group_members:
            seen = seen or set()
            if nid in seen:
                return []
            seen = seen | {nid}
            out = []
            for m in group_members[nid]:
                out.extend(resolve(m, seen))
            return [x for x in out if x in entity_ids]
        return []

    edges = []
    for r in relations:
        if r.get("type") not in DIRECTED:
            continue
        # a missing/null direction means the sentence direction from -> to;
        # treating it as "skip" silently collapsed every column to rank 0 and
        # flattened the whole pathway into one vertical stack
        d = r.get("direction") or "A_to_B"
        if d == "A_to_B":
            s, t = r.get("from"), r.get("to")
        elif d == "B_to_A":
            s, t = r.get("to"), r.get("from")
        else:
            continue
        for a in resolve(s):
            for b in resolve(t):
                if a != b:
                    edges.append((a, b))
    edges = list(dict.fromkeys(edges))

    # break cycles deterministically (DFS back-edge removal)
    broken = []
    adj = {}
    for s, t in edges:
        adj.setdefault(s, []).append(t)

    def find_back_edge():
        WHITE, GRAY, BLACK = 0, 1, 2
        color = {n: WHITE for n in entity_order}

        def visit(n, path_set):
            color[n] = GRAY
            path_set.add(n)
            for m in adj.get(n, []):
                if color[m] == GRAY:
                    return (n, m)
                if color[m] == WHITE:
                    r = visit(m, path_set)
                    if r:
                        return r
            path_set.discard(n)
            color[n] = BLACK
            return None

        for n in entity_order:
            if color.get(n) == WHITE:
                r = visit(n, set())
                if r:
                    return r
        return None

    while True:
        be = find_back_edge()
        if not be:
            break
        s, t = be
        if s in adj and t in adj[s]:
            adj[s].remove(t)
            if not adj[s]:
                del adj[s]
        broken.append(f"cycle_broken_for_layout: removed edge {s} -> {t}")

    # longest-path layering over the now-DAG adjacency
    indeg = {n: 0 for n in entity_order}
    for s in adj:
        for t in adj[s]:
            indeg[t] = indeg.get(t, 0) + 1
    rank = {n: 0 for n in entity_order}
    # Kahn topological order
    from collections import deque
    q = deque(n for n in entity_order if indeg.get(n, 0) == 0)
    topo = []
    while q:
        n = q.popleft()
        topo.append(n)
        for m in adj.get(n, []):
            indeg[m] -= 1
            if indeg[m] == 0:
                q.append(m)
    # remaining (shouldn't happen after cycle breaking) get rank 0
    for n in topo:
        for m in adj.get(n, []):
            rank[m] = max(rank[m], rank[n] + 1)
    return rank, broken, group_members


def effective_rank(nid, rank, group_members):
    """Rank of an entity or group id, for forward/back edge classification.
    A group's rank is the mean of its members' ranks (recursive)."""
    if nid in rank:
        return rank[nid]
    members = group_members.get(nid, [])
    rs = [effective_rank(m, rank, group_members) for m in members]
    return sum(rs) / len(rs) if rs else 0.0


def trim_segment_to_rect(cx, cy, w, h, x1, y1, x2, y2):
    """Clip segment P1->P2 to the rectangle; return (sx,sy,ex,ey) of the part
    inside the rect, or None. Used to find the entry point at the far side."""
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


def point_in_rect(px, py, cx, cy, w, h):
    return abs(px - cx) <= w / 2 + 1e-6 and abs(py - cy) <= h / 2 + 1e-6


def trim_quad(p0, ctrl, p2, src_rect, dst_rect):
    """Trim a quadratic (center-to-center) to the outside of src_rect and the
    outside of dst_rect. Returns (start_point, end_point)."""
    N = 96

    def pt(t):
        u = 1 - t
        return (u * u * p0[0] + 2 * u * t * ctrl[0] + t * t * p2[0],
                u * u * p0[1] + 2 * u * t * ctrl[1] + t * t * p2[1])

    pts = [pt(i / N) for i in range(N + 1)]
    # start: first point outside src rect
    start = pts[0]
    for p in pts:
        if not point_in_rect(p[0], p[1], *src_rect):
            start = p
            break
    # end: first point inside dst rect (tip) — but we want just outside; use
    # the point just before entering dst, then nudge outward by 2px along the
    # last segment for a clean arrowhead.
    end = pts[-1]
    prev = end
    for i in range(N + 1):
        if point_in_rect(pts[i][0], pts[i][1], *dst_rect):
            end = pts[i]
            break
        prev = pts[i]
    # nudge end back to prev (boundary outside)
    if point_in_rect(end[0], end[1], *dst_rect) and prev is not None:
        end = prev
    return start, end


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


# compartment layout constants (biological topology)
COMP_TOP_MARGIN = 40
COMP_GAP = 16
COMP_LABEL_H = 22
COMP_MIN_H = 96
MEMBRANE_H = 72
MEMBRANE_STACK_GAP = 4


def _layout_groups(groups, node_boxes, warnings):
    """Place containment boxes as bounding boxes of their members."""
    group_boxes = {}
    pending = list(groups)
    guard = 0
    while pending and guard < 1000:
        guard += 1
        progressed = False
        for g in list(pending):
            if all(m in node_boxes or m in group_boxes for m in g.get("members", [])):
                boxes = [node_boxes.get(m) or group_boxes.get(m) for m in g["members"]]
                min_x = min(b[0] - b[2] / 2 for b in boxes)
                max_x = max(b[0] + b[2] / 2 for b in boxes)
                min_y = min(b[1] - b[3] / 2 for b in boxes)
                max_y = max(b[1] + b[3] / 2 for b in boxes)
                pad = 14
                label_h = 18 if g.get("label") else 0
                bx = min_x - pad
                by = min_y - pad - label_h
                bw = max_x - min_x + 2 * pad
                bh = max_y - min_y + 2 * pad + label_h
                group_boxes[g["id"]] = (bx + bw / 2, by + bh / 2, bw, bh)
                pending.remove(g)
                progressed = True
                break
        if not progressed:
            for g in pending:
                warnings.append(f"group_member_not_laid_out: {g.get('id')}")
            break
    return group_boxes


def layout_with_compartments(entities, groups, sizes, rank, compartments, symbols,
                             top_offset=0, relations=()):
    """Lay out nodes into vertical compartment bands (top→bottom), ordered
    left→right by causal rank inside each band. Membrane compartments draw a
    membrane line; transmembrane entities sit on it. Returns
    (node_boxes, group_boxes, canvas_w, canvas_h, warnings, comp_bands)."""
    warnings = []
    comp_list = list(compartments)
    comp_order = {c.get("id"): i for i, c in enumerate(comp_list)}
    membrane_ids = set(symbols.get("compartments", {}).get("membrane_compartments", []))
    default_tints = symbols.get("compartments", {}).get("default_tints", {})
    infer = symbols.get("compartment_inference") or {}
    infer = {norm_type(k): v for k, v in infer.items()}
    for c in comp_list:
        if c.get("membrane") is True:
            membrane_ids.add(c.get("id"))

    # assign each entity to a compartment (explicit or inferred from type)
    ent_comp = {}
    for e in entities:
        comp = e.get("compartment")
        if not comp:
            comp = infer.get(norm_type(e.get("type", "")), "cytoplasm")
        if comp not in comp_order:
            comp = comp_list[0]["id"]
            warnings.append(f"entity_unknown_compartment: {e.get('id')} -> {comp}")
        ent_comp[e["id"]] = comp

    # x positions by rank (left→right causal order, global max width per column)
    rank_cols = sorted({rank.get(e["id"], 0) for e in entities})
    col_x = {}
    cursor = MARGIN
    for r in rank_cols:
        ids = [e["id"] for e in entities if rank.get(e["id"], 0) == r]
        w = max(sizes[i][0] for i in ids) if ids else MIN_NODE_W
        col_x[r] = cursor + w / 2
        cursor += w + COL_GAP
    content_right = cursor - COL_GAP + MARGIN

    # group entities by (compartment, rank) for vertical stacking
    stacks = {}
    for e in entities:
        eid = e["id"]
        stacks.setdefault((ent_comp[eid], rank.get(eid, 0)), []).append(eid)

    # compute band geometry top→bottom
    comp_bands = []
    band_map = {}
    y_top = top_offset + MARGIN + 8
    for c in comp_list:
        cid = c.get("id")
        label = c.get("label", cid)
        is_membrane = cid in membrane_ids
        # tallest single (compartment, rank) stack decides the band height, so
        # nodes can never spill out of their own band
        stack_heights = []
        for (comp, _r), ids in stacks.items():
            if comp != cid:
                continue
            gap = MEMBRANE_STACK_GAP if is_membrane else ROW_GAP
            stack_heights.append(sum(sizes[i][1] for i in ids) + gap * max(0, len(ids) - 1))
        tallest = max(stack_heights) if stack_heights else 0
        # a feedback arrow routed inside this band needs a clear lane under the
        # nodes, otherwise it has to cross into the next anatomical layer
        has_back = any(
            rank.get(r.get("from"), 0) > rank.get(r.get("to"), 0)
            and ent_comp.get(r.get("from")) == cid
            and r.get("type") in EDGE_TYPES
            for r in relations)
        lane_h = 34 if has_back else 0
        if is_membrane:
            h = max(MEMBRANE_H, tallest + 18) + lane_h
        else:
            h = max(COMP_MIN_H, COMP_LABEL_H + tallest + 14) + lane_h
        band = {"id": cid, "label": label, "membrane": is_membrane,
                "y_top": y_top, "y_bottom": y_top + h, "y_center": y_top + h / 2,
                "tint": c.get("tint") or default_tints.get(cid) or "#ffffff"}
        comp_bands.append(band)
        band_map[cid] = band
        y_top += h + COMP_GAP

    # place nodes
    node_boxes = {}
    for e in entities:
        eid = e["id"]
        comp = ent_comp[eid]
        r = rank.get(eid, 0)
        w, h, _ = sizes[eid]
        cx = col_x.get(r, MARGIN + w / 2)
        band = band_map.get(comp)
        if band is None:
            cy = COMP_TOP_MARGIN
            warnings.append(f"entity_compartment_not_drawn: {eid} -> {comp}")
        else:
            ids = stacks.get((comp, r), [eid])
            n = len(ids)
            gap = MEMBRANE_STACK_GAP if band["membrane"] else ROW_GAP
            total_h = sum(sizes[i][1] for i in ids) + gap * (n - 1)
            cy_start = band["y_center"] - total_h / 2
            idx = ids.index(eid)
            cy = cy_start + sum(sizes[i][1] for i in ids[:idx]) + gap * idx + h / 2
        node_boxes[eid] = (cx, cy, w, h)

    group_boxes = _layout_groups(groups, node_boxes, warnings)
    canvas_w = max(900, int(content_right + MARGIN))
    canvas_h = int(y_top + MARGIN)
    return node_boxes, group_boxes, canvas_w, canvas_h, warnings, comp_bands, ent_comp


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("-o", "--out", default="figure.svg")
    ap.add_argument("--report", default="layout.json")
    args = ap.parse_args(argv)

    symbols = load_symbols()
    rel_syms = symbols.get("relation_types", {})
    palette = symbols.get("palette", [])
    type_colors = symbols.get("type_colors") or {}

    try:
        model = json.loads(Path(args.model).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read model {args.model}: {exc}", file=sys.stderr)
        return 1

    entities = model.get("entities", [])
    relations = model.get("relations", [])
    groups = model.get("groups", [])
    warnings = []
    report = {}

    size_encoding = model.get("size_encoding")
    size_values = []
    for e in entities:
        v = e.get("size_value")
        if isinstance(v, (int, float)):
            size_values.append(float(v))
    size_min = min(size_values) if size_values else None

    sizes = {}
    node_scales = {}
    for e in entities:
        scale = compute_size_scale(e, size_encoding, size_min)
        node_scales[e["id"]] = scale
        w, h, lines = node_size(e, scale)
        sizes[e["id"]] = (w, h, lines)

    rank, broken, group_members = compute_ranks(entities, relations, groups)
    warnings.extend(broken)

    # reserve title/fig-label height BEFORE layout so compartment bands can
    # never overlap the heading
    title_h = 0
    title = model.get("title")
    fig_label = model.get("figure_label")
    if title:
        title_h += TITLE_FONT + 10
    if fig_label:
        title_h += TITLE_FONT + 4

    comp_cfg = symbols.get("compartments") or {}
    compartments = model.get("compartments") or []
    if not compartments:
        # No explicit compartments: derive the default top→bottom stack from the
        # entity types, so the drawing still carries the receptor → cytoplasm →
        # nucleus hierarchy instead of collapsing into one flat row.
        order = comp_cfg.get("default_order") or \
            ["extracellular", "plasma_membrane", "cytoplasm", "nucleus"]
        infer = {norm_type(k): v
                 for k, v in (symbols.get("compartment_inference") or {}).items()}
        used = set()
        for e in entities:
            used.add(e.get("compartment")
                     or infer.get(norm_type(e.get("type", "")), "cytoplasm"))
        picked = [c for c in order if c in used] or list(order)
        labels = comp_cfg.get("default_labels") or {}
        compartments = [{"id": c, "label": labels.get(c) or DEFAULT_COMP_LABELS.get(c, c)}
                        for c in picked]
        warnings.append("compartments_auto: " + ",".join(picked))

    node_boxes, group_boxes, canvas_w, canvas_h, cwarns, comp_bands, ent_comp = \
        layout_with_compartments(entities, groups, sizes, rank, compartments, symbols,
                                 top_offset=title_h, relations=relations)
    warnings.extend(cwarns)

    # title offset is already baked into the layout (top_offset=title_h);
    # nothing is shifted a second time here.

    if canvas_w > 900 or canvas_h > 600:
        warnings.append(f"canvas_expanded: {canvas_w}x{canvas_h}")

    # reserve vertical space for the legend (relation row + node-type row +
    # stacked legend_extra)
    drawn_types = sorted({r.get("type") for r in relations if r.get("type") in EDGE_TYPES})
    drawn_ent_types = []          # raw type strings, first-appearance order
    _seen_types = set()
    for e in entities:
        raw = e.get("type") or ""
        key = norm_type(raw)
        if key and key not in _seen_types:
            _seen_types.add(key)
            drawn_ent_types.append(raw)
    legend_extra_items = [x for x in (model.get("legend_extra") or [])
                          if isinstance(x, dict)]
    legend_rows = ((1 if drawn_types else 0) + (1 if drawn_ent_types else 0)
                   + len(legend_extra_items))
    if legend_rows:
        canvas_h += legend_rows * 16 + 8

    # build SVG
    parts = []
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas_w}" '
                 f'height="{int(canvas_h)}" viewBox="0 0 {canvas_w} {int(canvas_h)}" '
                 f'font-family="Arial, Helvetica, sans-serif">')
    parts.append('<defs>')
    parts.append(draw_marker_defs())
    parts.append('</defs>')
    parts.append(f'<rect class="canvas-bg" x="0" y="0" width="{canvas_w}" '
                 f'height="{int(canvas_h)}" fill="{BG}"/>')

    # title
    ty = MARGIN
    if fig_label:
        parts.append(f'<text class="figure-label" x="{MARGIN}" y="{ty + TITLE_FONT}" '
                     f'font-size="{TITLE_FONT}" font-weight="bold" fill="{INK}">'
                     f'{esc(fig_label)}</text>')
        ty += TITLE_FONT + 4
    if title:
        parts.append(f'<text class="figure-title" x="{MARGIN}" y="{ty + TITLE_FONT}" '
                     f'font-size="{TITLE_FONT}" font-weight="bold" fill="{INK}">'
                     f'{esc(title)}</text>')

    # compartment bands layer (biological topology: extracellular / membrane /
    # cytoplasm / nucleus), drawn behind everything else. A single implied
    # "cytoplasm" band carries no anatomical information (e.g. a technical-route
    # or process figure), so it is laid out but not labelled.
    flat_single = len(comp_bands) == 1 and comp_bands[0]["id"] == "cytoplasm"
    if comp_bands and not flat_single:
        parts.append('<g class="layer" id="layer-compartments">')
        for b in comp_bands:
            battrs = (f'data-compartment-id="{esc(b["id"])}" '
                      f'data-y-top="{b["y_top"]:.1f}" data-y-bottom="{b["y_bottom"]:.1f}" '
                      f'data-membrane="{"true" if b["membrane"] else "false"}"')
            parts.append(f'<g class="compartment" id="compartment-{sanitize_id(b["id"])}" '
                         f'{battrs}>')
            if b["tint"] and b["tint"] != "#ffffff":
                parts.append(f'<rect x="0" y="{b["y_top"]:.1f}" width="{canvas_w}" '
                             f'height="{b["y_bottom"] - b["y_top"]:.1f}" fill="{b["tint"]}" '
                             f'stroke="none"/>')
            if b["membrane"]:
                yc = b["y_center"]
                parts.append(f'<line x1="0" y1="{yc - 3:.1f}" x2="{canvas_w}" y2="{yc - 3:.1f}" '
                             f'stroke="{INK}" stroke-width="2" opacity="0.55"/>')
                parts.append(f'<line x1="0" y1="{yc + 3:.1f}" x2="{canvas_w}" y2="{yc + 3:.1f}" '
                             f'stroke="{INK}" stroke-width="2" opacity="0.55"/>')
            if b["label"]:
                # right-aligned so the band label never sits under a node
                parts.append(f'<text class="compartment-label" x="{canvas_w - 10}" '
                             f'y="{b["y_top"] + 14:.1f}" text-anchor="end" '
                             f'font-size="{LEGEND_FONT}" fill="#374151" font-weight="bold">'
                             f'{esc(b["label"])}</text>')
            parts.append('</g>')
        parts.append('</g>')

    # groups layer
    parts.append('<g class="layer" id="layer-groups">')
    for g in groups:
        if g["id"] not in group_boxes:
            continue
        cx, cy, w, h = group_boxes[g["id"]]
        ev = g.get("evidence") or {}
        attrs = (f'data-group-id="{esc(g["id"])}" data-label="{esc(g.get("label", ""))}" '
                 f'data-evidence-quote="{esc(ev.get("quote", ""))}" '
                 f'data-evidence-locator="{esc(ev.get("locator", ""))}" '
                 f'data-evidence-source="{esc(ev.get("source", ""))}"')
        parts.append(f'<g class="group" id="group-{sanitize_id(g["id"])}" {attrs}>')
        parts.append(f'<rect x="{cx - w/2:.1f}" y="{cy - h/2:.1f}" width="{w:.1f}" '
                     f'height="{h:.1f}" fill="{GROUP_FILL}" stroke="{GROUP_STROKE}" '
                     f'stroke-width="1.4" stroke-dasharray="4 3" rx="8"/>')
        if g.get("label"):
            parts.append(f'<text class="group-label" x="{cx - w/2 + 8:.1f}" '
                         f'y="{cy - h/2 + 14:.1f}" font-size="{LEGEND_FONT}" '
                         f'fill="{INK}" font-weight="bold">{esc(g["label"])}</text>')
        parts.append('</g>')
    parts.append('</g>')

    # edges layer
    parts.append('<g class="layer" id="layer-edges">')
    back_idx = 0
    for r in relations:
        rtype = r.get("type")
        if rtype not in EDGE_TYPES:
            continue
        frm, to = r.get("from"), r.get("to")
        direction = r.get("direction") or "A_to_B"
        if direction == "A_to_B":
            src_id, dst_id = frm, to
        elif direction == "B_to_A":
            src_id, dst_id = to, frm
        else:
            src_id, dst_id = frm, to

        src_box = node_boxes.get(src_id) or group_boxes.get(src_id)
        dst_box = node_boxes.get(dst_id) or group_boxes.get(dst_id)
        if not src_box or not dst_box:
            warnings.append(f"edge_endpoint_missing: {r.get('id')} ({src_id} -> {dst_id})")
            continue

        sx, sy = src_box[0], src_box[1]
        tx, ty = dst_box[0], dst_box[1]
        sym = rel_syms.get(rtype, {})
        line_style = sym.get("line", "solid")
        if r.get("direct") is False:
            line_style = "dashed"
        if direction == "unknown":
            line_style = "dashed"
        dash = ' stroke-dasharray="7 5"' if line_style == "dashed" else ""

        # marker assignment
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

        r_rank = effective_rank(src_id, rank, group_members)
        t_rank = effective_rank(dst_id, rank, group_members)

        path_d = ""
        axis = ""
        if src_id == dst_id:
            # self loop above the node
            x, y, w, h = src_box
            x1, y1 = x - w/4, y - h/2
            x2, y2 = x + w/4, y - h/2
            ctrl_y = y - h/2 - 42
            path_d = (f"M {x1:.1f} {y1:.1f} Q {x:.1f} {ctrl_y:.1f} "
                      f"{x2:.1f} {y2:.1f}")
            axis = f"{x1:.1f},{y1:.1f},{x2:.1f},{y2:.1f}"
        elif t_rank > r_rank:
            # forward straight edge: exit point of source rect + entry point of
            # target rect along the centre-to-centre segment.
            src_clip = trim_segment_to_rect(sx, sy, src_box[2], src_box[3], sx, sy, tx, ty)
            if src_clip:
                x1, y1 = src_clip[2], src_clip[3]
            else:
                x1, y1 = sx, sy
            tgt_clip = trim_segment_to_rect(tx, ty, dst_box[2], dst_box[3], sx, sy, tx, ty)
            if tgt_clip:
                x2, y2 = tgt_clip[0], tgt_clip[1]
            else:
                x2, y2 = tx, ty
            path_d = f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}"
            axis = f"{x1:.1f},{y1:.1f},{x2:.1f},{y2:.1f}"
        elif t_rank < r_rank:
            # feedback / back edge (target lies upstream of source): route it in
            # a dedicated lane BELOW both nodes. A straight bow would run behind
            # the intervening nodes and read as a missing arrow, which is exactly
            # the "feedback loop not shown" failure this figure must avoid.
            lane_y = max(sy + src_box[3] / 2, ty + dst_box[3] / 2) + 30 + 18 * (back_idx % 3)
            # keep the lane inside the source node's own compartment band, so a
            # feedback arrow is not drawn across the next anatomical layer
            src_band_bottom = None
            src_comp = ent_comp.get(src_id)
            for _b in comp_bands:
                if _b["id"] == src_comp:
                    src_band_bottom = _b["y_bottom"]
                    break
            hard_top = (src_band_bottom - 9) if src_band_bottom else \
                (canvas_h - (legend_rows * 16 + 40))
            lane_y = min(lane_y, hard_top)
            lane_y = max(lane_y, max(sy + src_box[3] / 2, ty + dst_box[3] / 2) + 6)
            x1 = sx
            y1 = sy + src_box[3] / 2
            x2 = tx
            y2 = ty + dst_box[3] / 2
            path_d = (f"M {x1:.1f} {y1:.1f} L {x1:.1f} {lane_y:.1f} "
                      f"L {x2:.1f} {lane_y:.1f} L {x2:.1f} {y2 + 1:.1f}")
            axis = f"{x1:.1f},{y1:.1f},{x2:.1f},{y2:.1f}"
            back_idx += 1
        else:
            # same-rank lateral edge: gentle curve bowing to the open side
            dx, dy = tx - sx, ty - sy
            if abs(dx) < abs(dy):
                # mostly vertical (stacked in one column): bow right into the
                # inter-column gap, away from the left margin
                ctrl = ((sx + tx) / 2 + 72, (sy + ty) / 2)
            else:
                # mostly horizontal: bow upward over the intervening columns
                ctrl = ((sx + tx) / 2, (sy + ty) / 2 - 64)
            start, end = trim_quad((sx, sy), ctrl, (tx, ty),
                                   (sx, sy, src_box[2] + 8, src_box[3] + 8),
                                   (tx, ty, dst_box[2], dst_box[3]))
            path_d = (f"M {start[0]:.1f} {start[1]:.1f} Q {ctrl[0]:.1f} {ctrl[1]:.1f} "
                      f"{end[0]:.1f} {end[1]:.1f}")
            axis = f"{start[0]:.1f},{start[1]:.1f},{end[0]:.1f},{end[1]:.1f}"

        ev = r.get("evidence") or {}
        label = r.get("label") or sym.get("default_label", "")
        if direction == "unknown":
            label = label or "?"
        stroke_width = r.get("stroke_width", 2)
        try:
            stroke_width = max(0.5, min(6.0, float(stroke_width)))
        except (TypeError, ValueError):
            stroke_width = 2.0
        attrs = (f'data-relation-id="{esc(r.get("id", ""))}" data-from="{esc(frm)}" '
                 f'data-to="{esc(to)}" data-type="{esc(rtype)}" '
                 f'data-direction="{esc(direction)}" '
                 f'data-stroke-width="{stroke_width:.2f}" '
                 f'data-axis="{axis}" '
                 f'data-evidence-quote="{esc(ev.get("quote", ""))}" '
                 f'data-evidence-locator="{esc(ev.get("locator", ""))}" '
                 f'data-evidence-source="{esc(ev.get("source", ""))}"')
        parts.append(f'<g class="edge" id="edge-{sanitize_id(r.get("id", ""))}" {attrs}>')
        parts.append(f'<path class="edge-path" d="{path_d}" fill="none" stroke="{INK}" '
                     f'stroke-width="{stroke_width:.2f}"{dash}{marker_end}{marker_start}/>')
        parts.append(f'<path class="edge-axis" data-role="edge-axis" d="{path_d}" '
                     f'fill="none" stroke="none"/>')
        if label:
            lx, ly = (sx + tx) / 2, (sy + ty) / 2 - 8
            if src_id != dst_id and " Q " in path_d:
                if abs(tx - sx) < abs(ty - sy):
                    lx, ly = (sx + tx) / 2 + 46, (sy + ty) / 2
                else:
                    lx, ly = (sx + tx) / 2, (sy + ty) / 2 - 42
            parts.append(f'<text class="edge-label" x="{lx:.1f}" y="{ly:.1f}" '
                         f'font-size="{LEGEND_FONT}" fill="{INK}" text-anchor="middle">'
                         f'{esc(label)}</text>')
        parts.append('</g>')
    parts.append('</g>')

    # nodes layer
    parts.append('<g class="layer" id="layer-nodes">')
    for e in entities:
        if e["id"] not in node_boxes:
            continue
        cx, cy, w, h = node_boxes[e["id"]]
        _, _, lines = sizes[e["id"]]
        ev = e.get("evidence") or {}
        fill = e.get("color") or color_for_type(e.get("type", ""), palette, type_colors)
        bio_types = symbols.get("bio_entity_types", {})
        italic_label = (bio_types.get(e.get("type", ""), {}).get("italic_label", False)
                        or e.get("label_style") == "italic")
        label_style = ' font-style="italic"' if italic_label else ""
        size_value = e.get("size_value")
        size_scale = node_scales.get(e["id"], 1.0)
        attrs = (f'data-entity-id="{esc(e["id"])}" data-label="{esc(e.get("label", ""))}" '
                 f'data-type="{esc(e.get("type", ""))}" '
                 f'data-compartment="{esc(ent_comp.get(e["id"], ""))}" '
                 f'data-cx="{cx:.1f}" data-cy="{cy:.1f}" data-w="{w:.1f}" data-h="{h:.1f}" '
                 f'data-value="{esc(size_value if size_value is not None else "")}" '
                 f'data-size-scale="{size_scale:.3f}" '
                 f'data-evidence-quote="{esc(ev.get("quote", ""))}" '
                 f'data-evidence-locator="{esc(ev.get("locator", ""))}" '
                 f'data-evidence-source="{esc(ev.get("source", ""))}"')
        parts.append(f'<g class="node" id="node-{sanitize_id(e["id"])}" {attrs}>')
        parts.append(f'<rect x="{cx - w/2:.1f}" y="{cy - h/2:.1f}" width="{w:.1f}" '
                     f'height="{h:.1f}" rx="6" fill="{fill}" stroke="{INK}" '
                     f'stroke-width="1.5"/>')
        # stack label → type → value from the top with fixed row heights;
        # the block is centred in the (possibly scaled) node box
        has_type = bool(e.get("type"))
        has_value = size_value is not None
        content_h = (len(lines) * LINE_HEIGHT
                     + (TYPE_ROW_H if has_type else 0)
                     + (VALUE_ROW_H if has_value else 0))
        top = cy - content_h / 2
        label_y = top + LINE_HEIGHT - 4
        for li, ln in enumerate(lines):
            parts.append(f'<text class="node-label" x="{cx:.1f}" y="{label_y + li*LINE_HEIGHT:.1f}" '
                         f'font-size="{NODE_FONT}" fill="{INK}" text-anchor="middle"'
                         f'{label_style}>'
                         f'{esc(ln)}</text>')
        next_y = top + len(lines) * LINE_HEIGHT
        if has_type:
            tyy = next_y + TYPE_GAP + 2
            parts.append(f'<text class="node-type" x="{cx:.1f}" y="{tyy:.1f}" '
                         f'font-size="{TYPE_FONT}" fill="#4b5563" text-anchor="middle" '
                         f'font-style="italic">{esc(e["type"])}</text>')
            next_y += TYPE_ROW_H
        if has_value:
            vyy = next_y + VALUE_GAP + 1
            parts.append(f'<text class="node-value" x="{cx:.1f}" y="{vyy:.1f}" '
                         f'font-size="{VALUE_FONT}" fill="#b45309" text-anchor="middle" '
                         f'font-weight="bold">{esc(size_value)}</text>')
        parts.append('</g>')
    parts.append('</g>')

    # legend layer
    if drawn_types or legend_extra_items or drawn_ent_types:
        parts.append('<g class="layer" id="layer-legend">')
        lx = MARGIN
        ly = int(canvas_h) - 26 - len(legend_extra_items) * 16
        # node-type row (colour carries entity class; one swatch per class drawn)
        if drawn_ent_types:
            ny = ly - 19
            nx = lx
            parts.append(f'<text class="legend-node-head" x="{nx}" y="{ny + 4}" '
                         f'font-size="{LEGEND_FONT}" fill="{INK}" '
                         f'font-weight="bold">node type:</text>')
            nx += 72
            for raw in drawn_ent_types:
                fill = color_for_type(raw, palette, type_colors)
                label = str(raw).replace("_", " ")
                parts.append(f'<rect x="{nx}" y="{ny - 6}" width="13" height="12" rx="2" '
                             f'fill="{esc(fill)}" stroke="{INK}" stroke-width="0.8"/>')
                parts.append(f'<text class="legend-node-label" x="{nx + 17}" y="{ny + 4}" '
                             f'font-size="{LEGEND_FONT}" fill="{INK}">{esc(label)}</text>')
                nx += 17 + len(label) * LEGEND_FONT * 0.56 + 16
        names = {
            "activates": "activates / promotes",
            "inhibits": "inhibits / represses",
            "binds": "binds (non-directional)",
            "modifies": "modifies",
            "transports": "transports / translocates",
            "recruits": "recruits",
            "indirect": "indirect / inferred",
            "precedes": "precedes (sequence)",
        }
        cx = lx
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
        # extra legend items (data encoding: color / size / line width → data),
        # stacked one per line so long meanings never collide with the node area
        for i, item in enumerate(legend_extra_items):
            key = str(item.get("key", item.get("name", "")))
            meaning = str(item.get("meaning", ""))
            value = item.get("value")
            color = item.get("color")
            size = item.get("size")
            if value is not None:
                text = f"{key} = {value}: {meaning}"
            elif key:
                text = f"{key}: {meaning}"
            else:
                text = meaning
            ly2 = int(canvas_h) - 26 - (len(legend_extra_items) - 1 - i) * 16
            swatch_w = 0
            if color:
                parts.append(f'<rect x="{lx}" y="{ly2-9}" width="14" height="14" '
                             f'rx="2" fill="{esc(str(color))}" stroke="{INK}" '
                             f'stroke-width="0.8"/>')
                swatch_w = 18
            elif size:
                parts.append(f'<circle cx="{lx+7}" cy="{ly2-2}" r="{esc(float(size))}" '
                             f'fill="{INK}" opacity="0.85"/>')
                swatch_w = 18
            parts.append(f'<text x="{lx+swatch_w}" y="{ly2+4}" font-size="{LEGEND_FONT}" '
                         f'fill="{INK}">{esc(text)}</text>')
        parts.append('</g>')

    parts.append('</svg>')
    svg = "\n".join(parts)

    Path(args.out).write_text(svg, encoding="utf-8")
    report = {
        "canvas": {"width": canvas_w, "height": int(canvas_h)},
        "nodes": {k: {"cx": round(v[0], 1), "cy": round(v[1], 1),
                      "w": round(v[2], 1), "h": round(v[3], 1)}
                  for k, v in node_boxes.items()},
        "groups": {k: {"cx": round(v[0], 1), "cy": round(v[1], 1),
                       "w": round(v[2], 1), "h": round(v[3], 1)}
                   for k, v in group_boxes.items()},
        "warnings": warnings,
    }
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    for w in warnings:
        print(f"WARN  {w}")
    print(f"rendered: {args.out} canvas={canvas_w}x{int(canvas_h)} "
          f"nodes={len(node_boxes)} edges={len([r for r in relations if r.get('type') in EDGE_TYPES])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
