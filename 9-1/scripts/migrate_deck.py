# -*- coding: utf-8 -*-
"""migrate_deck.py — migrate a starting deck into a DIFFERENT target template.

This is the scenario the task calls "concrete editable presentation": the case
provides BOTH a target template (master/layout/theme to apply) AND an actual
starting deck whose content (titles, bodies, figures, tables, charts, notes)
must be carried over into the target template — NOT edited in place.

Unlike build_deck.py --edit (which keeps the starting deck's own template),
this script builds the deck on the TARGET template and migrates content:

  * title / subtitle / body placeholders are rebound to the target layout's
    placeholders, copying only the source <a:p> paragraphs and preserving the
    target bodyPr/lstStyle (so typography still inherits from the target theme);
  * non-placeholder shapes (pictures, native tables, charts, custom shapes,
    grouped shapes) are deep-cloned with fresh p:cNvPr/@id reassignment,
    connector stCxn/endCxn remapping, and r:embed/r:id/r:link remapping to
    newly-cloned parts (images/media become independent parts in the target
    package);
  * geometry is scaled uniformly when the target slide size differs, so nothing
    stretches or distorts;
  * speaker notes are carried over; outline-level notes/QA/evidence are merged.

Layout for each page is chosen from the TARGET template (explicit layout name or
index wins; otherwise role matching), never from the starting deck.

Usage:
  python migrate_deck.py --outline outline.json --template template.pptx \
      --starting-deck starting.pptx --out deck.pptx --report migrate_report.json

Exit codes: 0 ok/partial (see report.status), 2 fatal.
"""
from __future__ import annotations

import argparse
import copy
import io
import json
import os
import posixpath
import re
import sys
import uuid

try:
    from pptx.opc.packuri import PackURI
    from pptx.opc.package import Part
    from pptx.oxml.ns import qn
    from pptx.oxml.xmlchemy import OxmlElement

    import build_deck as bd
    from tmpl_common import (
        DEFAULT_FLOORS, force_utf8_stdout, master_text_styles, open_pptx,
        ph_type_name, set_dynamic_slidenum, write_json,
    )
    _HAS_PPTX = True
except ImportError:  # stdlib-only evaluation sandbox: no python-pptx
    _HAS_PPTX = False

    def force_utf8_stdout():
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass

    def write_json(path, obj):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)

    DEFAULT_FLOORS = {"title": 18.0, "body": 12.0, "caption": 10.0}

TITLE_TYPES = ("TITLE", "CENTER_TITLE")
SUBTITLE_TYPES = ("SUBTITLE",)
BODY_TYPES = ("BODY", "OBJECT")
PICTURE_TYPES = ("PICTURE",)
FOOTER_TYPES = ("FOOTER", "DATE", "SLIDE_NUMBER")
ALL_FOOTER_TYPES = set(FOOTER_TYPES)


# ---------------------------------------------------------------------------
# low-level shape/part surgery
# ---------------------------------------------------------------------------
def next_free_shape_id(slide):
    max_id = 1
    for cnv in slide.shapes._spTree.iter(qn("p:cNvPr")):
        raw = cnv.get("id")
        if raw and raw.isdigit():
            max_id = max(max_id, int(raw))
    return max_id + 1


def reassign_shape_ids(elem, start_id):
    """Assign fresh p:cNvPr/@id values and remap connector stCxn/endCxn."""
    id_map = {}
    cur = start_id
    for cnv in elem.iter(qn("p:cNvPr")):
        old = cnv.get("id")
        new = str(cur)
        cur += 1
        if old is not None:
            id_map[old] = new
        cnv.set("id", new)
    for tag_name in ("a:stCxn", "a:endCxn"):
        for cxn in elem.iter(qn(tag_name)):
            old = cxn.get("id")
            if old in id_map:
                cxn.set("id", id_map[old])
    return cur, id_map


def unique_packuri(pkg, template_partname):
    existing = {str(p.partname) for p in pkg.iter_parts()}
    if template_partname not in existing:
        return PackURI(template_partname)
    base, ext = posixpath.splitext(template_partname)
    base = re.sub(r"\d+$", "", base)
    n = 1
    while "%s%d%s" % (base, n, ext) in existing:
        n += 1
    return PackURI("%s%d%s" % (base, n, ext))


