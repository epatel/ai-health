"""Release aihealth in two steps.

.venv/bin/python scripts/release.py prepare X.Y.Z
    Needs a `## X.Y.Z (YYYY-MM-DD)` section in CHANGELOG.md. Sets the
    version in src/aihealth/__init__.py and the `@vX.Y.Z` / `git checkout
    vX.Y.Z` pins in the install docs. Commit the result yourself.

.venv/bin/python scripts/release.py publish X.Y.Z [--dry-run]
    On a clean, committed main at version X.Y.Z: tags vX.Y.Z, pushes main
    and the tag together, and creates the GitHub release from the
    CHANGELOG section (scripts/release_notes.py).
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import release_notes

ROOT = Path(__file__).resolve().parent.parent
INIT = Path("src/aihealth/__init__.py")
PINNED_DOCS = ("README.md", "AGENT-INSTALL.md", "BADGE.md")
COMMANDS = ("prepare", "publish")
_VERSION_LINE = re.compile(r'^__version__ = "(\d+\.\d+\.\d+)"$', re.MULTILINE)
_SEMVER = re.compile(r"\d+\.\d+\.\d+")


class ReleaseError(Exception):
    """A check failed: the message says what to fix."""


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def repin(text: str, old: str, new: str) -> tuple[str, int]:
    """Move `@vOLD` and `git checkout vOLD` to NEW; return the text and the count."""
    pattern = re.compile(rf"(@v|git checkout v){re.escape(old)}\b")
    return pattern.subn(rf"\g<1>{new}", text)


@dataclass(frozen=True)
class Release:
    """Version ``version`` of the checkout at ``root``."""

    root: Path
    version: str

    @property
    def tag(self) -> str:
        return f"v{self.version}"

    def read(self, rel: str | Path) -> str:
        return (self.root / rel).read_text(encoding="utf-8")

    def current_version(self) -> str:
        match = _VERSION_LINE.search(self.read(INIT))
        if not match:
            raise ReleaseError(f"no __version__ line in {INIT}")
        return match.group(1)

    def notes(self) -> str:
        try:
            return release_notes.notes(self.read("CHANGELOG.md"), self.version)
        except KeyError:
            raise ReleaseError(
                f"CHANGELOG.md has no `## {self.version} (YYYY-MM-DD)` section: write it first"
            ) from None

    def prepare(self) -> list[str]:
        """Bump the version and the doc pins; return the changed files."""
        old = self.current_version()
        if _key(self.version) <= _key(old):
            raise ReleaseError(f"{self.version} is not newer than the current version {old}")
        self.notes()
        init = self.root / INIT
        init.write_text(self.read(INIT).replace(f'"{old}"', f'"{self.version}"', 1), "utf-8")
        for doc in PINNED_DOCS:
            text, count = repin(self.read(doc), old, self.version)
            if not count:
                raise ReleaseError(f"{doc} pins no v{old}: fix it by hand, then run prepare again")
            (self.root / doc).write_text(text, encoding="utf-8")
        return [str(INIT), *PINNED_DOCS]

    def git(self, *args: str) -> str:
        result = subprocess.run(
            ["git", *args], cwd=self.root, capture_output=True, text=True, check=False
        )
        return result.stdout.strip() if result.returncode == 0 else ""

    def check_publishable(self) -> None:
        current = self.current_version()
        if current != self.version:
            raise ReleaseError(f"{INIT} says {current}: run prepare {self.version} first")
        if self.git("branch", "--show-current") != "main":
            raise ReleaseError("not on main")
        if self.git("status", "--porcelain"):
            raise ReleaseError("uncommitted changes: commit the release first")
        if self.git("tag", "-l", self.tag):
            raise ReleaseError(f"tag {self.tag} exists already")

    def publish_commands(self, notes_file: Path) -> list[list[str]]:
        title = f"aihealth {self.version}"
        return [
            ["git", "tag", self.tag],
            ["git", "push", "--atomic", "origin", "main", self.tag],
            [
                "gh",
                "release",
                "create",
                self.tag,
                "--verify-tag",
                "--title",
                title,
                "--notes-file",
                str(notes_file),
            ],
        ]

    def publish(self, dry_run: bool) -> None:
        self.check_publishable()
        notes = self.notes()
        with tempfile.TemporaryDirectory() as scratch:
            notes_file = Path(scratch) / "notes.md"
            notes_file.write_text(notes, encoding="utf-8")
            for cmd in self.publish_commands(notes_file):
                print("+", " ".join(cmd))
                if not dry_run:
                    subprocess.run(cmd, cwd=self.root, check=True)
        if dry_run:
            print(f"\n--dry-run: nothing tagged or pushed. Release notes:\n\n{notes}", end="")


def _usage_ok(args: list[str]) -> bool:
    return len(args) == 2 and args[0] in COMMANDS and bool(_SEMVER.fullmatch(args[1]))


def main(argv: list[str]) -> int:
    args = [a for a in argv if a != "--dry-run"]
    if not _usage_ok(args):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    release = Release(ROOT, args[1])
    try:
        if args[0] == "prepare":
            print(f"{release.version}: updated {', '.join(release.prepare())}")
            print(f"Next: make test, commit as 'Release {release.version}', then publish it")
        else:
            release.publish("--dry-run" in argv)
    except ReleaseError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
