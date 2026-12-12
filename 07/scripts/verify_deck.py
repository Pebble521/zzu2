#!/usr/bin/env python3
"""Verify deck.json: structural integrity + evidence traceability.

This is the pre-render fail-stop gate. It does NOT generate anything; it
checks that the deck model (the single source of truth) is honest and
traceable BEFORE the PPTX is rendered:

  - one claim per slide, single-sentence heuristic, length caps
  - every figure/table reference resolves to a real caption in the materials
    inventory (a slide may say "no visual" explicitly instead)
  - every evidence entry carries a locator AND a verbatim quote that actually
    occurs in the parsed material (normalized whitespace substring match)
  - speaker notes exist and are NOT a copy of the slide text
  - numbers with units on slides appear in the source (anti-fabrication audit)
  - main-line coverage (question / method / results / conclusion / limitation)
  - slide count within the fixed limit

Exit codes: 0 pass (warns allowed), 1 fail, 2 usage/read error.
"""
import argparse
import json
import re
import sys
from pathlib import Path

VALID_KINDS = {"data", "schematic", "conceptual", "table", "equation", "none",
               "context"}
REQUIRED_SECTIONS = {"question", "method", "results", "conclusion"}
NUMBER_UNIT_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|nm|µm|μm|mM|µM|uM|μM|nM|pM|mg|μg|µg|g|kg|mL|μL|µL|"
    r"L|h|hr|hrs|min|s|kDa|Da|bp|kb|Mb|°C|℃|K|×|x|fold|times|Pa|V|A|W|J|Hz)")
FIG_TOKEN_RE = re.compile(r"(?i)\b(?:fig\.?|figure)\s*\d+[a-z]?")
TABLE_TOKEN_RE = re.compile(r"(?i)\btable\s*\d+[a-z]?")


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").strip()).strip()


def _nospace(s):
    return re.sub(r"\s+", "", s or "")


def load_inventory(path):
    """Build a searchable corpus + caption list from materials_index.json.

    Two match layers: (1) whitespace-collapsed verbatim, (2) whitespace-stripped
    verbatim — so a quote that crosses a PDF/line break still matches even when
    the break was written as a space instead of nothing.
    """
    if not path or not Path(path).exists():
        return {"paras": [], "captions": [], "fulltext": "",
                "fulltext_nospace": ""}
    idx = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    paras = []
    captions = []
    for f in idx.get("files", []):
        for sec in f.get("sections", []):
            pg = sec.get("page")
            for pi, para in enumerate(sec.get("paragraphs", []), 1):
                t = _norm(para)
                paras.append({"text": t, "text_nospace": _nospace(t),
                              "locator": f"{Path(f['path']).name} | page {pg} "
                                         f"| para {pi}",
                              "raw": para})
        for ft in f.get("figures_tables", []):
            captions.append(_norm(ft.get("text", "")))
    fulltext = "\n".join(p["text"] for p in paras)
    fulltext_nospace = _nospace(fulltext)
    return {"paras": paras, "captions": captions, "fulltext": fulltext,
            "fulltext_nospace": fulltext_nospace}


def quote_found(quote, corpus):
    q = _norm(quote)
    if not q:
        return False
    qs = _nospace(q)
    if q in corpus["fulltext"] or qs in corpus["fulltext_nospace"]:
        return True
    for p in corpus["paras"]:
        if q in p["text"] or qs in p["text_nospace"]:
            return True
    return False


def ref_resolves(ref, kind, captions):
    if kind in ("none", "conceptual", "schematic"):
        return True  # explicitly not a paper figure/table
    r = _norm(ref).lower()
    if not r:
        return True
    if FIG_TOKEN_RE.search(r) or TABLE_TOKEN_RE.search(r) or "scheme" in r:
        # must find a caption that mentions the same id
        m = FIG_TOKEN_RE.search(r) or TABLE_TOKEN_RE.search(r)
        if m:
            token = _norm(m.group(0)).lower()
            for c in captions:
                if token in c.lower():
                    return True
        return False
    # free-form reference: require the whole string in some caption
    for c in captions:
        if r in c:
            return True
    return False


def audit_numbers(text, corpus):
    missing = []
    for m in NUMBER_UNIT_RE.finditer(text or ""):
        token = _norm(m.group(0))
        if token and token not in corpus["fulltext"]:
            # try without trailing unit to tolerate unit normalization
            core = re.sub(r"[^0-9.%×x]+$", "", token)
            if core and core not in corpus["fulltext"]:
                missing.append(token)
    return missing


