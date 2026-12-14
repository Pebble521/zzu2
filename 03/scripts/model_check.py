#!/usr/bin/env python3
"""Validate a figure model (model.json) before rendering.

Exit codes:
  0  clean (warnings allowed)
  1  at least one fatal error (refuse to draw)
  2  usage error / unreadable model

Errors are semantic violations that would produce a wrong or untraceable
figure. Warnings are legitimate scientific states that must be preserved
(e.g. a relation with unknown direction, an entity without a verbatim quote).
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYMBOLS = HERE.parent / "symbols" / "symbols.json"

RELATION_TYPES = {
    "activates", "inhibits", "binds", "modifies", "transports",
    "recruits", "indirect", "precedes", "contains", "parallels",
}
DIRECTIONS = {"A_to_B", "B_to_A", "bidirectional", "unknown"}
ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


def load_symbols():
    try:
        return json.loads(SYMBOLS.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"warn: cannot load {SYMBOLS}: {exc}; using built-in relation set", file=sys.stderr)
        return {"relation_types": {t: {} for t in RELATION_TYPES}}


def main(argv):
    if len(argv) != 2:
        print("usage: model_check.py <model.json>", file=sys.stderr)
        return 2
    path = Path(argv[1])
    try:
        model = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read model {path}: {exc}", file=sys.stderr)
        return 2
    if not isinstance(model, dict):
        print("error: model must be a JSON object", file=sys.stderr)
        return 1

    symbols = load_symbols()
    allowed_types = set(symbols.get("relation_types", RELATION_TYPES))
    allowed_directions = set(symbols.get("directions", DIRECTIONS))

    errors = []
    warns = []

    entities = model.get("entities", [])
    relations = model.get("relations", [])
    groups = model.get("groups", [])

    if not isinstance(entities, list) or not isinstance(relations, list):
        errors.append("model_invalid_shape: entities/relations must be lists")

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
        ev = e.get("evidence") or {}
        quote = (ev.get("quote") or "").strip()
        if not quote:
            warns.append(f"entity_no_evidence: {eid}")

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
        direction = r.get("direction") or "A_to_B"
        if direction not in allowed_directions:
            errors.append(f"invalid_direction: {rid} direction={direction!r}")
        elif not r.get("direction"):
            # from -> to is the sentence direction; defaulting here keeps the
            # rank graph intact instead of collapsing every entity to one column
            warns.append(f"direction_defaulted: {rid} (from -> to assumed)")
        ev = r.get("evidence") or {}
        quote = (ev.get("quote") or "").strip()
        locator = (ev.get("locator") or "").strip()
        source = (ev.get("source") or "").strip()
        if not quote:
            if not locator and not source:
                errors.append(f"relation_no_evidence: {rid}")
            else:
                warns.append(f"relation_unquoted: {rid} (located but no verbatim quote)")
        if direction == "unknown":
            warns.append(f"direction_uncertain: {rid}")
        if frm == to and rtype in ("activates", "inhibits", "modifies", "transports", "indirect"):
            warns.append(f"self_loop: {rid} ({rtype} from {frm} to {to})")

    # cycle detection on the directed rank graph (activates/inhibits/modifies/
    # transports/indirect/precedes with A_to_B or B_to_A direction).
    graph = {}
    for r in relations:
        t = r.get("type")
        if t not in ("activates", "inhibits", "modifies", "transports", "recruits", "indirect", "precedes"):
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

    # containment sanity: a contains relation must have a group whose members
    # include the target.
    group_membership = {}
    for g in groups:
        for m in g.get("members", []):
            group_membership.setdefault(m, set()).add(g.get("id"))
    for r in relations:
        if r.get("type") == "contains":
            if r.get("to") not in group_membership:
                errors.append(f"contains_without_group: {r.get('id')} -> {r.get('to')}")

    # --- compartment validation (biological topology) ---
    compartments = model.get("compartments") or []
    if not isinstance(compartments, list):
        errors.append("compartments_not_a_list")
        compartments = []
    comp_ids = []
    for i, c in enumerate(compartments):
        if not isinstance(c, dict):
            errors.append(f"compartment[{i}] not an object")
            continue
        cid = c.get("id")
        if not cid or not isinstance(cid, str):
            errors.append("compartment_missing_id")
            continue
        if cid in comp_ids:
            errors.append(f"duplicate_compartment_id: {cid}")
        comp_ids.append(cid)
        if not c.get("label"):
            warns.append(f"compartment_no_label: {cid}")
    if compartments:
        # entities referencing an unknown compartment
        for e in entities:
            ecomp = e.get("compartment")
            if ecomp and ecomp not in comp_ids:
                errors.append(f"entity_unknown_compartment: {e.get('id')} -> {ecomp!r}")
        # membrane compartment should carry membrane: true to be drawn as a membrane line
        for c in compartments:
            if c.get("membrane") is True:
                warns.append(f"compartment_membrane: {c.get('id')} drawn as a membrane band")

    # --- data encoding sanity (size_encoding / legend_extra) ---
    size_encoding = model.get("size_encoding")
    if size_encoding is not None and not isinstance(size_encoding, dict):
        errors.append("size_encoding_must_be_object")
    if size_encoding and isinstance(size_encoding, dict):
        scale = size_encoding.get("scale", "area")
        if scale not in ("area", "linear"):
            warns.append(f"size_encoding_unknown_scale: {scale!r} (fallback area)")
        if not size_encoding.get("field") and not size_encoding.get("meaning"):
            warns.append("size_encoding_no_field: size legend has no field/meaning")
    legend_extra = model.get("legend_extra")
    if legend_extra is not None and not isinstance(legend_extra, list):
        errors.append("legend_extra_must_be_list")
    if isinstance(legend_extra, list):
        for i, item in enumerate(legend_extra):
            if not isinstance(item, dict) or not (item.get("key") or item.get("name") or item.get("meaning")):
                warns.append(f"legend_extra_item_incomplete: {i}")
    for e in entities:
        if "size_value" in e and not isinstance(e.get("size_value"), (int, float)):
            warns.append(f"entity_size_value_non_numeric: {e.get('id')}")

    for e in errors:
        print(f"ERROR {e}")
    for w in warns:
        print(f"WARN  {w}")
    print(f"summary: entities={len(entities)} relations={len(relations)} "
          f"groups={len(groups)} errors={len(errors)} warns={len(warns)}")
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
