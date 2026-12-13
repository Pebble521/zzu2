#!/usr/bin/env python3
"""Verify deck.json: structural integrity + evidence traceability + audience/Q&A.

This is the pre-render fail-stop gate. It does NOT generate anything; it
checks that the deck model (the single source of truth) is honest and
traceable BEFORE the PPTX is rendered:

  - report goal + audience profile present (the audience/goal/time adaptation);
    missing fields warn (strongly recommended) rather than fail, so a thin
    profile never blocks delivery
  - one claim per slide, single-sentence heuristic, length caps
  - every figure/table reference resolves to a real caption in the materials
    inventory (a slide may say "no visual" explicitly instead)
  - every evidence entry carries a locator AND a verbatim quote that actually
    occurs in the parsed material (normalized whitespace substring match)
  - speaker notes exist and are NOT a copy of the slide text
  - numbers with units on slides appear in the source (anti-fabrication audit)
  - main-line coverage (question / method / results / conclusion / limitation)
  - time arithmetic: page count must agree with the narration budget
    (usable_seconds = minutes*60 - 60), per-slide time_seconds and their total
    are checked; deviation warns, never fails
  - action titles: a bare section word ("Methods", "结果") as a slide title
    warns and asks for a full-sentence claim
  - anticipated Q&A: >= 3 questions spanning >= 3 topics, each with answer
    points + verbatim evidence + reference page; a thin Q&A pack warns, but a
    cited quote that does not occur in the material still fails
  - claim/evidence strength annotations are valid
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
VALID_STRENGTH = {"established", "supported", "preliminary", "hypothesis",
                  "context"}
VALID_TOPICS = {"mechanism", "data", "control", "limitation", "method", "general"}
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
    # "none" = the slide explicitly has no visual; "equation" = a formula ref,
    # which is checked via its evidence quote, not a figure/table caption.
    if kind in ("none", "equation"):
        return True
    # data / schematic / conceptual / table / context are all REAL figures or
    # tables in the paper and must resolve to a real caption.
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


def check_meta(deck, problems, warns):
    meta = deck.get("meta") or {}
    rg = meta.get("report_goal") or {}
    if isinstance(rg, str):
        rg = {}
    au = meta.get("audience") or {}
    if isinstance(au, str):
        au = {}
    if not _norm(rg.get("objective")):
        warns.append("meta.report_goal.objective is empty (strongly recommended)")
    if not _norm(rg.get("goal_type")):
        warns.append("meta.report_goal.goal_type is empty")
    if not _norm(au.get("audience")):
        warns.append("meta.audience.audience is empty")
    if not _norm(au.get("prior_knowledge")):
        warns.append("meta.audience.prior_knowledge is empty")
    for k in ("background_ratio", "terminology_scope", "evidence_depth"):
        if not _norm(au.get(k)):
            warns.append(f"meta.audience.{k} is empty")
    if not (au.get("concerns") or au.get("anticipated_challenges")):
        warns.append("meta.audience has no concerns / anticipated_challenges")


def check_qna(deck, corpus, problems, warns):
    qna = deck.get("qna") or {}
    questions = qna.get("anticipated_questions", []) or []
    if len(questions) < 3:
        warns.append(f"qna has {len(questions)} questions, recommend >= 3")
    topics = set()
    known_ids = set()
    for qi, q in enumerate(questions, 1):
        qid = q.get("id") or f"q{qi}"
        known_ids.add(qid)
        if not _norm(q.get("question")):
            warns.append(f"qna.{qid}: question empty")
        if not q.get("answer_points"):
            warns.append(f"qna.{qid}: answer_points empty")
        t = q.get("topic", "")
        if t not in VALID_TOPICS:
            warns.append(f"qna.{qid}: invalid topic {t!r}")
        else:
            topics.add(t)
        ev = q.get("evidence") or {}
        if not _norm(ev.get("quote")):
            warns.append(f"qna.{qid}: evidence quote missing")
        elif corpus["paras"] and not quote_found(ev["quote"], corpus):
            problems.append(f"qna.{qid}: evidence quote not found in material: "
                            f"{ev['quote'][:60]!r}")
        if not _norm(ev.get("locator")):
            warns.append(f"qna.{qid}: evidence locator missing")
        if not _norm(q.get("reference_page")):
            warns.append(f"qna.{qid}: reference_page missing")
    if len(topics) < 3:
        warns.append(f"qna covers {len(topics)} topics, recommend >= 3 "
                     f"(mechanism/data/control/limitation/method/general)")
    return known_ids


BANNED_TITLES = {"methods", "method", "results", "result", "background",
                 "conclusion", "discussion", "introduction", "references",
                 "approach", "方法", "结果", "结论", "背景", "讨论", "引言",
                 "参考文献", "研究问题", "研究背景", "研究方法", "研究结果",
                 "研究结论", "局限", "结论与局限", "局限与展望"}


def _check_timing(deck, slides, warns):
    meta = deck.get("meta") or {}
    minutes = meta.get("time_limit_minutes")
    if not minutes:
        return
    usable = int(minutes) * 60 - 60  # Q&A buffer + changeover
    if usable <= 0 or not slides:
        return
    per_slide = usable / len(slides)
    for i, s in enumerate(slides, 1):
        ts = s.get("time_seconds")
        if ts is None:
            continue
        try:
            ts = float(ts)
        except (TypeError, ValueError):
            warns.append(f"slide {i}: time_seconds invalid {ts!r}")
            continue
        if ts > 0 and (ts < per_slide * 0.4 or ts > per_slide * 2.5):
            warns.append(f"slide {i}: time_seconds {ts}s is far from "
                         f"{per_slide:.0f}s/slide average")
    total = sum(float(s.get("time_seconds") or 0) for s in slides
                if isinstance(s.get("time_seconds"), (int, float)))
    if total > 0 and abs(total - usable) > 0.15 * usable:
        warns.append(f"total time_seconds {total:.0f}s differs from usable "
                     f"budget {usable}s by >15%")


def _visible_text(slide):
    return _norm(" ".join([slide.get("title", ""), slide.get("claim", "")] +
                          list(slide.get("bullets", []) or [])))


def check_key_number_coverage(deck, slides, warns):
    """A key result's number must appear on some slide's visible text."""
    narrative = deck.get("narrative", {})
    visible = [_visible_text(s) for s in slides]
    joined = " ".join(visible)
    for kr in narrative.get("key_results", []) or []:
        value = _norm(str(kr.get("value", "")))
        claim = _norm(kr.get("claim", ""))
        if not value:
            continue
        if value not in joined and value not in claim:
            warns.append(f"key_result {claim[:40]!r} value {value!r} does not "
                         f"appear on any slide's visible text")


def check_editorial_decisions(deck, slides, problems, warns):
    """Every slide claim/evidence should trace to an explicit editorial
    decision (included) with a reason; exclusions should also be recorded."""
    decisions = deck.get("editorial_decisions", []) or []
    if not decisions:
        warns.append("editorial_decisions missing: record which claims were "
                     "included/excluded and why (the取舍 that makes the deck "
                     "reviewable)")
        return
    included = set()
    excluded = []
    for d in decisions:
        ref = _norm(d.get("item") or d.get("claim_id") or d.get("evidence") or "")
        if not ref:
            continue
        if d.get("decision") in ("included", "include"):
            included.add(ref)
        else:
            excluded.append(ref)
    # forward coverage: a CONTENT slide claim (results/discussion/conclusion)
    # not marked included is a review gap; structural pages are implied by the
    # narrative and need no editorial decision
    CONTENT_SECTIONS = {"results", "discussion", "conclusion"}
    for s in slides:
        if s.get("section") not in CONTENT_SECTIONS:
            continue
        claim = _norm(s.get("claim", ""))
        if claim and claim not in included:
            # allow substring match on the claim id / first words
            if not any(claim[:30] in r or r in claim for r in included):
                warns.append(f"slide claim {claim[:40]!r} has no explicit "
                             f"'included' editorial decision")
    if not excluded:
        warns.append("editorial_decisions has no excluded items: record what "
                     "was dropped and why (not just what was kept)")


def check_deck(deck, corpus, limit=None):
    problems = []
    warns = []
    slides = deck.get("slides", [])
    narrative = deck.get("narrative", {})

    # audience / report-goal adaptation
    check_meta(deck, problems, warns)

    # narrative coverage
    for k in ("research_question", "method", "conclusion"):
        if not _norm(narrative.get(k)):
            problems.append(f"narrative.{k} is empty")
    if not narrative.get("key_results"):
        problems.append("narrative.key_results is empty")
    if "limitations" not in narrative:
        problems.append("narrative.limitations missing (empty list ok)")
    for kr in narrative.get("key_results", []) or []:
        s = kr.get("strength", "")
        if not s:
            warns.append("narrative.key_results has entry without strength")
        elif s not in VALID_STRENGTH:
            problems.append(f"narrative.key_results: invalid strength {s!r}")
    cs = narrative.get("conclusion_strength")
    if cs and cs not in VALID_STRENGTH:
        problems.append(f"narrative.conclusion_strength invalid {cs!r}")
    elif not cs:
        warns.append("narrative.conclusion_strength missing")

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

    # time arithmetic: page count must agree with the narration budget
    _check_timing(deck, slides, warns)

    # anticipated Q&A
    known_qids = check_qna(deck, corpus, problems, warns)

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
        # action-title heuristic: a bare section word is not a claim
        if _norm(title).lower() in BANNED_TITLES:
            warns.append(f"{sid}: title is a bare section word {title!r}; "
                         f"use a full-sentence claim as the title")
        if len(bullets) > 5:
            problems.append(f"{sid}: {len(bullets)} bullets > 5")
        for b in bullets:
            if len(b) > 90:
                warns.append(f"{sid}: bullet {len(b)} chars > 90")
        # claim strength
        s_strength = s.get("strength", "")
        if s_strength and s_strength not in VALID_STRENGTH:
            problems.append(f"{sid}: invalid claim strength {s_strength!r}")
        elif not s_strength:
            warns.append(f"{sid}: claim strength missing")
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
                warns.append(f"{sid}: caption_quote for {fr.get('ref')!r} "
                             f"not found verbatim in material")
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
            es = e.get("strength", "")
            if es and es not in VALID_STRENGTH:
                problems.append(f"{sid}: invalid evidence strength {es!r}")
        # speaker notes separation
        sn = s.get("speaker_notes", {}) or {}
        if not any(_norm(v) for v in sn.values()):
            warns.append(f"{sid}: speaker notes empty")
        joined_slide = _norm(" ".join([claim] + bullets))
        joined_notes = _norm(" ".join(v for v in sn.values() if v))
        if joined_notes and joined_notes == joined_slide:
            problems.append(f"{sid}: speaker notes duplicate slide text")
        # slide-level qa references must resolve
        for qid in s.get("qa", []) or []:
            if qid not in known_qids:
                warns.append(f"{sid}: qa references unknown question {qid!r}")
        # number/unit audit
        for token in audit_numbers(claim + " " + " ".join(bullets), corpus):
            warns.append(f"{sid}: number/unit {token!r} not found in material "
                         f"(verify it is a faithful copy, not fabricated)")

    # key numbers must be visible; editorial取舍 must be recorded
    check_key_number_coverage(deck, slides, warns)
    check_editorial_decisions(deck, slides, problems, warns)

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
