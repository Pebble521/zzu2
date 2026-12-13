#!/usr/bin/env python3
"""Export a layered SVG to a 300-dpi PNG and a vector PDF.

Backends are tried in order and every failure is recorded; the last resort is
a pure-stdlib vector PDF writer (Helvetica/WinAnsi, non-Latin glyphs
transliterated) followed by a PDF→PNG raster step through pdftoppm/mutool, so
a usable PNG + PDF pair survives even in a naked Python environment.
"""
import math
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

INK = (0.121, 0.161, 0.216)

TRANSLIT = {
    "\u03b1": "alpha", "\u03b2": "beta", "\u03b3": "gamma", "\u03b4": "delta",
    "\u03b5": "epsilon", "\u03b6": "zeta", "\u03b7": "eta", "\u03b8": "theta",
    "\u03b9": "iota", "\u03ba": "kappa", "\u03bb": "lambda", "\u03bc": "mu",
    "\u03bd": "nu", "\u03be": "xi", "\u03c0": "pi", "\u03c1": "rho",
    "\u03c3": "sigma", "\u03c4": "tau", "\u03c6": "phi", "\u03c7": "chi",
    "\u03c8": "psi", "\u03c9": "omega", "\u0391": "Alpha", "\u0392": "Beta",
    "\u0393": "Gamma", "\u0394": "Delta", "\u2192": "->", "\u2190": "<-",
    "\u2191": "^", "\u2193": "v", "\u21d2": "=>", "\u2194": "<->",
    "\u2026": "...", "\u2013": "-", "\u2014": "-", "\u2018": "'", "\u2019": "'",
    "\u201c": '"', "\u201d": '"', "\u2022": "*", "\u2212": "-", "\u00d7": "x",
    "\u2264": "<=", "\u2265": ">=", "\u2248": "~", "\u2260": "!=",
    "\u00b5": "u", "\u03a9": "Ohm", "\u00b0": "deg", "\u2030": "o/oo",
    "\u207a": "+", "\u207b": "-", "\u00bd": "1/2",
}


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _nums(d):
    v = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d or "")]
    return v


def _svg_size(text):
    w = re.search(r'<svg[^>]*\swidth="([\d.]+)"', text)
    h = re.search(r'<svg[^>]*\sheight="([\d.]+)"', text)
    return (float(w.group(1)) if w else 900.0, float(h.group(1)) if h else 600.0)


def _hex(c, default=INK):
    if not c or c == "none":
        return None
    c = c.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return default
    try:
        return (int(c[0:2], 16) / 255, int(c[2:4], 16) / 255, int(c[4:6], 16) / 255)
    except ValueError:
        return default


# --------------------------------------------------------------------------- #
# backend 1: cairosvg
# --------------------------------------------------------------------------- #
def _try_cairosvg(svg, png, pdf):
    import cairosvg
    data = Path(svg).read_bytes()
    cairosvg.svg2png(bytestring=data, write_to=str(png), scale=300 / 98.4)
    if pdf:
        cairosvg.svg2pdf(bytestring=data, write_to=str(pdf))
    return "cairosvg"


# --------------------------------------------------------------------------- #
# backend 2: PyMuPDF (native SVG import, keeps vector text in the PDF)
# --------------------------------------------------------------------------- #
def _try_fitz(svg, png, pdf):
    try:
        import pymupdf as fitz
    except Exception:  # noqa: BLE001
        import fitz  # noqa: F401
    doc = fitz.open(str(svg))
    page = doc[0]
    pix = page.get_pixmap(dpi=300)
    pix.save(str(png))
    if pdf:
        doc.save(str(pdf))
    doc.close()
    return "pymupdf"


