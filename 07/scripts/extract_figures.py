#!/usr/bin/env python3
"""Extract candidate figure images from a PDF for placement on slides.

Two complementary passes, each best-effort and recorded separately:

  1. page-render  — render whole pages to PNG via pdftoppm (150 dpi). The Agent
     uses the figure caption's page locator to pick the right page image; a page
     image is always a faithful copy of what the paper shows, never a redraw.
  2. embedded     — pull embedded raster images via pypdf/PyPDF2 (best-effort).
     These are the paper's own image payloads and can be placed directly, but
     carry no caption or page mapping, so the Agent must confirm each against
     the figure caption before referencing it.

Nothing here draws or beautifies figures; it only extracts what is already in
the paper. A figure that cannot be extracted is recorded as a gap, and the
slide falls back to a citation-only figure reference.

Exit codes: 0 ok (even with partial extraction — status is recorded per pass),
2 usage error.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path


def which(name):
    import shutil
    return shutil.which(name)


def render_pages(pdf, outdir, dpi=150):
    """Render every page to PNG via pdftoppm. Returns (files, error)."""
    pdftoppm = which("pdftoppm")
    if not pdftoppm:
        return [], "no pdftoppm on PATH"
    prefix = Path(outdir) / "page"
    rc, _, err = _run([pdftoppm, "-png", "-r", str(dpi), str(pdf), str(prefix)])
    files = sorted(Path(outdir).glob("page-*.png"))
    if files:
        return files, None
    return [], f"pdftoppm exit {rc}: {err[:300]}"


def _run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=300)
        return r.returncode, r.stdout.decode("utf-8", errors="replace"), \
            r.stderr.decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        return None, "", str(exc)


def _crop_white_borders(pil_img, thresh=245, margin=0.02):
    """Remove near-white margins so a figure occupies its frame on a slide.

    Uses the alpha channel when present, else luminance; keeps a small margin
    so labels/axis ticks right at the edge are not clipped. Returns the cropped
    image, or the original when cropping would empty the image.
    """
    try:
        import PIL.ImageChops  # noqa: PLC0415
        if pil_img.mode == "RGBA":
            alpha = pil_img.getchannel("A")
            bbox = alpha.point(lambda p: 255 if p > 0 else 0).getbbox()
        elif pil_img.mode in ("L", "P", "1"):
            bbox = pil_img.point(lambda p: 255 if p < thresh else 0).getbbox()
        else:
            gray = pil_img.convert("L")
            bbox = gray.point(lambda p: 255 if p < thresh else 0).getbbox()
        if bbox is None:
            return pil_img
        w, h = pil_img.size
        mw, mh = int(w * margin), int(h * margin)
        left = max(0, bbox[0] - mw)
        top = max(0, bbox[1] - mh)
        right = min(w, bbox[2] + mw)
        bottom = min(h, bbox[3] + mh)
        if right - left < 10 or bottom - top < 10:
            return pil_img
        return pil_img.crop((left, top, right, bottom))
    except Exception:  # noqa: BLE001
        return pil_img


def extract_embedded(pdf, outdir, crop=True):
    """Extract embedded raster images via pypdf/PyPDF2. Returns (files, error).

    When crop is true, near-white margins are removed so the figure fills its
    slide frame without extra whitespace. The uncropped image is always kept at
    *_full.png so nothing is lost.
    """
    files = []
    backend = None
    reader = None
    for mod in ("pypdf", "PyPDF2"):
        try:
            pkg = __import__(mod)
            reader = pkg.PdfReader(str(pdf))
            backend = mod
            break
        except Exception:  # noqa: BLE001
            continue
    if reader is None:
        return [], "no pypdf/PyPDF2 available"
    try:
        for pi, page in enumerate(reader.pages, 1):
            for ii, img in enumerate(getattr(page, "images", []) or [], 1):
                try:
                    pil = img.image
                    stem = f"embedded_p{pi:02d}_{ii:02d}"
                    full = Path(outdir) / f"{stem}_full.png"
                    pil.save(full)
                    out = Path(outdir) / f"{stem}.png"
                    (crop and _crop_white_borders(pil) or pil).save(out)
                    files.append({"path": str(out), "page": pi,
                                  "index": ii, "backend": backend,
                                  "full": str(full)})
                except Exception:  # noqa: BLE001
                    continue
    except Exception as exc:  # noqa: BLE001
        return files, str(exc)
    return files, None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True, help="paper PDF path")
    ap.add_argument("--outdir", required=True, help="output dir for images")
    ap.add_argument("--dpi", default=150, type=int)
    ap.add_argument("--no-crop", action="store_true",
                    help="keep full frames (disable white-margin removal)")
    ap.add_argument("--report", default=None, help="write JSON report here")
    args = ap.parse_args(argv)

    pdf = Path(args.pdf)
    if not pdf.exists():
        print(f"error: pdf not found: {pdf}", file=sys.stderr)
        return 2
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    page_files, page_err = render_pages(pdf, outdir, args.dpi)
    embedded, emb_err = extract_embedded(pdf, outdir, crop=not args.no_crop)

    report = {
        "source_pdf": str(pdf),
        "page_renders": [str(f) for f in page_files],
        "page_render_error": page_err,
        "embedded_images": embedded,
        "embedded_error": emb_err,
        "page_count": len(page_files),
        "embedded_count": len(embedded),
        "crop": not args.no_crop,
    }
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False,
                                                indent=2), encoding="utf-8")
    print(f"extracted: page_renders={len(page_files)} "
          f"embedded={len(embedded)} "
          f"page_error={page_err or 'none'} embedded_error={emb_err or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
