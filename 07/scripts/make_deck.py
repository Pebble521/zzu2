#!/usr/bin/env python3
"""deck.json -> editable .pptx, template-aware (python-pptx).

Modes:
  --template PATH   build a NEW deck using PATH's slide master/layouts/theme
  --adapt PATH      rebuild using an existing starting deck's master/layouts/
                    theme (all slides are cleared and refilled; the package's
                    master, theme, colours and footer rules are preserved)
  (neither)         build from python-pptx's default template (16:9)

Slide anatomy (per deck.json slide):
  title placeholder   = slide.title
  body placeholder    = claim (bold) followed by bullets
  figure image(s)     = placed on the right side when figure_refs[].image /
                        slide.image point to real image files (PNG/JPG/SVG);
                        text column is narrowed so nothing overlaps; aspect
                        ratio is preserved (width-fixed, height auto)
  evidence footer     = "Fig/Table refs · locator" in small grey text
                        (kept on-slide so a reviewer can trace every page)
  notes slide         = speaker notes: transition / emphasis / backup

Template provenance: the --report records the loaded template's slide size,
master/layout inventory and, per slide, which layout and placeholder were
actually used — so "was the master/layout really inherited" is checkable after
the fact, not just asserted.

Text-fit policy: word_wrap on, auto_size off, conservative sizes from --style.
The deck is expected to already satisfy verify_deck's length caps; this script
only renders and records a per-slide length estimate in --report.

Exit codes: 0 ok, 1 missing python-pptx, 2 usage, 3 invalid deck.json.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.util import Emu, Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.oxml.ns import qn
    HAVE_PPTX = True
except Exception:  # noqa: BLE001
    HAVE_PPTX = False

DEFAULT_STYLE = {
    "font": "",                 # empty = inherit theme font
    "title_size": 28,
    "title_slide_title_size": 40,
    "subtitle_size": 20,
    "body_size": 18,
    "claim_bold": True,
    "evidence_size": 10,
    "max_bullets": 5,
    "max_bullet_chars": 90,
    "max_title_chars": 60,
}

SECTIONS = {"title", "background", "question", "method", "results",
            "discussion", "conclusion", "references"}


def _try_install():
    try:
        subprocess.run([sys.executable, "-m", "pip", "install", "python-pptx"],
                       capture_output=True, timeout=300)
        import importlib
        importlib.invalidate_caches()
        import pptx  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def load_deck(path):
    with open(path, encoding="utf-8-sig") as f:
        deck = json.load(f)
    if not isinstance(deck, dict) or "slides" not in deck or "narrative" not in deck:
        raise ValueError("deck.json must have 'narrative' and 'slides' keys")
    if deck.get("schema") not in (None, "deck-v1"):
        print(f"warn: unknown deck schema {deck.get('schema')!r}; assuming deck-v1",
              file=sys.stderr)
    return deck


def pick_layout(prs, kind):
    layouts = list(prs.slide_layouts)
    names = [(l.name or "").lower() for l in layouts]
    # English + Chinese layout names (templates are often localized)
    if kind == "title":
        for i, n in enumerate(names):
            if "title slide" in n or "标题幻灯片" in n:
                return layouts[i]
        for i, n in enumerate(names):
            if n.strip() in ("title", "标题"):
                return layouts[i]
        return layouts[0]
    if kind == "section":
        for i, n in enumerate(names):
            if "section header" in n or "节标题" in n:
                return layouts[i]
    # content
    for i, n in enumerate(names):
        if ("title and content" in n or "title and text" in n or
                "two content" in n or "标题和内容" in n or
                "标题与内容" in n or "两栏内容" in n):
            return layouts[i]
    for i, n in enumerate(names):
        if "title" in n or "标题" in n:
            return layouts[i]
    return layouts[1] if len(layouts) > 1 else layouts[0]


def _set_run_font(run, style):
    if style.get("font"):
        run.font.name = style["font"]
        # also set east-asian typeface so CJK does not fall back to tofu.
        # a:ea must follow a:latin in CT_TextCharacterProperties, so insert it
        # right after latin when latin exists, otherwise append.
        rPr = run._r.get_or_add_rPr()
        ea = rPr.find(qn("a:ea"))
        if ea is None:
            ea = rPr.makeelement(qn("a:ea"), {})
            latin = rPr.find(qn("a:latin"))
            if latin is not None:
                latin.addnext(ea)
            else:
                rPr.append(ea)
        ea.set("typeface", style["font"])


def _fill_title(shape, text, size, style):
    shape.text_frame.word_wrap = True
    tf = shape.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = True
    _set_run_font(run, style)


def _fill_body(shape, claim, bullets, size, style):
    tf = shape.text_frame
    tf.word_wrap = True
    tf.clear()
    # lead claim, bold
    p0 = tf.paragraphs[0]
    r0 = p0.add_run()
    r0.text = claim
    r0.font.size = Pt(size)
    r0.font.bold = bool(style.get("claim_bold", True))
    _set_run_font(r0, style)
    for b in bullets:
        p = tf.add_paragraph()
        p.level = 1
        run = p.add_run()
        run.text = b
        run.font.size = Pt(size)
        _set_run_font(run, style)


def _evidence_line(slide_dict):
    refs = []
    for fr in slide_dict.get("figure_refs", []) or []:
        refs.append(f"{fr.get('ref', '?')} [{fr.get('kind', '?')}]")
    for tr in slide_dict.get("table_refs", []) or []:
        refs.append(f"{tr.get('ref', '?')} [table]")
    loc = ""
    ev = slide_dict.get("evidence", []) or []
    if ev:
        loc = ev[0].get("locator", "")
    parts = [s for s in refs if s]
    if loc:
        parts.append(loc)
    if not parts:
        return ""
    return " · ".join(parts)


def _rel_rect(prs, left_f, top_f, width_f, height_f):
    """Fractional rect relative to the actual slide size.

    Templates can be 4:3, 16:9, A4, etc.; hard-coding 13.33in x 7.5in would
    overflow a narrower template. Everything below is expressed as a fraction
    of the loaded slide width/height instead.
    """
    sw, sh = prs.slide_width, prs.slide_height
    return (Emu(int(sw * left_f)), Emu(int(sh * top_f)),
            Emu(int(sw * width_f)), Emu(int(sh * height_f)))


def add_evidence_footer(slide, prs, line, size, style):
    if not line:
        return
    left, top, width, height = _rel_rect(prs, 0.0375, 0.92, 0.925, 0.055)
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    run = p.add_run()
    run.text = "证据: " + line
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor(0x59, 0x59, 0x59)
    _set_run_font(run, style)


def _collect_images(slide_dict):
    """Return ordered, deduped image paths for a slide.

    Sources: figure_refs[].image (primary), slide.image / slide.images
    (secondary). Only real existing files are kept; missing files are skipped
    and reported so the Agent can see a gap instead of a broken placeholder.
    """
    out = []
    seen = set()
    for fr in slide_dict.get("figure_refs", []) or []:
        p = fr.get("image")
        if p:
            if p not in seen:
                out.append(p)
                seen.add(p)
    extra = slide_dict.get("images") or []
    if slide_dict.get("image"):
        extra = [slide_dict["image"]] + list(extra)
    for p in extra:
        if p and p not in seen:
            out.append(p)
            seen.add(p)
    return out


def _place_images(prs, slide, image_paths, style):
    """Place images in the right column of the slide (relative geometry).

    Layout: images stack top-to-bottom in the right ~40% of the slide body,
    expressed as fractions of the loaded slide size so 4:3 / 16:9 / A4 templates
    all keep the text column clear. Aspect ratio is preserved (width-fixed,
    height auto). Up to 3 images fit; more are skipped and reported.
    """
    placed = []
    missing = []
    limit = 3
    left = _rel_rect(prs, 0.565, 0, 0.40, 0)[0]
    width = _rel_rect(prs, 0, 0, 0.40, 0)[2]
    top = _rel_rect(prs, 0, 0.20, 0, 0.66)[1]
    gap = _rel_rect(prs, 0, 0, 0, 0.024)[3]
    for p in image_paths[:limit]:
        if not Path(p).exists():
            missing.append(p)
            continue
        try:
            pic = slide.shapes.add_picture(str(p), left, top, width=width)
        except Exception:  # noqa: BLE001
            missing.append(p)
            continue
        placed.append(str(p))
        top += pic.height + gap
    return placed, missing


def _narrow_body(prs, shape):
    """Narrow the body placeholder so text never runs under the image column."""
    if shape is None:
        return
    try:
        right_edge = _rel_rect(prs, 0.565, 0, 0, 0)[0]
        if shape.left < right_edge:
            shape.width = max(_rel_rect(prs, 0.12, 0, 0, 0)[2],
                              right_edge - shape.left)
    except Exception:  # noqa: BLE001
        pass


def add_notes(slide, notes):
    notes_slide = slide.notes_slide
    tf = notes_slide.notes_text_frame
    tf.text = notes


def notes_text(slide_dict):
    sn = slide_dict.get("speaker_notes", {}) or {}
    parts = []
    if sn.get("transition"):
        parts.append("过渡: " + sn["transition"])
    if sn.get("emphasis"):
        parts.append("强调: " + sn["emphasis"])
    if sn.get("backup"):
        parts.append("备答: " + sn["backup"])
    return "\n".join(parts)


def _remove_slide(prs, slide):
    sld_id_lst = prs.slides._sldIdLst  # noqa: SLF001
    rid = None
    for sld_id in list(sld_id_lst):
        if sld_id.id == slide.slide_id:
            rid = sld_id.rId
            sld_id_lst.remove(sld_id)
            break
    if rid is not None:
        prs.part.drop_rel(rid)


def _clear_all_slides(prs):
    for s in list(prs.slides):
        _remove_slide(prs, s)


def _placeholder_by_idx(slide, idx):
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == idx:
            return ph
    return None


def _master_info(prs):
    masters = []
    for m in prs.slide_masters:
        layouts = [l.name or "" for l in m.slide_layouts]
        masters.append({"name": m.name or "", "layout_count": len(layouts),
                        "layouts": layouts})
    return masters


def build(deck, out, template=None, adapt=None, style=None):
    style = {**DEFAULT_STYLE, **(style or {})}
    if template:
        prs = Presentation(template)
        mode = "template"
    elif adapt:
        prs = Presentation(adapt)
        _clear_all_slides(prs)
        mode = "adapt"
    else:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        mode = "default"

    slides = deck["slides"]
    report = {
        "slides": [],
        "backend": "python-pptx",
        "mode": mode,
        "template": template or adapt or None,
        "slide_size": {"width_emu": prs.slide_width,
                       "height_emu": prs.slide_height,
                       "width_in": prs.slide_width / 914400.0,
                       "height_in": prs.slide_height / 914400.0},
        "masters": _master_info(prs),
        "layout_count": len(prs.slide_layouts),
    }

    for i, s in enumerate(slides):
        section = s.get("section", "content")
        is_title = (section == "title" or i == 0)
        layout = pick_layout(prs, "title" if is_title else section)
        slide = prs.slides.add_slide(layout)

        title = s.get("title", "")
        claim = s.get("claim", "")
        bullets = s.get("bullets", []) or []
        meta = deck.get("meta", {}) or {}

        title_ph_used = "title-placeholder" if slide.shapes.title is not None else "none"
        body_ph_used = "none"
        body_shape = None

        if is_title:
            tshape = slide.shapes.title
            if tshape is not None:
                _fill_title(tshape, title or claim,
                            style["title_slide_title_size"], style)
            sub_lines = []
            presenter = meta.get("presenter", "")
            if presenter:
                sub_lines.append("主讲: " + presenter)
            ctx = meta.get("context", "")
            if ctx:
                sub_lines.append(ctx)
            sub = _placeholder_by_idx(slide, 1)
            if sub is not None:
                _fill_body(sub, claim or "", sub_lines,
                           style["subtitle_size"], style)
                body_ph_used = "subtitle-placeholder"
                body_shape = sub
            elif sub_lines or claim:
                left, top, width, height = _rel_rect(prs, 0.075, 0.42, 0.85, 0.35)
                box = slide.shapes.add_textbox(left, top, width, height)
                _fill_body(box, claim or "", sub_lines,
                           style["subtitle_size"], style)
                body_ph_used = "textbox-fallback"
                body_shape = box
        else:
            tshape = slide.shapes.title
            if tshape is not None:
                _fill_title(tshape, title, style["title_size"], style)
            bshape = _placeholder_by_idx(slide, 1)
            if bshape is not None:
                _fill_body(bshape, claim, bullets, style["body_size"], style)
                body_ph_used = "body-placeholder"
                body_shape = bshape
            else:
                left, top, width, height = _rel_rect(prs, 0.075, 0.24, 0.85, 0.65)
                box = slide.shapes.add_textbox(left, top, width, height)
                _fill_body(box, claim, bullets, style["body_size"], style)
                body_ph_used = "textbox-fallback"
                body_shape = box

        # figure images (title slides carry no figures)
        images = _collect_images(s) if not is_title else []
        placed_images, missing_images = _place_images(prs, slide, images, style)
        if placed_images:
            _narrow_body(prs, body_shape)

        ev = _evidence_line(s)
        if ev:
            add_evidence_footer(slide, prs, ev, style["evidence_size"], style)

        nt = notes_text(s)
        if nt:
            add_notes(slide, nt)

        report["slides"].append({
            "id": s.get("id", f"s{i + 1:02d}"),
            "section": section,
            "layout": layout.name or "",
            "title_ph": title_ph_used,
            "body_ph": body_ph_used,
            "title_chars": len(title),
            "body_chars": len(claim) + sum(len(b) for b in bullets),
            "bullets": len(bullets),
            "images_placed": len(placed_images),
            "images_missing": missing_images,
            "has_evidence_footer": bool(ev),
            "has_notes": bool(nt),
            "estimate_ok": (len(bullets) <= style["max_bullets"] and
                            len(claim) + sum(len(b) for b in bullets) <=
                            style["max_bullets"] * style["max_bullet_chars"]),
        })

    Path(out).parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("deck", help="deck.json path")
    ap.add_argument("-o", "--out", default="deck.pptx")
    ap.add_argument("--template", default=None)
    ap.add_argument("--adapt", default=None)
    ap.add_argument("--style", default=None, help="JSON file overriding style")
    ap.add_argument("--report", default=None, help="JSON report path")
    args = ap.parse_args(argv)

    global HAVE_PPTX
    if not HAVE_PPTX:
        print("python-pptx not found; attempting pip install ...", file=sys.stderr)
        if _try_install():
            try:
                import pptx  # noqa: F401
                HAVE_PPTX = True
            except Exception:  # noqa: BLE001
                HAVE_PPTX = False
    if not HAVE_PPTX:
        print("ERROR: python-pptx unavailable (pip install failed). "
              "Write deck.json + deck.md as the editable intermediate and mark "
              "render_record.pptx=null in result.json.", file=sys.stderr)
        return 1

    try:
        deck = load_deck(args.deck)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: invalid deck.json: {exc}", file=sys.stderr)
        return 3

    style = {}
    if args.style:
        style = json.loads(Path(args.style).read_text(encoding="utf-8-sig"))

    report = build(deck, args.out, template=args.template, adapt=args.adapt,
                   style=style)
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False,
                                                indent=2), encoding="utf-8")
    print(f"wrote {args.out}: {len(deck['slides'])} slides, "
          f"template={report['template']}, mode={report['mode']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
