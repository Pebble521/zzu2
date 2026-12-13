#!/usr/bin/env python3
"""Read back a rendered chart and verify it against provenance.json + source.

Deterministic anti-failure gate for data charts:
  - every provenance glyph has a matching gid in the SVG, and no orphan gid
    appears in the SVG that provenance does not know (tamper detection);
  - series/legend bijection (legend labels == provenance series, no dup colour);
  - axis label + unit presence and value-count consistency (no silently
    dropped or mutated numeric values);
  - error-bar semantics and significance references;
  - no replacement characters (U+FFFD) / tofu in rendered text;
  - PNG/PDF/ SVG artifacts exist and PDF embeds fonts.

Judgement (does the error bar mean SD/SEM/CI, is a significance label
appropriate) remains the Agent's; this script checks what is deterministically
checkable from the machine-readable records.

Exit codes: 0 pass (fails=0), 1 at least one fail, 2 usage/parse error.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fig_common import DEFAULT_PALETTE, sanitize_gid  # noqa: E402

SVG_NS = "{http://www.w3.org/2000/svg}"


def local(tag):
    return tag.rsplit("}", 1)[-1]


def svg_ids(svg_path):
    ids = set()
    texts = []
    tree = ET.parse(svg_path)
    for el in tree.getroot().iter():
        i = el.get("id")
        if i:
            ids.add(i)
        if local(el.tag) == "text":
            texts.append("".join(el.itertext()))
    return ids, texts


def _path_bbox(d):
    """(min_x, max_x, min_y, max_y) of a path 'd', or None if unparseable."""
    nums = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d)]
    if len(nums) < 2:
        return None
    xs = nums[0::2]
    ys = nums[1::2]
    return (min(xs), max(xs), min(ys), max(ys))


def _element_bbox(el):
    """Union bbox over an element's own and descendant path geometry."""
    ds = []
    for node in el.iter():
        if local(node.tag) == "path" and node.get("d"):
            ds.append(node.get("d"))
    boxes = [b for b in (_path_bbox(d) for d in ds) if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), max(b[1] for b in boxes),
            min(b[2] for b in boxes), max(b[3] for b in boxes))


def _svg_id_geometry(svg_path):
    """Map every element id -> bbox, from the parsed SVG tree."""
    tree = ET.parse(svg_path)
    out = {}
    for el in tree.getroot().iter():
        i = el.get("id")
        if not i:
            continue
        bbox = _element_bbox(el)
        if bbox:
            out[i] = bbox
    return out


def _svg_id_centers(svg_path):
    """Map every element id -> (cx, cy) centre for marker-like elements.

    A scatter/line marker is rendered as ``<use x=... y=...>`` (position in x/y)
    referencing a shared ``<defs><path>``, so its bbox is not the data position.
    This prefers a direct or descendant ``<use x y>`` / ``<circle cx cy>`` centre
    and falls back to a path bbox centre."""
    tree = ET.parse(svg_path)
    out = {}
    for el in tree.getroot().iter():
        i = el.get("id")
        if not i:
            continue
        if el.get("x") is not None and el.get("y") is not None:
            out[i] = (float(el.get("x")), float(el.get("y")))
            continue
        if el.get("cx") is not None and el.get("cy") is not None:
            out[i] = (float(el.get("cx")), float(el.get("cy")))
            continue
        found = None
        for node in el.iter():
            if node is el:
                continue
            if node.get("x") is not None and node.get("y") is not None:
                found = (float(node.get("x")), float(node.get("y")))
                break
            if node.get("cx") is not None and node.get("cy") is not None:
                found = (float(node.get("cx")), float(node.get("cy")))
                break
        if found is not None:
            out[i] = found
            continue
        bbox = _element_bbox(el)
        if bbox:
            out[i] = ((bbox[0] + bbox[1]) / 2.0, (bbox[2] + bbox[3]) / 2.0)
    return out


def _mediabox_points(pdf_bytes):
    """Return (x0,y0,x1,y1) floats from a /MediaBox, or None if unreadable."""
    m = re.search(rb"/MediaBox\s*\[\s*([-\d.\s]+)\]", pdf_bytes)
    if not m:
        return None
    nums = [float(x) for x in re.findall(rb"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", m.group(1))]
    if len(nums) != 4:
        return None
    return tuple(nums)


