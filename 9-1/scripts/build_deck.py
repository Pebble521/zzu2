# -*- coding: utf-8 -*-
"""build_deck.py — stdlib template-faithful deck assembler.

Builds a fresh deck from a target template + outline, using ONLY the standard
library (zipfile + xml.etree). The template's master/layout/theme parts are
copied byte-for-byte; each slide is a thin <p:sld> whose placeholders carry
EMPTY <p:spPr/> so geometry/fonts/colors inherit from the layout.

Usage:
    python build_deck.py --outline outline.json --out deck.pptx \
        --template template.pptx [--report report.json] [--max-slides N]

Exit codes: 0 ok/partial, 2 usage error.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

from stdlib_pptx import (
    A_NS, P_NS, R_NS, add_media, add_relationship, add_sld_id,
    add_slide_override, build_slide_xml, find_layout, force_utf8_stdout,
    parse_layouts, read_pptx, slide_rels_bytes, suggest_layouts, write_json,
    write_pptx,
)
from xml.sax.saxutils import escape


def _pic_xml(sp_id, name, geo, rid):
    xfrm = ""
    if geo and geo.get("x") is not None and geo.get("cx") is not None:
        xfrm = ('<a:xfrm><a:off x="%s" y="%s"/><a:ext cx="%s" cy="%s"/></a:xfrm>'
                % (geo["x"], geo["y"], geo["cx"], geo["cy"]))
    return ('<p:pic><p:nvPicPr><p:cNvPr id="%d" name="%s"/><p:cNvPicPr/><p:nvPr/>'
            '</p:nvPicPr><p:blipFill><a:blip r:embed="%s"/>'
            '<a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
            % (sp_id, escape(name or "Picture"), rid, xfrm))


def _insert_pics(page, layout, sp_id, parts):
    """Add <p:pic> for page figures into the slide. Returns (xml_parts, next_sp_id,
    image_rels dict). The caller splices them into the slide body before </p:spTree>."""
    figures = page.get("figures", []) or []
    pics_xml = []
    image_rels = {}
    rid_n = 2
    pic_phs = [p for p in layout["placeholders"] if p["type"] == "pic"]
    for i, fig in enumerate(figures):
        if not isinstance(fig, dict):
            continue
        path = fig.get("path")
        if not path:
            continue
        partname, _ct = add_media(parts, path)
        if partname is None:
            continue
        rid = "rId%d" % rid_n
        image_rels[rid] = "../media/%s" % os.path.basename(partname)
        rid_n += 1
        geo = pic_phs[i]["xfrm"] if i < len(pic_phs) and pic_phs[i].get("xfrm") else None
        if geo is None:
            geo = {"x": "914400", "y": "2743200", "cx": "10363200", "cy": "4114800"}
        pics_xml.append(_pic_xml(sp_id, fig.get("caption") or "Picture", geo, rid))
        sp_id += 1
    return "".join(pics_xml), sp_id, image_rels


def _clear_existing_slides(parts):
    """Remove any pre-existing slides (and their rels/content-types) so the
    output only contains the pages we generate."""
    for key in list(parts.keys()):
        if key.startswith("ppt/slides/"):
            del parts[key]
    # strip slide Overrides from content types
    ct = parts.get("[Content_Types].xml")
    if ct:
        text = ct.decode("utf-8", "replace")
        text = re.sub(r'<Override PartName="/ppt/slides/slide\d+\.xml"[^/]*/>', "", text)
        parts["[Content_Types].xml"] = text.encode("utf-8")
    # strip slide relationships from presentation rels
    pr = parts.get("ppt/_rels/presentation.xml.rels")
    if pr:
        text = pr.decode("utf-8", "replace")
        text = re.sub(r'<Relationship Id="rId\d+" Type="[^"]*/relationships/slide" Target="slides/slide\d+\.xml"/>',
                      "", text)
        parts["ppt/_rels/presentation.xml.rels"] = text.encode("utf-8")
    # empty sldIdLst in presentation.xml
    pxml = parts.get("ppt/presentation.xml")
    if pxml:
        text = pxml.decode("utf-8", "replace")
        text = re.sub(r'<p:sldIdLst>.*?</p:sldIdLst>', "<p:sldIdLst></p:sldIdLst>", text, flags=re.S)
        parts["ppt/presentation.xml"] = text.encode("utf-8")


def main(argv=None):
    force_utf8_stdout()
    ap = argparse.ArgumentParser(description="stdlib template-faithful deck assembler")
    ap.add_argument("--outline", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--template", default=None)
    ap.add_argument("--max-slides", type=int, default=0)
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)

    if not os.path.isfile(args.outline):
        print(json.dumps({"status": "error", "reason": "OUTLINE_NOT_FOUND:%s" % args.outline}))
        return 2
    try:
        with open(args.outline, encoding="utf-8-sig") as f:
            outline = json.load(f)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "error", "reason": "OUTLINE_UNREADABLE:%s" % exc}))
        return 2
    if "pages" not in outline:
        print(json.dumps({"status": "error", "reason": "outline missing 'pages'"}))
        return 2

    pages = outline["pages"]
    if args.max_slides and len(pages) > args.max_slides:
        pages = pages[:args.max_slides]

    report = {"case_id": outline.get("case_id"), "mode": "new", "template": {},
              "adaptations": [], "warnings": [], "demotions": [],
              "figure_status": [], "layout_usage": [], "slides": [],
              "needs_split_slides": [], "hard_rules": [
                  "template master/layout/theme copied byte-for-byte",
                  "slide placeholders use empty spPr -> geometry/fonts inherit layout",
                  "no font names or RGB colors written",
              ]}

    if not args.template or not os.path.isfile(args.template):
        print(json.dumps({"status": "error", "reason": "TEMPLATE_NOT_FOUND:%s" % (args.template or "")}))
        return 2
    try:
        parts = read_pptx(args.template)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"status": "error", "reason": "TEMPLATE_BAD:%s" % exc}))
        return 2

    layouts = parse_layouts(parts)
    role_mapping = suggest_layouts(layouts)
    _clear_existing_slides(parts)

    for page in pages:
        layout = find_layout(layouts, page, role_mapping)
        if layout is None:
            report["warnings"].append("NO_LAYOUT:page=%s" % page.get("page_no"))
            continue
        n = len(report["slides"]) + 1
        slide_part = "ppt/slides/slide%d.xml" % n

        xml, sp_id = build_slide_xml(layout, page)
        pics, sp_id, image_rels = _insert_pics(page, layout, sp_id, parts)
        if pics:
            xml = xml.replace("</p:spTree>", pics + "</p:spTree>")
        parts[slide_part] = xml.encode("utf-8")
        parts["ppt/slides/_rels/slide%d.xml.rels" % n] = slide_rels_bytes(
            layout["partname"], image_rels)

        # register slide rel in presentation rels
        prels = parts.get("ppt/_rels/presentation.xml.rels")
        if prels is None:
            report["warnings"].append("NO_PRESENTATION_RELS")
        else:
            new_rels, rid = add_relationship(prels, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide",
                                             "slides/slide%d.xml" % n)
            parts["ppt/_rels/presentation.xml.rels"] = new_rels
            parts["ppt/presentation.xml"], sld_id = add_sld_id(
                parts.get("ppt/presentation.xml", b""), rid)

        parts["[Content_Types].xml"] = add_slide_override(
            parts.get("[Content_Types].xml", b""), slide_part)

        report["slides"].append({"page": page.get("page_no", n), "title": page.get("title", ""),
                                 "layout": layout["name"]})
        report["layout_usage"].append({"page": page.get("page_no", n),
                                       "layout": layout["name"],
                                       "selection": "explicit" if page.get("layout") else "role match"})

    write_pptx(args.out, parts)
    report["template"] = {"source": args.template, "slides": len(report["slides"])}
    if args.report:
        write_json(args.report, report)
    print(json.dumps({"status": "ok", "slides": len(report["slides"]),
                      "out": args.out,
                      "warnings": len(report["warnings"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
