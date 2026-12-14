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


def force_utf8_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)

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


VALID_TOPICS = {"mechanism", "data", "control", "limitation", "method", "general"}

BANNED_TITLES = {
    "methods", "method", "results", "result", "background", "conclusion",
    "discussion", "introduction", "references", "approach",
    "方法", "结果", "结论", "背景", "讨论", "引言", "参考文献",
    "研究问题", "研究背景", "研究方法", "研究结果", "研究结论", "局限",
    "结论与局限", "局限与展望",
}


def check_meta(outline, warns):
    """Listener adaptation: audience + goal + prior knowledge must be explicit,
    so the '背景比例/术语范围/证据深度' decisions are traceable."""
    deck = outline.get("deck") or {}
    if not _norm(deck.get("audience")):
        warns.append("deck.audience is empty (listener adaptation)")
    if not _norm(outline.get("goal")):
        warns.append("goal is empty (report objective)")
    if not _norm(outline.get("audience_prior")):
        warns.append("audience_prior is empty (prior knowledge)")


def check_qna(outline, corpus, problems, warns):
    """Q&A prep: >= 3 follow-up questions across >= 3 topics, each with an
    answer and verbatim evidence. A cited quote that does not occur in the
    material fails; a thin Q&A pack only warns (legal but weaker)."""
    questions = []
    for s in outline.get("pages", []) or []:
        for q in s.get("qa", []) or []:
            questions.append(q)
    if len(questions) < 3:
        warns.append("qa has %d questions, recommend >= 3 "
                     "(mechanism/data/control/limitation/method/general)" % len(questions))
    topics = set()
    for qi, q in enumerate(questions, 1):
        qid = "qa.%d" % qi
        if not _norm(q.get("q")):
            warns.append("%s: question empty" % qid)
        if not _norm(q.get("a")):
            warns.append("%s: answer empty" % qid)
        t = q.get("topic", "")
        if t:
            if t not in VALID_TOPICS:
                warns.append("%s: invalid topic %r" % (qid, t))
            else:
                topics.add(t)
        ev = q.get("evidence") or {}
        if not _norm(ev.get("quote")):
            warns.append("%s: evidence quote missing" % qid)
        elif corpus.get("fulltext") and not quote_found(ev["quote"], corpus):
            problems.append("%s: evidence quote not found in material: %r"
                            % (qid, ev["quote"][:60]))
        if not _norm(ev.get("locator")):
            warns.append("%s: evidence locator missing" % qid)
    if topics and len(topics) < 3:
        warns.append("qa covers %d topics, recommend >= 3" % len(topics))


def check_timing(outline, warns):
    """Time budget: per-slide time_seconds and their total must agree with the
    usable narration budget (minutes*60 - 60s Q&A buffer). Deviation warns only."""
    deck = outline.get("deck") or {}
    minutes = deck.get("duration_minutes")
    if not minutes:
        return
    try:
        usable = int(minutes) * 60 - 60
    except (TypeError, ValueError):
        return
    pages = outline.get("pages", []) or []
    if usable <= 0 or not pages:
        return
    per_slide = usable / len(pages)
    total = 0.0
    for i, s in enumerate(pages, 1):
        ts = s.get("time_seconds")
        if ts is None:
            continue
        try:
            ts = float(ts)
        except (TypeError, ValueError):
            warns.append("page %d: time_seconds invalid %r" % (i, ts))
            continue
        total += ts
        if ts > 0 and (ts < per_slide * 0.4 or ts > per_slide * 2.5):
            warns.append("page %d: time_seconds %.0fs far from %.0fs/slide average"
                         % (i, ts, per_slide))
    if total > 0 and abs(total - usable) > 0.15 * usable:
        warns.append("total time_seconds %.0fs differs from usable budget %ds by >15%%"
                     % (total, usable))


def check_action_titles(pages, warns):
    """A bare section word as a slide title is a missed claim; ask for a full
    sentence. This is a quality signal, not a hard failure."""
    for i, s in enumerate(pages, 1):
        title = _norm(s.get("title", ""))
        if not title:
            continue
        low = title.lower()
        if low in BANNED_TITLES or title in BANNED_TITLES:
            warns.append("page %d: title %r is a bare section word — make it a "
                         "full-sentence claim" % (i, title))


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

    # listener adaptation + Q&A prep + time budget + action titles
    check_meta(outline, warns)
    check_qna(outline, corpus, problems, warns)
    check_timing(outline, warns)
    check_action_titles(pages, warns)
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
