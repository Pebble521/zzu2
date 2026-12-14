# -*- coding: utf-8 -*-
"""stdlib_pptx.py — pure-standard-library PPTX read/write helpers.

No python-pptx, no lxml, no PIL. Uses only zipfile + xml.etree.ElementTree +
re + json + os + shutil. This is the dependency-free core that lets the Skill
build a template-faithful deck inside an evaluation sandbox that has ONLY the
Python standard library.

Design (matches how python-pptx emits slides):
  - slide placeholders use EMPTY <p:spPr/> so geometry/fonts/colors inherit
    from the layout/master/theme (byte-preserved by copying the template zip);
  - a slide is a thin <p:sld> with placeholder shapes; the layout is referenced
    via the slide's .rels, so no master/layout/theme bytes are ever rewritten.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import sys
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'

# relationship type URIs
RT_SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
RT_LAYOUT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"
RT_MASTER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster"
RT_IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"

CT_SLIDE = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
CT_LAYOUT = "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"
CT_PRESENTATION = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
CT_RELS = "application/vnd.openxmlformats-package.relationships+xml"

_IMAGE_EXT_CT = {
    "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
    "gif": "image/gif", "bmp": "image/bmp", "tif": "image/tiff",
    "tiff": "image/tiff", "emf": "image/x-emf", "wmf": "image/x-wmf",
    "svg": "image/svg+xml",
}


def q(ns, tag):
    return "{%s}%s" % (ns, tag)


def force_utf8_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def read_pptx(path):
    """Return {partname: bytes} for every entry in a .pptx zip."""
    parts = {}
    with zipfile.ZipFile(path, "r") as zf:
        for name in zf.namelist():
            parts[name] = zf.read(name)
    return parts


def write_pptx(path, parts):
    """Write {partname: bytes} to a .pptx zip (write-new, not in-place)."""
    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in parts.items():
            zf.writestr(name, data)
    shutil.move(tmp, path)


def parse_xml(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return ET.fromstring(data)


def serialize_xml(root):
    buf = io.BytesIO()
    ET.ElementTree(root).write(buf, encoding="utf-8", xml_declaration=True)
    return buf.getvalue()


def _local(tag):
    return tag.split("}", 1)[1] if "}" in tag else tag


def parse_layouts(parts):
    """Return layouts: [{index, name, placeholders:[{type,idx,name}]}] ordered
    by slideLayoutN. Placeholder 'type' is p:ph/@type ('title','ctrTitle',
    'subTitle','pic','dt','ftr','sldNum',...); a ph with @idx but no @type is a
    body ('body')."""
    layouts = []
    for partname, data in sorted(parts.items()):
        if not re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", partname):
            continue
        try:
            root = parse_xml(data)
        except ET.ParseError:
            continue
        name = root.attrib.get("name", "")
        csld = root.find(q(P_NS, "cSld"))
        if csld is not None:
            name = csld.attrib.get("name", name)
        phs = []
        for sp in root.iter(q(P_NS, "sp")):
            ph = sp.find(".//" + q(P_NS, "ph"))
            if ph is None:
                continue
            ptype = ph.attrib.get("type")
            idx = ph.attrib.get("idx")
            nv = sp.find(".//" + q(P_NS, "cNvPr"))
            phname = nv.attrib.get("name", "") if nv is not None else ""
            if ptype is None and idx is not None:
                ptype = "body"
            xfrm = sp.find(".//" + q(A_NS, "xfrm"))
            off = xfrm.find(q(A_NS, "off")) if xfrm is not None else None
            ext = xfrm.find(q(A_NS, "ext")) if xfrm is not None else None
            geo = None
            if off is not None and ext is not None:
                geo = {"x": off.attrib.get("x"), "y": off.attrib.get("y"),
                       "cx": ext.attrib.get("cx"), "cy": ext.attrib.get("cy")}
            phs.append({"type": ptype, "idx": idx, "name": phname, "xfrm": geo})
        m = re.search(r"slideLayout(\d+)", partname)
        index = int(m.group(1)) if m else len(layouts) + 1
        layouts.append({"index": index, "partname": partname, "name": name,
                        "placeholders": phs})
    layouts.sort(key=lambda l: l["index"])
    return layouts


def _has(layout, types):
    return any(p["type"] in types for p in layout["placeholders"])


def _body_count(layout):
    return sum(1 for p in layout["placeholders"] if p["type"] == "body")


def suggest_layouts(layouts):
    """Role -> best layout (by name/index). Returns {role: layout}."""
    def pick(cond, prefer=None, avoid_vertical=False):
        cands = [l for l in layouts if cond(l)]
        if avoid_vertical:
            nonv = [l for l in cands if "vertical" not in (l.get("name") or "").lower()]
            if nonv:
                cands = nonv
        if not cands:
            cands = layouts
        if prefer:
            for p in prefer:
                for l in cands:
                    if p in (l.get("name") or ""):
                        return l
        for l in cands:
            if _has(l, {"title", "ctrTitle"}):
                return l
        return cands[0] if cands else None

    mapping = {}
    mapping["title"] = pick(lambda l: _has(l, {"ctrTitle", "title"}), prefer=["Title"])
    mapping["section"] = pick(lambda l: _has(l, {"ctrTitle"}), prefer=["Section"])
    mapping["content"] = pick(lambda l: _has(l, {"title"}) and _body_count(l) >= 1,
                              prefer=["Title and Content"], avoid_vertical=True)
    mapping["two_content"] = pick(lambda l: _body_count(l) >= 2, prefer=["Two Content"])
    mapping["picture"] = pick(lambda l: _has(l, {"pic"}) or (_has(l, {"title"}) and _body_count(l) >= 1),
                              prefer=["Picture"])
    mapping["closing"] = pick(lambda l: _has(l, {"title", "ctrTitle"}), prefer=["Title"])
    return {k: (v["name"] if v else None) for k, v in mapping.items()}


def _ph_attr(p):
    if p["type"] in ("body", None) and p.get("idx") is not None:
        return 'idx="%s"' % p["idx"]
    if p["type"] in ("title", "ctrTitle", "subTitle", "pic", "dt", "ftr", "sldNum", "obj"):
        return 'type="%s"' % p["type"]
    if p.get("idx") is not None:
        return 'idx="%s"' % p["idx"]
    return 'type="body"'


def build_slide_xml(layout, page):
    """Build a slide XML string for a page, matching the layout's placeholders.
    Fills title/ctrTitle/subTitle from page.title/subtitle, body placeholders
    from page.bullets. Returns (xml_str, shape_id_used)."""
    title = page.get("title", "") or ""
    subtitle = page.get("subtitle", "") or ""
    bullets = page.get("bullets", []) or []
    if isinstance(bullets, str):
        bullets = [bullets]
    bullets = [b for b in bullets if isinstance(b, str) and b.strip()]

    sp_parts = []
    sp_id = 2
    body_done = False
    for p in layout["placeholders"]:
        ptype = p["type"]
        if ptype in ("title", "ctrTitle"):
            if title:
                sp_parts.append(_sp_text(sp_id, p.get("name") or "Title", _ph_attr(p), [title]))
                sp_id += 1
        elif ptype == "subTitle":
            if subtitle:
                sp_parts.append(_sp_text(sp_id, p.get("name") or "Subtitle", _ph_attr(p), [subtitle]))
                sp_id += 1
        elif ptype == "body":
            if bullets and not body_done:
                sp_parts.append(_sp_text(sp_id, p.get("name") or "Content", _ph_attr(p), bullets))
                sp_id += 1
                body_done = True
        # date/footer/slide-number placeholders are left to the template (not written)
    if title and not any("Title" in s for s in sp_parts) and not sp_parts:
        sp_parts.append(_sp_text(sp_id, "Title", 'type="title"', [title]))
        sp_id += 1

    header = (XML_DECL + '<p:sld xmlns:a="%s" xmlns:p="%s" xmlns:r="%s">'
              "<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/>"
              "<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>"
              % (A_NS, P_NS, R_NS))
    footer = "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    return header + "".join(sp_parts) + footer, sp_id


def _sp_text(sp_id, name, ph_attr, texts):
    paras = "".join("<a:p><a:r><a:t>%s</a:t></a:r></a:p>" % escape(t) for t in texts)
    return ("<p:sp><p:nvSpPr><p:cNvPr id=\"%d\" name=\"%s\"/>"
            "<p:cNvSpPr><a:spLocks noGrp=\"1\"/></p:cNvSpPr>"
            "<p:nvPr><p:ph %s/></p:nvPr></p:nvSpPr>"
            "<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>"
            % (sp_id, escape(name or ""), ph_attr, paras))


def _next_rId(rels_xml):
    ids = [int(m) for m in re.findall(r'rId(\d+)', rels_xml)]
    return (max(ids) + 1) if ids else 1


def add_relationship(rels_bytes, rel_type, target):
    """Append a Relationship to a .rels part, returning new bytes."""
    text = rels_bytes.decode("utf-8", "replace")
    rid = _next_rId(text)
    new_rel = ('<Relationship Id="rId%d" Type="%s" Target="%s"/>'
               % (rid, rel_type, escape(target)))
    if "</Relationships>" in text:
        text = text.replace("</Relationships>", new_rel + "</Relationships>")
    else:
        text = (XML_DECL + '<Relationships xmlns="%s">%s</Relationships>'
                % (REL_NS, new_rel))
    return text.encode("utf-8"), "rId%d" % rid


def add_slide_override(content_types_bytes, slide_partname):
    """Add an Override for a slide part, returning new bytes."""
    text = content_types_bytes.decode("utf-8", "replace")
    override = ('<Override PartName="/%s" ContentType="%s"/>'
                % (escape(slide_partname), CT_SLIDE))
    if "</Types>" in text:
        text = text.replace("</Types>", override + "</Types>")
    return text.encode("utf-8")


def add_sld_id(presentation_bytes, rid):
    """Append <p:sldId> to <p:sldIdLst>, returning new bytes and the sld id."""
    text = presentation_bytes.decode("utf-8", "replace")
    ids = [int(m) for m in re.findall(r'<p:sldId id="(\d+)"', text)]
    next_id = (max(ids) + 1) if ids else 256
    entry = '<p:sldId id="%d" r:id="%s"/>' % (next_id, rid)
    if "</p:sldIdLst>" in text:
        text = text.replace("</p:sldIdLst>", entry + "</p:sldIdLst>")
    else:
        # insert before </p:presentation>
        text = text.replace("</p:presentation>",
                            "<p:sldIdLst>%s</p:sldIdLst></p:presentation>" % entry)
    return text.encode("utf-8"), next_id


def slide_rels_bytes(layout_partname, image_rels=None):
    """Build a slide .rels part: one rel to the layout + optional image rels.
    image_rels = {rid: target}. Target paths are relative to ppt/slides/."""
    layout_target = layout_partname
    if layout_target.startswith("ppt/"):
        layout_target = "../" + layout_target[len("ppt/"):]
    rels = ['<Relationship Id="rId1" Type="%s" Target="%s"/>' % (RT_LAYOUT, layout_target)]
    for rid, target in (image_rels or {}).items():
        rels.append('<Relationship Id="%s" Type="%s" Target="%s"/>'
                    % (rid, RT_IMAGE, escape(target)))
    return (XML_DECL + '<Relationships xmlns="%s">%s</Relationships>'
            % (REL_NS, "".join(rels))).encode("utf-8")


def add_media(parts, image_path):
    """Copy an image file into ppt/media, returning (partname, content_type)
    or (None, None) on failure."""
    if not image_path or not os.path.isfile(image_path):
        return None, None
    ext = os.path.splitext(image_path)[1].lstrip(".").lower()
    if ext == "jpeg":
        ext = "jpg"
    ct = _IMAGE_EXT_CT.get(ext)
    if ct is None:
        return None, None
    existing = [n for n in parts if re.match(r"ppt/media/image\d+\.", n)]
    num = 1
    while "ppt/media/image%d.%s" % (num, ext) in parts:
        num += 1
    partname = "ppt/media/image%d.%s" % (num, ext)
    try:
        with open(image_path, "rb") as f:
            parts[partname] = f.read()
    except OSError:
        return None, None
    # register default content type if not present
    ct_text = parts.get("[Content_Types].xml", b"").decode("utf-8", "replace")
    if 'Extension="%s"' % ext not in ct_text:
        default = '<Default Extension="%s" ContentType="%s"/>' % (ext, ct)
        if "</Types>" in ct_text:
            ct_text = ct_text.replace("</Types>", default + "</Types>")
        parts["[Content_Types].xml"] = ct_text.encode("utf-8")
    return partname, ct


def find_layout(layouts, page, role_mapping=None):
    """Choose a layout for a page: explicit layout name/index, else role map,
    else first layout with a title/body."""
    target = page.get("layout")
    if target is not None:
        for l in layouts:
            if str(target) == str(l["index"]) or target == l["name"]:
                return l
    role = page.get("type") or "content"
    if role_mapping:
        name = role_mapping.get(role)
        if name:
            for l in layouts:
                if l["name"] == name:
                    return l
    for l in layouts:
        if _has(l, {"title", "ctrTitle", "body"}):
            return l
    return layouts[0] if layouts else None