# --------------------------------------------------------------------------- #
# backend 3: Pillow raster (shapes + text, no PDF)
# --------------------------------------------------------------------------- #
def _try_pil(svg, png, pdf):
    """Pillow raster fallback: shapes keep their stroke/fill, text keeps its
    size, colour and anchor. A rotated label is drawn to a tile and pasted."""
    from PIL import Image, ImageDraw, ImageFont

    text = Path(svg).read_text(encoding="utf-8")
    W, H = _svg_size(text)
    scale = 300 / 96.0
    if W * scale > 6000:
        scale = 6000 / W
    img = Image.new("RGB", (int(W * scale), int(H * scale)), "white")
    dr = ImageDraw.Draw(img)
    root = ET.fromstring(text)

    FONT_DIRS = ["", "/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/truetype/liberation/",
                 "/usr/share/fonts/", "C:/Windows/Fonts/", "/Library/Fonts/",
                 "/System/Library/Fonts/"]
    FONT_NAMES = ["DejaVuSans.ttf", "LiberationSans-Regular.ttf", "Arial.ttf",
                  "arial.ttf", "Helvetica.ttc", "FreeSans.ttf"]
    BOLD_NAMES = ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "Arial Bold.ttf",
                  "arialbd.ttf", "FreeSansBold.ttf"]

    font_cache = {}

    def font(sz, bold=False):
        key = (max(6, int(round(sz * scale))), bold)
        if key in font_cache:
            return font_cache[key]
        f = None
        for name in (BOLD_NAMES if bold else []) + FONT_NAMES:
            for d in FONT_DIRS:
                try:
                    f = ImageFont.truetype(d + name, key[0])
                    break
                except Exception:  # noqa: BLE001
                    continue
            if f is not None:
                break
        if f is None:
            try:
                f = ImageFont.load_default(size=key[0])
            except Exception:  # noqa: BLE001
                f = ImageFont.load_default()
        font_cache[key] = f
        return f

    def paint(c):
        return tuple(int(v * 255) for v in c) if c else None

    def lw_of(el, default=1.2):
        try:
            return max(1, int(round(float(el.get("stroke-width") or default) * scale)))
        except ValueError:
            return max(1, int(round(default * scale)))

    for el in root.iter():
        tag = _local(el.tag)
        try:
            if tag == "rect":
                x, y = float(el.get("x", 0)) * scale, float(el.get("y", 0)) * scale
                w, h = float(el.get("width", 0)) * scale, float(el.get("height", 0)) * scale
                fill, stroke = _hex(el.get("fill")), _hex(el.get("stroke"))
                if not fill and not stroke:
                    continue
                rx = el.get("rx")
                box = [x, y, x + w, y + h]
                if rx and float(rx) > 0:
                    dr.rounded_rectangle(box, radius=float(rx) * scale, fill=paint(fill),
                                         outline=paint(stroke), width=lw_of(el, 1.4) if stroke else 1)
                else:
                    dr.rectangle(box, fill=paint(fill), outline=paint(stroke),
                                 width=lw_of(el, 1.4) if stroke else 1)
            elif tag == "line":
                dr.line([float(el.get("x1", 0)) * scale, float(el.get("y1", 0)) * scale,
                         float(el.get("x2", 0)) * scale, float(el.get("y2", 0)) * scale],
                        fill=paint(_hex(el.get("stroke")) or INK), width=lw_of(el))
            elif tag == "polygon":
                pts = [float(v) * scale for v in
                       (el.get("points") or "").replace(",", " ").split()]
                if len(pts) >= 6:
                    dr.polygon(list(zip(pts[0::2], pts[1::2])),
                               fill=paint(_hex(el.get("fill")) or INK))
            elif tag in ("circle", "ellipse"):
                cx, cy = float(el.get("cx", 0)) * scale, float(el.get("cy", 0)) * scale
                if tag == "circle":
                    rx = ry = float(el.get("r", 0)) * scale
                else:
                    rx, ry = float(el.get("rx", 0)) * scale, float(el.get("ry", 0)) * scale
                dr.ellipse([cx - rx, cy - ry, cx + rx, cy + ry],
                           fill=paint(_hex(el.get("fill"))), outline=paint(_hex(el.get("stroke"))),
                           width=lw_of(el) if _hex(el.get("stroke")) else 1)
            elif tag == "path":
                # straight segments and one quadratic arc: sampled as a polyline
                d = el.get("d") or ""
                nums = _nums(d)
                cols = paint(_hex(el.get("stroke")) or INK)
                wid = lw_of(el, 1.6)
                if "Q" in d and len(nums) >= 6:
                    p0, c, p2 = nums[0:2], nums[2:4], nums[4:6]
                    pts = []
                    for i in range(17):
                        t = i / 16
                        pts.append((((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0]
                                     + t ** 2 * p2[0]) * scale,
                                    ((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1]
                                     + t ** 2 * p2[1]) * scale))
                    dr.line(pts, fill=cols, width=wid)
                else:
                    pts = list(zip([v * scale for v in nums[0::2]],
                                   [v * scale for v in nums[1::2]]))
                    if len(pts) >= 2:
                        dr.line(pts, fill=cols, width=wid)
            elif tag == "text":
                s = "".join(el.itertext())
                if not s.strip():
                    continue
                fs = float(el.get("font-size") or 11)
                bold = (el.get("font-weight") or "") == "bold"
                col = paint(_hex(el.get("fill")) or INK)
                anchor = {"middle": "m", "end": "r"}.get(el.get("text-anchor") or "start", "l")
                m = _parse_transform(el.get("transform"))
                ang = -math.degrees(math.atan2(m[1], m[0])) if (
                    abs(m[1]) > 1e-9 or abs(m[0] - 1) > 1e-9) else 0.0
                ax = float(el.get("x") or 0) * scale
                ay = float(el.get("y") or 0) * scale
                if abs(ang) < 0.5:
                    try:
                        dr.text((ax, ay), s, fill=col, font=font(fs, bold), anchor=anchor + "s")
                    except Exception:  # noqa: BLE001
                        dr.text((ax, ay), s, fill=col, font=font(fs, bold))
                else:
                    fnt = font(fs, bold)
                    box = dr.textbbox((0, 0), s, font=fnt, anchor="ls")
                    tw, th = box[2] - box[0] + 8, box[3] - box[1] + 8
                    tile = Image.new("RGBA", (max(tw, 2), max(th, 2)), (0, 0, 0, 0))
                    ImageDraw.Draw(tile).text((4 - box[0], 4 - box[1]), s,
                                              fill=col + (255,), font=fnt, anchor="ls")
                    rot = tile.rotate(ang, expand=True, resample=Image.BICUBIC)
                    dx = {"m": -rot.width / 2, "r": -rot.width}.get(anchor, 0)
                    img.paste(rot, (int(ax + dx), int(ay - rot.height / 2)), rot)
        except Exception:  # noqa: BLE001
            continue
    img.save(str(png), dpi=(round(scale * 96), round(scale * 96)))
    return "pillow"


