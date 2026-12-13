#!/usr/bin/env python3
"""Export a rendered SVG to 300-dpi PNG and vector PDF with a backend
fallback chain, and report per-artifact compliance checks.

Backends (first success wins, every failure is recorded):
  1. cairosvg      — true SVG export (PNG + PDF)
  2. matplotlib    — re-renders the SVG geometry as vector PDF + raster PNG
  3. PIL           — PNG-only raster fallback (no PDF)
If no backend can produce a PDF, the PDF is reported as null with a reason
(honest partial result).

Exit codes: 0 ok (even if some artifacts failed — they are marked), 2 usage.
"""
import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

INK = "#1f2937"

CJK_FONT_CANDIDATES = [
    "Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC", "Source Han Sans CN",
    "WenQuanYi Zen Hei", "WenQuanYi Micro Hei", "Microsoft YaHei", "SimHei",
    "PingFang SC", "Hiragino Sans GB", "AR PL UMing CN", "Droid Sans Fallback",
]


def _has_cjk(text):
    # CJK unified ideographs, extensions, compatibility ideographs, and common
    # CJK punctuation ranges. Anything above 0x2E80 is treated as "needs a CJK
    # font" so Greek/Latin/WinAnsi text is untouched.
    return any(ord(ch) > 0x2E80 for ch in text)


def _find_cjk_font():
    """Return an installed CJK font family name, or None if none found."""
    try:
        from matplotlib import font_manager  # noqa: PLC0415
        available = {f.name for f in font_manager.fontManager.ttflist}
        for cand in CJK_FONT_CANDIDATES:
            if cand in available:
                return cand
    except Exception:  # noqa: BLE001
        return None
    return None


def local(tag):
    return tag.rsplit("}", 1)[-1]


def num_pairs(d):
    nums = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d)]
    return [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]


def svg_size(svg_text):
    m = re.search(r'<svg[^>]*\swidth="([\d.]+)"', svg_text)
    w = float(m.group(1)) if m else 900
    m = re.search(r'<svg[^>]*\sheight="([\d.]+)"', svg_text)
    h = float(m.group(1)) if m else 600
    return w, h


def check_png(path):
    try:
        from PIL import Image  # noqa: PLC0415
        im = Image.open(path).convert("RGB")
        w, h = im.size
        corner = im.getpixel((2, 2))
        white = tuple(v >= 250 for v in corner)
        return {"width": w, "height": h, "mode": "RGB",
                "white_bg": all(white), "corner_rgb": corner}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def check_pdf(path):
    try:
        data = Path(path).read_bytes()
        head = data[:1024].decode("latin-1", errors="replace")
        body = data[:200000].decode("latin-1", errors="replace")
        is_pdf = head.lstrip().startswith("%PDF")
        mediabox = bool(re.search(r"/MediaBox\s*\[", body))
        fontfile = bool(re.search(r"/FontFile\d*", body))
        return {"is_pdf": is_pdf, "has_mediabox": mediabox,
                "font_embedded": fontfile, "bytes": len(data)}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def export_cairosvg(svg_path, png_path, pdf_path):
    import cairosvg  # noqa: PLC0415
    svg_bytes = Path(svg_path).read_bytes()
    scale = 300 / 96
    cairosvg.svg2png(bytestring=svg_bytes, write_to=str(png_path), scale=scale)
    cairosvg.svg2pdf(bytestring=svg_bytes, write_to=str(pdf_path))
    return "cairosvg"


