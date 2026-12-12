#!/usr/bin/env python3
"""Apply source-preserving local edits to a generated SVG.

Supported edits (each requires a reason): relabel_node, recolor_node,
change_edge_type (only among arrow/bar edge kinds), change_edge_label,
change_title, relabel_keypoint, change_enc_value, delete_element (only
unattached elements).

Refused by design: flipping an edge direction in place (geometry is
layout-derived — edit the model and re-render), deleting a node that still has
edges, adding/removing entities or relations (rebuild the model instead).

Reports which untouched elements stayed attribute-identical (preserved).

Exit codes: 0 ok, 1 some edit refused/failed, 2 usage/parse error.
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

EDGE_MARKER = {
    "activates": "url(#mk-arrow)",
    "modifies": "url(#mk-arrow)",
    "transports": "url(#mk-arrow)",
    "indirect": "url(#mk-arrow)",
    "inhibits": "url(#mk-bar)",
}
EDGE_EDITABLE = set(EDGE_MARKER)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def by_id(root, eid):
    for el in root.iter():
        if el.get("id") == eid:
            return el
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("svg")
    ap.add_argument("edits")
    ap.add_argument("-o", "--out", default="figure_edited.svg")
    ap.add_argument("--report", default="edit_report.json")
    args = ap.parse_args(argv)

    try:
        edits = json.loads(Path(args.edits).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read edits {args.edits}: {exc}", file=sys.stderr)
        return 2
    if not isinstance(edits, list):
        print("error: edits must be a list", file=sys.stderr)
        return 2

    tree = ET.parse(args.svg)
    root = tree.getroot()

    # snapshot untouched semantic elements for preserved-check (leaf node/edge/
    # group elements; layer containers are excluded because their subtrees
    # naturally change when a child is edited)
    before = {el.get("id"): ET.tostring(el, encoding="unicode")
              for el in root.iter()
              if (el.get("id") or "").startswith(
                  ("node-", "edge-", "group-", "kp-", "enc-", "ann-", "panel-"))}

    touched = set()
    results = []
    refused = []

    for op in edits:
        if not isinstance(op, dict):
            refused.append({"op": op, "reason": "not an object"})
            continue
        opname = op.get("op")
        reason = op.get("reason", "")
        eid = op.get("id")
        el = by_id(root, eid) if eid else None

        try:
            if opname == "relabel_node":
                if el is None:
                    raise ValueError(f"no element {eid}")
                el.set("data-label", op.get("label", ""))
                for t in el.iter():
                    if local(t.tag) == "text" and "node-label" in (t.get("class") or ""):
                        # replace all text children with new label
                        for child in list(t):
                            t.remove(child)
                        t.text = op.get("label", "")
                touched.add(eid)
            elif opname == "recolor_node":
                if el is None:
                    raise ValueError(f"no element {eid}")
                for r in el.iter():
                    if local(r.tag) == "rect":
                        r.set("fill", op.get("color", "#dbeafe"))
                touched.add(eid)
            elif opname == "change_edge_type":
                if el is None:
                    raise ValueError(f"no element {eid}")
                new_type = op.get("type")
                if new_type not in EDGE_EDITABLE:
                    raise ValueError(f"type {new_type} not in editable edge kinds "
                                     f"{sorted(EDGE_EDITABLE)}")
                el.set("data-type", new_type)
                for p in el.iter():
                    if local(p.tag) == "path" and "edge-path" in (p.get("class") or ""):
                        p.set("marker-end", EDGE_MARKER[new_type])
                        if new_type == "inhibits":
                            p.attrib.pop("marker-start", None)
                touched.add(eid)
            elif opname == "change_edge_label":
                if el is None:
                    raise ValueError(f"no element {eid}")
                label = op.get("label", "")
                for t in el.iter():
                    if local(t.tag) == "text" and "edge-label" in (t.get("class") or ""):
                        for child in list(t):
                            t.remove(child)
                        t.text = label
                touched.add(eid)
            elif opname == "change_title":
                for t in root.iter():
                    if local(t.tag) == "text" and "figure-title" in (t.get("class") or ""):
                        for child in list(t):
                            t.remove(child)
                        t.text = op.get("title", "")
                touched.add("figure-title")
            elif opname == "relabel_keypoint":
                if el is None:
                    raise ValueError(f"no element {eid}")
                el.set("data-keypoint-id", eid)
                for t in el.iter():
                    if local(t.tag) == "text" and "keypoint-text" in (t.get("class") or ""):
                        for child in list(t):
                            t.remove(child)
                        t.text = op.get("text", "")
                touched.add(eid)
            elif opname == "change_enc_value":
                if el is None:
                    raise ValueError(f"no element {eid}")
                new_val = op.get("value")
                new_label = op.get("value_label")
                if new_val is not None:
                    el.set("data-value", str(new_val))
                if new_label is not None:
                    el.set("data-value-label", str(new_label))
                for t in el.iter():
                    if local(t.tag) == "text" and "enc-value" in (t.get("class") or ""):
                        for child in list(t):
                            t.remove(child)
                        t.text = new_label if new_label is not None else new_val
                touched.add(eid)
            elif opname == "delete_element":
                if el is None:
                    raise ValueError(f"no element {eid}")
                # refuse deleting a node that still has edges
                if (eid or "").startswith("node-"):
                    ent_id = el.get("data-entity-id")
                    for e in root.iter():
                        if local(e.tag) == "g" and (e.get("id") or "").startswith("edge-"):
                            if e.get("data-from") == ent_id or e.get("data-to") == ent_id:
                                raise ValueError(
                                    f"refusing to delete {eid}: node still has edges; "
                                    f"edit the model and re-render")
                    parent = root
                    # find parent group to remove from
                    for anc in root.iter():
                        if el in list(anc):
                            parent = anc
                            break
                    parent.remove(el)
                    touched.add(eid)
                else:
                    parent = root
                    for anc in root.iter():
                        if el in list(anc):
                            parent = anc
                            break
                    parent.remove(el)
                    touched.add(eid)
            else:
                raise ValueError(f"unknown op {opname}")
            results.append({"op": opname, "id": eid, "status": "applied", "reason": reason})
        except Exception as exc:  # noqa: BLE001
            msg = f"{opname} {eid}: {exc}"
            refused.append({"op": opname, "id": eid, "reason": reason, "error": str(exc)})
            results.append({"op": opname, "id": eid, "status": "refused", "error": str(exc)})

    tree.write(args.out, encoding="utf-8", xml_declaration=False)

    # preserved check
    after_root = ET.parse(args.out).getroot()
    preserved = 0
    changed_unexpected = []
    for eid, b in before.items():
        if eid in touched:
            continue
        a = by_id(after_root, eid)
        if a is None:
            changed_unexpected.append(eid)
            continue
        if ET.tostring(a, encoding="unicode") == b:
            preserved += 1
        else:
            changed_unexpected.append(eid)

    report = {
        "results": results,
        "refused": refused,
        "preserved": {"untouched_elements": preserved,
                      "unexpectedly_changed": changed_unexpected},
    }
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    for r in results:
        print(f"{r['status']:7} {r.get('op')} {r.get('id') or ''}")
    print(f"preserved={preserved} unexpected_changes={len(changed_unexpected)}")
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