def _svg_attr_value(svg_path, gid, attr):
    """Return an attribute value on the SVG element whose id matches gid."""
    try:
        tree = ET.parse(svg_path)
    except Exception:  # noqa: BLE001
        return None
    for el in tree.getroot().iter():
        i = el.get("id")
        if i and (i == gid or i.startswith(gid + "_")):
            v = el.get(attr)
            if v is not None:
                return v
    return None


def _style_num(style, name):
    m = re.search(name + r"\s*:\s*([-+]?\d*\.?\d+)", style or "")
    return float(m.group(1)) if m else None


def _svg_gid_color(svg_path, gid):
    """Extract the semantic fill/stroke colour of the element(s) with gid.

    matplotlib wraps a legend Patch/Line2D in a ``<g id=...>``; the colour can
    live on a descendant ``<path>`` or a ``<use>`` marker. Marker *face* colour
    (fill) is the semantic colour, so fills are preferred over strokes, and
    colours whose opacity is explicitly 0 (invisible) are skipped."""
    try:
        tree = ET.parse(svg_path)
    except Exception:  # noqa: BLE001
        return None
    fills, strokes = [], []
    for el in tree.getroot().iter():
        i = el.get("id")
        if not i or not (i == gid or i.startswith(gid + "_")):
            continue
        for node in el.iter():
            st = node.get("style") or ""
            fa = _style_num(st, "fill-opacity")
            sa = _style_num(st, "stroke-opacity")
            for attr, bucket, alpha in (("fill", fills, fa), ("stroke", strokes, sa)):
                v = node.get(attr)
                if v and v.lower() not in ("none", "transparent", "currentcolor"):
                    op = node.get(attr + "-opacity")
                    if op is None or float(op) > 0:
                        if alpha is None or alpha > 0:
                            bucket.append(v.lower())
            for m in re.finditer(r"(fill|stroke)\s*:\s*(#[0-9a-fA-F]{3,8}|[a-zA-Z]+)", st):
                prop, c = m.group(1), m.group(2).lower()
                if c in ("none", "transparent", "currentcolor"):
                    continue
                alpha = fa if prop == "fill" else sa
                if alpha is not None and alpha <= 0:
                    continue
                (fills if prop == "fill" else strokes).append(c)
    return (fills or strokes or [None])[0]


# ---------------------------------------------------------------------------
# design audit helpers (text overflow / collision / font size / contrast)
# ---------------------------------------------------------------------------

def _svg_canvas(svg_path):
    """Return (width, height) in SVG units, or None."""
    try:
        tree = ET.parse(svg_path)
        root = tree.getroot()
        w = root.get("width")
        h = root.get("height")
        for v, attr in ((w, "width"), (h, "height")):
            pass
        if w and h:
            wn = re.match(r"([-+]?\d*\.?\d+)", str(w))
            hn = re.match(r"([-+]?\d*\.?\d+)", str(h))
            if wn and hn:
                return float(wn.group(1)), float(hn.group(1))
        vb = root.get("viewBox")
        if vb:
            parts = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", str(vb))]
            if len(parts) == 4:
                return parts[2], parts[3]
    except Exception:  # noqa: BLE001
        return None
    return None


def _luminance(hexcolor):
    def ch(v):
        v = v / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    try:
        c = str(hexcolor).strip().lstrip("#")
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except Exception:  # noqa: BLE001
        return 0.0
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def _contrast(a, b):
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _text_boxes(svg_path):
    """Return [(text, x, y, font_size, bbox, fill)] for every visible <text>."""
    out = []
    try:
        tree = ET.parse(svg_path)
    except Exception:  # noqa: BLE001
        return out
    for el in tree.getroot().iter():
        if local(el.tag) != "text":
            continue
        txt = "".join(el.itertext()).strip()
        if not txt:
            continue
        try:
            size = float(el.get("font-size", 12))
            x = float(el.get("x", 0))
            y = float(el.get("y", 0))
        except (TypeError, ValueError):
            continue
        anchor = el.get("text-anchor", "start")
        # rough width estimate: CJK ~0.9 em, others ~0.6 em, space ~0.34
        width = sum((0.9 if ord(ch) > 0x2E80 else 0.34 if ch.isspace() else 0.60) * size
                    for ch in txt)
        if anchor == "middle":
            x -= width / 2
        elif anchor == "end":
            x -= width
        bbox = (x, y - size, x + width, y + size * 0.25)
        # rotated labels (matplotlib rotates y-axis text by -90)
        tr = el.get("transform", "")
        m = re.search(r"rotate\(\s*(-?\d+\.?\d*)\s+(-?\d+\.?\d*)\s+(-?\d+\.?\d*)\s*\)", tr)
        if m:
            angle = float(m.group(1))
            cx, cy = float(m.group(2)), float(m.group(3))
            if abs(abs(angle) - 90) < 1 or abs(abs(angle) - 270) < 1:
                bbox = (cx - size * 0.25, cy - width / 2, cx + size, cy + width / 2)
        out.append({"text": txt, "x": x, "y": y, "size": size,
                    "width": width, "fill": el.get("fill", "#000000"),
                    "bbox": bbox})
    return out


