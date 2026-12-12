#!/usr/bin/env python3
"""Validate result.json against the case contract before finalizing.

Checks that:
  - case_id matches the case
  - every output_contract field (or default contract) is present (may be null
    but must have a null_reasons entry when null)
  - required meta fields exist
  - referenced artifact paths exist when non-null

Exit codes: 0 pass, 1 problems found, 2 usage/read error.
"""
import argparse
import json
import sys
from pathlib import Path

REQUIRED_META = {"case_id", "status", "null_reasons", "uncertainty", "change_records"}
VALID_STATUS = {"running", "complete", "partial", "failed_input", "failed_render"}
DEFAULT_CONTRACT = ["editable_source", "exported_artifacts", "rendered_preview",
                    "entity_relation_table", "verification_report", "sources"]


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

    # referenced paths
    for key in ("editable_source", "rendered_preview", "exported_artifacts"):
        val = result.get(key)
        if key == "exported_artifacts" and isinstance(val, list):
            for item in val:
                if isinstance(item, dict) and item.get("path"):
                    if not Path(item["path"]).exists():
                        problems.append(f"artifact not found: {item['path']}")
        elif isinstance(val, str) and val and not val.startswith("{"):
            if not Path(val).exists():
                problems.append(f"path not found: {val}")

    for p in problems:
        print(f"ERROR {p}")
    if not problems:
        print(f"result.json valid: status={result.get('status')!r} "
              f"fields={list(result.keys())}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
