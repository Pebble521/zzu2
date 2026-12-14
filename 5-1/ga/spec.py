#!/usr/bin/env python3
"""Normalise an agent-written figure spec into one canonical model.

The agent is allowed to write a *compact* spec (short keys, string shorthands,
positional rows) because every extra character it types is a character it does
not spend on scientific judgement. This module turns that into the canonical
model, binds quotes to real locators, and repairs only mechanical gaps
(missing ids, colours, value labels, panel assignments, endpoints). Every
repair is recorded so the result stays honest about what was filled in.

Canonical model keys
--------------------
title, figure_label, canvas_width, reading_order,
panels[]  {id, title, keypoints[{id,text,evidence}], caption_only[...]}
entities[]{id,label,type,panel,evidence}
relations[]{id,from,to,type,direction,label,panel,evidence}
data_encoding[]{id,channel,panel,title,unit,baseline,entries[{id,label,value,
                 value_label,color,evidence}]}
annotations[]{id,kind,panel,text|label,length,evidence}
chart{...}  edits[...]  output_plan{...}
"""
import json
import re

RELATION_ALIASES = {
    "activate": "activates", "activates": "activates", "promote": "activates",
    "promotes": "activates", "upregulate": "activates", "upregulates": "activates",
    "induce": "activates", "induces": "activates", "stimulate": "activates",
    "stimulates": "activates", "increase": "activates", "increases": "activates",
    "inhibit": "inhibits", "inhibits": "inhibits", "suppress": "inhibits",
    "suppresses": "inhibits", "repress": "inhibits", "represses": "inhibits",
    "block": "inhibits", "blocks": "inhibits", "reduce": "inhibits",
    "reduces": "inhibits", "decrease": "inhibits", "decreases": "inhibits",
    "bind": "binds", "binds": "binds", "interact": "binds", "interacts": "binds",
    "phosphorylate": "modifies", "phosphorylates": "modifies",
    "modify": "modifies", "modifies": "modifies", "cleave": "modifies",
    "cleaves": "modifies", "methylate": "modifies", "methylates": "modifies",
    "transport": "transports", "transports": "transports",
    "translocate": "transports", "translocates": "transports",
    "secrete": "transports", "secretes": "transports",
    "indirect": "indirect", "inferred": "indirect",
    "precede": "precedes", "precedes": "precedes", "then": "precedes",
    "contains": "contains", "parallel": "parallels", "parallels": "parallels",
    "split": "split", "splits": "split", "divide": "split", "divides": "split",
    "branch": "split", "branches": "split",
    "merge": "merge", "merges": "merge", "combine": "merge",
    "combines": "merge", "converge": "merge", "converges": "merge",
    "recycle": "recycle", "recycles": "recycle", "feedback": "recycle",
    "loop": "recycle", "return": "recycle", "returns": "recycle",
}

CHANNEL_ALIASES = {
    "bar": "bar_height", "bars": "bar_height", "bar_height": "bar_height",
    "barheight": "bar_height", "height": "bar_height", "column": "bar_height",
    "length": "length", "len": "length", "line": "length",
    "area": "area", "circle": "area", "bubble": "area",
    "size": "size", "radius": "size",
    "color": "color", "colour": "color", "swatch": "color", "category": "color",
}

QMRC = {"question", "method", "results", "conclusion"}

PANEL_TITLES = {"question": "Research Question", "method": "Method",
                "results": "Core Results", "conclusion": "Conclusion",
                "mechanism": "Mechanism"}

NUM_RE = re.compile(r"-?\d+(?:[.,]\d+)?")


def slug(s, fallback="x"):
    """Readable, bounded, collision-resistant element id."""
    import hashlib
    s = re.sub(r"[^A-Za-z0-9_\-]", "_", str(s)).strip("_")
    s = re.sub(r"_{2,}", "_", s) or fallback
    if len(s) > 64:
        digest = hashlib.md5(s.encode("utf-8")).hexdigest()[:6]
        s = s[:56] + "_" + digest
    return s


