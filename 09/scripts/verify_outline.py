#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_outline.py — pre-render fail-stop gate for outline.json.

This is the evidence-integrity check that runs BEFORE build_deck. It does NOT
generate anything; it verifies that the outline model (the single source of
truth) is honest and traceable against the parsed materials:

  * narrative coverage (problem / method / results / limitations)
  * every evidence entry carries a locator AND a verbatim quote that actually
    occurs in the parsed material (whitespace-normalized substring match)
  * figure/table captions referenced as "available" resolve to a real caption
    in the materials inventory (or the image file exists)
  * numbers with units on slides appear in the source (anti-fabrication audit)
  * speaker notes exist and are NOT a copy of the slide text
  * one bounded claim per page, bullet-count cap, title-length cap

Exit codes: 0 pass (warns allowed), 1 fail, 2 usage/read error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

from tmpl_common import force_utf8_stdout, write_json

NUMBER_UNIT_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|nm|µm|μm|mM|µM|uM|μM|nM|pM|mg|μg|µg|g|kg|mL|μL|µL|"
    r"L|h|hr|hrs|min|s|kDa|Da|bp|kb|Mb|°C|℃|K|×|x|fold|times|Pa|V|A|W|J|Hz)")
FIG_TOKEN_RE = re.compile(r"(?i)\b(?:fig\.?|figure)\s*\d+[a-z]?")
TABLE_TOKEN_RE = re.compile(r"(?i)\btable\s*\d+[a-z]?")
REQUIRED_NARRATIVE = ("problem", "method", "results", "limitations")


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").strip()).strip()


def _nospace(s):
    return re.sub(r"\s+", "", s or "")


def load_inventory(path):
    """Build a searchable corpus from materials_index.json (parse_sources output).

    Two match layers: whitespace-collapsed verbatim, and whitespace-stripped
    verbatim, so a quote crossing a PDF/line break still matches."""
    empty = {"fulltext": "", "fulltext_nospace": "", "captions": []}
    if not path or not os.path.isfile(path):
        return empty
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            idx = json.load(f)
    except Exception:  # noqa: BLE001
        return empty
    texts, captions = [], []
    for f in idx.get("files", []) or []:
        parse = f.get("parse", {}) or {}
        if parse.get("text"):
            texts.append(parse["text"])
        for pg in parse.get("pages", []) or []:
            if pg.get("text"):
                texts.append(pg["text"])
        for line in parse.get("lines", []) or []:
            if isinstance(line, str):
                texts.append(line)
        for sl in parse.get("slides", []) or []:
            if sl.get("text"):
                texts.append(sl["text"])
            if sl.get("notes"):
                texts.append(sl["notes"])
        for ft in parse.get("figures_tables", []) or []:
            cap = ft.get("caption") or ft.get("text") or ""
            if cap:
                captions.append(_norm(cap))
            if ft.get("id"):
                captions.append(_norm(ft["id"]))
    fulltext = "\n".join(t for t in texts if t)
    return {"fulltext": _norm(fulltext), "fulltext_nospace": _nospace(fulltext),
            "captions": captions}


def quote_found(quote, corpus):
    q = _norm(quote)
    if not q:
        return False
    qs = _nospace(q)
    return q in corpus["fulltext"] or qs in corpus["fulltext_nospace"]


def caption_resolves(caption, corpus):
    c = _norm(caption)
    if not c:
        return True
    if FIG_TOKEN_RE.search(c) or TABLE_TOKEN_RE.search(c):
        m = FIG_TOKEN_RE.search(c) or TABLE_TOKEN_RE.search(c)
        token = _norm(m.group(0)).lower()
        for cap in corpus["captions"]:
            if token in cap.lower() or _nospace(token) in _nospace(cap).lower():
                return True
        return False
    for cap in corpus["captions"]:
        if c.lower() in cap.lower():
            return True
    return False


def audit_numbers(text, corpus):
    missing = []
    for m in NUMBER_UNIT_RE.finditer(text or ""):
        token = _norm(m.group(0))
        if token and token not in corpus["fulltext"]:
            core = re.sub(r"[^0-9.%×x]+$", "", token)
            if core and core not in corpus["fulltext"]:
                missing.append(token)
    return missing


def _bullet_text(b):
    if isinstance(b, str):
        return b
    if isinstance(b, dict):
        return str(b.get("text", ""))
    return ""


