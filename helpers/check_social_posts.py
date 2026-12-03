from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

FACEBOOK_RANGE = (1800, 2200)
THREADS_LIMIT = 500


def extract_draft(path: Path) -> str | None:
    """Return text between '## Draft' and the next '## ' section (or EOF)."""
    text = path.read_text(encoding="utf-8")
    match = re.search(r"^## Draft\s*\n(.*?)(?=^## |\Z)", text, flags=re.M | re.S)
    if not match:
        return None
    return match.group(1).strip()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check social post drafts: filled and within length targets"
    )
    parser.add_argument("--edit-dir", type=Path, required=True, help="Edit directory")
    args = parser.parse_args()

    edit_dir = args.edit_dir.resolve()
    failures: list[str] = []
    notes: list[str] = []

    for filename in ("facebook_post.md", "threads_post.md"):
        path = edit_dir / filename
        if not path.exists():
            failures.append(f"{filename}: missing (run helpers/init_deliverables.py first)")
            continue
        draft = extract_draft(path)
        if draft is None:
            failures.append(f"{filename}: no '## Draft' section")
            continue
        if not draft or "TODO" in draft:
            failures.append(f"{filename}: draft not filled")
            continue
        count = len(draft)  # every character counts: spaces, punctuation, line breaks
        if filename == "threads_post.md":
            if count > THREADS_LIMIT:
                failures.append(f"{filename}: {count} chars > {THREADS_LIMIT} hard limit")
            else:
                notes.append(f"{filename}: {count} chars (<= {THREADS_LIMIT}) OK")
        else:
            lo, hi = FACEBOOK_RANGE
            status = "OK" if lo <= count <= hi else f"WARN outside {lo}-{hi} target"
            notes.append(f"{filename}: {count} chars ({status})")

    for note in notes:
        print(note)
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
