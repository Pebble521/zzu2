#!/usr/bin/env python3
"""One-command entry: spec -> editable SVG + PNG + PDF -> verified result.json.

The Agent's only judgement task is to WRITE a spec from the materials:
  - mechanism/pathway  ->  model.json      (entities / relations / compartments)
  - data chart         ->  chart_spec.json (data.columns / axes / encodings)

This script then runs the whole deterministic chain in one call — parse the
materials (optional), validate the spec, render the layered SVG, read the
drawing back to verify semantics, export 300-dpi PNG + vector PDF, and assemble
an honest result.json that mirrors the case output_contract.

Exit codes:
  0  complete   (verify fail=0 AND export ok)
  1  partial    (something failed; result.json is still written and honest)
  2  usage / no spec yet (run again after writing model.json or chart_spec.json)
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SKILL = SCRIPTS.parent

DEFAULT_CONTRACT = ["editable_source", "exported_artifacts", "rendered_preview",
                    "entity_relation_table", "verification_report", "sources"]
VALID_STATUS = {"running", "complete", "partial", "failed_input", "failed_render"}


def run(name, args, timeout=600):
    """Run a sibling script; return (exit_code, stdout+stderr)."""
    r = subprocess.run([sys.executable, str(SCRIPTS / f"{name}.py")] + args,
                       capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def contract_fields(contract):
    if isinstance(contract, dict):
        return list(contract.keys())
    if isinstance(contract, list):
        fs = []
        for item in contract:
            if isinstance(item, str):
                fs.append(item)
            elif isinstance(item, dict) and item.get("name"):
                fs.append(item["name"])
        return fs
    return list(DEFAULT_CONTRACT)


def parse_summary(text):
    """Parse 'summary: pass=N fail=M warn=K' from a script's output."""
    for line in text.splitlines():
        if "summary:" in line:
            d = {}
            for p in line.split()[1:]:
                if "=" in p:
                    k, v = p.split("=", 1)
                    try:
                        d[k] = int(v)
                    except ValueError:
                        d[k] = v
            return d
    return {}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--name", default="figure")
    ap.add_argument("--materials", default=None,
                    help="material file or directory to parse (optional pre-step)")
    args = ap.parse_args(argv)

    work = Path(args.work)
    outdir = Path(args.output)
    work.mkdir(parents=True, exist_ok=True)
    outdir.mkdir(parents=True, exist_ok=True)

    # ---- 0. read case ------------------------------------------------
    try:
        case = json.loads(Path(args.case).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read case {args.case}: {exc}", file=sys.stderr)
        return 2
    case_id = case.get("case_id") or case.get("id") or Path(args.case).stem
    fields = contract_fields(case.get("output_contract"))

    result = {
        "case_id": case_id,
        "status": "running",
    }
    null_reasons = {}
    for f in fields:
        result[f] = None
        null_reasons[f] = "pending: to be produced by run_pipeline"
    result["null_reasons"] = null_reasons
    result["uncertainty"] = []
    result["change_records"] = []
    steps_log = []

    def record(step, code, txt):
        steps_log.append({"step": step, "exit": code,
                          "note": (txt or "").strip()[-400:]})

    # ---- 1. parse materials (optional, idempotent) -------------------
    materials_index = work / "materials_index.json"
    if args.materials and not materials_index.exists():
        code, txt = run("parse_sources", ["--input", args.materials,
                                          "--out", str(materials_index),
                                          "--render-dir", str(work / "rendered_pages")])
        record("parse_sources", code, txt)
        print(txt)
        if code != 0:
            result["status"] = "failed_input"
            result["uncertainty"].append(f"parse_sources failed (exit {code})")

    # ---- 2. detect spec ----------------------------------------------
    model_path = work / "model.json"
    spec_path = work / "chart_spec.json"
    if model_path.exists():
        chain = "A"
        spec = model_path
    elif spec_path.exists():
        chain = "B"
        spec = spec_path
    else:
        # Nothing to render yet: still write the honest scaffold.
        result["status"] = "failed_input"
        for f in fields:
            null_reasons[f] = "no spec: write model.json (mechanism) or " \
                              "chart_spec.json (chart) into the work dir, then rerun"
        _write_result(outdir, result, case, fields)
        print("no spec found. Write one of:")
        print("  - <work>/model.json      (biological mechanism / pathway)")
        print("  - <work>/chart_spec.json (data chart)")
        print("then rerun this command.")
        return 2

    # ---- 3. run the chain --------------------------------------------
    fig_svg = work / f"{args.name}.svg"
    if chain == "A":
        code, txt = run("model_check", [str(spec)])
        record("model_check", code, txt)
        print(txt)
        if code == 1:
            result["status"] = "failed_render"
            result["uncertainty"].append("model_check fatal errors; see log")
            _write_result(outdir, result, case, fields)
            return 1
        if code == 2:
            result["status"] = "failed_render"
            result["uncertainty"].append("model_check usage/read error")
            _write_result(outdir, result, case, fields)
            return 1

        code, txt = run("make_schematic", [str(spec), "-o", str(fig_svg),
                                           "--report", str(work / "layout.json")])
        record("make_schematic", code, txt)
        print(txt)
        if code != 0:
            result["status"] = "failed_render"
            result["uncertainty"].append(f"make_schematic failed (exit {code})")
            _write_result(outdir, result, case, fields)
            return 1

        code, txt = run("verify_svg", [str(spec), str(fig_svg),
                                       "--out", str(work / "verify.json")])
        record("verify_svg", code, txt)
        print(txt)
        vsum = parse_summary(txt)

        code, txt = run("export_svg", [str(fig_svg), "-o", str(outdir),
                                       "--pdf", "--report", str(work / "export_report.json")])
        record("export_svg", code, txt)
        print(txt)
        export_ok = (code == 0)

        # editable source into output dir
        shutil.copyfile(fig_svg, outdir / f"{args.name}.svg")
        shutil.copyfile(spec, outdir / "model.json")

        # editability round-trip proof: change a <text> + a fill, re-export,
        # pixel-compare. Proves the SVG master is really editable.
        edit_proof = work / "editability_proof.json"
        code, txt = run("prove_editability", [str(fig_svg),
                                              "--png", str(outdir / f"{args.name}_300dpi.png"),
                                              "--out", str(edit_proof),
                                              "--work", str(work)])
        record("prove_editability", code, txt)
        print(txt)
        result["editability_proof"] = str(edit_proof) if edit_proof.exists() else None

        png = outdir / f"{args.name}_300dpi.png"
        pdf = outdir / f"{args.name}.pdf"
        _fill_common(result, fields, case_id, chain,
                     fig_svg=outdir / f"{args.name}.svg",
                     png=png, pdf=pdf, spec=outdir / "model.json",
                     vsum=vsum, verify_detail=work / "verify.json",
                     sources=materials_index, extra_note="model.json + layered SVG",
                     entity_summary=_model_summary(spec))
    else:  # chain == "B"
        code, txt = run("chart_check", [str(spec)])
        record("chart_check", code, txt)
        print(txt)
        if code not in (0, 1):
            result["status"] = "failed_render"
            result["uncertainty"].append("chart_check read error")
            _write_result(outdir, result, case, fields)
            return 1

        prov = work / "chart_provenance.json"
        code, txt = run("make_chart", [str(spec), "-o", str(outdir),
                                       "--name", args.name, "--report", str(prov)])
        record("make_chart", code, txt)
        print(txt)
        if code != 0:
            result["status"] = "failed_render"
            result["uncertainty"].append(f"make_chart failed (exit {code})")
            _write_result(outdir, result, case, fields)
            return 1

        code, txt = run("verify_chart", ["--spec", str(spec),
                                         "--provenance", str(prov),
                                         "--svg", str(outdir / f"{args.name}.svg"),
                                         "--out", str(work / "verify_chart.json")])
        record("verify_chart", code, txt)
        print(txt)
        vsum = parse_summary(txt)

        code, txt = run("audit_source", ["--spec", str(spec),
                                         "--provenance", str(prov),
                                         "--out", str(outdir / "source_audit.json")])
        record("audit_source", code, txt)
        print(txt)
        audit_ok = (code == 0)
        export_ok = True  # make_chart already wrote svg+pdf+png

        png = outdir / f"{args.name}_300dpi.png"
        pdf = outdir / f"{args.name}.pdf"
        _fill_common(result, fields, case_id, chain,
                     fig_svg=outdir / f"{args.name}.svg",
                     png=png, pdf=pdf, spec=spec,
                     vsum=vsum, verify_detail=work / "verify_chart.json",
                     sources=prov, extra_note="chart_spec.json + provenance",
                     entity_summary=None)
        # chart-specific extra fields
        try:
            prov_data = json.loads(prov.read_text(encoding="utf-8"))
            result["data_mapping"] = {
                "provenance": str(prov),
                "n_glyphs": prov_data.get("n_glyphs", 0),
                "cell_to_marks": len(prov_data.get("cell_to_marks", {})) or None,
            }
        except Exception:  # noqa: BLE001
            result["data_mapping"] = {"provenance": str(prov)}
        result["chart_spec"] = str(spec)
        result["source_audit"] = str(outdir / "source_audit.json")

    # ---- 4. final status ---------------------------------------------
    fails = int(vsum.get("fail", 0))
    warns = int(vsum.get("warn", 0))
    if fails == 0 and export_ok:
        result["status"] = "complete"
    else:
        result["status"] = "partial"
        if fails:
            result["uncertainty"].append(f"verify fail={fails}; see verification_report")
        if not export_ok:
            result["uncertainty"].append("export backend(s) failed; see exported_artifacts")

    result["change_records"] = steps_log
    _write_result(outdir, result, case, fields)

    # ---- 5. final contract check -------------------------------------
    code, txt = run("check_result", ["--result", str(outdir / "result.json"),
                                     "--case", str(args.case)])
    record("check_result", code, txt)
    print(txt)

    print(f"pipeline done: chain={chain} status={result['status']} "
          f"verify pass={vsum.get('pass', '?')} fail={fails} warn={warns}")
    return 0 if (fails == 0 and export_ok and code == 0) else 1


def _model_summary(model_path):
    try:
        m = json.loads(Path(model_path).read_text(encoding="utf-8"))
        vr = m.get("visual_review") or []
        return {"model": str(model_path),
                "entities": len(m.get("entities", [])),
                "relations": len(m.get("relations", [])),
                "groups": len(m.get("groups", [])),
                "compartments": len(m.get("compartments", []) or []),
                "visual_review": vr}
    except Exception:  # noqa: BLE001
        return {"model": str(model_path)}


def _sources_list(src_path):
    items = []
    try:
        data = json.loads(Path(src_path).read_text(encoding="utf-8"))
        for r in data.get("files", []):
            items.append({"path": r.get("path"), "sha256": r.get("sha256"),
                          "status": r.get("status"), "role": "material"})
    except Exception:  # noqa: BLE001
        pass
    return items


def _rendered_pages_list(src_path):
    pages = []
    try:
        data = json.loads(Path(src_path).read_text(encoding="utf-8"))
        for r in data.get("files", []):
            for p in r.get("rendered_pages", []):
                pages.append({"source": r.get("path"), "page": p.get("page"),
                              "png": p.get("path")})
    except Exception:  # noqa: BLE001
        pass
    return pages


def _fill_common(result, fields, case_id, chain, fig_svg, png, pdf, spec,
                 vsum, verify_detail, sources, extra_note, entity_summary):
    """Fill the standard contract fields (idempotent; never deletes a key)."""
    result["editable_source"] = {
        "svg": str(fig_svg),
        "spec": str(spec),
        "note": f"layered SVG with per-element data-evidence attrs; {extra_note}",
    }
    artifacts = []
    for p, fmt, dpi in ((png, "png", 300), (pdf, "pdf", None)):
        if Path(p).exists():
            art = {"path": str(p), "format": fmt}
            if dpi:
                art["dpi"] = dpi
            artifacts.append(art)
    result["exported_artifacts"] = artifacts
    result["rendered_preview"] = str(png) if Path(png).exists() else None
    result["entity_relation_table"] = entity_summary
    result["verification_report"] = {
        "pass": vsum.get("pass", 0), "fail": vsum.get("fail", 0),
        "warn": vsum.get("warn", 0), "detail": str(verify_detail),
    }
    result["sources"] = _sources_list(sources)
    result["visual_review"] = {
        "model_findings": (entity_summary or {}).get("visual_review", []),
        "rendered_pages": _rendered_pages_list(sources),
    }
    for f in fields:
        if f in result and result[f] is not None and f in result.get("null_reasons", {}):
            del result["null_reasons"][f]


def _write_result(outdir, result, case, fields):
    # mirror contract fields: any missing key -> null + reason
    for f in fields:
        if f not in result:
            result[f] = None
            result.setdefault("null_reasons", {})[f] = "not produced by this run"
    out = outdir / "result.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {out} (status={result.get('status')!r})")


if __name__ == "__main__":
    sys.exit(main())