def clone_related_part(src_part, dst_slide_part, memo):
    key = str(src_part.partname)
    if key in memo:
        return memo[key]
    dst_pkg = dst_slide_part.package
    new_uri = unique_packuri(dst_pkg, key)
    new_part = Part(new_uri, src_part.content_type, dst_pkg, src_part.blob)
    memo[key] = new_part
    for rel in src_part.rels.values():
        if rel.is_external:
            new_part.rels.get_or_add_ext_rel(rel.reltype, rel.target_ref)
        else:
            target = rel.target_part
            if "slideLayout" in str(target.partname) or "slideMaster" in str(target.partname):
                continue
            cloned_child = clone_related_part(target, dst_slide_part, memo)
            new_part.rels.get_or_add(rel.reltype, cloned_child)
    return new_part


def remap_element_rels(elem, src_slide, dst_slide, part_memo):
    rel_attrs = (qn("r:id"), qn("r:embed"), qn("r:link"))
    for node in elem.iter():
        for attr in rel_attrs:
            old_rid = node.get(attr)
            if not old_rid or old_rid not in src_slide.part.rels:
                continue
            rel = src_slide.part.rels[old_rid]
            if rel.is_external:
                new_rid = dst_slide.part.rels.get_or_add_ext_rel(rel.reltype, rel.target_ref)
                node.set(attr, new_rid)
            else:
                target_part = rel.target_part
                tname = str(target_part.partname).lstrip("/")
                if "media/" in tname:
                    _img_part, new_rid = dst_slide.part.get_or_add_image_part(
                        io.BytesIO(target_part.blob))
                    node.set(attr, new_rid)
                elif "slideLayout" not in tname and "notesSlide" not in tname:
                    cloned = clone_related_part(target_part, dst_slide.part, part_memo)
                    new_rid = dst_slide.part.rels.get_or_add(rel.reltype, cloned)
                    node.set(attr, new_rid)


def scale_xfrm_uniform(elem, src_w, src_h, dst_w, dst_h):
    if src_w == dst_w and src_h == dst_h:
        return
    if not src_w or not src_h:
        return
    scale = min(dst_w / src_w, dst_h / src_h)
    dx = int(round((dst_w - src_w * scale) / 2.0))
    dy = int(round((dst_h - src_h * scale) / 2.0))
    xfrm = elem.find(".//%s" % qn("a:xfrm"))
    if xfrm is None:
        return
    off = xfrm.find(qn("a:off"))
    ext = xfrm.find(qn("a:ext"))
    if off is not None and ext is not None:
        x = int(round(int(off.get("x", "0")) * scale)) + dx
        y = int(round(int(off.get("y", "0")) * scale)) + dy
        cx = int(round(int(ext.get("cx", "0")) * scale))
        cy = int(round(int(ext.get("cy", "0")) * scale))
        off.set("x", str(max(0, x)))
        off.set("y", str(max(0, y)))
        ext.set("cx", str(max(1, cx)))
        ext.set("cy", str(max(1, cy)))


def copy_txbody_into_placeholder(src_shape, dst_placeholder):
    """Copy source <a:p> paragraphs into a target placeholder, preserving the
    destination bodyPr/lstStyle so theme typography still applies."""
    src_tx = src_shape._element.find(qn("p:txBody"))
    dst_tx = dst_placeholder._element.find(qn("p:txBody"))
    if src_tx is None or dst_tx is None:
        return False
    for p in list(dst_tx.findall(qn("a:p"))):
        dst_tx.remove(p)
    for p in src_tx.findall(qn("a:p")):
        dst_tx.append(copy.deepcopy(p))
    return True


def is_ph_of_types(shape, types):
    return shape.is_placeholder and ph_type_name(shape) in types


