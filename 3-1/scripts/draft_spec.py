#!/usr/bin/env python3
"""Heuristic spec draft from parsed materials (budget fallback + accelerator).

Conservatively mines candidate entities and relations from the materials index
produced by parse_sources.py, every candidate carrying a verbatim quote and a
``_draft`` marker. This is NOT a substitute for scientific judgement: the Agent
MUST review each entry (drop wrong edges, fix entity type/compartment, add the
main path) before delivering. If the budget is exhausted, the reviewed-by-flag
draft is an honest fallback — not a silent success.

Exit codes: 0 ok, 2 usage.
"""
import argparse
import json
import re
import sys
from pathlib import Path

# (label, type) — a compact lexicon of common bio vocabulary for the prompt,
# used only to seed candidate detection, never to assert truth.
TOKEN_RE = re.compile(
    r"\b(?:[A-Z][A-Z0-9]{1,9}(?:-[A-Z0-9]{1,6})?|"
    r"[A-Za-z][A-Za-z0-9]{2,20}(?:-[A-Za-z0-9]{2,12})?)\b")
ACTION_VERBS = ("activates", "inhibits", "binds", "phosphorylates", "ubiquitinates",
                "recruits", "translocates", "transports", "induces", "suppresses",
                "promotes", "blocks", "mediates", "regulates", "interacts",
                "degrades", "cleaves", "acetylates", "methylates", "dephosphorylates")


def _candidate_entities(texts):
    """Yield (name, locator, quote) candidates: gene-like tokens + capitalized names."""
    seen = {}
    for locator, text in texts:
        for m in TOKEN_RE.finditer(text):
            tok = m.group(0)
            if len(tok) < 2 or tok.lower() in ("the", "and", "for", "with", "figure", "table"):
                continue
            # require a gene/protein-ish signal: uppercase start and not a stopword
            if tok[0].isupper() and re.search(r"[0-9]", tok):
                key = tok.upper()
                if key not in seen:
                    seen[key] = {"name": tok, "locator": locator, "quote": text.strip()[:120]}
    return list(seen.values())


def _candidate_relations(texts, entities_by_name):
    out = []
    for locator, text in texts:
        for sent in re.split(r"(?<=[.!?])\s+", text):
            for verb in ACTION_VERBS:
                m = re.search(rf"(\w[\w-]{{1,20}})\s+{verb}s?\s+(\w[\w-]{{1,20}})", sent)
                if m:
                    src, dst = m.group(1), m.group(2)
                    if src in entities_by_name and dst in entities_by_name:
                        out.append({
                            "from": entities_by_name[src],
                            "to": entities_by_name[dst],
                            "type": "activates" if verb in ("activates", "induces", "promotes")
                                    else "inhibits" if verb in ("inhibits", "suppresses", "blocks")
                                    else "binds" if verb in ("binds", "interacts", "mediates")
                                    else "modifies" if verb in ("phosphorylates", "ubiquitinates",
                                                                "acetylates", "methylates",
                                                                "dephosphorylates", "cleaves")
                                    else "transports" if verb in ("translocates", "transports")
                                    else "recruits" if verb == "recruits"
                                    else "indirect",
                            "evidence": {"source": "materials", "locator": locator,
                                         "quote": sent.strip()[:160]},
                            "_draft": True,
                        })
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--parsed", default="/app/work/materials_index.json")
    ap.add_argument("--out", default="/app/work/model_draft.json")
    args = ap.parse_args(argv)

    p = Path(args.parsed)
    if not p.exists():
        print(f"error: parsed index not found: {p}", file=sys.stderr)
        return 2
    data = json.loads(p.read_text(encoding="utf-8"))
    texts = []
    for f in data.get("files", []):
        if f.get("status") != "ok":
            continue
        for sec in f.get("sections", []):
            page = sec.get("page")
            for para in sec.get("paragraphs", []):
                texts.append((f"{f.get('path')}:page {page}" if page else f.get("path"),
                              para))

    ents = _candidate_entities(texts)
    names = {e["name"]: e["name"] for e in ents}
    rels = _candidate_relations(texts, names)

    draft = {
        "title": None,
        "compartments": [],
        "entities": [{"id": re.sub(r"[^A-Za-z0-9_-]", "_", e["name"].lower()),
                      "label": e["name"], "type": "protein",
                      "evidence": {"source": e["locator"].split(":")[0],
                                   "locator": e["locator"], "quote": e["quote"]},
                      "_draft": True} for e in ents],
        "relations": rels,
        "notes": "HEURISTIC DRAFT — review every entry before delivering; "
                 "drop wrong edges, fix entity type/compartment, add the main path.",
    }
    Path(args.out).write_text(json.dumps(draft, ensure_ascii=False, indent=2),
                              encoding="utf-8")
    print(f"draft: entities={len(draft['entities'])} relations={len(draft['relations'])} "
          f"output={args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