# --------------------------------------------------------------------------- #
# backend 4: pure-stdlib vector PDF
# --------------------------------------------------------------------------- #
def _winansi(s):
    out = []
    for ch in str(s):
        o = ord(ch)
        if 32 <= o <= 126 or 160 <= o <= 255:
            out.append(ch)
        else:
            out.append(TRANSLIT.get(ch, "?"))
    return "".join(out)


def _pdf_str(s):
    data = bytes(_winansi(s), "latin-1", errors="replace")
    parts = []
    for b in data:
        if b in (0x28, 0x29, 0x5C):
            parts.append(b"\\" + bytes([b]))
        elif 32 <= b <= 126:
            parts.append(bytes([b]))
        else:
            parts.append(b"\\" + format(b, "03o").encode("ascii"))
    return b"(" + b"".join(parts) + b")"


def _mat_mul(m1, m2):
    """Compose two SVG affine matrices (a,b,c,d,e,f), x' = a x + c y + e."""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def _parse_transform(s):
    """Parse an SVG transform list into one matrix. Unknown ops are skipped."""
    m = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    for name, raw in re.findall(r"([a-zA-Z]+)\s*\(([^)]*)\)", s or ""):
        try:
            v = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", raw)]
        except ValueError:  # noqa: BLE001
            continue
        name = name.lower()
        if name == "translate" and v:
            t = (1.0, 0.0, 0.0, 1.0, v[0], v[1] if len(v) > 1 else 0.0)
        elif name == "scale" and v:
            sx = v[0]
            sy = v[1] if len(v) > 1 else sx
            t = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif name == "rotate" and v:
            ang = math.radians(v[0])
            cs, sn = math.cos(ang), math.sin(ang)
            t = (cs, sn, -sn, cs, 0.0, 0.0)
            if len(v) >= 3:  # rotate about a point
                t = _mat_mul(_mat_mul((1.0, 0.0, 0.0, 1.0, v[1], v[2]), t),
                             (1.0, 0.0, 0.0, 1.0, -v[1], -v[2]))
        elif name == "matrix" and len(v) >= 6:
            t = tuple(v[:6])
        else:
            continue
        m = _mat_mul(m, t)
    return m


def _quad_to_cubic(p0, c, p2):
    c1 = (p0[0] + 2 / 3 * (c[0] - p0[0]), p0[1] + 2 / 3 * (c[1] - p0[1]))
    c2 = (p2[0] + 2 / 3 * (c[0] - p2[0]), p2[1] + 2 / 3 * (c[1] - p2[1]))
    return c1, c2


