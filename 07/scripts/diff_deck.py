#!/usr/bin/env python3
"""Per-page diff between two deck.json versions (deck-v1).

This makes multi-round iteration reviewable: given two versions of the same
deck model, it reports which slides were added / removed / kept, and for kept
slides which fields changed (title, claim, bullets, figure_refs, table_refs,
speaker_notes, evidence). It is the "逐页 diff" evidence a reviewer needs to
see *what* changed and *where*, without diffing the rendered binary.

It diffs the deck MODEL (deck.json), not the PPTX bytes — because the model is
the single source of truth and a JSON diff is human-readable and re-runnable.

Exit codes: 0 ok, 2 usage/read error.
"""
import argparse
import json
import sys
from pathlib import Path


def _norm(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True) if v is not None else None


def _diff_value(a, b):
    if _norm(a) == _norm(b):
        return None
    return {"before": a, "after": b}


def diff_decks(old, new):
    old_slides = {s.get("id"): s for s in old.get("slides", [])}
    new_slides = {s.get("id"): s for s in new.get("slides", [])}
    old_ids = set(old_slides)
    new_ids = set(new_slides)

    result = {
        "added": sorted(new_ids - old_ids),
        "removed": sorted(old_ids - new_ids),
        "changed": [],
        "unchanged": [],
    }
    field_keys = ["title", "claim", "bullets", "figure_refs", "table_refs",
                  "speaker_notes", "evidence", "section"]
    for sid in sorted(old_ids & new_ids):
        a, b = old_slides[sid], new_slides[sid]
        changes = {}
        for k in field_keys:
            d = _diff_value(a.get(k), b.get(k))
            if d is not None:
                changes[k] = d
        if changes:
            result["changed"].append({"id": sid, "fields": changes})

    changed_ids = {c["id"] for c in result["changed"]}
    result["unchanged"] = sorted((old_ids & new_ids) - changed_ids)

    # narrative changes (question / method / results / conclusion / limitations)
    narr_changes = {}
    for k in ("research_question", "gap", "method", "conclusion", "limitations"):
        d = _diff_value(old.get("narrative", {}).get(k),
                        new.get("narrative", {}).get(k))
        if d is not None:
            narr_changes[k] = d
    result["narrative_changed"] = narr_changes

    result["slide_count"] = {"before": len(old.get("slides", [])),
                             "after": len(new.get("slides", []))}
    return result


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("old", help="previous deck.json")
    ap.add_argument("new", help="current deck.json")
    ap.add_argument("--out", default=None, help="write diff JSON here")
    args = ap.parse_args(argv)

    try:
        old = json.loads(Path(args.old).read_text(encoding="utf-8-sig"))
        new = json.loads(Path(args.new).read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read decks: {exc}", file=sys.stderr)
        return 2

    d = diff_decks(old, new)
    if args.out:
        Path(args.out).write_text(json.dumps(d, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
    print(f"slides {d['slide_count']['before']} -> {d['slide_count']['after']} "
          f"(added {len(d['added'])}, removed {len(d['removed'])}, "
          f"changed {len(d['changed'])}, unchanged {len(d['unchanged'])})")
    if d["narrative_changed"]:
        print(f"narrative changed fields: {', '.join(d['narrative_changed'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
