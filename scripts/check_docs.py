"""Check the links in the docs. Run: python scripts/check_docs.py

- Every relative link and image in the Markdown docs points at a file that exists.
- Every #anchor points at a heading in the target file.
Exits 1 and lists the problems if there are any. Uses only the standard library."""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def slug(heading: str) -> str:
    """GitHub's anchor for a heading: lower case, punctuation dropped, spaces to hyphens."""
    text = re.sub(r"`|\*|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", heading.strip().lower())
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(path: Path) -> set[str]:
    text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    return {slug(h) for h in re.findall(r"^#{1,6}\s+(.*)$", text, re.MULTILINE)}


def main() -> int:
    problems: list[str] = []
    files = sorted([*REPO.glob("*.md"), *REPO.glob("docs/**/*.md")])
    for doc in files:
        rel = doc.relative_to(REPO).as_posix()
        prose = re.sub(r"```.*?```", "", doc.read_text(encoding="utf-8"), flags=re.DOTALL)
        targets = re.findall(r"\]\(([^)\s]+)\)", prose) + re.findall(r'(?:src|href)="([^"]+)"', prose)
        for target in targets:
            if re.match(r"[a-z]+:", target):      # http:, https:, mailto:
                continue
            path_part, _, anchor = target.partition("#")
            dest = (doc.parent / path_part).resolve() if path_part else doc
            if not dest.exists():
                problems.append(f"{rel}: link to a missing file: {target}")
            elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
                problems.append(f"{rel}: no heading for the anchor in: {target}")
    for line in problems:
        print(line)
    print(f"checked {len(files)} files: {len(problems)} problem{'s' if len(problems) != 1 else ''}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
