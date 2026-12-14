#!/usr/bin/env python3
"""One command from case material to a reviewed, editable scientific figure.

    python run_pipeline.py --case /input/case.json --out /app/output

It parses the real material, normalises the agent-written spec (or derives one
extractively when none exists), renders layered SVG, verifies the drawing
against the model, exports 300-dpi PNG + vector PDF, checks the files on disk,
and writes result.json. Exit code 0 means every gate passed; 1 means a partial
deliverable was still written (see result.json:uncertainty); 2 means usage.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

try:  # keep unicode labels printable on Windows consoles
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from ga import pipeline  # noqa: E402


MATERIAL_EXT = {".pdf", ".txt", ".md", ".csv", ".tsv", ".xlsx",
                ".docx", ".pptx", ".svg"}


def synthesise_case(indir=Path("/input")):
    """A missing case.json (or renamed input dir) must not yield an empty run.

    Discover the material files that are actually there and wrap them in the
    smallest honest case. The pipeline still traces every drawn element to a
    verbatim quote, and result.json says plainly that the case was rebuilt.
    """
    if not indir.is_dir():
        return None
    files = [p for p in sorted(indir.rglob("*"))
             if p.is_file() and p.suffix.lower() in MATERIAL_EXT]
    if not files:
        return None
    case = {
        "case_id": "auto",
        "task": "graphical_abstract",
        "materials": [str(p.resolve()) for p in files],
        "output_contract": {"editable_source": "svg",
                            "exported_artifacts": "png+pdf",
                            "evidence_table": "required",
                            "result_status": "required"},
        "note": ("case.json was not found; this case was reconstructed from the "
                 "material files present in /input"),
    }
    # /app only exists in the harness image; do not invent a C://app on Windows
    bases = ([Path("/app/work")] if Path("/app").is_dir() else []) + [Path.cwd()]
    for base in bases:
        try:
            base.mkdir(parents=True, exist_ok=True)
            out = base / "case.recovered.json"
            out.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
            return out
        except OSError:
            continue
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Graphical abstract / mechanism figure / data chart pipeline")
    ap.add_argument("--case", default="/input/case.json",
                    help="case.json describing the task and its materials")
    ap.add_argument("--out", default="/app/output", help="deliverable directory")
    ap.add_argument("--work", default="/app/work", help="intermediate directory")
    ap.add_argument("--spec", default=None,
                    help="figure spec (default: <work>/spec.json, /input/spec.json)")
    ap.add_argument("--materials", nargs="*", default=None,
                    help="explicit material files/directories (otherwise read from case.json)")
    ap.add_argument("--no-pdf", action="store_true", help="skip the vector PDF")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--skill-root", default=str(HERE))
    ap.add_argument("--inspect", metavar="SVG", default=None,
                    help="list the editable elements (ids, labels, relation triples) of an SVG")
    args = ap.parse_args(argv)

    if args.inspect:
        import re
        from pathlib import Path as _P
        raw = _P(args.inspect).read_text(encoding="utf-8", errors="replace")
        print("panels:", re.findall(r'data-panel-id="([^"]*)"', raw))
        print("\nentities (id | label | type):")
        for m in re.finditer(r'id="(node-[^"]+)"[^>]*data-label="([^"]*)"[^>]*data-type="([^"]*)"', raw):
            print(f"  {m.group(1)} | {m.group(2)} | {m.group(3)}")
        print("\nrelations (id | from -type-> to):")
        for m in re.finditer(r'id="(edge-[^"]+)"[^>]*data-from="([^"]*)"[^>]*data-to="([^"]*)"'
                             r'[^>]*data-type="([^"]*)"', raw):
            print(f"  {m.group(1)} | {m.group(2)} -{m.group(4)}-> {m.group(3)}")
        print("\nkeypoints:", re.findall(r'id="(kp-[^"]+)"', raw))
        print("encodings:", sorted(set(re.findall(r'data-entry-id="([^"]*)"', raw))))
        return 0

    if not Path(args.case).exists() and args.case == "/input/case.json":
        for alt in (HERE / "case.json", Path("case.json"), Path("/app/input/case.json")):
            if alt.exists():
                args.case = str(alt)
                break
    if not Path(args.case).exists():
        recovered = synthesise_case()
        if recovered is None:
            print(f"error: case file not found: {args.case}", file=sys.stderr)
            print("hint: pass --case <path/to/case.json>, or put the material "
                  "files under /input", file=sys.stderr)
            return 2
        print(f"warning: {args.case} not found; rebuilt the case from /input -> "
              f"{recovered}", file=sys.stderr)
        args.case = str(recovered)

    res = pipeline.run(args.case, args.out, args.work, args.skill_root,
                       spec_path=args.spec, materials=args.materials,
                       want_pdf=not args.no_pdf, verbose=not args.quiet)
    return 0 if res.get("status") == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())