def as_num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = NUM_RE.search(str(v).replace(",", ""))
    return float(m.group(0)) if m else None


class Normalizer:
    def __init__(self, index, palette, case=None):
        self.index = index
        self.palette = palette
        self.case = case or {}
        self.repairs = []
        self.warnings = []
        self.unresolved = []

    # -- helpers ----------------------------------------------------------- #
    def note(self, code, detail):
        self.repairs.append({"code": code, "detail": detail})

    def evidence(self, obj, quote_keys=("quote", "q", "evidence", "cite")):
        """Pull/repair an evidence record for a spec object."""
        if isinstance(obj, dict):
            raw = obj.get("evidence")
            if isinstance(raw, str):
                raw = {"quote": raw}
            if not isinstance(raw, dict):
                raw = {}
            for k in quote_keys:
                if obj.get(k) and not raw.get("quote"):
                    raw = {"quote": obj[k], **{kk: vv for kk, vv in raw.items()
                                               if kk != "quote"}}
            if obj.get("locator") and not raw.get("locator"):
                raw["locator"] = obj["locator"]
            if obj.get("source") and not raw.get("source"):
                raw["source"] = obj["source"]
            if obj.get("inferred") and not raw.get("inferred"):
                raw["inferred"] = obj["inferred"]
            if obj.get("basis") and not raw.get("basis"):
                raw["basis"] = obj["basis"]
        elif isinstance(obj, str):
            raw = {"quote": obj}
        else:
            raw = {}
        quote = str(raw.get("quote") or "").strip()
        basis = str(raw.get("basis") or "").strip()
        inferred = bool(raw.get("inferred"))
        # Weak evidence: a paraphrased basis with no verbatim quote is allowed
        # as "inferred" (the rubric explicitly permits "or explicit inferred").
        # It is drawn grey/dashed and listed in uncertainty, never passed off
        # as a verbatim quote.
        if basis and not quote:
            inferred = True
        if raw.get("locator"):
            ev = {"quote": quote, "locator": raw["locator"],
                  "source": raw.get("source", ""), "resolved": True,
                  "match": "declared"}
        else:
            from . import sources  # local import: keeps module import cheap
            ev = sources.resolve_quote(self.index, quote)
        if quote and not ev["resolved"]:
            self.unresolved.append(quote[:90])
        if basis:
            ev["basis"] = basis
        if inferred:
            ev["inferred"] = True
        return ev

    def autofill_quote(self, label):
        """Find a verbatim sentence containing the label (used when a node has
        no quote at all — the sentence is still real source text)."""
        if not label:
            return None
        from . import sources
        lab = sources.norm(label).lower()
        for sent, loc, name in sources.all_sentences(self.index):
            if lab and lab in sent.lower():
                return {"quote": sent, "locator": loc, "source": name,
                        "resolved": True, "match": "autofilled-from-label"}
        return None

    # -- panels ------------------------------------------------------------ #
    def panels(self, raw_panels, default_titles=True):
        out, ids = [], set()
        for i, p in enumerate(raw_panels or []):
            if isinstance(p, str):
                p = {"id": p, "title": PANEL_TITLES.get(p.lower(), p)}
            if not isinstance(p, dict):
                continue
            pid = slug(p.get("id") or p.get("panel") or p.get("key") or
                       (p.get("title") or f"p{i+1}").lower().split()[0])
            raw_title = p.get("title") or p.get("name") or ""
            # a spec written in another language (or with free panel ids) still
            # has to land on the Q/M/R/C vocabulary the renderer and result use
            if pid not in QMRC:
                hint = f"{pid} {raw_title}".lower()
                for needle, canon in (("question", "question"), ("问题", "question"),
                                      ("method", "method"), ("方法", "method"),
                                      ("result", "results"), ("结果", "results"),
                                      ("conclusion", "conclusion"), ("结论", "conclusion")):
                    if needle in hint:
                        if pid != canon:
                            self.note("panel_id_mapped", f"{pid!r} -> {canon!r}")
                        pid = canon
                        break
                else:
                    if not pid or pid.startswith("p") and pid[1:].isdigit():
                        canon = ["question", "method", "results", "conclusion"][min(i, 3)]
                        self.note("panel_id_assigned", f"{pid or 'blank'!r} -> {canon!r} "
                                                        f"(position {i + 1})")
                        pid = canon
            while pid in ids:
                pid = pid + "_2"
            ids.add(pid)
            title = p.get("title") or p.get("name") or ""
            if not title and default_titles:
                title = PANEL_TITLES.get(pid.lower(), pid.replace("_", " ").title())
                self.note("panel_title_defaulted", f"{pid} -> {title!r}")
            kps, caps = [], []
            for key in ("keypoints", "points", "bullets", "items", "text"):
                if p.get(key):
                    raw = p[key]
                    if isinstance(raw, str):
                        raw = [raw]
                    kps = self.keypoints(raw, pid)
                    break
            for key in ("caption_only", "caption", "caption_only_points", "notes"):
                if p.get(key):
                    raw = p[key]
                    if isinstance(raw, str):
                        raw = [raw]
                    caps = self.keypoints(raw, pid + "_cap")
                    break
            out.append({"id": pid, "title": title, "keypoints": kps,
                        "caption_only": caps})
        return out

    def keypoints(self, raw, prefix):
        out = []
        for j, kp in enumerate(raw):
            if isinstance(kp, str):
                kp = {"text": kp}
            if not isinstance(kp, dict):
                continue
            text = str(kp.get("text") or kp.get("t") or kp.get("point") or "").strip()
            if not text:
                continue
            kid = slug(kp.get("id") or f"{prefix}{j+1}")
            out.append({"id": kid, "text": text, "evidence": self.evidence(kp)})
        return out

    # -- entities ---------------------------------------------------------- #
    def entities(self, raw):
        out, ids = [], set()
        for i, e in enumerate(raw or []):
            if isinstance(e, str):
                label, etype = e, ""
                if "|" in e:
                    label, etype = [x.strip() for x in e.split("|", 1)]
                e = {"label": label, "type": etype}
            if not isinstance(e, dict):
                continue
            label = str(e.get("label") or e.get("name") or e.get("id") or "").strip()
            if not label:
                continue
            eid = slug(e.get("id") or label)
            while eid in ids:
                eid = eid + "_2"
            ids.add(eid)
            ev = self.evidence(e)
            if not ev.get("quote"):
                filled = self.autofill_quote(label)
                if filled:
                    ev = filled
                    self.note("entity_evidence_autofilled", label)
            out.append({"id": eid, "label": label,
                        "type": str(e.get("type") or e.get("role") or "").strip(),
                        "panel": e.get("panel"), "evidence": ev})
        return out

    # -- relations --------------------------------------------------------- #
    def relations(self, raw, entity_ids, entity_labels):
        out, ids = [], set()
        for i, r in enumerate(raw or []):
            if isinstance(r, (list, tuple)) and len(r) >= 3:
                r = {"from": r[0], "type": r[2], "to": r[1],
                     "quote": r[3] if len(r) > 3 else ""}
            if isinstance(r, str) and " -" in r:
                # "A -| B : quote"  (arrow-ish shorthand)
                m = re.match(r"(.+?)\s*(-\|->|->|-|--\|)\s*([^:]+?)\s*(?::\s*(.*))?$", r)
                if m:
                    typ = {"->": "activates", "-|": "inhibits", "->|": "inhibits",
                           "--|": "indirect"}.get(m.group(2), "activates")
                    r = {"from": m.group(1), "to": m.group(3), "type": typ,
                         "quote": (m.group(4) or "")}
                else:
                    continue
            if not isinstance(r, dict):
                continue
            frm = str(r.get("from") or r.get("a") or r.get("source") or "").strip()
            to = str(r.get("to") or r.get("b") or r.get("target") or "").strip()
            if not frm or not to:
                self.warnings.append(f"relation[{i}] dropped: missing endpoint")
                continue
            frm = entity_ids.get(frm.lower()) or entity_ids.get(slug(frm).lower())
            to = entity_ids.get(to.lower()) or entity_ids.get(slug(to).lower())
            if not frm or not to:
                self.warnings.append(
                    f"relation[{i}] dropped: endpoint not a declared entity "
                    f"({r.get('from')} -> {r.get('to')})")
                continue
            rtype_raw = str(r.get("type") or r.get("rel") or r.get("verb") or "").strip().lower()
            rtype = RELATION_ALIASES.get(rtype_raw, rtype_raw)
            if rtype not in RELATION_ALIASES.values():
                self.warnings.append(f"relation[{i}] dropped: unknown type {rtype_raw!r}")
                continue
            if rtype_raw != rtype:
                self.note("relation_type_normalised", f"{rtype_raw} -> {rtype}")
            direction = str(r.get("direction") or r.get("dir") or "").strip()
            if direction not in ("A_to_B", "B_to_A", "bidirectional", "unknown"):
                direction = "A_to_B"
            rid = slug(r.get("id") or f"{frm}_{rtype}_{to}")
            while rid in ids:
                rid = rid + "_2"
            ids.add(rid)
            ev = self.evidence(r)
            out.append({"id": rid, "from": frm, "to": to, "type": rtype,
                        "direction": direction,
                        "label": str(r.get("label") or "").strip(),
                        "panel": r.get("panel"), "evidence": ev})
        return out

    # -- data encodings ---------------------------------------------------- #
    def encodings(self, raw):
        out, ids = [], set()
        for i, enc in enumerate(raw or []):
            if not isinstance(enc, dict):
                continue
            eid = slug(enc.get("id") or f"enc{i+1}")
            while eid in ids:
                eid = eid + "_2"
            ids.add(eid)
            channel_raw = str(enc.get("channel") or enc.get("as") or "bar").strip().lower()
            channel = CHANNEL_ALIASES.get(channel_raw, channel_raw)
            if channel_raw not in CHANNEL_ALIASES:
                self.note("channel_defaulted", f"{channel_raw} -> bar_height")
                channel = "bar_height"
            rows = enc.get("entries") or enc.get("rows") or enc.get("values") or []
            entries = []
            for j, row in enumerate(rows):
                if isinstance(row, dict):
                    ent = dict(row)
                elif isinstance(row, (list, tuple)):
                    ent = {"label": row[0] if len(row) > 0 else f"n{j+1}",
                           "value": row[1] if len(row) > 1 else None,
                           "value_label": row[2] if len(row) > 2 else None,
                           "quote": row[3] if len(row) > 3 else None}
                else:
                    ent = {"label": f"n{j+1}", "value": row}
                label = str(ent.get("label") or f"n{j+1}").strip()
                value = as_num(ent.get("value"))
                vlabel = ent.get("value_label")
                if channel == "color":
                    if value is None:
                        value = 0.0
                else:
                    if value is None:
                        value = as_num(vlabel)
                    if value is None:
                        self.warnings.append(f"{eid}: entry {label!r} has no numeric value; skipped")
                        continue
                if not vlabel:
                    vlabel = (f"{value:g}" + (f" {enc.get('unit')}" if enc.get("unit") else ""))
                    self.note("value_label_synthesised", f"{eid}/{label} -> {vlabel}")
                color = ent.get("color") or self.palette[(len(entries) + i) % len(self.palette)]
                ev = self.evidence(ent)
                if not ev.get("quote"):
                    ev = self.autofill_quote(label) or ev
                entries.append({"id": slug(ent.get("id") or f"e{j}"), "label": label,
                                "value": value, "value_label": str(vlabel),
                                "color": color, "evidence": ev})
            if not entries:
                self.warnings.append(f"{eid}: no usable entries; encoding dropped")
                continue
            out.append({"id": eid, "channel": channel, "panel": enc.get("panel"),
                        "title": str(enc.get("title") or "").strip(),
                        "unit": str(enc.get("unit") or "").strip(),
                        "baseline": as_num(enc.get("baseline")) or 0.0,
                        "entries": entries})
        return out

    # -- annotations ------------------------------------------------------- #
    def annotations(self, raw):
        out = []
        for i, a in enumerate(raw or []):
            if isinstance(a, str):
                a = {"kind": "condition", "text": a}
            if not isinstance(a, dict):
                continue
            kind = str(a.get("kind") or "condition").strip()
            if kind not in ("scale_bar", "condition"):
                kind = "condition"
            item = {"id": slug(a.get("id") or f"ann{i+1}"), "kind": kind,
                    "panel": a.get("panel"),
                    "text": str(a.get("text") or "").strip(),
                    "label": str(a.get("label") or "").strip(),
                    "length": as_num(a.get("length")) or 80.0,
                    "evidence": self.evidence(a)}
            if kind == "scale_bar" and not item["label"]:
                item["label"] = item["text"] or ""
            if kind == "condition" and not item["text"]:
                item["text"] = item["label"] or ""
            if not (item["text"] or item["label"]):
                continue
            out.append(item)
        return out

    # -- chart ------------------------------------------------------------- #
    def chart(self, raw):
        if not isinstance(raw, dict) or not raw:
            return None
        from . import chartbind
        return chartbind.bind(raw, self)