def migrate_slide(src_slide, dst_slide, src_size, dst_size, part_memo):
    """Migrate a starting-deck slide into a target-template slide.

    Returns a dict with rebound/cloned counts and the original speaker notes."""
    dst_titles = [s for s in dst_slide.placeholders if is_ph_of_types(s, TITLE_TYPES)]
    dst_subtitles = [s for s in dst_slide.placeholders if is_ph_of_types(s, SUBTITLE_TYPES)]
    dst_bodies = [s for s in dst_slide.placeholders if is_ph_of_types(s, BODY_TYPES)]
    dst_pictures = [s for s in dst_slide.placeholders if is_ph_of_types(s, PICTURE_TYPES)]

    used_title = False
    used_subtitle = False
    used_body = 0
    used_picture = 0
    cloned_shapes = 0
    skipped_footer = 0
    next_id = next_free_shape_id(dst_slide)

    for src_shape in src_slide.shapes:
        try:
            is_ph = src_shape.is_placeholder
        except Exception:  # noqa: BLE001
            is_ph = False
        if is_ph and ph_type_name(src_shape) in ALL_FOOTER_TYPES:
            skipped_footer += 1  # target template handles footer/date/page number
            continue
        if is_ph and ph_type_name(src_shape) in TITLE_TYPES and dst_titles and not used_title:
            copy_txbody_into_placeholder(src_shape, dst_titles[0])
            used_title = True
            continue
        if is_ph and ph_type_name(src_shape) in SUBTITLE_TYPES and dst_subtitles and not used_subtitle:
            copy_txbody_into_placeholder(src_shape, dst_subtitles[0])
            used_subtitle = True
            continue
        if is_ph and ph_type_name(src_shape) in BODY_TYPES and used_body < len(dst_bodies):
            copy_txbody_into_placeholder(src_shape, dst_bodies[used_body])
            used_body += 1
            continue
        if is_ph and ph_type_name(src_shape) in PICTURE_TYPES and used_picture < len(dst_pictures):
            # carry the source image into the target picture placeholder (aspect-preserved)
            try:
                blob = src_shape.image.blob
                dst_pictures[used_picture].insert_picture(io.BytesIO(blob))
                used_picture += 1
                continue
            except Exception:  # noqa: BLE001
                pass  # fall through to generic clone
        # clone non-placeholder / overflow shapes (pictures, tables, charts, groups)
        cloned = copy.deepcopy(src_shape._element)
        nv_pr = cloned.find(".//%s" % qn("p:nvPr"))
        if nv_pr is not None:
            ph_el = nv_pr.find(qn("p:ph"))
            if ph_el is not None:
                nv_pr.remove(ph_el)  # strip stale placeholder identity
        next_id, _ = reassign_shape_ids(cloned, next_id)
        remap_element_rels(cloned, src_slide, dst_slide, part_memo)
        scale_xfrm_uniform(cloned, src_size[0], src_size[1], dst_size[0], dst_size[1])
        dst_slide.shapes._spTree.append(cloned)
        cloned_shapes += 1

    orig_notes = ""
    try:
        if src_slide.has_notes_slide and src_slide.notes_slide.notes_text_frame:
            orig_notes = (src_slide.notes_slide.notes_text_frame.text or "").strip()
    except Exception:  # noqa: BLE001
        orig_notes = ""
    return {
        "rebound_title": used_title,
        "rebound_subtitle": used_subtitle,
        "rebound_bodies": used_body,
        "rebound_pictures": used_picture,
        "cloned_shapes": cloned_shapes,
        "skipped_footer_shapes": skipped_footer,
        "original_notes_present": bool(orig_notes),
        "original_notes": orig_notes,
    }


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main(argv=None):
    force_utf8_stdout()
    ap = argparse.ArgumentParser(description="Migrate a starting deck into a target template")
    ap.add_argument("--outline", required=True)
    ap.add_argument("--template", required=True, help="TARGET template pptx")
    ap.add_argument("--starting-deck", required=True, help="source deck whose content to migrate")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", default=None)
    ap.add_argument("--max-slides", type=int, default=0)
    ap.add_argument("--floor-title", type=float, default=DEFAULT_FLOORS["title"])
    ap.add_argument("--floor-body", type=float, default=DEFAULT_FLOORS["body"])
    ap.add_argument("--floor-caption", type=float, default=DEFAULT_FLOORS["caption"])
    args = ap.parse_args(argv)

    if not _HAS_PPTX:
        report = {"status": "degraded", "reason": "stdlib_no_pptx",
                  "migrations": [], "notes":
                      "python-pptx unavailable; fall back to build_deck.py 5a rebuild "
                      "(read starting-deck content into outline, then rebuild on the "
                      "target template)."}
        if args.report:
            write_json(args.report, report)
        print(json.dumps({"status": "degraded", "reason": "stdlib_no_pptx"}, ensure_ascii=False))
        return 0

    floors = {"title": args.floor_title, "body": args.floor_body,
              "caption": args.floor_caption}
    if not os.path.isfile(args.outline):
        print(json.dumps({"status": "error", "reason": "OUTLINE_NOT_FOUND:%s" % args.outline},
                         ensure_ascii=False))
        return 2
    try:
        with open(args.outline, "r", encoding="utf-8-sig") as f:
            outline = json.load(f)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "error",
                          "reason": "OUTLINE_UNREADABLE:%s" % type(exc).__name__},
                         ensure_ascii=False))
        return 2
    for key in ("case_id", "pages"):
        if key not in outline:
            print(json.dumps({"status": "error", "reason": "outline missing key %r" % key},
                             ensure_ascii=False))
            return 2

    report = {"case_id": outline.get("case_id"), "mode": "migrate",
              "template": {}, "starting_deck": args.starting_deck,
              "adaptations": [], "warnings": [], "figure_status": [],
              "layout_usage": [], "slides": [], "migrations": [],
              "floors_pt": floors,
              "hard_rules": [
                  "content migrated into the TARGET template's master/layout/theme",
                  "title/subtitle/body rebound to target placeholders (target bodyPr/lstStyle kept)",
                  "non-placeholder shapes cloned with fresh cNvPr ids + connector/rel remapping",
                  "geometry scaled uniformly when slide sizes differ (no distortion)",
                  "footers/date/page numbers left to the target template",
              ]}

    # load target template (clear sample slides) + starting deck (read-only)
    try:
        prs = open_pptx(args.template)
        bd.clear_slides(prs)
        report["template"] = {"path": args.template,
                              "source": "target template (sample slides cleared)"}
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "failed",
                          "reason": "TEMPLATE_UNREADABLE:%s:%s" % (args.template, type(exc).__name__)},
                         ensure_ascii=False))
        return 2
    try:
        src_prs = open_pptx(args.starting_deck)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "failed",
                          "reason": "STARTING_DECK_UNREADABLE:%s:%s" % (args.starting_deck, type(exc).__name__)},
                         ensure_ascii=False))
        return 2

    src_slides = list(src_prs.slides)
    src_size = (src_prs.slide_width, src_prs.slide_height)
    dst_size = (prs.slide_width, prs.slide_height)
    master = prs.slide_masters[0]
    master_styles = master_text_styles(master)
    cjk = {"font": None, "count": 0}  # migration never hardcodes fonts

    pages = outline["pages"]
    if args.max_slides:
        pages = bd.enforce_budget(pages, args.max_slides, report)

    part_memo = {}
    for idx, page in enumerate(pages, 1):
        role = bd.normalize_role(page)
        spec = {"layout": page.get("layout"), "role": role}
        layout = bd.resolve_layout(prs, spec, report["warnings"])
        slide = bd.safe_add_slide(prs, layout)

        mig = None
        src_idx = page.get("source_slide_index")
        if src_idx is not None:
            si = int(src_idx)
            if 1 <= si <= len(src_slides):
                mig = migrate_slide(src_slides[si - 1], slide, src_size, dst_size, part_memo)
                mig["source_slide_index"] = si
                mig["target_layout"] = layout.name
                report["migrations"].append(mig)
            else:
                report["warnings"].append(
                    "SOURCE_SLIDE_INDEX_OUT_OF_RANGE:%d (deck has %d slides) — content left to outline"
                    % (si, len(src_slides)))
        else:
            report["warnings"].append(
                "page %s has no source_slide_index — built from outline only" % page.get("page_no"))

        # merge carried-over notes when the outline doesn't override them
        eff = dict(page)
        if mig and not (eff.get("notes") or "").strip() and mig.get("original_notes"):
            eff["notes"] = mig["original_notes"]

        rep = {"page": page.get("page_no"), "role": role, "layout": layout.name,
               "warnings": [], "fit": {}, "trims": [], "figures": [],
               "title": page.get("title", ""), "migration": mig}
        report["layout_usage"].append(
            {"page": page.get("page_no"), "role": role, "layout": layout.name,
             "selection": "explicit" if page.get("layout") is not None else "role match",
             "migrated_from": mig["source_slide_index"] if mig else None})

        bd.populate_slide(prs, slide, eff, master, master_styles, floors, report, rep, cjk)

        # dynamic slide-number field
        sn = page.get("slide_number", idx)
        try:
            sn_ph = None
            for ph in slide.placeholders:
                if ph_type_name(ph) == "SLIDE_NUMBER":
                    sn_ph = ph
                    break
            if sn_ph is not None:
                set_dynamic_slidenum(sn_ph, int(sn))
        except Exception as exc:  # noqa: BLE001
            rep["warnings"].append("SLIDENUM_FAILED:%s" % type(exc).__name__)

        report["slides"].append(rep)

    try:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        prs.save(args.out)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "failed", "reason": "SAVE_FAILED:%s" % type(exc).__name__},
                         ensure_ascii=False))
        return 2

    report["deck"] = args.out
    report["slide_count"] = len(report["slides"])
    report["status"] = "partial" if (
        report["warnings"] or any(r["warnings"] for r in report["slides"])) else "ok"
    if args.report:
        write_json(args.report, report)
    print(json.dumps({"status": report["status"], "deck": args.out,
                      "slide_count": report["slide_count"],
                      "migrations": report["migrations"],
                      "warnings": report["warnings"]},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