def export_matplotlib(svg_path, png_path, pdf_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    from matplotlib.patches import Circle, Polygon, Rectangle  # noqa: PLC0415

    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    matplotlib.rcParams["font.family"] = "DejaVu Sans"
    matplotlib.rcParams["axes.unicode_minus"] = False

    svg_text = Path(svg_path).read_text(encoding="utf-8")
    w, h = svg_size(svg_text)

    # CJK handling: the SVG master stores UTF-8 text (always correct); the
    # raster/vector exports need a real CJK font, otherwise glyphs render as
    # boxes. Detect and use an installed CJK font when the text needs one.
    font_info = {"cjk_text": False, "family": "DejaVu Sans"}
    if _has_cjk(svg_text):
        font_info["cjk_text"] = True
        cjk_font = _find_cjk_font()
        if cjk_font:
            matplotlib.rcParams["font.family"] = [cjk_font, "DejaVu Sans"]
            font_info["family"] = cjk_font
        else:
            font_info["family"] = None
            font_info["note"] = ("CJK text present but no CJK font installed; "
                                 "PNG/PDF may show boxes — the SVG master is correct")
    tree = ET.fromstring(svg_text)

    fig = plt.figure(figsize=(w / 96, h / 96), dpi=96)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.invert_yaxis()
    ax.axis("off")
    fig.patch.set_facecolor("white")

    def c(color):
        return color if color else INK

    # groups (behind)
    for el in tree.iter():
        if local(el.tag) != "g" or not (el.get("id") or "").startswith("group-"):
            continue
        rect = next((ch for ch in el if local(ch.tag) == "rect"), None)
        if rect is None:
            continue
        x, y = float(rect.get("x")), float(rect.get("y"))
        ww, hh = float(rect.get("width")), float(rect.get("height"))
        ax.add_patch(Rectangle((x, y), ww, hh, facecolor=rect.get("fill") or "#f3f4f6",
                               edgecolor=rect.get("stroke") or "#9ca3af",
                               linewidth=1.4, linestyle=(0, (4, 3))))
        for t in el:
            if local(t.tag) == "text":
                txt = "".join(t.itertext()).strip()
                if txt:
                    ax.text(float(t.get("x")), float(t.get("y")) - 3, txt,
                            fontsize=11, ha="left", va="top", color=INK, weight="bold")

    # edges + markers
    for el in tree.iter():
        if local(el.tag) != "g" or not (el.get("id") or "").startswith("edge-"):
            continue
        path_el = next((ch for ch in el if "edge-path" in (ch.get("class") or "")), None)
        if path_el is None:
            continue
        d = path_el.get("d", "")
        pairs = num_pairs(d)
        if len(pairs) < 2:
            continue
        dash = (0, (7, 5)) if path_el.get("stroke-dasharray") else (0, ())
        xs = [p[0] for p in pairs]
        ys = [p[1] for p in pairs]
        ax.plot(xs, ys, color=INK, linewidth=2, linestyle=dash, solid_joinstyle="round")
        marker_end = path_el.get("marker-end") or ""
        tip = pairs[-1]
        # tangent direction at the tip
        prev = pairs[-2]
        dx, dy = tip[0] - prev[0], tip[1] - prev[1]
        ln = math.hypot(dx, dy) or 1
        dx, dy = dx / ln, dy / ln
        if "mk-arrow" in marker_end:
            ang = math.atan2(dy, dx)
            size = 9
            b1 = (tip[0] - size * math.cos(ang - 0.5), tip[1] - size * math.sin(ang - 0.5))
            b2 = (tip[0] - size * math.cos(ang + 0.5), tip[1] - size * math.sin(ang + 0.5))
            ax.add_patch(Polygon([tip, b1, b2], closed=True, facecolor=INK, edgecolor=INK))
        elif "mk-bar" in marker_end:
            ang = math.atan2(dy, dx) + math.pi / 2
            size = 6
            p1 = (tip[0] - size * math.cos(ang), tip[1] - size * math.sin(ang))
            p2 = (tip[0] + size * math.cos(ang), tip[1] + size * math.sin(ang))
            ax.plot([p1[0], p2[0]], [p1[1], p2[1]], color=INK, linewidth=2.6)
        # edge label
        for t in el:
            if local(t.tag) == "text":
                txt = "".join(t.itertext()).strip()
                if txt:
                    ax.text(float(t.get("x")), float(t.get("y")), txt,
                            fontsize=11, ha="center", va="center", color=INK)

    # nodes (on top)
    for el in tree.iter():
        if local(el.tag) != "g" or not (el.get("id") or "").startswith("node-"):
            continue
        rect = next((ch for ch in el if local(ch.tag) == "rect"), None)
        if rect is None:
            continue
        x, y = float(rect.get("x")), float(rect.get("y"))
        ww, hh = float(rect.get("width")), float(rect.get("height"))
        ax.add_patch(Rectangle((x, y), ww, hh, facecolor=rect.get("fill") or "#dbeafe",
                               edgecolor=rect.get("stroke") or INK, linewidth=1.5))
        for t in el:
            if local(t.tag) != "text":
                continue
            txt = "".join(t.itertext()).strip()
            if not txt:
                continue
            cls = t.get("class") or ""
            if "node-type" in cls:
                ax.text(float(t.get("x")), float(t.get("y")), txt, fontsize=10,
                        ha="center", va="baseline", color="#4b5563", style="italic")
            else:
                ax.text(float(t.get("x")), float(t.get("y")), txt, fontsize=13,
                        ha="center", va="baseline", color=INK)

    # legend / standalone line symbols (not inside node/edge/group groups)
    def _is_semantic_descendant(el):
        # skip anything inside <defs>/<marker> (definitions) or inside an
        # already-handled node/edge/group element
        for anc in tree.iter():
            if el is anc:
                break
            tag = local(anc.tag)
            if tag in ("defs", "marker"):
                return True
            aid = anc.get("id") or ""
            if aid.startswith(("node-", "edge-", "group-")):
                return True
        return False

    def draw_line_markers(x1, y1, x2, y2, marker_end, dash=(0, ())):
        ax.plot([x1, x2], [y1, y2], color=INK, linewidth=2, linestyle=dash,
                solid_capstyle="round")
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy) or 1
        dx, dy = dx / ln, dy / ln
        if "mk-arrow" in marker_end:
            ang = math.atan2(dy, dx)
            size = 8
            b1 = (x2 - size * math.cos(ang - 0.5), y2 - size * math.sin(ang - 0.5))
            b2 = (x2 - size * math.cos(ang + 0.5), y2 - size * math.sin(ang + 0.5))
            ax.add_patch(Polygon([(x2, y2), b1, b2], closed=True, facecolor=INK, edgecolor=INK))
        elif "mk-bar" in marker_end:
            ang = math.atan2(dy, dx) + math.pi / 2
            size = 5
            p1 = (x2 - size * math.cos(ang), y2 - size * math.sin(ang))
            p2 = (x2 + size * math.cos(ang), y2 + size * math.sin(ang))
            ax.plot([p1[0], p2[0]], [p1[1], p2[1]], color=INK, linewidth=2.6)

    for el in tree.iter():
        tag = local(el.tag)
        if tag == "line" and not _is_semantic_descendant(el):
            try:
                x1, y1 = float(el.get("x1")), float(el.get("y1"))
                x2, y2 = float(el.get("x2")), float(el.get("y2"))
            except (TypeError, ValueError):
                continue
            dash = (0, (7, 5)) if el.get("stroke-dasharray") else (0, ())
            draw_line_markers(x1, y1, x2, y2, el.get("marker-end") or "", dash)
        elif tag == "circle" and not _is_semantic_descendant(el):
            try:
                cx, cy, r = float(el.get("cx")), float(el.get("cy")), float(el.get("r"))
            except (TypeError, ValueError):
                continue
            ax.add_patch(Circle((cx, cy), r, facecolor=el.get("fill") or INK,
                                edgecolor="none"))

    # remaining texts (title, legend) that are not inside node/edge/group groups
    for el in tree.iter():
        if local(el.tag) != "text":
            continue
        parent = None
        # crude: check if this text is a descendant of node/edge/group already handled
        cls = el.get("class") or ""
        if cls in ("node-label", "node-type", "edge-label", "group-label"):
            continue
        txt = "".join(el.itertext()).strip()
        if not txt or el.get("x") is None:
            continue
        size = 15 if cls in ("figure-title", "figure-label") else 11
        ax.text(float(el.get("x")), float(el.get("y")), txt, fontsize=size,
                ha="left", va="baseline", color=INK,
                weight="bold" if cls in ("figure-title", "figure-label") else "normal")

    fig.savefig(str(png_path), dpi=300, facecolor="white")
    fig.savefig(str(pdf_path), format="pdf", facecolor="white")
    plt.close(fig)
    return "matplotlib", font_info