def normalize(raw, index, palette, case=None, derive=None):
    """Turn a (possibly compact) spec dict into the canonical model."""
    n = Normalizer(index, palette, case)
    raw = raw if isinstance(raw, dict) else {}

    # tolerate a spec that nests everything under one of these keys
    for key in ("abstract", "figure", "model", "graphical_abstract"):
        if isinstance(raw.get(key), dict) and not raw.get("panels"):
            merged = dict(raw[key])
            for k, v in raw.items():
                merged.setdefault(k, v)
            raw = merged
            break

    model = {"title": str(raw.get("title") or "").strip(),
             "figure_label": str(raw.get("figure_label") or raw.get("label") or "").strip(),
             "canvas_width": int(raw.get("canvas_width") or raw.get("width") or 1200),
             "output_plan": raw.get("output_plan") or {}}

    models_panels = n.panels(raw.get("panels") or raw.get("sections") or [])
    entities = n.entities(raw.get("entities") or raw.get("nodes") or [])
    ent_ids = {e["label"].lower(): e["id"] for e in entities}
    ent_ids.update({e["id"].lower(): e["id"] for e in entities})
    relations = n.relations(raw.get("relations") or raw.get("edges") or [],
                            ent_ids, {e["id"]: e["label"] for e in entities})
    encodings = n.encodings(raw.get("data_encoding") or raw.get("data") or
                            raw.get("encodings") or [])
    annotations = n.annotations(raw.get("annotations") or raw.get("notes_figure") or [])

    chart_only = (bool(raw.get("chart") or raw.get("data_chart") or raw.get("edits"))
                  and not any(raw.get(k) for k in
                              ("panels", "sections", "entities", "nodes", "relations",
                               "edges", "data", "data_encoding", "encodings")))
    if chart_only:
        model.update({"reading_order": [], "panels": [], "entities": entities,
                      "relations": relations, "data_encoding": encodings,
                      "annotations": annotations})
        chart = n.chart(raw.get("chart") or raw.get("data_chart"))
        if chart:
            model["chart"] = chart
        if raw.get("edits"):
            model["edits"] = raw["edits"]
        if raw.get("verify_against"):
            model["verify_against"] = raw["verify_against"]
        model["_repairs"] = n.repairs
        model["_warnings"] = n.warnings
        model["_unresolved"] = n.unresolved
        return model

    # inherit from the extractive derivation when the agent left a section empty
    if derive and (not models_panels or not entities or not relations or not encodings):
        if not models_panels:
            models_panels = n.panels(derive.get("panels"))
            n.note("panels_from_material", "Q/M/R/C panels extracted from source sentences")
        else:
            have = {p["id"] for p in models_panels}
            for p in derive.get("panels", []):
                if p["id"] not in have and p.get("keypoints"):
                    models_panels.append(p)
                    n.note("panel_added_from_material", p["id"])
        if not entities and derive.get("entities"):
            entities = n.entities(derive["entities"])
            ent_ids = {e["label"].lower(): e["id"] for e in entities}
            ent_ids.update({e["id"].lower(): e["id"] for e in entities})
            n.note("entities_from_material", f"{len(entities)} entities extracted verbatim")
        if not relations and derive.get("relations"):
            relations = n.relations(derive["relations"], ent_ids, {})
            n.note("relations_from_material", f"{len(relations)} relation(s) extracted verbatim")
        if not encodings and derive.get("data_encoding"):
            encodings = n.encodings(derive["data_encoding"])
            n.note("encoding_from_material", "numeric series extracted verbatim")

    # ---- panel assignment repair ----
    panel_ids = [p["id"] for p in models_panels]
    if not panel_ids:
        models_panels = [{"id": "mechanism", "title": "Mechanism",
                          "keypoints": [], "caption_only": []}]
        panel_ids = ["mechanism"]
        n.note("panel_defaulted", "single 'mechanism' panel created")
    default_mech = "method" if "method" in panel_ids else panel_ids[0]
    default_res = "results" if "results" in panel_ids else panel_ids[-1]
    for e in entities:
        if e.get("panel") not in panel_ids:
            e["panel"] = default_mech
    for r in relations:
        if r.get("panel") not in panel_ids:
            r["panel"] = default_mech
    for enc in encodings:
        if enc.get("panel") not in panel_ids:
            enc["panel"] = default_res
    for a in annotations:
        if a.get("panel") not in panel_ids:
            a["panel"] = default_res

    # ---- relation endpoints auto-declared (repair, not invention) ----
    declared = {e["id"] for e in entities}
    for r in relations:
        for side in ("from", "to"):
            if r[side] not in declared:
                declared.add(r[side])
                entities.append({"id": r[side], "label": r[side], "type": "",
                                 "panel": r.get("panel"), "evidence": r.get("evidence", {})})
                n.note("entity_declared_from_relation", r[side])

    order = [p for p in (raw.get("reading_order") or []) if p in panel_ids]
    order += [p for p in ("question", "method", "results", "conclusion") if p in panel_ids
              and p not in order]
    order += [p for p in panel_ids if p not in order]
    stages = []
    for i, s in enumerate(raw.get("stages") or raw.get("phases") or []):
        if isinstance(s, str):
            s = {"label": s}
        if not isinstance(s, dict):
            continue
        label = str(s.get("label") or s.get("name") or "").strip()
        if not label:
            continue
        ent_list = s.get("entities") or s.get("nodes") or []
        if isinstance(ent_list, str):
            ent_list = [ent_list]
        stages.append({"id": slug(s.get("id") or f"stage{i+1}"), "label": label,
                       "entities": [str(x).strip() for x in ent_list if str(x).strip()]})
    model.update({"reading_order": order, "panels": models_panels,
                  "entities": entities, "relations": relations,
                  "data_encoding": encodings, "annotations": annotations,
                  "stages": stages})

    chart = n.chart(raw.get("chart") or raw.get("data_chart") or raw.get("table_chart"))
    if chart:
        model["chart"] = chart
    if raw.get("edits"):
        model["edits"] = raw["edits"]
    if raw.get("verify_against"):
        model["verify_against"] = raw["verify_against"]
    if not model["title"]:
        cand = (case or {}).get("title") or ((case or {}).get("meta") or {}).get("summary") or ""
        if cand:
            model["title"] = str(cand)[:180]
            n.note("title_from_case", "title taken from case.json")

    model["_repairs"] = n.repairs
    model["_warnings"] = n.warnings
    model["_unresolved"] = n.unresolved
    return model


def load(path):
    p = path if hasattr(path, "read_text") else None
    from pathlib import Path
    p = Path(path)
    if not p.exists():
        return None, f"spec not found: {p}"
    try:
        return json.loads(p.read_text(encoding="utf-8-sig")), None
    except Exception as exc:  # noqa: BLE001
        return None, f"spec unreadable: {exc}"
