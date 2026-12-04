"""Print a version's CHANGELOG.md section as GitHub release notes.

    .venv/bin/python scripts/release_notes.py 0.8.1 > notes.md
    gh release create v0.8.1 --verify-tag --title "aihealth 0.8.1" --notes-file notes.md

GitHub renders every line break in release notes, so wrapped paragraphs
and list items are joined into one line each; relative links point to the
file at the tag; an install line is added.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = "https://github.com/epatel/ai-health"
CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
_SECTION = re.compile(r"^## (\d+\.\d+\.\d+) \(([\d-]+)\)\n", re.MULTILINE)
_RELATIVE_LINK = re.compile(r"\]\((?!https?:|#)([^)]+)\)")
_BLOCK_START = re.compile(r"^\s*([-*+] |\d+\. |>|#|\||```)")


def section(text: str, version: str) -> tuple[str, str]:
    """(date, body) of ``version``'s section; KeyError if there is none."""
    parts = _SECTION.split(text)
    for i in range(1, len(parts), 3):
        if parts[i] == version:
            return parts[i + 1], parts[i + 2].strip()
    raise KeyError(version)


def _continues(line: str, previous: str | None) -> bool:
    """A wrapped line that belongs to the paragraph or item above it."""
    if not previous or not previous.strip():
        return False
    if previous.lstrip().startswith("```"):
        return False
    return bool(line.strip()) and not _BLOCK_START.match(line)


def unwrap(body: str) -> str:
    out: list[str] = []
    fence = False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
        if not fence and _continues(line, out[-1] if out else None):
            out[-1] = f"{out[-1].rstrip()} {line.strip()}"
        else:
            out.append(line)
    return "\n".join(out)


def notes(text: str, version: str) -> str:
    date, body = section(text, version)
    body = _RELATIVE_LINK.sub(lambda m: f"]({REPO}/blob/v{version}/{m.group(1)})", body)
    install = f'uv tool install "git+{REPO}@v{version}"'
    return f"{unwrap(body)}\n\nReleased {date}. Install: `{install}`\n"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        print(notes(CHANGELOG.read_text(encoding="utf-8"), argv[0]), end="")
    except KeyError:
        print(f"no section for {argv[0]} in {CHANGELOG.name}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
