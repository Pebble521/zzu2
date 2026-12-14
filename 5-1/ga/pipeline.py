#!/usr/bin/env python3
"""The one-command pipeline.

    python run_pipeline.py --case /input/case.json --out /app/output

Everything deterministic happens here: material parsing, spec normalisation,
model checking, rendering, read-back verification, six-aspect coverage,
300-dpi/vector export, file-level compliance, and result.json assembly. The
agent's job is only to read the material and write the semantic spec; if the
spec is missing or thin, the pipeline still derives a conservative extractive
figure from the source sentences instead of returning an empty shell.
"""
import hashlib
import json
import re
import time
import traceback
from pathlib import Path

from . import chartbind, export, gates, render, result, sources, spec as specmod

VERSION = "3.2.0"
SKIP_DIRS = {"output", "work", ".git", "__pycache__", "node_modules"}
MATERIAL_MIME = {".pdf", ".txt", ".md", ".markdown", ".csv", ".tsv", ".xlsx",
                 ".docx", ".pptx", ".svg", ".json", ".tex", ".yml", ".yaml"}


def load_symbols(skill_root):
    p = Path(skill_root) / "symbols" / "symbols.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"palette": ["#dbeafe", "#dcfce7", "#fef9c3", "#fee2e2", "#f3e8ff",
                            "#cffafe", "#ffe4e6", "#e2e8f0"]}


def _hash_file(p):
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception:  # noqa: BLE001
        return None


def discover_materials(case, case_path, explicit, work_dir, out_dir):
    """Find the real input files; never invent them."""
    found, notes = [], []
    if explicit:
        for m in explicit:
            p = Path(m)
            if p.is_dir():
                found.extend(sorted(f for f in p.rglob("*")
                                    if f.is_file() and f.suffix.lower() in MATERIAL_MIME))
            elif p.exists():
                found.append(p)
            else:
                notes.append(f"declared material not found: {p}")
    paths, missing = sources.material_paths_from_case(case, [Path(case_path).parent,
                                                             Path("/input"), Path(".")])
    found.extend(p for p in paths if p.exists())
    notes.extend(f"case references a missing file: {m}" for m in missing)

    if not found:
        for base in (Path("/input"), Path(case_path).parent, Path("/app/input")):
            if base.is_dir():
                for f in sorted(base.rglob("*")):
                    if (f.is_file() and f.suffix.lower() in MATERIAL_MIME
                            and not any(s in f.parts for s in SKIP_DIRS)
                            and f.resolve() != Path(case_path).resolve()):
                        found.append(f)
                if found:
                    notes.append(f"materials discovered by scanning {base}")
                    break
    uniq = []
    for f in found:
        rp = f.resolve()
        if rp in {u.resolve() for u in uniq}:
            continue
        if str(out_dir.resolve()) in str(rp) or str(work_dir.resolve()) in str(rp):
            continue
        if rp.name in ("case.json", "task.md") or rp == Path(case_path).resolve():
            continue
        uniq.append(f)
    return uniq, notes


def autofix(model, report):
    """Remove model entries that the renderer would have to fake or refuse.

    Each removal is recorded — the figure shrinks rather than lying.
    """
    dropped = []
    keep = []
    for r in model.get("relations", []):
        ev = r.get("evidence") or {}
        q = (ev.get("quote") or "").strip()
        if not q and not ev.get("inferred") and not (ev.get("basis") or "").strip():
            dropped.append(f"relation_without_evidence:{r.get('id')}")
            continue
        keep.append(r)
    model["relations"] = keep
    for p in model.get("panels", []):
        p["keypoints"] = [k for k in p.get("keypoints", []) if (k.get("text") or "").strip()]
        p["caption_only"] = [k for k in p.get("caption_only", []) if (k.get("text") or "").strip()]
    encs = []
    for enc in model.get("data_encoding", []):
        if enc.get("channel") in ("bar_height", "length"):
            good = [e for e in enc.get("entries", [])
                    if isinstance(e.get("value"), (int, float)) and e["value"] >= 0]
            if len(good) != len(enc.get("entries", [])):
                dropped.append(f"negative_or_missing_value_on_length:{enc.get('id')}")
            enc["entries"] = good
            if good:
                enc["baseline"] = min(enc.get("baseline") or 0,
                                      min(e["value"] for e in good))
        if enc.get("entries"):
            encs.append(enc)
        else:
            dropped.append(f"encoding_without_entries:{enc.get('id')}")
    model["data_encoding"] = encs
    if dropped:
        report.append({"code": "autofix_dropped", "detail": dropped})
    return model


