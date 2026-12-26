"""Print the changelog text of the version in pyproject.toml. Run: python scripts/release_notes.py [tag]

With a tag it also fails unless the tag is "v" and that version, and the changelog gives it a date."""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def main(tag: str | None) -> int:
    version = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    changelog = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    entry = re.search(rf"^## {re.escape(version)} - (.+)\n([\s\S]*?)(?=^## |\Z)", changelog, re.MULTILINE)
    if entry is None:
        sys.exit(f"CHANGELOG.md has no heading for {version}")
    if tag is not None and tag != f"v{version}":
        sys.exit(f"The tag is {tag}, but pyproject.toml says {version}")
    if tag is not None and not re.fullmatch(r"\d{4}-\d\d-\d\d", entry[1]):
        sys.exit(f"CHANGELOG.md has no date for {version}")
    print(entry[2].strip())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