def export_pil(svg_path, png_path):
    """PNG-only last resort: rasterize node/edge geometry without text shaping
    fidelity. Keeps a usable preview even with only Pillow available."""
    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415
    svg_text = Path(svg_path).read_text(encoding="utf-8")
    w, h = svg_size(svg_text)
    scale = 3.0
    img = Image.new("RGB", (int(w * scale), int(h * scale)), "white")
    dr = ImageDraw.Draw(img)
    tree = ET.fromstring(svg_text)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", int(13 * scale))
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default()

    def S(v):
        return float(v) * scale

    for el in tree.iter():
        tag = local(el.tag)
        if tag == "rect" and "canvas-bg" not in (el.get("class") or ""):
            x, y, ww, hh = S(el.get("x")), S(el.get("y")), S(el.get("width")), S(el.get("height"))
            fill = el.get("fill")
            if fill and fill != "none" and el.get("class") != "canvas-bg":
                dr.rectangle([x, y, x + ww, y + hh], fill=fill, outline=INK, width=2)
        elif tag == "path" and "edge-path" in (el.get("class") or ""):
            d = el.get("d", "")
            pairs = num_pairs(d)
            pts = [(p[0] * scale, p[1] * scale) for p in pairs]
            if len(pts) >= 2:
                dr.line(pts, fill=INK, width=2)
        elif tag == "text":
            x, y = S(el.get("x")), S(el.get("y"))
            txt = "".join(el.itertext()).strip()
            if txt:
                dr.text((x, y), txt, fill=INK, font=font)
    img.save(str(png_path), dpi=(300, 300))
    return "pil"


