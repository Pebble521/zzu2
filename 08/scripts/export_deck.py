#!/usr/bin/env python3
"""Render an editable .pptx to PDF + PNG previews for inspection.

Chain (best effort, every backend failure is recorded, never silently skipped):
  pptx --(LibreOffice headless)--> PDF --(pdftoppm)--> page PNGs
Fallback for PDF when soffice is absent: none reliable in stdlib — the PDF is
left null with a reason, and the PPTX remains the editable source of truth.

Exit codes: 0 ok (partial export allowed, status recorded in report),
2 usage error.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def which(name):
    return shutil.which(name)


SOFFICE_CANDIDATES = [
    "soffice", "libreoffice",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/usr/bin/soffice", "/opt/libreoffice/program/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
]


def find_soffice():
    import glob as _glob
    for cand in SOFFICE_CANDIDATES:
        try:
            p = shutil.which(cand) or (cand if Path(cand).is_file() else None)
        except OSError:
            p = None
        if p:
            return p
    for pat in (r"C:\Program Files*\LibreOffice*\program\soffice.exe",):
        hits = _glob.glob(pat)
        if hits:
            return hits[0]
    return None


def run(cmd, timeout=300):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return r.returncode, r.stdout.decode("utf-8", errors="replace"), \
            r.stderr.decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        return None, "", str(exc)


def _renderer_cli_convert(pptx, outdir):
    """Try a platform `office-renderer` CLI if one exists."""
    tool = which("office-renderer") or which("office_renderer")
    if not tool:
        return None, None, "no office-renderer CLI on PATH"
    rc, out, err = run([tool, str(pptx), str(outdir)])
    pdf = Path(outdir) / (Path(pptx).stem + ".pdf")
    if pdf.exists() and pdf.stat().st_size > 0:
        return pdf, "office-renderer", None
    return None, "office-renderer", f"office-renderer exit {rc}: {err[:300]}"


def pptx_to_pdf(pptx, outdir):
    """Return (pdf_path or None, backend, error)."""
    pdf, backend, err = _renderer_cli_convert(pptx, outdir)
    if pdf is not None:
        return pdf, backend, None
    soffice = find_soffice()
    if not soffice:
        return None, None, ("no soffice/libreoffice on PATH and no "
                            "office-renderer CLI (tried renderer first)")
    rc, _, err = run([soffice, "--headless", "--convert-to", "pdf",
                      "--outdir", str(outdir), str(pptx)])
    pdf = Path(outdir) / (Path(pptx).stem + ".pdf")
    if pdf.exists() and pdf.stat().st_size > 0:
        return pdf, "libreoffice", None
    return None, "libreoffice", f"soffice exit {rc}: {err[:300]}"


def pdf_to_pngs(pdf, outdir):
    pdftoppm = which("pdftoppm")
    if not pdftoppm:
        return [], None, "no pdftoppm on PATH"
    prefix = Path(outdir) / (pdf.stem + "_page")
    rc, _, err = run([pdftoppm, "-png", "-r", "110", str(pdf), str(prefix)])
    pngs = sorted(Path(outdir).glob(pdf.stem + "_page-*.png"))
    return pngs, "pdftoppm", (None if pngs else f"pdftoppm exit {rc}: {err[:300]}")


def pdf_sanity(pdf):
    with open(pdf, "rb") as f:
        head = f.read(8)
    return head.startswith(b"%PDF")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx", help="editable .pptx path")
    ap.add_argument("-o", "--outdir", default=".")
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)

    pptx = Path(args.pptx)
    if not pptx.exists():
        print(f"error: pptx not found: {pptx}", file=sys.stderr)
        return 2
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    report = {"source_pptx": str(pptx), "preview_pdf": None,
              "preview_pngs": [], "backends": {}, "errors": []}

    pdf, backend, err = pptx_to_pdf(pptx, outdir)
    report["backends"]["pdf"] = backend
    if pdf is None:
        report["errors"].append({"stage": "pdf", "message": err or "failed"})
    else:
        if pdf_sanity(pdf):
            report["preview_pdf"] = str(pdf)
        else:
            report["errors"].append({"stage": "pdf", "message": "bad PDF header"})
        pngs, png_backend, perr = pdf_to_pngs(pdf, outdir)
        report["backends"]["png"] = png_backend
        if pngs:
            report["preview_pngs"] = [str(p) for p in pngs]
        if perr:
            report["errors"].append({"stage": "png", "message": perr})

    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False,
                                                indent=2), encoding="utf-8")
    print(f"export: pdf={report['preview_pdf']} pngs={len(report['preview_pngs'])} "
          f"errors={len(report['errors'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