def check_outline(outline, corpus, limit=None):
    problems, warns = [], []
    narrative = outline.get("narrative", {}) or {}
    pages = outline.get("pages", []) or []

    for k in REQUIRED_NARRATIVE:
        v = narrative.get(k) or {}
        if isinstance(v, dict):
            if not _norm(v.get("claim", "")) and not _norm(v.get("quote", "")):
                warns.append("narrative.%s has no claim/quote" % k)
        elif not _norm(v):
            warns.append("narrative.%s is empty" % k)

    if limit is not None and len(pages) > int(limit):
        problems.append("slide count %d > limit %d" % (len(pages), limit))

    for i, s in enumerate(pages, 1):
        sid = "page %d" % (s.get("page_no") or i)
        title = s.get("title", "")
        bullets = s.get("bullets", []) or []
        notes = s.get("notes", "")
        if not _norm(title):
            problems.append("%s: title empty" % sid)
        if len(title) > 60:
            warns.append("%s: title %d chars > 60" % (sid, len(title)))
        if len(bullets) > 5:
            problems.append("%s: %d bullets > 5" % (sid, len(bullets)))
        for b in bullets:
            if len(_bullet_text(b)) > 90:
                warns.append("%s: bullet > 90 chars" % sid)
        # figures: captions that claim a real source must resolve
        for fg in s.get("figures", []) or []:
            status = fg.get("status", "available")
            cap = fg.get("caption", "")
            path = fg.get("path", "")
            if status == "available":
                if not (os.path.isfile(path) if path else False) and cap \
                        and not caption_resolves(cap, corpus):
                    problems.append("%s: figure caption %r not found in material "
                                    "and image file missing" % (sid, cap[:60]))
            elif status not in ("missing", "none"):
                warns.append("%s: unusual figure status %r" % (sid, status))
        # evidence: verbatim quote must occur in the material
        ev = s.get("evidence", []) or []
        if not ev:
            warns.append("%s: no evidence entry" % sid)
        for e in ev:
            if not _norm(e.get("locator", "")):
                problems.append("%s: evidence missing locator" % sid)
            q = e.get("quote", "")
            if not _norm(q):
                problems.append("%s: evidence missing verbatim quote" % sid)
            elif corpus["fulltext"] and not quote_found(q, corpus):
                problems.append("%s: evidence quote not found in material: %r"
                                % (sid, q[:60]))
        # notes must exist and not duplicate slide text
        if not _norm(notes):
            warns.append("%s: speaker notes empty" % sid)
        slide_text = _norm(" ".join([title] + [_bullet_text(b) for b in bullets]))
        if _norm(notes) and _norm(notes) == slide_text:
            problems.append("%s: speaker notes duplicate slide text" % sid)
        # number/unit audit
        for token in audit_numbers(title + " " + " ".join(_bullet_text(b) for b in bullets),
                                  corpus):
            warns.append("%s: number/unit %r not found in material "
                         "(verify it is a faithful copy)" % (sid, token))
    return problems, warns


def main(argv=None):
    force_utf8_stdout()
    ap = argparse.ArgumentParser(description="Pre-render evidence-integrity gate")
    ap.add_argument("--outline", required=True)
    ap.add_argument("--materials", default=None, help="materials_index.json (parse_sources)")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    if not os.path.isfile(args.outline):
        print(json.dumps({"status": "error",
                          "reason": "OUTLINE_NOT_FOUND:%s" % args.outline}, ensure_ascii=False))
        return 2
    try:
        with open(args.outline, "r", encoding="utf-8-sig") as f:
            outline = json.load(f)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "error",
                          "reason": "OUTLINE_UNREADABLE:%s" % type(exc).__name__},
                         ensure_ascii=False))
        return 2
    corpus = load_inventory(args.materials)
    problems, warns = check_outline(outline, corpus, args.limit)
    report = {"outline": args.outline, "materials": args.materials,
              "problems": problems, "warns": warns,
              "pass": len(problems) == 0,
              "problem_count": len(problems), "warn_count": len(warns)}
    if args.out:
        write_json(args.out, report)
    for w in warns:
        print("WARN %s" % w)
    for p in problems:
        print("FAIL %s" % p)
    if not problems:
        print("outline valid: %d slides, %d warnings" % (len(outline.get("pages", [])),
                                                          len(warns)))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
