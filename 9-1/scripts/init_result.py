#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""init_result.py — write the result.json scaffold (the "agent-authored safety net").

Reads the case's output_contract (dict / list / missing) and writes a
contract-complete result.json with every field explicitly null + a reason, plus
status "running". The agent then only *fills* fields; it never deletes them.
This is the only part of the toolchain that is guaranteed to work even when the
evaluation environment's contract shape differs from what we expect.

Usage:
  python init_result.py --case /input/case.json --output /app/output \
      [--schema default-contract.json]
"""
import argparse
import json
import os
import sys

DEFAULT_CONTRACT = {
    "editable_deck": "可编辑演示文件：页级结构、主张、图表、讲稿/备注和模板结果",
    "page_evidence_map": "页级证据映射：每页内容对应论文图、表、章节或数据",
    "render_record": "渲染与版本记录：源文件、导出件、字体/模板和修改记录",
}


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:  # tolerate Windows BOM
        return json.load(f)


def extract_contract(case):
    oc = case.get("output_contract") or case.get("outputContract")
    if isinstance(oc, dict):
        return oc
    if isinstance(oc, list):
        return {x if isinstance(x, str) else x.get("name", "?"): None for x in oc}
    return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--schema", default=None)
    args = ap.parse_args()
    case = load_json(args.case) if os.path.isfile(args.case) else {}
    case_id = case.get("case_id") or case.get("id") or "unknown"
    contract = extract_contract(case)
    if not contract and args.schema and os.path.isfile(args.schema):
        contract = load_json(args.schema)
    if not contract:
        contract = dict(DEFAULT_CONTRACT)
    null_reasons = {k: "Step 1 scaffold; to be filled by a later step" for k in contract}
    result = {"case_id": case_id, "status": "running",
              "sources": [], "uncertainty": [], "change_records": [],
              "null_reasons": null_reasons}
    for k in contract:
        result[k] = None
    os.makedirs(args.output, exist_ok=True)
    out_path = os.path.join(args.output, "result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": "ok", "result": out_path,
                      "case_id": case_id, "contract_fields": len(contract)},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