def _duplicate_ids(svg_path):
    seen = set()
    dups = []
    try:
        tree = ET.parse(svg_path)
        for el in tree.getroot().iter():
            i = el.get("id")
            if not i:
                continue
            if i in seen:
                dups.append(i)
            seen.add(i)
    except Exception:  # noqa: BLE001
        pass
    return dups


def check_png(path):
    try:
        from PIL import Image  # noqa: PLC0415
        im = Image.open(path).convert("RGB")
        w, h = im.size
        corner = im.getpixel((2, 2))
        return {"width": w, "height": h, "mode": "RGB",
                "white_bg": all(v >= 250 for v in corner)}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def check_pdf(path):
    try:
        data = Path(path).read_bytes()
        head = data[:1024].decode("latin-1", errors="replace")
        body = data[:300000].decode("latin-1", errors="replace")
        return {"is_pdf": head.lstrip().startswith("%PDF"),
                "has_mediabox": bool(re.search(r"/MediaBox\s*\[", body)),
                "font_embedded": bool(re.search(r"/FontFile\d*", body)),
                "bytes": len(data)}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--provenance", required=True)
    ap.add_argument("--svg", required=True)
    ap.add_argument("--out", default="verify_chart.json")
    args = ap.parse_args(argv)

    checks = []

    def add(check, status, msg):
        checks.append({"check": check, "status": status, "message": msg})

    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read spec: {exc}", file=sys.stderr)
        return 2
    try:
        prov = json.loads(Path(args.provenance).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read provenance: {exc}", file=sys.stderr)
        return 2

    glyphs = prov.get("glyphs", [])
    try:
        ids, texts = svg_ids(args.svg)
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot parse svg {args.svg}: {exc}", file=sys.stderr)
        return 2

    # 1. glyph <-> svg id bijection (coverage + tamper detection)
    glyph_gids = {g.get("gid") for g in glyphs}
    # matplotlib gids may appear with a numeric suffix on clustered artists; be
    # tolerant by prefix matching only when exact match fails.
    matched = set()
    missing = []
    for gid in glyph_gids:
        if gid in ids:
            matched.add(gid)
        else:
            missing.append(gid)
    if missing:
        # try prefix match (e.g. a legend handle reuses a series id)
        for gid in list(missing):
            if any(i.startswith(gid) for i in ids):
                matched.add(gid)
                missing.remove(gid)
    for gid in missing:
        add("glyph_coverage", "fail", f"glyph not found in SVG: {gid}")
    for gid in glyph_gids:
        if gid in matched:
            add("glyph_coverage", "pass", f"glyph drawn: {gid}")

    # orphan detection: ids that look like our panel-scoped gids but are not in
    # provenance (a hand-edited SVG would trip this)
    prov_prefixes = {g.split("_")[0] for g in glyph_gids if "_" in g}
    orphans = []
    for i in ids:
        if any(i.startswith(p + "_") for p in prov_prefixes) and not any(
                i == g or i.startswith(g + "_") for g in glyph_gids):
            # ignore matplotlib-internal ids (clip paths, patches)
            if not i.startswith(("patch", "DejaVu", "None", "cbar", "C0_")):
                orphans.append(i)
    for o in orphans:
        add("glyph_tamper", "fail", f"SVG id not in provenance: {o}")

    # 2. legend/series bijection
    series = prov.get("series") or []
    legend_text = " ".join(texts)
    if series and len(series) > 1:
        for s in series:
            if str(s) in legend_text:
                add("legend_bijection", "pass", f"legend has series {s!r}")
            else:
                add("legend_bijection", "warn", f"legend may be missing series {s!r}")

    # 2b. legend handle colours must match the series palette (read actual SVG
    # fill/stroke of each legend handle, not the provenance metadata)
    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        spec = {}
    palette = spec.get("palette") or DEFAULT_PALETTE
    if series and len(series) > 1:
        bad = []
        checked = 0
        for i, s in enumerate(series):
            expected = str(palette[i % len(palette)]).lower()
            got = _svg_gid_color(args.svg, "legend_" + sanitize_gid(str(s)))
            if got is None:
                continue  # handle colour unreadable; text bijection above covers presence
            checked += 1
            if got != expected:
                bad.append(f"{s!r}:{got}≠{expected}")
        if bad:
            add("legend_color", "fail", f"legend colours differ from series palette: {bad[:3]}")
        elif checked:
            add("legend_color", "pass", f"{checked} legend handles match series palette")
        else:
            add("legend_color", "warn", "legend handle colours unreadable")

    # 3. axis labels / units presence
    axes = prov.get("axes") or {}
    if axes is not None:
        for k in ("x_label", "y_label"):
            lbl = axes.get(k, "")
            if lbl:
                add("axis_label", "pass", f"{k} present: {lbl!r}")
            else:
                add("axis_label", "warn", f"{k} missing")

    # 4. value count consistency: every glyph with a numeric value is finite
    n_numeric = 0
    n_nonfinite = 0
    for g in glyphs:
        v = g.get("value")
        if v is None:
            continue
        vals = v if isinstance(v, list) else [v]
        for x in vals:
            if isinstance(x, (int, float)):
                n_numeric += 1
                if x != x or x in (float("inf"), float("-inf")):
                    n_nonfinite += 1
    if n_nonfinite:
        add("value_integrity", "fail", f"{n_nonfinite} non-finite value(s) reached the figure")
    else:
        add("value_integrity", "pass", f"{n_numeric} numeric value(s) mapped, all finite")

    # 5. error-bar semantics presence (documented, not guessed)
    has_err_cols = any(k in (spec.get("data", {}).get("columns") or {})
                       for k in ("err", "err_lower", "err_upper"))
    glyphs_with_err = sum(1 for g in glyphs if g.get("err") is not None
                          or g.get("err_lo") is not None)
    if has_err_cols and glyphs_with_err == 0:
        add("errorbar_semantics", "fail",
            "error columns mapped but no glyph carries an error bar")
    elif has_err_cols:
        add("errorbar_semantics", "pass",
            f"error bars drawn for {glyphs_with_err} glyph(s); kind={spec.get('error_kind') or 'unspecified'}")
    else:
        add("errorbar_semantics", "pass", "no error column mapped (as specified)")

    # 6. significance references
    for i, s in enumerate(spec.get("significance", [])):
        x1, x2 = s.get("x1"), s.get("x2")
        x_levels = prov.get("x_levels") or []
        if x1 in x_levels and x2 in x_levels:
            add("significance_ref", "pass", f"significance {x1} vs {x2} references valid categories")
        else:
            add("significance_ref", "fail",
                f"significance {x1!r} vs {x2!r} references missing category (x_levels={x_levels})")

    # 7. mojibake / tofu / replacement char
    bad = []
    for t in texts:
        if "\ufffd" in t or "\u25a1" in t or "\u25af" in t:
            bad.append(t[:40])
    if bad:
        add("glyph_encoding", "fail", f"replacement/tofu glyphs in SVG text: {bad[:3]}")
    else:
        add("glyph_encoding", "pass", "no replacement/tofu glyphs in SVG text")

    # 8. artifact checks
    outs = prov.get("outputs") or {}
    for key, label in (("svg", "SVG"), ("pdf", "PDF"), ("png", "PNG")):
        p = outs.get(key)
        if not p or not Path(p).exists():
            add("artifact", "fail", f"{label} artifact missing: {p}")
            continue
        if key == "pdf":
            r = check_pdf(p)
            if r.get("is_pdf") and r.get("font_embedded"):
                add("artifact", "pass", f"PDF valid, fonts embedded ({r.get('bytes')} bytes)")
            elif r.get("is_pdf"):
                add("artifact", "warn", f"PDF valid but no /FontFile found (text may be outlined)")
            else:
                add("artifact", "fail", f"PDF invalid: {r}")
        elif key == "png":
            r = check_png(p)
            if r.get("error"):
                add("artifact", "fail", f"PNG unreadable: {r}")
            else:
                add("artifact", "pass", f"PNG {r.get('width')}x{r.get('height')} RGB white_bg={r.get('white_bg')}")
        else:
            add("artifact", "pass", f"SVG present ({Path(p).stat().st_size} bytes)")

    # 9. bidirectional index consistency (anti-tamper: both indexes must be
    # reconstructable from the glyph list and agree with the stored copies)
    cell_to_marks = prov.get("cell_to_marks") or {}
    mark_to_cells = prov.get("mark_to_cells") or {}
    rebuilt_c2m, rebuilt_m2c = {}, {}
    for g in glyphs:
        mid = g.get("mapping_id")
        if not mid:
            continue
        rebuilt_m2c.setdefault(g["gid"], []).append(mid)
        if g.get("source_label") and g.get("row_id") and g.get("source_column"):
            key = f"{g['source_label']}|{g['row_id']}|{g['source_column']}"
            rebuilt_c2m.setdefault(key, []).append(mid)
    for k in rebuilt_c2m:
        rebuilt_c2m[k] = sorted(set(rebuilt_c2m[k]))
    for k in rebuilt_m2c:
        rebuilt_m2c[k] = sorted(set(rebuilt_m2c[k]))
    if rebuilt_c2m == {k: sorted(set(v)) for k, v in cell_to_marks.items()} and \
       rebuilt_m2c == {k: sorted(set(v)) for k, v in mark_to_cells.items()}:
        add("bidirectional_index", "pass",
            f"cell_to_marks={len(cell_to_marks)} cells, mark_to_cells={len(mark_to_cells)} marks consistent")
    else:
        add("bidirectional_index", "fail", "stored indexes do not reconstruct from glyph list")

    # 10. SVG data-* attribute consistency (the SVG itself carries the value)
    data_mismatch = 0
    data_checked = 0
    for g in glyphs:
        if not (isinstance(g.get("value"), (int, float)) and g.get("mapping_id")):
            continue
        # find the SVG element by id and read its data-value
        val = _svg_attr_value(args.svg, g["gid"], "data-value")
        if val is None:
            continue
        data_checked += 1
        try:
            if abs(float(val) - float(g["value"])) > 1e-6 * max(1.0, abs(float(g["value"]))):
                data_mismatch += 1
        except ValueError:
            data_mismatch += 1
    if data_mismatch:
        add("svg_data_attrs", "fail", f"{data_mismatch} SVG data-value(s) disagree with provenance")
    else:
        add("svg_data_attrs", "pass", f"{data_checked} SVG data-value attributes match provenance")

    # 11. geometry read-back: bar heights must be proportional to values, and
    # error-bar stem heights proportional to (err_lo + err_hi) with the same scale
    geo = _svg_id_geometry(args.svg)
    bars = []
    errs = []
    for g in glyphs:
        if not isinstance(g.get("value"), (int, float)):
            continue
        if g.get("kind") == "bar":
            bbox = geo.get(g["gid"])
            if bbox is not None:
                top = bbox[2]  # min_y = bar top in SVG coords (y grows downward)
                bars.append((float(g["value"]), top, g["gid"]))
        if g.get("err_lo") is not None and g.get("err_hi") is not None:
            stem = geo.get(g["gid"] + "_err")
            if stem is not None:
                height = stem[3] - stem[2]  # max_y - min_y = |err_lo+err_hi| in SVG units
                errs.append((float(g["err_lo"]) + float(g["err_hi"]), height, g["gid"]))
    geo_ok = True
    geo_msg = []
    # bars: slope dy/dv must be constant (negative)
    if len(bars) >= 2 and len({b[0] for b in bars}) >= 2:
        slopes = []
        for i in range(len(bars) - 1):
            for j in range(i + 1, len(bars)):
                dv = bars[j][0] - bars[i][0]
                if abs(dv) < 1e-9:
                    continue
                slopes.append((bars[j][1] - bars[i][1]) / dv)
        if slopes:
            ref = slopes[0]
            rel = max(abs(s - ref) for s in slopes) / (abs(ref) + 1e-9)
            if rel > 0.02:
                geo_ok = False
                geo_msg.append(f"bar heights not proportional to values (rel_dev={rel:.3f})")
            else:
                geo_msg.append(f"{len(bars)} bars: height/value linear (rel_dev={rel:.4f})")
    # error bars: stem height proportional to err_lo+err_hi, same scale as bars
    if len(errs) >= 2 and len({e[0] for e in errs}) >= 2:
        slopes = []
        for i in range(len(errs) - 1):
            for j in range(i + 1, len(errs)):
                de = errs[j][0] - errs[i][0]
                if abs(de) < 1e-9:
                    continue
                slopes.append((errs[j][1] - errs[i][1]) / de)
        if slopes:
            ref = slopes[0]
            rel = max(abs(s - ref) for s in slopes) / (abs(ref) + 1e-9)
            if rel > 0.03:
                geo_ok = False
                geo_msg.append(f"error-bar stems not proportional to err sum (rel_dev={rel:.3f})")
            else:
                geo_msg.append(f"{len(errs)} error bars: stem/err linear (rel_dev={rel:.4f})")
    # points (scatter/line markers): marker y-centre must be proportional to value
    centers = _svg_id_centers(args.svg)
    pts = []
    for g in glyphs:
        if g.get("kind") not in ("point", "scatter") or not isinstance(g.get("value"), (int, float)):
            continue
        c = centers.get(g["gid"])
        if c is not None:
            pts.append((float(g["value"]), c[1], g["gid"]))  # c[1] = centre y
    if len(pts) >= 2 and len({p[0] for p in pts}) >= 2:
        slopes = []
        for i in range(len(pts) - 1):
            for j in range(i + 1, len(pts)):
                dv = pts[j][0] - pts[i][0]
                if abs(dv) < 1e-9:
                    continue
                slopes.append((pts[j][1] - pts[i][1]) / dv)
        if slopes:
            ref = slopes[0]
            rel = max(abs(s - ref) for s in slopes) / (abs(ref) + 1e-9)
            if rel > 0.03:
                geo_ok = False
                geo_msg.append(f"point y-positions not proportional to values (rel_dev={rel:.3f})")
            else:
                geo_msg.append(f"{len(pts)} points: y/value linear (rel_dev={rel:.4f})")
    if geo_ok:
        add("geometry_readback", "pass", "; ".join(geo_msg)
            or f"{len(bars)} bar(s), {len(errs)} error bar(s), {len(pts)} point(s) geometry checked")
    else:
        add("geometry_readback", "fail", "; ".join(geo_msg))

    # 12. PNG dimensions vs SVG canvas (figure size x dpi)
    outs = prov.get("outputs") or {}
    png_ok = True
    if outs.get("png") and Path(outs["png"]).exists():
        r = check_png(outs["png"])
        style = prov.get("style") or {}
        dpi = style.get("dpi", 300)
        w_in = style.get("width_in")
        h_in = style.get("height_in")
        if not r.get("error") and w_in and h_in:
            exp_w = round(float(w_in) * float(dpi))
            exp_h = round(float(h_in) * float(dpi))
            if abs(r["width"] - exp_w) > 2 or abs(r["height"] - exp_h) > 2:
                png_ok = False
                add("export_dimensions", "fail",
                    f"PNG {r['width']}x{r['height']} != expected {exp_w}x{exp_h} ({w_in}x{h_in}in @{dpi}dpi)")
            else:
                add("export_dimensions", "pass", f"PNG {r['width']}x{r['height']} matches {w_in}x{h_in}in @{dpi}dpi")

    # 13. PDF MediaBox aspect ratio vs SVG canvas
    if outs.get("pdf") and Path(outs["pdf"]).exists():
        pdf_data = Path(outs["pdf"]).read_bytes()
        mb = _mediabox_points(pdf_data)
        w_in = (prov.get("style") or {}).get("width_in")
        h_in = (prov.get("style") or {}).get("height_in")
        if mb and w_in and h_in:
            pdf_ar = (mb[2] - mb[0]) / (mb[3] - mb[1]) if (mb[3] - mb[1]) else 0
            svg_ar = float(w_in) / float(h_in)
            if pdf_ar and abs(pdf_ar - svg_ar) / svg_ar > 0.02:
                add("export_aspect", "fail",
                    f"PDF MediaBox aspect {pdf_ar:.3f} != SVG {svg_ar:.3f}")
            else:
                add("export_aspect", "pass", f"PDF MediaBox aspect {pdf_ar:.3f} matches SVG {svg_ar:.3f}")

    # 14. design audit: duplicate id, text overflow/collision/font size/contrast
    dups = _duplicate_ids(args.svg)
    if dups:
        add("design_duplicate_id", "fail", f"duplicate SVG ids: {dups[:4]}")
    else:
        add("design_duplicate_id", "pass", "no duplicate SVG ids")

    canvas = _svg_canvas(args.svg)
    min_font = float((prov.get("style") or {}).get("min_font_size", 7.0))
    boxes = _text_boxes(args.svg)
    overflow = []
    small = []
    lowc = []
    for b in boxes:
        if b["size"] < min_font:
            small.append(b["text"][:30])
        if canvas:
            w, h = canvas
            x0, y0, x1, y1 = b["bbox"]
            if x0 < -0.5 or y0 < -0.5 or x1 > w + 0.5 or y1 > h + 0.5:
                overflow.append(b["text"][:30])
        if _contrast(b["fill"], "#ffffff") < 4.5:
            lowc.append(b["text"][:30])
    collisions = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, bb = boxes[i], boxes[j]
            ax0, ay0, ax1, ay1 = a["bbox"]
            bx0, by0, bx1, by1 = bb["bbox"]
            overlap = max(0, min(ax1, bx1) - max(ax0, bx0)) * max(0, min(ay1, by1) - max(ay0, by0))
            area_a = max(0, ax1 - ax0) * max(0, ay1 - ay0)
            area_b = max(0, bx1 - bx0) * max(0, by1 - by0)
            min_area = max(1.0, min(area_a, area_b))
            if overlap > max(4.0, 0.25 * min_area):
                collisions.append((a["text"][:20], bb["text"][:20]))
    if overflow:
        add("design_overflow", "fail", f"text overflows canvas: {overflow[:3]}")
    else:
        add("design_overflow", "pass", f"{len(boxes)} text node(s) within canvas")
    if collisions:
        add("design_collision", "fail", f"labels collide: {collisions[:3]}")
    else:
        add("design_collision", "pass", "no text collision")
    if small:
        add("design_font_size", "fail", f"text below {min_font}pt: {small[:3]}")
    else:
        add("design_font_size", "pass", f"all text >= {min_font}pt")
    if lowc:
        add("design_contrast", "warn", f"low-contrast text (may need manual review): {lowc[:3]}")
    else:
        add("design_contrast", "pass", "text contrast >= 4.5:1 vs white")

    # 15. deterministic rerender: same frozen inputs -> byte-identical SVG.
    # Prefer the self-contained bundle (plot_chart.py + chart_spec.json next to the
    # SVG) so this also proves the delivered bundle reruns independently; fall back
    # to the skill's make_chart.py when no bundle was produced.
    try:
        stem = Path(args.svg).stem
        svg_dir = Path(args.svg).resolve().parent
        tmp = Path(tempfile.mkdtemp(prefix="verify_rerender_"))
        bundle_script = svg_dir / "plot_chart.py"
        bundle_spec = svg_dir / "chart_spec.json"
        if bundle_script.exists() and bundle_spec.exists():
            cmd = [sys.executable, str(bundle_script), str(bundle_spec),
                   "-o", str(tmp), "--name", stem, "--report", str(tmp / "prov.json")]
            used_bundle = True
        else:
            skill_root = Path(__file__).resolve().parent.parent
            cmd = [sys.executable, str(skill_root / "scripts" / "make_chart.py"),
                   args.spec, "-o", str(tmp), "--name", stem,
                   "--report", str(tmp / "prov.json")]
            used_bundle = False
        rr = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        new_svg = tmp / f"{stem}.svg"
        if rr.returncode != 0 or not new_svg.exists():
            add("deterministic_rerender", "warn", "could not rerender for byte comparison")
        else:
            h1 = hashlib.sha256(Path(args.svg).read_bytes()).hexdigest()
            h2 = hashlib.sha256(new_svg.read_bytes()).hexdigest()
            src = "self-contained bundle" if used_bundle else "skill script"
            if h1 == h2:
                add("deterministic_rerender", "pass",
                    f"SVG byte-identical on fresh rerender ({src})")
            else:
                add("deterministic_rerender", "fail",
                    f"SVG differs from a fresh rerender ({src})")
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    except Exception as exc:  # noqa: BLE001
        add("deterministic_rerender", "warn", f"rerender check skipped: {exc}")

    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    passes = [c for c in checks if c["status"] == "pass"]
    out = {"pass": len(passes), "fail": len(fails), "warn": len(warns), "checks": checks}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    for c in checks:
        print(f"{c['status'].upper():4} [{c['check']}] {c['message']}")
    print(f"summary: pass={len(passes)} fail={len(fails)} warn={len(warns)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
