#!/usr/bin/env python3
"""Check the submission tree against the platform resource limits.

    python tests/audit.py [root]

Limits: <=50 UTF-8 text files, <=500 KB each, <=2 MB total, no symlinks,
no binary resources. Exit code 0 when every limit holds.
"""
import sys
from pathlib import Path

MAX_FILES, MAX_EACH, MAX_TOTAL = 50, 500 * 1024, 2 * 1024 * 1024
SKIP = {"__pycache__", ".git", ".pytest_cache"}
BIN = {".png", ".jpg", ".jpeg", ".pdf", ".pptx", ".docx", ".xlsx", ".zip", ".ttf"}


def main(argv):
    root = Path(argv[1] if len(argv) > 1 else Path(__file__).resolve().parent.parent)
    files, bad, total = [], [], 0
    for p in sorted(root.rglob("*")):
        if any(s in p.parts for s in SKIP) or not p.is_file():
            continue
        if p.is_symlink():
            bad.append(f"symlink: {p.relative_to(root)}")
            continue
        size = p.stat().st_size
        total += size
        rel = p.relative_to(root)
        files.append((rel, size))
        if p.suffix.lower() in BIN:
            bad.append(f"binary resource: {rel}")
        if size > MAX_EACH:
            bad.append(f">500KB: {rel} ({size} bytes)")
        try:
            data = p.read_bytes()
            data.decode("utf-8")
            if b"\x00" in data:
                bad.append(f"NUL byte: {rel}")
        except UnicodeDecodeError:
            bad.append(f"not UTF-8 text: {rel}")

    print(f"root   : {root}")
    print(f"files  : {len(files)} / {MAX_FILES}")
    print(f"total  : {total / 1024:.1f} KB / {MAX_TOTAL / 1024:.0f} KB")
    print(f"largest: {max(files, key=lambda x: x[1])[0] if files else '-'} "
          f"({max((s for _, s in files), default=0) / 1024:.1f} KB)")
    for rel, size in files:
        print(f"  {size:>7}  {rel}")
    if len(files) > MAX_FILES:
        bad.append(f"{len(files)} files > {MAX_FILES}")
    if total > MAX_TOTAL:
        bad.append(f"total {total} bytes > {MAX_TOTAL}")
    for b in bad:
        print(f"FAIL  {b}")
    print(f"\naudit: {'pass' if not bad else 'fail'} ({len(bad)} issue(s))")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