TRANSLIT = {
    "\u03b1": "alpha", "\u03b2": "beta", "\u03b3": "gamma", "\u03b4": "delta",
    "\u03b5": "epsilon", "\u03b6": "zeta", "\u03b7": "eta", "\u03b8": "theta",
    "\u03b9": "iota", "\u03ba": "kappa", "\u03bb": "lambda", "\u03bc": "mu",
    "\u03bd": "nu", "\u03be": "xi", "\u03bf": "omicron", "\u03c0": "pi",
    "\u03c1": "rho", "\u03c3": "sigma", "\u03c4": "tau", "\u03c5": "upsilon",
    "\u03c6": "phi", "\u03c7": "chi", "\u03c8": "psi", "\u03c9": "omega",
    "\u0391": "Alpha", "\u0392": "Beta", "\u0393": "Gamma", "\u0394": "Delta",
    "\u03b8\u03b1": "", "\u2192": "->", "\u2190": "<-", "\u2191": "^",
    "\u2193": "v", "\u21d2": "=>", "\u21d0": "<=", "\u2194": "<->",
    "\u2026": "...", "\u2013": "-", "\u2014": "-", "\u2018": "'",
    "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2022": "*",
    "\u2212": "-", "\u00d7": "x", "\u2264": "<=", "\u2265": ">=",
    "\u2248": "~", "\u2260": "!=", "\u207b": "-",
}


def winansi(text):
    out = []
    for ch in str(text):
        o = ord(ch)
        if 32 <= o <= 126 or 160 <= o <= 255:
            out.append(ch)
        else:
            out.append(TRANSLIT.get(ch, "?"))
    return "".join(out)


def pdf_string(text):
    data = bytes(winansi(text), "latin-1")
    parts = []
    for b in data:
        if b in (0x28, 0x29, 0x5C):
            parts.append(b"\\" + bytes([b]))
        elif 32 <= b <= 126:
            parts.append(bytes([b]))
        else:
            parts.append(b"\\" + format(b, "03o").encode("ascii"))
    return b"(" + b"".join(parts) + b")"


def hex_rgb(color):
    c = (color or "#1f2937").lstrip("#")
    if len(c) != 6:
        return (0.121, 0.161, 0.216)
    try:
        return (int(c[0:2], 16) / 255, int(c[2:4], 16) / 255, int(c[4:6], 16) / 255)
    except ValueError:
        return (0.121, 0.161, 0.216)