def check_deck(deck, corpus, limit=None):
    problems = []
    warns = []
    slides = deck.get("slides", [])
    narrative = deck.get("narrative", {})

    # narrative coverage
    for k in ("research_question", "method", "conclusion"):
        if not _norm(narrative.get(k)):
            problems.append(f"narrative.{k} is empty")
    if not narrative.get("key_results"):
        problems.append("narrative.key_results is empty")
    if "limitations" not in narrative:
        problems.append("narrative.limitations missing (empty list ok)")

    # numbers ledger: every key number on slides must be recorded with a
    # verbatim source quote + locator. This is the anti-fabrication ledger.
    # Tokens are compared space-insensitively so "1.2 μM" and "1.2μM" match.
    ledger_nums = set()
    ledger_nospace = set()
    ledger_entries = []
    for kr in narrative.get("key_results", []) or []:
        v = _norm(kr.get("value", ""))
        u = _norm(kr.get("unit", ""))
        token = _norm(f"{v} {u}") if v and u else (v or u)
        if token:
            ledger_nums.add(token)
            ledger_nospace.add(_nospace(token))
        ledger_entries.append(kr)
    for n in deck.get("numbers", []) or []:
        v = _norm(n.get("value", ""))
        u = _norm(n.get("unit", ""))
        token = _norm(f"{v} {u}") if v and u else (v or u)
        if token:
            ledger_nums.add(token)
            ledger_nospace.add(_nospace(token))
        ledger_entries.append(n)
    for n in ledger_entries:
        if corpus["paras"] and n.get("quote") and not quote_found(n["quote"], corpus):
            problems.append(f"numbers ledger: quote for value "
                            f"{n.get('value')!r} not found verbatim in material")
        if not _norm(n.get("locator", "")):
            problems.append(f"numbers ledger: value {n.get('value')!r} "
                            f"missing locator")

    # section coverage across slides
    sections = {s.get("section") for s in slides}
    narrative_covers = {
        "question": bool(_norm(narrative.get("research_question"))),
        "method": bool(_norm(narrative.get("method"))),
        "results": bool(narrative.get("key_results")),
        "conclusion": bool(_norm(narrative.get("conclusion"))),
    }
    for sec in REQUIRED_SECTIONS:
        if sec not in sections and not narrative_covers.get(sec):
            warns.append(f"section '{sec}' not represented as a slide and "
                         f"not covered in narrative")

    limit = limit or deck.get("meta", {}).get("slide_limit")
    if limit is not None and len(slides) > int(limit):
        problems.append(f"slide count {len(slides)} > limit {limit}")

    for i, s in enumerate(slides, 1):
        sid = s.get("id", f"slide{i}")
        title = s.get("title", "")
        claim = s.get("claim", "")
        bullets = s.get("bullets", []) or []
        if not _norm(title):
            problems.append(f"{sid}: title empty")
        if not _norm(claim):
            problems.append(f"{sid}: claim empty")
        # single-sentence heuristic (allow 1 terminal punctuation)
        n_sent = len(re.findall(r"[。.!?！？](?:\s|$)", _norm(claim)))
        if n_sent > 1:
            warns.append(f"{sid}: claim looks multi-sentence ({n_sent})")
        if len(title) > 60:
            warns.append(f"{sid}: title {len(title)} chars > 60 (overflow risk)")
        if len(bullets) > 5:
            problems.append(f"{sid}: {len(bullets)} bullets > 5")
        for b in bullets:
            if len(b) > 90:
                warns.append(f"{sid}: bullet {len(b)} chars > 90")
        # figure/table refs
        for fr in s.get("figure_refs", []) or []:
            kind = fr.get("kind", "data")
            if kind not in VALID_KINDS:
                problems.append(f"{sid}: invalid figure kind {kind!r}")
            if not ref_resolves(fr.get("ref", ""), kind, corpus["captions"]):
                problems.append(f"{sid}: figure/table ref {fr.get('ref')!r} "
                                f"not found in material captions")
            if fr.get("caption_quote") and not quote_found(
                    fr["caption_quote"], corpus):
                problems.append(f"{sid}: caption_quote for {fr.get('ref')!r} "
                                f"not found verbatim in material "
                                f"(figure/caption must match the paper)")
        for tr in s.get("table_refs", []) or []:
            if not ref_resolves(tr.get("ref", ""), "table", corpus["captions"]):
                problems.append(f"{sid}: table ref {tr.get('ref')!r} "
                                f"not found in material captions")
        # evidence
        ev = s.get("evidence", []) or []
        if not ev:
            warns.append(f"{sid}: no evidence entry")
        for e in ev:
            if not _norm(e.get("locator")):
                problems.append(f"{sid}: evidence missing locator")
            if not _norm(e.get("quote")):
                problems.append(f"{sid}: evidence missing verbatim quote")
            elif corpus["paras"] and not quote_found(e.get("quote"), corpus):
                problems.append(f"{sid}: evidence quote not found in material: "
                                f"{e['quote'][:60]!r}")
        # speaker notes separation
        sn = s.get("speaker_notes", {}) or {}
        if not any(_norm(v) for v in sn.values()):
            warns.append(f"{sid}: speaker notes empty")
        joined_slide = _norm(" ".join([claim] + bullets))
        joined_notes = _norm(" ".join(v for v in sn.values() if v))
        if joined_notes and joined_notes == joined_slide:
            problems.append(f"{sid}: speaker notes duplicate slide text")
        # number/unit audit: any number-with-unit on a slide must occur in the
        # source or be recorded in the numbers ledger with a source quote.
        slide_text = claim + " " + " ".join(bullets)
        for token in audit_numbers(slide_text, corpus):
            if token in ledger_nums or _nospace(token) in ledger_nospace:
                continue
            problems.append(f"{sid}: number/unit {token!r} not found in "
                            f"material and not in numbers ledger (copy it "
                            f"verbatim from the source, or drop it)")

    return problems, warns


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("deck", help="deck.json path")
    ap.add_argument("--materials", default=None,
                    help="materials_index.json (parse_sources output)")
    ap.add_argument("--limit", default=None, type=int)
    ap.add_argument("--out", default=None, help="write report JSON here")
    args = ap.parse_args(argv)

    try:
        deck = json.loads(Path(args.deck).read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read deck {args.deck}: {exc}", file=sys.stderr)
        return 2

    corpus = load_inventory(args.materials)
    problems, warns = check_deck(deck, corpus, args.limit)

    report = {"deck": args.deck, "materials": args.materials,
              "problems": problems, "warns": warns,
              "pass": len(problems) == 0,
              "problem_count": len(problems), "warn_count": len(warns)}
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False,
                                             indent=2), encoding="utf-8")
    for w in warns:
        print(f"WARN {w}")
    for p in problems:
        print(f"FAIL {p}")
    if not problems:
        print(f"deck valid: {len(deck.get('slides', []))} slides, "
              f"{len(warns)} warnings")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