def stdlib_pdf(svg, pdf):
    text = Path(svg).read_text(encoding="utf-8")
    W, H = _svg_size(text)
    root = ET.fromstring(text)
    S = 72.0 / 96.0
    X = lambda v: float(v) * S
    Y = lambda v: (H - float(v)) * S
    ops = [b"q 1 1 1 rg 0 0 " + f"{W * S:.2f} {H * S:.2f}".encode() + b" re f"]

    def state(el, default_stroke=True):
        out = []
        fill = _hex(el.get("fill"))
        stroke = _hex(el.get("stroke"))
        if fill:
            out.append(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg".encode())
        if stroke:
            out.append(f"{stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG".encode())
        elif default_stroke:
            out.append(b"0.121 0.161 0.216 RG")
        try:
            lw = float(el.get("stroke-width") or 0) * S
        except ValueError:
            lw = 0
        if lw:
            out.append(f"{lw:.2f} w".encode())
        dash = el.get("stroke-dasharray")
        if dash:
            d = " ".join(f"{float(v) * S:.2f}" for v in re.findall(r"[\d.]+", dash))
            out.append(f"[{d}] 0 d".encode())
        else:
            out.append(b"[] 0 d")
        return out

    def walk(el):
        tag = _local(el.tag)
        if tag in ("defs", "marker", "title", "desc"):
            return
        try:
            if tag == "rect":
                cls = el.get("class") or ""
                if "canvas-bg" in cls:
                    return
                x, y = X(el.get("x", 0)), Y(el.get("y", 0))
                w, h = X(el.get("width", 0)), X(el.get("height", 0))
                ops.extend(state(el))
                ops.append(f"{x:.2f} {y - h:.2f} {w:.2f} {h:.2f} re".encode())
                has_f = bool(_hex(el.get("fill")))
                has_s = bool(_hex(el.get("stroke")))
                ops.append(b"B" if (has_f and has_s) else (b"f" if has_f else b"S"))
            elif tag == "path":
                nums = _nums(el.get("d"))
                pts = list(zip(nums[0::2], nums[1::2]))
                if len(pts) < 2:
                    return
                ops.extend(state(el))
                p = [(X(a), Y(b)) for a, b in pts]
                if "Q" in el.get("d", "") and len(p) == 3:
                    c1, c2 = _quad_to_cubic(p[0], p[1], p[2])
                    ops.append((f"{p[0][0]:.2f} {p[0][1]:.2f} m "
                                f"{c1[0]:.2f} {c1[1]:.2f} {c2[0]:.2f} {c2[1]:.2f} "
                                f"{p[2][0]:.2f} {p[2][1]:.2f} c S").encode())
                else:
                    ops.append(f"{p[0][0]:.2f} {p[0][1]:.2f} m".encode())
                    for q in p[1:]:
                        ops.append(f"{q[0]:.2f} {q[1]:.2f} l".encode())
                    ops.append(b"S")
            elif tag == "line":
                ops.extend(state(el))
                ops.append(f"{X(el.get('x1', 0)):.2f} {Y(el.get('y1', 0)):.2f} m "
                           f"{X(el.get('x2', 0)):.2f} {Y(el.get('y2', 0)):.2f} l S".encode())
            elif tag == "polygon":
                nums = _nums(el.get("points"))
                p = [(X(a), Y(b)) for a, b in zip(nums[0::2], nums[1::2])]
                if len(p) < 3:
                    return
                ops.extend(state(el))
                ops.append(f"{p[0][0]:.2f} {p[0][1]:.2f} m".encode())
                for q in p[1:]:
                    ops.append(f"{q[0]:.2f} {q[1]:.2f} l".encode())
                ops.append(b"h f")
            elif tag == "circle":
                cx, cy = X(el.get("cx", 0)), Y(el.get("cy", 0))
                r = X(el.get("r", 0))
                k = 0.5523 * r
                fill = _hex(el.get("fill")) or INK
                ops.append(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg".encode())
                ops.append((f"{cx + r:.2f} {cy:.2f} m "
                            f"{cx + r:.2f} {cy + k:.2f} {cx + k:.2f} {cy + r:.2f} {cx:.2f} {cy + r:.2f} c "
                            f"{cx - k:.2f} {cy + r:.2f} {cx - r:.2f} {cy + k:.2f} {cx - r:.2f} {cy:.2f} c "
                            f"{cx - r:.2f} {cy - k:.2f} {cx - k:.2f} {cy - r:.2f} {cx:.2f} {cy - r:.2f} c "
                            f"{cx + k:.2f} {cy - r:.2f} {cx + r:.2f} {cy - k:.2f} {cx + r:.2f} {cy:.2f} c f").encode())
        except Exception:  # noqa: BLE001
            pass
        for child in el:
            walk(child)

    for child in root:
        walk(child)

    # text last so labels sit above the shapes.
    # Each label is its own text object: a transform (rotated tick labels, axis
    # titles) has to be expressible as a text matrix, and cm is illegal inside
    # BT/ET — closing every label keeps the CTM honest.
    def collect_text(el, m, acc):
        m = _mat_mul(m, _parse_transform(el.get("transform")))
        if _local(el.tag) == "text":
            acc.append((el, m))
        for child in el:
            collect_text(child, m, acc)

    texts = []
    for child in root:
        collect_text(child, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), texts)

    def emit_text(el, m):
        s = "".join(el.itertext())
        if not s.strip():
            return
        size = float(el.get("font-size") or 11) * S
        k = math.hypot(m[0], m[1]) or 1.0          # uniform scale in the transform
        ang = math.atan2(m[1], m[0])                # SVG rotation (y down)
        cos_a, sin_a = math.cos(-ang), math.sin(-ang)   # PDF rotates the other way
        ax, ay = float(el.get("x") or 0), float(el.get("y") or 0)
        px, py = X(m[0] * ax + m[2] * ay + m[4]), Y(m[1] * ax + m[3] * ay + m[5])
        anchor = el.get("text-anchor") or "start"
        est = len(_winansi(s)) * size * 0.5 * k
        dx = -est / 2 if anchor == "middle" else (-est if anchor == "end" else 0.0)
        bold = (el.get("font-weight") or "") == "bold"
        col = _hex(el.get("fill")) or INK
        ops.append(b"q")
        ops.append(f"{col[0]:.3f} {col[1]:.3f} {col[2]:.3f} rg".encode())
        if abs(ang) > 1e-6:
            ops.append(f"{cos_a:.5f} {sin_a:.5f} {-sin_a:.5f} {cos_a:.5f} "
                       f"{px:.2f} {py:.2f} cm".encode())
            tx, ty = dx, 0.0
        else:
            tx, ty = px + dx, py
        ops.append(b"BT")
        ops.append(f"/{'F2' if bold else 'F1'} {size * k:.2f} Tf "
                   f"1 0 0 1 {tx:.2f} {ty:.2f} Tm".encode())
        ops.append(_pdf_str(s) + b" Tj")
        ops.append(b"ET Q")

    for el, m in texts:
        emit_text(el, m)
    ops.append(b"Q")

    content = b"\n".join(ops)
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W * S:.2f} {H * S:.2f}] "
         f"/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>").encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
    ]
    out, offsets = [b"%PDF-1.4"], []
    for i, body in enumerate(objs, 1):
        offsets.append(sum(len(x) + 1 for x in out))
        out.append(f"{i} 0 obj".encode())
        out.append(body)
        out.append(b"endobj")
    xref = sum(len(x) + 1 for x in out)
    out.append(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f ".encode())
    for off in offsets:
        out.append(f"{off:010d} 00000 n ".encode())
    out.append(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    Path(pdf).write_bytes(b"\n".join(out))
    return "stdlib"


# --------------------------------------------------------------------------- #
# PDF -> PNG raster + pHYs injection (stdlib)
# --------------------------------------------------------------------------- #
def _has_phys(png_path):
    try:
        data = Path(png_path).read_bytes()
        pos = 8
        while pos + 8 <= len(data):
            ln = struct.unpack(">I", data[pos:pos + 4])[0]
            ctype = data[pos + 4:pos + 8]
            if ctype == b"pHYs":
                return True
            if ctype == b"IDAT":
                return False
            pos += 12 + ln
    except Exception:  # noqa: BLE001
        return False
    return False


def _inject_phys(png_path, dpi):
    """Insert a pHYs chunk so the PNG declares its resolution (idempotent)."""
    data = Path(png_path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return False
    ppm = int(round(dpi / 0.0254))
    phys = struct.pack(">IIB", ppm, ppm, 1)
    chunk = (struct.pack(">I", len(phys)) + b"pHYs" + phys +
             struct.pack(">I", zlib.crc32(b"pHYs" + phys) & 0xFFFFFFFF))
    pos, out, done = 8, [data[:8]], False
    while pos + 8 <= len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        if ctype == b"pHYs":
            pos += 12 + ln
            continue
        if ctype == b"IDAT" and not done:
            out.append(chunk)
            done = True
        out.append(data[pos:pos + 12 + ln])
        pos += 12 + ln
    Path(png_path).write_bytes(b"".join(out))
    return done


def png_from_pdf(pdf, png, dpi=300):
    """Rasterise a vector PDF with whatever PDF rasteriser the box has."""
    for cmd in (["pdftoppm", "-r", str(dpi), "-png", "-singlefile", str(pdf), str(png)[:-4]],
                ["mutool", "draw", "-r", str(dpi), "-o", str(png), str(pdf)]):
        if not shutil.which(cmd[0]):
            continue
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=180)
            cand = Path(str(png)[:-4] + ".png") if cmd[0] == "pdftoppm" else Path(png)
            if cand.exists() and cand != Path(png):
                Path(png).write_bytes(cand.read_bytes())
                cand.unlink(missing_ok=True)
            if Path(png).exists():
                _inject_phys(png, dpi)
                return cmd[0]
        except Exception:  # noqa: BLE001
            continue
    return None


# --------------------------------------------------------------------------- #
# orchestration
# --------------------------------------------------------------------------- #
def export_figure(svg_path, outdir, dpi=300, want_pdf=True):
    svg_path, outdir = Path(svg_path), Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    png = outdir / f"{svg_path.stem}_300dpi.png"
    pdf = outdir / f"{svg_path.stem}.pdf"
    rep = {"svg": str(svg_path), "png": None, "pdf": None,
           "backends_tried": [], "failures": [], "dpi": dpi}

    def fail(name, exc):
        rep["failures"].append(f"{name}: {type(exc).__name__}: {exc}")
        rep["backends_tried"].append(name)

    if png.exists():
        png.unlink()
    if pdf.exists():
        pdf.unlink()

    for name, fn in (("cairosvg", _try_cairosvg), ("pymupdf", _try_fitz), ("pillow", _try_pil)):
        if rep["png"] and (rep["pdf"] or not want_pdf):
            break
        try:
            fn(svg_path, png, pdf if want_pdf else None)
            rep["backends_tried"].append(name)
            if png.exists() and not rep["png"]:
                rep["png"] = {"path": str(png), "backend": name}
            if want_pdf and pdf.exists() and not rep["pdf"]:
                rep["pdf"] = {"path": str(pdf), "backend": name}
        except Exception as exc:  # noqa: BLE001
            fail(name, exc)

    if want_pdf and not rep["pdf"]:
        try:
            stdlib_pdf(svg_path, pdf)
            rep["backends_tried"].append("stdlib_pdf")
            rep["pdf"] = {"path": str(pdf), "backend": "stdlib_pdf",
                          "note": "Helvetica/WinAnsi vector fallback; "
                                  "non-Latin glyphs transliterated (SVG master keeps them)"}
        except Exception as exc:  # noqa: BLE001
            fail("stdlib_pdf", exc)

    if not rep["png"] and pdf.exists():
        try:
            used = png_from_pdf(pdf, png, dpi)
            if used:
                rep["backends_tried"].append(f"pdf2png:{used}")
                rep["png"] = {"path": str(png), "backend": f"pdf2png:{used}",
                              "note": "rasterised from the vector PDF at export dpi"}
        except Exception as exc:  # noqa: BLE001
            fail("pdf2png", exc)

    if rep["png"] and Path(png).exists():
        # every backend samples the same vector art at `dpi`; declare it
        if not _has_phys(png):
            _inject_phys(png, dpi)
        info = {"bytes": Path(png).stat().st_size}
        try:
            data = png.read_bytes()
            w = struct.unpack(">II", data[16:24])
            info.update({"width": w[0], "height": w[1]})
        except Exception:  # noqa: BLE001
            pass
        rep["png"].update(info)
    else:
        rep["png"] = {"path": None, "reason": "no raster backend succeeded"}
    if want_pdf and not rep["pdf"]:
        rep["pdf"] = {"path": None, "reason": "no PDF backend succeeded"}
    return rep
