"""A path's score at two revisions: `aihealth scan PATH --base REV [--head REV]`.

Both sides are scanned with the same (current) config, so only the code
differs. Unlike delta, which judges each changed file, this gates the whole
path: a regression spread thinly over many files, or a healthy file deleted,
lowers it too. The verdict is degraded when the score drops by more than
`[scan] max_drop`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from aihealth import gitutil
from aihealth.config import Config
from aihealth.delta import DEGRADED, IMPROVED, UNCHANGED
from aihealth.engine import ScanResult, scan
from aihealth.report import ReportOptions, cell, code
from aihealth.scoring import FileScore, band

_EPSILON = 1e-9  # scores are rounded to 2 decimals; compare them as such


@dataclass(frozen=True)
class FileChange:
    """A file added, removed, or scored differently between the two sides."""

    path: str
    before: FileScore | None
    after: FileScore | None

    @property
    def status(self) -> str:
        if self.before is None:
            return "added"
        return "removed" if self.after is None else "changed"

    def effect(self, reference: float) -> float:
        """Its pull on the LoC-weighted score, relative to ``reference``:
        negative when it lowers the score (a worse file, a new smelly file, a
        deleted healthy one)."""

        def pull(fs: FileScore | None) -> float:
            return (fs.score - reference) * fs.loc if fs else 0.0

        return pull(self.after) - pull(self.before)

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "status": self.status,
            "before": self.before.score if self.before else None,
            "after": self.after.score if self.after else None,
            "loc_before": self.before.loc if self.before else None,
            "loc_after": self.after.loc if self.after else None,
        }


@dataclass
class ScanComparison:
    base: ScanResult
    head: ScanResult
    base_rev: str
    head_label: str
    max_drop: float

    @property
    def difference(self) -> float | None:
        """Head score minus base score; None when one side scored nothing."""
        if self.base.score is None or self.head.score is None:
            return None
        return round(self.head.score - self.base.score, 2)

    @property
    def verdict(self) -> str:
        diff = self.difference
        if diff is not None and -diff > self.max_drop + _EPSILON:
            return DEGRADED
        return IMPROVED if diff is not None and diff > _EPSILON else UNCHANGED

    def changes(self) -> list[FileChange]:
        """Files added, removed or scored differently, those lowering the
        score most first."""
        before = {f.path: f for f in self.base.files}
        after = {f.path: f for f in self.head.files}
        pairs = [
            FileChange(path, before.get(path), after.get(path))
            for path in sorted(before.keys() | after.keys())
        ]
        changed = [c for c in pairs if _differs(c)]
        reference = self.base.score if self.base.score is not None else 10.0
        return sorted(changed, key=lambda c: c.effect(reference))

    def to_dict(self) -> dict:
        return {
            "root": self.head.root,
            "base": _side_dict(self.base, self.base_rev),
            "head": _side_dict(self.head, self.head_label),
            "difference": self.difference,
            "max_drop": self.max_drop,
            "verdict": self.verdict,
            "files": [c.to_dict() for c in self.changes()],
        }


def _differs(c: FileChange) -> bool:
    """Added, removed, or scored differently."""
    if c.before is None or c.after is None:
        return True
    return c.before.score != c.after.score


def _side_dict(result: ScanResult, rev: str) -> dict:
    score = result.score
    return {
        "rev": rev,
        "score": score,
        "band": band(score) if score is not None else None,
        "loc": result.loc,
        "file_count": len(result.files),
        "skipped": [{"path": p, "reason": r} for p, r in result.skipped],
    }


def compare(root: Path, config: Config, revs: gitutil.Revisions) -> ScanComparison:
    """Scan ``root`` at ``revs.base`` and at ``revs.head`` (a commit or the
    working tree), both with ``config``."""
    gitutil.repo_root(root)  # GitError outside a repository
    for rev in (revs.base, revs.head):
        if rev is not gitutil.WORKTREE and not gitutil.has_revision(root, rev):
            raise gitutil.GitError(f"unknown revision: {rev}")
    return ScanComparison(
        base=scan(root, config, revs.base),
        head=scan(root, config, revs.head),
        base_rev=revs.base,
        head_label=revs.head_label,
        max_drop=config.section("scan")["max_drop"],
    )


# --- rendering ------------------------------------------------------------------------


def render_comparison(cmp: ScanComparison, fmt: str, opts: ReportOptions | None = None) -> str:
    opts = opts or ReportOptions()
    if fmt == "json":
        return json.dumps(cmp.to_dict(), indent=2)
    if fmt == "markdown":
        return _markdown(cmp, opts)
    return _text(cmp, opts)


def _score(score: float | None) -> str:
    return "n/a" if score is None else f"{score:.2f}"


def _summary(cmp: ScanComparison) -> str:
    """`9.42 → 9.31 (-0.11), degraded`, or why there is nothing to compare."""
    scores = f"{_score(cmp.base.score)} → {_score(cmp.head.score)}"
    diff = cmp.difference
    if diff is None:
        side = "base" if cmp.base.score is None else "head"
        return f"{scores}, nothing scored at the {side}: no comparison"
    return f"{scores} ({diff:+.2f}), {cmp.verdict}"


def _sizes(cmp: ScanComparison) -> str:
    return (
        f"base {len(cmp.base.files)} files, {cmp.base.loc} LoC · "
        f"head {len(cmp.head.files)} files, {cmp.head.loc} LoC"
    )


def _file_scores(c: FileChange) -> tuple[str, str]:
    before = "new" if c.before is None else f"{c.before.score:.2f}"
    after = "removed" if c.after is None else f"{c.after.score:.2f}"
    return before, after


def _text(cmp: ScanComparison, opts: ReportOptions) -> str:
    out = [
        f"aihealth scan {cmp.head.root} ({cmp.base_rev} → {cmp.head_label})",
        f"score: {_summary(cmp)}  (allowed drop {cmp.max_drop:g}, [scan] max_drop)",
        _sizes(cmp),
    ]
    changes = cmp.changes()
    if not changes:
        return "\n".join([*out, "", "no file scored differently"])
    shown = changes if opts.verbose else changes[: opts.top]
    out += ["", "changed files (lowering the score most first):"]
    for c in shown:
        before, after = _file_scores(c)
        out.append(f"  {before:>5} → {after:<7}  {c.path}")
    if len(changes) > len(shown):
        out.append(f"  ... {len(changes) - len(shown)} more (use -v)")
    return "\n".join(out)


def _markdown(cmp: ScanComparison, opts: ReportOptions) -> str:
    out = [
        f"## Code health of {code(cmp.head.root)}: {_summary(cmp)}",
        "",
        (
            f"{code(cmp.base_rev)} → {cmp.head_label} · allowed drop {cmp.max_drop:g} "
            f"(`[scan] max_drop`) · {_sizes(cmp)}"
        ),
    ]
    if cmp.verdict == DEGRADED:
        out += [
            "",
            f"Run `aihealth delta --base {cmp.base_rev}` for the new or worse smells per file.",
        ]
    changes = cmp.changes()
    if not changes:
        return "\n".join([*out, "", "No file scored differently."])
    shown = changes[: opts.max_findings]
    out += ["", "| File | Before | After |", "|---|---|---|"]
    for c in shown:
        before, after = _file_scores(c)
        out.append(f"| {cell(code(c.path))} | {before} | {after} |")
    if len(changes) > len(shown):
        out += ["", f"_…and {len(changes) - len(shown)} more changed files._"]
    return "\n".join(out)