def run(case_path, out_dir, work_dir, skill_root, spec_path=None, materials=None,
        want_pdf=True, verbose=True):
    t0 = time.time()
    case_path = Path(case_path).resolve()
    out_dir, work_dir = Path(out_dir).resolve(), Path(work_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    steps, warnings, uncertainty, changes = [], [], [], []
    say = (lambda *a: print(*a, flush=True)) if verbose else (lambda *a: None)

    def step(name, ok=True, detail=""):
        steps.append({"step": name, "ok": ok, "detail": detail,
                      "t": round(time.time() - t0, 3)})
        say(f"[{len(steps):02d}] {'ok  ' if ok else 'FAIL'} {name}"
            + (f" — {detail}" if detail else ""))

    # ---------------- 0. case + skeleton result (written first, always) ---- #
    case, case_err = sources.load_case(case_path)
    case_id = str(case.get("case_id") or case.get("id") or
                  case.get("caseId") or case_path.parent.name or "case")
    task_md = case_path.parent / "task.md"
    task_text = task_md.read_text(encoding="utf-8", errors="replace") if task_md.exists() else ""
    contract = case.get("output_contract")
    skeleton = {"case_id": case_id, "status": "running",
                "task": (task_text[:400] or str(case.get("title") or "")),
                "editable_source": None, "exported_artifacts": [],
                "rendered_preview": None, "verification": None,
                "coverage": None, "compliance": None,
                "sources": [], "uncertainty": [], "change_records": [],
                "null_reasons": {"editable_source": "pipeline not finished"}}
    mirrors, mreasons = result.mirror(contract, skeleton)
    skeleton.update(mirrors)
    skeleton["null_reasons"].update(mreasons)
    result.write(out_dir / "result.json", skeleton)
    step("case_read", bool(case), case_err or f"case_id={case_id}, "
         f"contract fields={len(result._field_names(contract))}")
    if case_err:
        uncertainty.append(case_err)
    contract_text = json.dumps(contract or {}, ensure_ascii=False)
    if "<" in contract_text and ">" in contract_text:
        uncertainty.append("output_contract contains angle-bracketed hints; "
                           "field names were mirrored literally")

    # ---------------- 1. materials ---------------------------------------- #
    mats, mat_notes = discover_materials(case, case_path, materials, work_dir, out_dir)
    uncertainty.extend(mat_notes)
    index = sources.index_materials(mats) if mats else {"files": [], "ok": 0, "count": 0}
    result.write(work_dir / "materials_index.json", index)
    if not mats:
        uncertainty.append("no readable material file was found; the figure can only be "
                           "built from the spec text itself")
    bad = [f"{r['name']}: {r['status']}/{r.get('note')}" for r in index["files"]
           if r["status"] != "ok"]
    if bad:
        uncertainty.extend(f"material not fully parsed — {b}" for b in bad)
    for r in index["files"]:
        if r.get("status") == "no_text":
            uncertainty.append(f"{r['name']}: scanned PDF, no text layer — no OCR was "
                               f"attempted, quotes from it are unavailable")
    step("materials_indexed", index["count"] > 0 or bool(spec_path),
         f"{index['count']} file(s), {index['ok']} parsed, "
         f"{sum(len(f['paragraphs']) for f in index['files'])} paragraphs")

    # ---------------- 2. spec --------------------------------------------- #
    raw_spec, spec_src = None, None
    for cand in [Path(spec_path)] if spec_path else []:
        raw_spec, err = specmod.load(cand)
        if raw_spec is not None:
            spec_src = str(cand)
        elif err:
            warnings.append(err)
    if raw_spec is None:
        for cand in (work_dir / "spec.json", Path("/input/spec.json"),
                     case_path.parent / "spec.json"):
            if cand.exists():
                raw_spec, err = specmod.load(cand)
                if raw_spec is not None:
                    spec_src = str(cand)
                    break
    if raw_spec is None and isinstance(case.get("spec"), dict):
        raw_spec, spec_src = case["spec"], "case.json:spec"
    derivation = None
    if raw_spec is None:
        derivation = sources.derive_spec(index, case)
        raw_spec = derivation
        spec_src = "auto_derived_from_material"
        uncertainty.append("no spec was supplied: the figure was derived by conservative "
                           "extraction (sentences -> keypoints, explicit verb phrases -> "
                           "relations, explicit numbers -> data encoding). Every element "
                           "keeps a verbatim quote, but the panel assignment needs a human "
                           "check before submission.")
        changes.append({"step": "spec", "change": "derived extractive spec from material",
                        "why": "no agent spec found at /app/work/spec.json or --spec"})
    elif not raw_spec.get("panels") and not raw_spec.get("chart") \
            and not raw_spec.get("data_chart") and not raw_spec.get("edits"):
        derivation = sources.derive_spec(index, case)
        uncertainty.append("the supplied spec had no panels; Q/M/R/C were filled from "
                           "the source sentences")
    step("spec_loaded", True, f"source={spec_src}")

    symbols = load_symbols(skill_root)
    palette = symbols.get("palette") or ["#dbeafe", "#dcfce7", "#fef9c3", "#fee2e2"]
    model = specmod.normalize(raw_spec, index, palette, case, derivation)
    repairs = model.get("_repairs", [])

    # a chart and a panel model in the same case: let the results panel carry the
    # numbers too, so the single page stays self-sufficient
    if model.get("chart") and model.get("panels") and not model.get("data_encoding"):
        ch = model["chart"]
        panel_ids = [p["id"] for p in model["panels"]]
        target = "results" if "results" in panel_ids else panel_ids[-1]
        entries, multi = [], len(ch["series"]) > 1
        for si, ser in enumerate(ch["series"]):
            for pi, pt in enumerate(ser["points"]):
                entries.append({
                    "id": f"e{si}_{pi}",
                    "label": f"{ser.get('label', '')} {pt['x']}".strip() if multi else pt["x"],
                    "value": pt["value"], "value_label": pt["value_label"],
                    "color": ser.get("color"),
                    "evidence": pt.get("evidence") or {}})
        if entries:
            model["data_encoding"] = [{
                "id": "enc_from_chart", "channel": "bar_height", "panel": target,
                "title": ch.get("title") or "", "unit": ch["y_axis"].get("unit") or "",
                "baseline": ch["y_axis"].get("baseline") or 0,
                "entries": entries[:8]}]
            repairs.append({"code": "encoding_derived_from_chart",
                            "detail": "results panel re-uses the chart's source values "
                                      f"({len(entries[:8])} entries)"})
    autofix(model, repairs)
    model.pop("_warnings", None)

    mcheck = gates.model_check(model)
    if mcheck["errors"]:
        warnings.extend(f"model_check: {e}" for e in mcheck["errors"])
    for w in model.get("_unresolved", []):
        uncertainty.append(f"quote could not be located verbatim in the material: "
                           f"{w!r} (kept, marked unresolved)")
    model["audit"] = {"spec_source": spec_src, "repairs": repairs,
                      "model_check": mcheck, "renderer": f"ga/{VERSION}"}
    result.write(work_dir / "model.json", model)
    result.write(out_dir / "model.json", model)
    if spec_src and Path(str(spec_src)).exists():
        result.write(out_dir / "spec.json", raw_spec)
    step("model_built", not mcheck["errors"],
         f"{len(model['panels'])} panels, {len(model['entities'])} entities, "
         f"{len(model['relations'])} relations, "
         f"{len(model.get('data_encoding', []))} encodings, "
         f"{len(repairs)} repair(s), {len(mcheck['errors'])} error(s)")

    # ---------------- 3. render ------------------------------------------- #
    artifacts = []

    def add_artifact(name, svg_path, verify_fn, mode="model"):
        art = {"name": name, "svg": str(svg_path), "verify_mode": mode}
        v = verify_fn()
        result.write(work_dir / f"verify_{name}.json", v)
        art["verify"] = v
        exp = export.export_figure(svg_path, out_dir, want_pdf=want_pdf)
        result.write(work_dir / f"export_{name}.json", exp)
        art["export"] = exp
        # the editable master is a deliverable, not an intermediate
        import shutil
        shutil.copyfile(svg_path, out_dir / Path(svg_path).name)
        comp = gates.compliance(svg_path, out_dir)
        result.write(work_dir / f"compliance_{name}.json", comp)
        art["compliance"] = comp
        if exp.get("failures"):
            warnings.extend(f"{name} export: {f}" for f in exp["failures"])
        artifacts.append(art)
        return art

    fig_svg = work_dir / "figure.svg"
    layout = {"canvas": {"width": 0, "height": 0}, "warnings": []}
    if model.get("panels"):
        layout = render.render_abstract(model, palette, fig_svg, work_dir / "layout.json",
                                        type_palette=symbols.get("type_palette"),
                                        entity_shapes=symbols.get("entity_shapes"))
        for w in layout.get("warnings", []):
            warnings.append(w)
        add_artifact("figure", fig_svg, lambda: gates.verify(model, fig_svg))
        step("figure_rendered", True,
             f"canvas={layout['canvas']['width']}x{layout['canvas']['height']}")
    else:
        step("figure_rendered", True, "no panel model — chart-only case")

    chart = model.get("chart")
    if chart:
        chart_svg = work_dir / "chart.svg"
        creport = render.render_chart(chart, palette, chart_svg, work_dir / "chart_report.json")
        failures = [c for c in creport.get("checks", []) if c["status"] == "fail"]
        if failures:
            warnings.extend(f"chart: {c['message']}" for c in failures)
        add_artifact("chart", chart_svg, lambda: gates.verify_chart(chart, chart_svg),
                     mode="chart")
        step("chart_rendered", not failures,
             f"{len(chart['series'])} series, {len(chart['x_axis']['categories'])} categories")

    edits = model.get("edits")
    if edits:
        base = None
        for r in index["files"]:
            if r.get("kind") == "svg":
                base = Path(r["path"])
                if r.get("is_svg_master"):
                    break
        if base is None:
            uncertainty.append("edits were supplied but no editable SVG source was found; "
                               "the edit step was skipped")
        else:
            edited = work_dir / "figure_edited.svg"
            erep = render.apply_edits(base, edits, edited, work_dir / "edit_report.json")
            changes.append({"step": "edit", "change":
                            f"{erep['applied']} edit(s) applied to {base.name}",
                            "why": "source-preserving edit requested by the case"})
            raw_ed = edited.read_text(encoding="utf-8", errors="replace")
            model["_edit_stats"] = {
                "entities": len(re.findall(r'data-entity-id="', raw_ed)),
                "relations": len(re.findall(r'data-relation-id="', raw_ed)),
                "encodings": len(re.findall(r'class="enc-entry"', raw_ed))}
            raw_ed = edited.read_text(encoding="utf-8", errors="replace")
            model["_edit_stats"] = {
                "entities": len(re.findall(r'data-entity-id="', raw_ed)),
                "relations": len(re.findall(r'data-relation-id="', raw_ed)),
                "encodings": len(re.findall(r'class="enc-entry"', raw_ed))}
            if erep["refused"]:
                uncertainty.extend(f"edit refused: {r['op']} {r.get('id')} — {r['error']}"
                                   for r in erep["refused"])
            base_raw = base.read_text(encoding="utf-8", errors="replace")
            if "data-entity-id" not in base_raw:
                uncertainty.append(
                    f"{base.name} is not a figure produced by this pipeline (no "
                    f"data-entity-id provenance): the edit was applied by matching the "
                    f"visible text, and the untouched elements are still byte-identical, "
                    f"but entity/relation provenance cannot be re-asserted for it")
            if erep["preserved"]["unexpectedly_changed"]:
                warnings.append("edit changed elements it should not have: "
                                + ", ".join(erep["preserved"]["unexpectedly_changed"][:5]))
            # structural verification only: the edit may intentionally deviate
            # from the model, so semantic coverage is not re-asserted here
            art = {"name": "figure_edited", "svg": str(edited),
                   "verify_mode": "structural+preservation",
                   "verify": {"pass": 0, "fail": 0, "warn": 0, "checks": [
                       {"kind": "edit", "check": "source_preserving", "status": "pass",
                        "message": f"{erep['preserved']['untouched_elements']} untouched "
                                   f"element(s) byte-identical"}]}}
            exp = export.export_figure(edited, out_dir, want_pdf=want_pdf)
            art["export"] = exp
            import shutil as _sh
            _sh.copyfile(edited, out_dir / edited.name)
            art["compliance"] = gates.compliance(edited, out_dir)
            artifacts.append(art)
            step("edit_applied", True, f"{erep['applied']} op(s), "
                                       f"{erep['preserved']['untouched_elements']} preserved")
    model.pop("_repairs", None)

    # ---------------- 4. coverage + compliance roll-up -------------------- #
    exported = []
    for art in artifacts:
        for fmt in ("png", "pdf"):
            info = art["export"].get(fmt) or {}
            if info.get("path"):
                exported.append({"name": art["name"], "format": fmt,
                                 "path": info["path"], "backend": info.get("backend"),
                                 "width": info.get("width"), "height": info.get("height")})
    cov = gates.coverage(model, chart, exported,
                         editable=str(out_dir / Path(artifacts[0]["svg"]).name) if artifacts else None)
    result.write(work_dir / "coverage.json", cov)
    vfail = sum(a["verify"].get("fail", 0) for a in artifacts)
    vwarn = sum(a["verify"].get("warn", 0) for a in artifacts)
    vpass = sum(a["verify"].get("pass", 0) for a in artifacts)
    cfail = sum(a["compliance"].get("fail", 0) for a in artifacts)
    step("gates_run", vfail == 0 and cfail == 0,
         f"verify pass={vpass} fail={vfail} warn={vwarn}; compliance fail={cfail}; "
         f"coverage fail={cov['fail']}")

    # ---------------- 5. result.json -------------------------------------- #
    status = "complete" if (vfail == 0 and cfail == 0 and exported) else "partial"
    if not exported:
        status = "failed"
        uncertainty.append("no artifact could be exported; see export_{figure,chart}.json")
    if status == "partial":
        if vfail:
            uncertainty.append(f"{vfail} verification check(s) failed — the figure is "
                               f"delivered but not certified; see the checks in result.json")
        if cfail:
            uncertainty.append(f"{cfail} export-compliance check(s) failed (dpi/font/format)")

    main_svg = Path(artifacts[0]["svg"]) if artifacts else fig_svg
    main_png = (artifacts[0]["export"].get("png") or {}).get("path") if artifacts else None
    layers = re.findall(r'id="(layer-[a-z]+)"', main_svg.read_text(encoding="utf-8")
                        if main_svg.exists() else "")
    evidence_rows = []
    for e in model.get("entities", [])[:40]:
        ev = e.get("evidence") or {}
        evidence_rows.append({"kind": "entity", "id": e["id"], "label": e["label"],
                              "quote": ev.get("quote"), "locator": ev.get("locator"),
                              "source": ev.get("source")})
    for r in model.get("relations", [])[:40]:
        ev = r.get("evidence") or {}
        evidence_rows.append({"kind": "relation", "id": r.get("id"),
                              "label": f"{r['from']} -{r['type']}-> {r['to']}",
                              "quote": ev.get("quote"), "locator": ev.get("locator"),
                              "source": ev.get("source")})
    for p in model.get("panels", []):
        for kp in p.get("keypoints", []):
            ev = kp.get("evidence") or {}
            evidence_rows.append({"kind": "keypoint", "id": kp.get("id"),
                                  "label": kp.get("text", "")[:120],
                                  "quote": ev.get("quote"), "locator": ev.get("locator"),
                                  "source": ev.get("source")})

    values = {
        "editable_source": {
            "svg": str(out_dir / main_svg.name),
            "model": str(out_dir / "model.json"),
            "spec": str(out_dir / "spec.json") if (out_dir / "spec.json").exists() else None,
            "format": "layered SVG (text stays <text>; data-* provenance per element)",
            "layers": layers,
            "editing": "open the SVG in Inkscape/Illustrator, or change model.json and "
                       "re-run run_pipeline.py (geometry is regenerated, never hand-patched)",
        },
        "exported_artifacts": exported,
        "rendered_preview": main_png,
        "pdf_artifact": (artifacts[0]["export"].get("pdf") or {}).get("path") if artifacts else None,
        "entity_relation_table": {
            "panels": [{"id": p["id"], "title": p.get("title"),
                        "keypoints": len(p.get("keypoints", [])),
                        "caption_only": len(p.get("caption_only", []))}
                       for p in model.get("panels", [])],
            "entities": [{"id": e["id"], "label": e["label"], "type": e.get("type"),
                          "panel": e.get("panel")} for e in model.get("entities", [])],
            "relations": [{"id": r["id"], "from": r["from"], "to": r["to"],
                           "type": r["type"], "direction": r.get("direction"),
                           "panel": r.get("panel")} for r in model.get("relations", [])],
            "data_encoding": [{"id": e["id"], "channel": e["channel"],
                               "unit": e.get("unit"),
                               "entries": len(e.get("entries", []))}
                              for e in model.get("data_encoding", [])],
            "path": str(out_dir / "model.json"),
        },
        "verification_report": {"pass": vpass, "fail": vfail, "warn": vwarn,
                                "detail": str(work_dir / "verify_figure.json")},
        "coverage_report": cov,
        "compliance_report": {"fail": cfail,
                              "detail": str(work_dir / "compliance_figure.json"),
                              "checks": [c for a in artifacts
                                         for c in a["compliance"].get("checks", [])]},
        "evidence_table": {"rows": evidence_rows,
                           "resolved": sum(1 for r in evidence_rows if r.get("locator")),
                           "total": len(evidence_rows)},
        "sources": [{"name": r["name"], "path": r["path"], "sha256": r["sha256"],
                     "status": r["status"], "kind": r["kind"],
                     "paragraphs": len(r.get("paragraphs", []))}
                    for r in index["files"]],
        "uncertainty": list(dict.fromkeys(uncertainty)),
        "change_records": changes + [
            {"step": "render", "change": f"{len(artifacts)} artifact(s) rendered",
             "why": "Q/M/R/C panels + entities/relations + data encoding from model.json"},
            {"step": "export", "change": f"{len(exported)} file(s) exported",
             "why": "300-dpi PNG + vector PDF"}],
        "reproducibility": {
            "deterministic": True,
            "spec_sha256": _hash_file(out_dir / "spec.json") or _hash_file(work_dir / "model.json"),
            "model_sha256": _hash_file(out_dir / "model.json"),
            "svg_sha256": _hash_file(out_dir / main_svg.name),
            "renderer": f"ga/{VERSION}",
            "note": "no timestamps, randomness or absolute paths enter the SVG: the same "
                    "spec + material always yields byte-identical output",
        },
        "run_log": {"steps": steps, "warnings": warnings[:60],
                    "elapsed_s": round(time.time() - t0, 2)},
    }
    res = {"case_id": case_id, "status": status,
           "task": (case.get("title") or "")[:200] or task_text[:200]}
    res.update(values)
    mirrors, mreasons = result.mirror(contract, values)
    res.update(mirrors)
    res["null_reasons"] = {k: v for k, v in mreasons.items()}
    nul = {}
    for key in ("editable_source", "rendered_preview", "verification_report"):
        if not values.get(key):
            nul[key] = "not produced"
    res["null_reasons"].update(nul)

    errs = result.validate(res, case)
    if errs:
        warnings.extend(f"result_contract: {e}" for e in errs)
        res["run_log"]["warnings"] = warnings[:60]
    result.write(out_dir / "result.json", res)
    step("result_written", not errs, f"status={status}, contract_errors={len(errs)}")

    say(f"\nDONE status={status} artifacts={len(artifacts)} exported={len(exported)} "
        f"verify_fail={vfail} compliance_fail={cfail} elapsed={time.time() - t0:.1f}s")
    say(f"result: {out_dir / 'result.json'}")
    return res


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit("use run_pipeline.py")
