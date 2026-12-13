#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""self_test.py — regression baseline for the template-adaptation toolchain.

Builds a minimal template, then runs parse -> analyze -> build -> check ->
check_result on the bundled example, and verifies the deck opens and its
per-page layout_usage is recorded. This is a *self-check*, never a substitute
for the platform's three fixed cases.

Usage:
  python self_test.py [--workdir <dir>]
Exit codes: 0 = pass, 1 = fail.

By default the scratch dir is a fresh temp directory (never pollutes the skill
root, so a run does not leak .pptx binaries into the submission bundle).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True)
    out = (r.stdout or b"").decode("utf-8", "replace")
    err = (r.stderr or b"").decode("utf-8", "replace")
    return r.returncode, out + err


def make_template(path):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    # add a title slide and a content slide as sample (they get cleared later)
    lay = prs.slide_layouts[0]
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = "sample title"
    lay = prs.slide_layouts[1]
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = "sample content"
    prs.save(path)


def make_starting_deck(path):
    from pptx import Presentation
    prs = Presentation()
    for i, txt in enumerate(["ORIG-A", "ORIG-B", "ORIG-C", "ORIG-D"], 1):
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = txt
        s.placeholders[1].text_frame.text = "body %d" % i
    prs.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default=None,
                    help="scratch dir (default: a fresh temp dir)")
    args = ap.parse_args()
    if args.workdir:
        wd = os.path.abspath(args.workdir)
        if os.path.isdir(wd):
            shutil.rmtree(wd)
        os.makedirs(wd)
    else:
        wd = tempfile.mkdtemp(prefix="ppt_selftest_")
    template = os.path.join(wd, "template.pptx")
    make_template(template)

    outline = os.path.join(ROOT, "examples", "outline.example.json")
    paper = os.path.join(ROOT, "examples", "paper.txt")

    steps = []
    def step(name, cmd):
        code, out = run(cmd)
        steps.append({"step": name, "exit": code, "output": out[-2000:]})
        return code

    ok = True
    ok &= step("parse_sources",
               [sys.executable, os.path.join(HERE, "parse_sources.py"),
                "--input", paper, "--out", os.path.join(wd, "materials_index.json")]) == 0
    ok &= step("analyze_template",
               [sys.executable, os.path.join(HERE, "analyze_template.py"),
                template, "--out", os.path.join(wd, "manifest.json")]) == 0
    ok &= step("verify_outline",
               [sys.executable, os.path.join(HERE, "verify_outline.py"),
                "--outline", outline,
                "--materials", os.path.join(wd, "materials_index.json"),
                "--out", os.path.join(wd, "verify_outline_report.json")]) == 0
    ok &= step("build_deck",
               [sys.executable, os.path.join(HERE, "build_deck.py"),
                "--outline", outline, "--template", template,
                "--out", os.path.join(wd, "deck.pptx"),
                "--report", os.path.join(wd, "build_report.json")]) == 0
    ok &= step("check_deck",
               [sys.executable, os.path.join(HERE, "check_deck.py"),
                os.path.join(wd, "deck.pptx"),
                "--out", os.path.join(wd, "check_report.json")]) == 0
    # ---- edit mode regression: preserve untouched slides ----
    starting = os.path.join(wd, "starting.pptx")
    make_starting_deck(starting)
    edit_outline = {
        "case_id": "edit-test", "delete_slides": [3],
        "pages": [
            {"page_no": 1, "slide_index": 2, "type": "content",
             "title": "EDITED-B", "bullets": ["新要点一", "新要点二"],
             "notes": "改过的讲稿",
             "evidence": [{"locator": "材料 p.1", "quote": "逐字", "strength": "direct"}]},
            {"page_no": 2, "type": "closing", "title": "新增尾页",
             "bullets": ["收尾要点"], "notes": "新页讲稿",
             "evidence": [{"locator": "材料 p.9", "quote": "结论", "strength": "direct"}]},
        ],
    }
    edit_outline_path = os.path.join(wd, "edit_outline.json")
    with open(edit_outline_path, "w", encoding="utf-8") as f:
        json.dump(edit_outline, f, ensure_ascii=False)
    ok &= step("build_deck_edit",
               [sys.executable, os.path.join(HERE, "build_deck.py"),
                "--outline", edit_outline_path, "--template", starting, "--edit",
                "--out", os.path.join(wd, "deck_edit.pptx"),
                "--report", os.path.join(wd, "edit_report.json")]) == 0
    try:
        from pptx import Presentation
        prs_e = Presentation(os.path.join(wd, "deck_edit.pptx"))
        titles = [s.shapes.title.text for s in prs_e.slides]
        with open(os.path.join(wd, "edit_report.json"), encoding="utf-8") as f:
            rep_e = json.load(f)
        assert titles == ["ORIG-A", "EDITED-B", "ORIG-D", "新增尾页"], titles
        assert rep_e["edit"]["untouched_mismatches"] == [], rep_e["edit"]["untouched_mismatches"]
        steps.append({"step": "edit_readback", "exit": 0,
                      "output": "titles=%s untouched_mismatches=%s" % (
                          titles, rep_e["edit"]["untouched_mismatches"])})
    except Exception as exc:  # noqa: BLE001
        ok = False
        steps.append({"step": "edit_readback", "exit": 1, "output": str(exc)})
    # ---- migrate mode regression: starting deck -> target template ----
    migrate_outline = {
        "case_id": "migrate-test",
        "pages": [
            {"page_no": 1, "source_slide_index": 1, "type": "content",
             "title": "Migrated-Title",
             "evidence": [{"locator": "材料 p.1", "quote": "逐字", "strength": "direct"}]},
            {"page_no": 2, "source_slide_index": 2, "type": "content",
             "bullets": ["迁移后要点"],
             "evidence": [{"locator": "材料 p.9", "quote": "结论", "strength": "direct"}]},
        ],
    }
    migrate_outline_path = os.path.join(wd, "migrate_outline.json")
    with open(migrate_outline_path, "w", encoding="utf-8") as f:
        json.dump(migrate_outline, f, ensure_ascii=False)
    ok &= step("migrate_deck",
               [sys.executable, os.path.join(HERE, "migrate_deck.py"),
                "--outline", migrate_outline_path,
                "--template", template, "--starting-deck", starting,
                "--out", os.path.join(wd, "deck_migrated.pptx"),
                "--report", os.path.join(wd, "migrate_report.json")]) == 0
    try:
        from pptx import Presentation
        prs_m = Presentation(os.path.join(wd, "deck_migrated.pptx"))
        with open(os.path.join(wd, "migrate_report.json"), encoding="utf-8") as f:
            rep_m = json.load(f)
        assert len(prs_m.slides) == 2, len(prs_m.slides)
        assert rep_m["migrations"][1]["cloned_shapes"] >= 0
        steps.append({"step": "migrate_readback", "exit": 0,
                      "output": "slides=%d migrations=%d" % (
                          len(prs_m.slides), len(rep_m["migrations"]))})
    except Exception as exc:  # noqa: BLE001
        ok = False
        steps.append({"step": "migrate_readback", "exit": 1, "output": str(exc)})
    # ---- independent audit: OOXML chain + template byte fidelity (no soffice needed) ----
    ok &= step("audit_delivery",
               [sys.executable, os.path.join(HERE, "audit_delivery.py"),
                "--pptx", os.path.join(wd, "deck.pptx"),
                "--outdir", os.path.join(wd, "audit"),
                "--template", template,
                "--out", os.path.join(wd, "audit_report.json")]) == 0
    try:
        with open(os.path.join(wd, "audit_report.json"), encoding="utf-8") as f:
            audit = json.load(f)
        assert audit["ooXML_chain"]["ok"], audit["ooXML_chain"]["problems"]
        assert audit["template_fidelity"]["ok"], audit["template_fidelity"]
        steps.append({"step": "audit_readback", "exit": 0,
                      "output": "chain_ok=%s fidelity_ok=%s" % (
                          audit["ooXML_chain"]["ok"], audit["template_fidelity"]["ok"])})
    except Exception as exc:  # noqa: BLE001
        ok = False
        steps.append({"step": "audit_readback", "exit": 1, "output": str(exc)})
    # verify deck opens and layout_usage recorded
    try:
        from pptx import Presentation
        prs = Presentation(os.path.join(wd, "deck.pptx"))
        n = len(prs.slides)
        with open(os.path.join(wd, "build_report.json"), encoding="utf-8") as f:
            rep = json.load(f)
        layouts = len(rep.get("layout_usage", []))
        print("deck slides=%d, layout_usage=%d" % (n, layouts))
        ok &= n >= 5 and layouts >= 5
    except Exception as exc:  # noqa: BLE001
        ok = False
        steps.append({"step": "readback", "exit": 1, "output": str(exc)})
    report = {"status": "pass" if ok else "fail", "workdir": wd, "steps": steps}
    with open(os.path.join(wd, "selftest_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": report["status"]}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
