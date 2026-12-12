#!/usr/bin/env python3
"""Scaffold a minimal honest result.json from /input/case.json.

Reads case_id and output_contract (dict, list of strings/{name}, or absent),
then writes a result.json with every contract field mirrored and set to null,
plus null_reasons and status="running". Later steps only strengthen fields,
never delete them. If this script cannot run, the Agent writes the same
scaffold by hand — the guarantee must not depend on the script.

Default contract (paper-to-PPT task): editable_deck, page_evidence_map,
render_record, sources.

Exit codes: 0 ok, 1 could not read case, 2 usage.
"""
import argparse
import json
import sys
from pathlib import Path

DEFAULT_CONTRACT = ["editable_deck", "page_evidence_map", "render_record",
                    "report_plan", "qna", "sources"]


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
    ap.add_argument("--case", required=True)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    args = ap.parse_args(argv)

    try:
        case = json.loads(Path(args.case).read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: cannot read case {args.case}: {exc}", file=sys.stderr)
        return 1

    case_id = case.get("case_id") or case.get("id") or Path(args.case).stem
    fields = contract_fields(case.get("output_contract"))

    result = {
        "case_id": case_id,
        "status": "running",
    }
    null_reasons = {}
    for f in fields:
        result[f] = None
        null_reasons[f] = "pending: to be produced in a later step"
    # always expose the audience/goal plan, Q&A and sources even when the case
    # contract does not list them — they are core/required deliverables
    for extra in ("report_plan", "qna", "sources"):
        if extra not in result:
            result[extra] = None
            null_reasons[extra] = "pending: to be produced in a later step"
    # standard meta fields
    result["null_reasons"] = null_reasons
    result["uncertainty"] = []
    result["change_records"] = []

    Path(args.output).mkdir(parents=True, exist_ok=True)
    out = Path(args.output) / "result.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"scaffolded {out} with case_id={case_id!r} and {len(fields)} "
          f"contract fields")
    return 0


if __name__ == "__main__":
    sys.exit(main())
