#!/usr/bin/env python3
"""Validate result.json against the case contract before finalizing.

Checks that:
  - case_id matches the case
  - every output_contract field (or default contract) is present (may be null
    but must have a null_reasons entry when null)
  - required meta fields exist
  - referenced artifact paths exist when non-null (walk known container fields)

Exit codes: 0 pass, 1 problems found, 2 usage/read error.
"""
import argparse
import json
import sys
from pathlib import Path

REQUIRED_META = {"case_id", "status", "null_reasons", "uncertainty",
                 "change_records"}
VALID_STATUS = {"running", "complete", "partial", "failed_input",
                "failed_render"}
DEFAULT_CONTRACT = ["editable_deck", "page_evidence_map", "render_record",
                    "report_plan", "qna", "sources"]

# container fields that may hold file paths to verify
PATH_KEYS = ("file", "path", "source", "preview_pdf", "preview_png", "pptx",
             "pdf", "png")


def contract_fields(contract):
    if isinstance(contract, dict):
        return list(contract.keys())
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict) and item.get("name"):
                fields.append(item["name"])
        return fields
    return list(DEFAULT_CONTRACT)


def _collect_paths(node, out, _depth=0):
    """Collect string values under path-like keys, recursively, bounded depth."""
    if _depth > 6:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, str) and k in PATH_KEYS and v and not v.startswith("{"):
                out.append(v)
            elif isinstance(v, (dict, list)):
                _collect_paths(v, out, _depth + 1)
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, str) and item and not item.startswith("{"):
                # a bare string in a list is only a path if it looks like one
                if item.endswith((".pptx", ".pdf", ".png", ".jpg", ".svg", ".json")):
                    out.append(item)
            elif isinstance(item, (dict, list)):
                _collect_paths(item, out, _depth + 1)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", required=True)
    args = ap.parse_args(argv)

    try:
        result = json.loads(Path(args.result).read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read result {args.result}: {exc}", file=sys.stderr)
        return 2
    try:
        case = json.loads(Path(args.case).read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read case {args.case}: {exc}", file=sys.stderr)
        return 2

    problems = []
    case_id = case.get("case_id") or case.get("id") or Path(args.case).stem
    if result.get("case_id") != case_id:
        problems.append(f"case_id mismatch: {result.get('case_id')!r} != {case_id!r}")
    if result.get("status") not in VALID_STATUS:
        problems.append(f"invalid status: {result.get('status')!r}")

    for f in REQUIRED_META:
        if f not in result:
            problems.append(f"missing meta field: {f}")

    fields = contract_fields(case.get("output_contract"))
    for f in fields:
        if f not in result:
            problems.append(f"missing contract field: {f}")
        elif result[f] is None:
            if "null_reasons" not in result or f not in result["null_reasons"]:
                problems.append(f"field {f} is null but has no null_reasons entry")

    # referenced paths (skip for running scaffold, which has everything null)
    if result.get("status") != "running":
        for key in fields:
            val = result.get(key)
            if isinstance(val, (dict, list)):
                _collect_paths(val, problems_walk := [])
                for p in problems_walk:
                    if not Path(p).exists():
                        problems.append(f"artifact not found: {p}")

    for p in problems:
        print(f"ERROR {p}")
    if not problems:
        print(f"result.json valid: status={result.get('status')!r} "
              f"fields={list(result.keys())}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
