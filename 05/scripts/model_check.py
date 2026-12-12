#!/usr/bin/env python3
"""Validate a graphical-abstract figure model (model.json) before rendering.

This is a superset of the relationship-schematic model checker: it validates
the entity/relation/group graph AND the graphical-abstract additions — panels
(question/method/results/conclusion), traceable keypoints, data encodings
(value -> visual channel) and annotations (scale bars / condition labels).

Exit codes:
  0  clean (warnings allowed)
  1  at least one fatal error (refuse to draw)
  2  usage error / unreadable model
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYMBOLS = HERE.parent / "symbols" / "symbols.json"

RELATION_TYPES = {
    "activates", "inhibits", "binds", "modifies", "transports",
    "indirect", "precedes", "contains", "parallels",
}
DIRECTIONS = {"A_to_B", "B_to_A", "bidirectional", "unknown"}
DATA_CHANNELS = {"color", "bar_height", "length", "area", "size"}
ANNOTATION_KINDS = {"scale_bar", "condition"}
ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def load_symbols():
    try:
        return json.loads(SYMBOLS.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"warn: cannot load {SYMBOLS}: {exc}; using built-in sets", file=sys.stderr)
        return {
            "relation_types": {t: {} for t in RELATION_TYPES},
            "directions": list(DIRECTIONS),
            "data_channels": {c: {} for c in DATA_CHANNELS},
        }


def _ev_quote(obj):
    return ((obj.get("evidence") or {}).get("quote") or "").strip()


def main(argv):
    if len(argv) != 2:
        print("usage: model_check.py <model.json>", file=sys.stderr)
        return 2
    path = Path(argv[1])
    try:
        model = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read model {path}: {exc}", file=sys.stderr)
        return 2
    if not isinstance(model, dict):
        print("error: model must be a JSON object", file=sys.stderr)
        return 1

    symbols = load_symbols()
    allowed_types = set(symbols.get("relation_types", RELATION_TYPES))
    allowed_directions = set(symbols.get("directions", DIRECTIONS))
    allowed_channels = set(symbols.get("data_channels", DATA_CHANNELS))

    errors = []
    warns = []

    entities = model.get("entities", [])
    relations = model.get("relations", [])
    groups = model.get("groups", [])
    panels = model.get("panels", [])
    encodings = model.get("data_encoding", [])
    annotations = model.get("annotations", [])

    if not isinstance(entities, list) or not isinstance(relations, list):
        errors.append("model_invalid_shape: entities/relations must be lists")

    # ---- entities ----
    entity_ids = []
    for i, e in enumerate(entities):
        if not isinstance(e, dict):
            errors.append(f"entity[{i}] not an object")
            continue
        eid = e.get("id")
        if not eid or not isinstance(eid, str):
            errors.append("entity_missing_id")
            continue
        if not ID_RE.match(eid):
            errors.append(f"id_needs_sanitising: {eid!r}")
        if eid in entity_ids:
            errors.append(f"duplicate_entity_id: {eid}")
        entity_ids.append(eid)
        if not e.get("label"):
            errors.append(f"entity_no_label: {eid}")
        if not _ev_quote(e):
            warns.append(f"entity_no_evidence: {eid}")

    # ---- groups ----
    group_ids = []
    for i, g in enumerate(groups):
        if not isinstance(g, dict):
            errors.append(f"group[{i}] not an object")
            continue
        gid = g.get("id")
        if not gid or not isinstance(gid, str):
            errors.append("group_missing_id")
            continue
        if gid in group_ids:
            errors.append(f"duplicate_group_id: {gid}")
        group_ids.append(gid)
        members = g.get("members", [])
        if not isinstance(members, list) or not members:
            warns.append(f"empty_group: {gid}")
        for m in members:
            if m not in entity_ids and m not in group_ids:
                errors.append(f"dangling_group_member: {gid} -> {m}")
            if m == gid:
                errors.append(f"group_self_containment: {gid}")

    known = set(entity_ids) | set(group_ids)

    # ---- relations ----
    relation_ids = []
    for i, r in enumerate(relations):
        if not isinstance(r, dict):
            errors.append(f"relation[{i}] not an object")
            continue
        rid = r.get("id") or f"r{i}"
        if rid in relation_ids:
            errors.append(f"duplicate_relation_id: {rid}")
        relation_ids.append(rid)
        frm, to = r.get("from"), r.get("to")
        if frm not in known:
            errors.append(f"dangling_relation_endpoint: {rid} from={frm!r}")
        if to not in known:
            errors.append(f"dangling_relation_endpoint: {rid} to={to!r}")
        rtype = r.get("type")
        if rtype not in allowed_types:
            errors.append(f"unknown_relation_type: {rid} type={rtype!r}")
        direction = r.get("direction")
        if direction not in allowed_directions:
            errors.append(f"invalid_direction: {rid} direction={direction!r}")
        if not _ev_quote(r):
            errors.append(f"relation_no_evidence: {rid}")
        if direction == "unknown":
            warns.append(f"direction_uncertain: {rid}")
        if frm == to and rtype in ("activates", "inhibits", "modifies", "transports", "indirect"):
            warns.append(f"self_loop: {rid} ({rtype} from {frm} to {to})")

    # cycle detection (directed rank graph)
    graph = {}
    for r in relations:
        t = r.get("type")
        if t not in ("activates", "inhibits", "modifies", "transports", "indirect", "precedes"):
            continue
        d = r.get("direction")
        if d == "A_to_B":
            src, dst = r.get("from"), r.get("to")
        elif d == "B_to_A":
            src, dst = r.get("to"), r.get("from")
        else:
            continue
        if src in known and dst in known:
            graph.setdefault(src, set()).add(dst)
    if _has_cycle(graph):
        warns.append("cycle_in_rank_graph")

    # containment sanity
    group_membership = {}
    for g in groups:
        for m in g.get("members", []):
            group_membership.setdefault(m, set()).add(g.get("id"))
    for r in relations:
        if r.get("type") == "contains":
            if r.get("to") not in group_membership:
                errors.append(f"contains_without_group: {r.get('id')} -> {r.get('to')}")

    # ---- panels (graphical-abstract core) ----
    panel_ids = []
    panel_id_set = set()
    for i, p in enumerate(panels):
        if not isinstance(p, dict):
            errors.append(f"panel[{i}] not an object")
            continue
        pid = p.get("id")
        if not pid or not isinstance(pid, str):
            errors.append("panel_missing_id")
            continue
        if pid in panel_id_set:
            errors.append(f"duplicate_panel_id: {pid}")
        panel_id_set.add(pid)
        panel_ids.append(pid)
        if not p.get("title"):
            errors.append(f"panel_no_title: {pid}")
        keypoints = p.get("keypoints", [])
        if not isinstance(keypoints, list):
            errors.append(f"panel_{pid}_keypoints_not_list")
            keypoints = []
        kp_ids = []
        for j, kp in enumerate(keypoints):
            if not isinstance(kp, dict):
                errors.append(f"keypoint[{pid}][{j}] not an object")
                continue
            kid = kp.get("id") or f"{pid}_kp{j}"
            if kid in kp_ids:
                errors.append(f"duplicate_keypoint_id: {kid}")
            kp_ids.append(kid)
            if not kp.get("text"):
                errors.append(f"keypoint_no_text: {kid}")
            if not _ev_quote(kp):
                warns.append(f"keypoint_no_evidence: {kid}")
        # caption_only keypoints (info that goes to the caption, not the figure)
        caption = p.get("caption_only", [])
        if caption is not None and not isinstance(caption, list):
            errors.append(f"panel_{pid}_caption_only_not_list")

    # reading order must reference declared panels
    order = model.get("reading_order")
    if order is not None:
        if not isinstance(order, list):
            errors.append("reading_order_must_be_list")
        else:
            for oid in order:
                if oid not in panel_id_set:
                    errors.append(f"reading_order_unknown_panel: {oid}")

    # panel membership of entities/relations must reference a declared panel
    for e in entities:
        if e.get("panel") is not None and e.get("panel") not in panel_id_set:
            errors.append(f"entity_unknown_panel: {e.get('id')} -> {e.get('panel')!r}")
    for r in relations:
        if r.get("panel") is not None and r.get("panel") not in panel_id_set:
            errors.append(f"relation_unknown_panel: {r.get('id')} -> {r.get('panel')!r}")

    # ---- data encoding ----
    enc_ids = []
    for i, enc in enumerate(encodings):
        if not isinstance(enc, dict):
            errors.append(f"data_encoding[{i}] not an object")
            continue
        eid = enc.get("id") or f"enc{i}"
        if eid in enc_ids:
            errors.append(f"duplicate_data_encoding_id: {eid}")
        enc_ids.append(eid)
        channel = enc.get("channel")
        if channel not in allowed_channels:
            errors.append(f"unknown_data_channel: {eid} channel={channel!r}")
        if enc.get("panel") is not None and enc.get("panel") not in panel_id_set:
            errors.append(f"data_encoding_unknown_panel: {eid} -> {enc.get('panel')!r}")
        entries = enc.get("entries", [])
        if not isinstance(entries, list) or not entries:
            errors.append(f"data_encoding_no_entries: {eid}")
            continue
        entry_ids = []
        for j, ent in enumerate(entries):
            if not isinstance(ent, dict):
                errors.append(f"encoding_entry[{eid}][{j}] not an object")
                continue
            tid = ent.get("id") or f"{eid}_{j}"
            if tid in entry_ids:
                errors.append(f"duplicate_encoding_entry_id: {tid}")
            entry_ids.append(tid)
            if not ent.get("label"):
                errors.append(f"encoding_entry_no_label: {tid}")
            # colour channel needs a colour; numeric channels need a value
            if channel == "color":
                if not ent.get("color"):
                    errors.append(f"encoding_entry_no_color: {tid}")
            elif not isinstance(ent.get("value"), (int, float)):
                errors.append(f"encoding_entry_no_value: {tid}")
            if not _ev_quote(ent):
                warns.append(f"encoding_entry_no_evidence: {tid}")
        # value monotonicity is a data-consistency hint, not a hard error
        if channel in ("bar_height", "length", "area", "size"):
            vals = [ent.get("value") for ent in entries if isinstance(ent.get("value"), (int, float))]
            if vals and (min(vals) < 0):
                errors.append(f"data_encoding_negative_value: {eid} (visual length/area cannot be negative)")

    # ---- annotations ----
    ann_ids = []
    for i, a in enumerate(annotations):
        if not isinstance(a, dict):
            errors.append(f"annotation[{i}] not an object")
            continue
        aid = a.get("id") or f"ann{i}"
        if aid in ann_ids:
            errors.append(f"duplicate_annotation_id: {aid}")
        ann_ids.append(aid)
        kind = a.get("kind")
        if kind not in ANNOTATION_KINDS:
            errors.append(f"unknown_annotation_kind: {aid} kind={kind!r}")
        if a.get("panel") is not None and a.get("panel") not in panel_id_set:
            errors.append(f"annotation_unknown_panel: {aid} -> {a.get('panel')!r}")
        if kind == "scale_bar":
            if not a.get("label"):
                errors.append(f"scale_bar_no_label: {aid}")
            if not isinstance(a.get("length"), (int, float)) or a.get("length") <= 0:
                errors.append(f"scale_bar_invalid_length: {aid}")
        elif kind == "condition":
            if not a.get("text"):
                errors.append(f"condition_no_text: {aid}")

    for e in errors:
        print(f"ERROR {e}")
    for w in warns:
        print(f"WARN  {w}")
    print(f"summary: entities={len(entities)} relations={len(relations)} "
          f"groups={len(groups)} panels={len(panels)} "
          f"data_encoding={len(encodings)} annotations={len(annotations)} "
          f"errors={len(errors)} warns={len(warns)}")
    return 1 if errors else 0


def _has_cycle(graph):
    WHITE, GRAY, BLACK = 0, 1, 2
    all_nodes = set(graph)
    for targets in graph.values():
        all_nodes.update(targets)
    color = {n: WHITE for n in all_nodes}

    def visit(n):
        color[n] = GRAY
        for m in graph.get(n, ()):
            if color[m] == GRAY:
                return True
            if color[m] == WHITE and visit(m):
                return True
        color[n] = BLACK
        return False

    for n in graph:
        if color[n] == WHITE and visit(n):
            return True
    return False


if __name__ == "__main__":
    sys.exit(main(sys.argv))