def export_stdlib_pdf(svg_path, pdf_path):
    """Pure-stdlib vector PDF fallback (no cairosvg/matplotlib). Draws shapes
    and Helvetica text with selectable WinAnsi glyphs; characters outside
    WinAnsi (Greek letters, arrows) are transliterated. The SVG master keeps
    the correct glyphs; the limitation is reported."""
    svg_text = Path(svg_path).read_text(encoding="utf-8")
    W_svg, H_svg = svg_size(svg_text)
    tree = ET.fromstring(svg_text)
    S = 72 / 96.0
    W, H = W_svg * S, H_svg * S

    def X(v):
        return float(v) * S

    def Y(v):
        return (H_svg - float(v)) * S

    rects, paths, lines, texts = [], [], [], []

    def walk(el, in_semantic=False):
        tag = local(el.tag)
        aid = el.get("id") or ""
        semantic = in_semantic or aid.startswith(("node-", "edge-", "group-"))
        if tag in ("defs", "marker"):
            return
        if tag == "rect" and "canvas-bg" not in (el.get("class") or ""):
            rects.append((X(el.get("x")), Y(el.get("y")) - X(el.get("height")),
                          X(el.get("width")), X(el.get("height")),
                          el.get("fill"), el.get("stroke"),
                          float(el.get("stroke-width") or 0),
                          el.get("stroke-dasharray")))
        elif tag == "path" and "edge-path" in (el.get("class") or ""):
            paths.append((el.get("d", ""), el.get("marker-end") or "",
                          el.get("stroke-dasharray") or ""))
        elif tag == "line":
            lines.append((X(el.get("x1")), Y(el.get("y1")),
                          X(el.get("x2")), Y(el.get("y2")),
                          el.get("marker-end") or "",
                          el.get("stroke-dasharray") or ""))
        elif tag == "text":
            txt = "".join(el.itertext()).strip()
            if txt:
                texts.append((X(el.get("x")), Y(el.get("y")),
                              float(el.get("font-size") or 11) * S,
                              txt, el.get("text-anchor") or "start"))
        for ch in el:
            walk(ch, semantic)

    for el in tree:
        walk(el)

    ops = [b"q"]  # save graphics state, then draw everything in one pass
    # rects (groups first, then nodes — same order as collected)
    for x, y, w, h, fill, stroke, lw, dash in rects:
        if dash:
            ops.append(b"[" + dash.encode() + b"] 0 d")
        if fill and fill != "none":
            r, g, b = hex_rgb(fill)
            ops.append(f"{r:.3f} {g:.3f} {b:.3f} rg".encode())
        if stroke:
            r, g, b = hex_rgb(stroke)
            ops.append(f"{r:.3f} {g:.3f} {b:.3f} RG".encode())
        if lw:
            ops.append(f"{lw * S:.2f} w".encode())
        ops.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re".encode())
        if fill and stroke:
            ops.append(b"B")
        elif fill:
            ops.append(b"f")
        else:
            ops.append(b"S")
        ops.append(b"[] 0 d")

    # paths (edges)
    for d, marker_end, dash in paths:
        pts = num_pairs(d)
        if len(pts) < 2:
            continue
        ops.append(b"[] 0 d" if not dash else b"[" + dash.encode() + b"] 0 d")
        ops.append(b"0.121 0.161 0.216 RG 2.0 w")
        p = [(X(a), Y(b)) for a, b in pts]
        if len(pts) == 2:
            ops.append(f"{p[0][0]:.2f} {p[0][1]:.2f} m {p[1][0]:.2f} {p[1][1]:.2f} l S".encode())
        else:
            p0, c, p2 = p[0], p[1], p[2]
            c1 = (p0[0] + 2 / 3 * (c[0] - p0[0]), p0[1] + 2 / 3 * (c[1] - p0[1]))
            c2 = (p2[0] + 2 / 3 * (c[0] - p2[0]), p2[1] + 2 / 3 * (c[1] - p2[1]))
            ops.append((f"{p0[0]:.2f} {p0[1]:.2f} m {c1[0]:.2f} {c1[1]:.2f} "
                        f"{c2[0]:.2f} {c2[1]:.2f} {p2[0]:.2f} {p2[1]:.2f} c S").encode())
        tip, prev = p[-1], p[-2]
        dx, dy = tip[0] - prev[0], tip[1] - prev[1]
        ln = math.hypot(dx, dy) or 1
        dx, dy = dx / ln, dy / ln
        ops.extend(_pdf_marker(tip, dx, dy, marker_end))
        ops.append(b"[] 0 d")

    # lines (legend)
    for x1, y1, x2, y2, marker_end, dash in lines:
        ops.append(b"[] 0 d" if not dash else b"[" + dash.encode() + b"] 0 d")
        ops.append(b"0.121 0.161 0.216 RG 1.5 w")
        ops.append(f"{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S".encode())
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy) or 1
        ops.extend(_pdf_marker((x2, y2), dx / ln, dy / ln, marker_end))
        ops.append(b"[] 0 d")

    # texts on top
    ops.append(b"BT /F1 1 Tf")
    for x, y, size, txt, anchor in texts:
        est = len(winansi(txt)) * size * 0.5
        if anchor == "middle":
            x -= est / 2
        elif anchor == "end":
            x -= est
        ops.append(f"/F1 {size:.1f} Tf {x:.2f} {y:.2f} Td".encode())
        ops.append(pdf_string(txt) + b" Tj")
    ops.append(b"ET Q")

    content = b"\n".join(ops)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W:.2f} {H:.2f}] "
         f"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>").encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
    ]
    out = [b"%PDF-1.4"]
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(b"\n".join(out)))
        out.append(f"{i} 0 obj".encode())
        out.append(obj)
        out.append(b"endobj")
    xref_pos = len(b"\n".join(out))
    out.append(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.append(f"{off:010d} 00000 n \n".encode())
    out.append(f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF".encode())
    Path(pdf_path).write_bytes(b"\n".join(out))
    return "stdlib"


def _pdf_marker(tip, dx, dy, marker_end):
    ops = []
    if "mk-arrow" in marker_end:
        ang = math.atan2(dy, dx)
        size = 8 * 0.75
        b1 = (tip[0] - size * math.cos(ang - 0.5), tip[1] - size * math.sin(ang - 0.5))
        b2 = (tip[0] - size * math.cos(ang + 0.5), tip[1] - size * math.sin(ang + 0.5))
        ops.append(("0.121 0.161 0.216 rg "
                    f"{tip[0]:.2f} {tip[1]:.2f} m {b1[0]:.2f} {b1[1]:.2f} l "
                    f"{b2[0]:.2f} {b2[1]:.2f} l h f").encode())
    elif "mk-bar" in marker_end:
        ang = math.atan2(dy, dx) + math.pi / 2
        size = 6 * 0.75
        p1 = (tip[0] - size * math.cos(ang), tip[1] - size * math.sin(ang))
        p2 = (tip[0] + size * math.cos(ang), tip[1] + size * math.sin(ang))
        ops.append(("0.121 0.161 0.216 RG 2.0 w "
                    f"{p1[0]:.2f} {p1[1]:.2f} m {p2[0]:.2f} {p2[1]:.2f} l S").encode())
    return ops


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("svg")
    ap.add_argument("-o", "--out", default="/app/output")
    ap.add_argument("--pdf", action="store_true", help="also produce PDF")
    ap.add_argument("--report", default="export_report.json")
    args = ap.parse_args(argv)

    svg_path = Path(args.svg)
    if not svg_path.exists():
        print(f"error: svg not found: {svg_path}", file=sys.stderr)
        return 2
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    name = svg_path.stem
    png_path = outdir / f"{name}_300dpi.png"
    pdf_path = outdir / f"{name}.pdf"

    report = {"png": None, "pdf": None, "backends_tried": [], "failures": []}

    def note_failure(backend, exc):
        report["backends_tried"].append(backend)
        report["failures"].append(f"{backend}: {exc}")

    # 1. cairosvg
    try:
        export_cairosvg(svg_path, png_path, pdf_path)
        report["backends_tried"].append("cairosvg")
        report["png"] = {"path": str(png_path), "backend": "cairosvg", **check_png(png_path)}
        if args.pdf:
            report["pdf"] = {"path": str(pdf_path), "backend": "cairosvg", **check_pdf(pdf_path)}
    except Exception as exc:  # noqa: BLE001
        note_failure("cairosvg", exc)

    # 2. matplotlib
    if report["png"] is None or (args.pdf and report["pdf"] is None):
        try:
            backend, font_info = export_matplotlib(svg_path, png_path, pdf_path)
            report["backends_tried"].append("matplotlib")
            if report["png"] is None:
                report["png"] = {"path": str(png_path), "backend": backend,
                                 "font": font_info, **check_png(png_path)}
            if args.pdf and report["pdf"] is None:
                report["pdf"] = {"path": str(pdf_path), "backend": backend,
                                 "font": font_info, **check_pdf(pdf_path)}
        except Exception as exc:  # noqa: BLE001
            note_failure("matplotlib", exc)

    # 3. PIL (PNG only)
    if report["png"] is None:
        try:
            backend = export_pil(svg_path, png_path)
            report["backends_tried"].append("pil")
            report["png"] = {"path": str(png_path), "backend": backend, **check_png(png_path)}
        except Exception as exc:  # noqa: BLE001
            note_failure("pil", exc)

    # 4. stdlib vector PDF (always available; WinAnsi text with transliteration)
    if args.pdf and report["pdf"] is None:
        try:
            export_stdlib_pdf(svg_path, pdf_path)
            report["backends_tried"].append("stdlib")
            report["pdf"] = {"path": str(pdf_path), "backend": "stdlib",
                             **check_pdf(pdf_path),
                             "note": "Helvetica/WinAnsi fallback; non-Latin glyphs transliterated"}
        except Exception as exc:  # noqa: BLE001
            note_failure("stdlib", exc)

    if args.pdf and report["pdf"] is None:
        report["pdf"] = {"path": None, "backend": None,
                         "reason": "no PDF backend produced a file"}

    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    for k in ("png", "pdf"):
        v = report[k] or {}
        print(f"{k}: backend={v.get('backend')} path={v.get('path')} "
              f"{ {kk: v.get(kk) for kk in v if kk not in ('path', 'backend')} }")
    return 0


if __name__ == "__main__":
    sys.exit(main())
