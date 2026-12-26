"""Finds the project files a change may have copied from (or into).

Delta sees only the changed files, and parsing the whole project after every
edit would be too slow. So the lines a change adds or removes are looked up in
the text of all other files: a file where several of them stand close together
is a possible partner, and only those are parsed for the clone detector
(`duplication.py`), which decides.

Lines are compared as text, so a copy whose every line has another literal or
name is not found here, though a scan may report it.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from aihealth.config import Config
from aihealth.engine import project_sources, skip_as_generated

# shorter lines (`}`, `else:`, `return x`) stand close together everywhere
_MIN_LINE = 8
_MAX_PARTNERS = 20  # the best matches; bounds parsing when boilerplate changes

Versions = tuple[bytes | None, bytes | None]  # a file's content before and after


def changed_lines(versions: Iterable[Versions]) -> set[bytes]:
    """The telling lines, stripped, that are in only one version of a file."""
    changed: set[bytes] = set()
    for before, after in versions:
        changed |= _lines(before) ^ _lines(after)
    return changed


def find_partners(
    root: Path, rev: str | None, versions: dict[str, Versions], config: Config
) -> dict[str, bytes]:
    """Path -> content at ``rev`` of the files, other than those in
    ``versions``, that hold a run of the changed lines."""
    dup = config.section("duplication")
    if not dup["cross_file"] or not config.weight_anywhere("code_duplication"):
        return {}
    search = _Search(
        changed_lines(versions.values()), 2 * dup["min_lines"], max(2, dup["min_lines"] // 2)
    )
    if len(search.wanted) < search.min_hits:
        return {}  # a small edit: nothing to look for, no file is read
    found = []
    for path, source in project_sources(root, rev, config):
        if path in versions:
            continue
        hits = search.best(source)
        if hits and not skip_as_generated(source, config):
            found.append((-hits, path, source))
    return {path: source for _, path, source in sorted(found)[:_MAX_PARTNERS]}


def _lines(source: bytes | None) -> set[bytes]:
    return {s for s in _stripped(source or b"") if len(s) >= _MIN_LINE}


def _stripped(source: bytes) -> Iterator[bytes]:
    return map(bytes.strip, source.splitlines())


@dataclass(frozen=True)
class _Search:
    """Looks for ``min_hits`` different ``wanted`` lines within ``window`` lines."""

    wanted: set[bytes]
    window: int
    min_hits: int

    def best(self, source: bytes) -> int:
        """The most hits in one window of ``source``; 0 below ``min_hits``."""
        if len(self.wanted.intersection(_stripped(source))) < self.min_hits:
            return 0  # nearly every file: decided without a Python loop
        hits = [(n, line) for n, line in enumerate(_stripped(source)) if line in self.wanted]
        best = max(self._from(hits[i : i + self.window]) for i in range(len(hits)))
        return best if best >= self.min_hits else 0

    def _from(self, hits: list[tuple[int, bytes]]) -> int:
        """Different lines among the ``hits`` in the window the first one opens."""
        end = hits[0][0] + self.window
        return len({line for n, line in hits if n < end})
