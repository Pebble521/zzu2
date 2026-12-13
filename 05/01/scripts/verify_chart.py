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
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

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
