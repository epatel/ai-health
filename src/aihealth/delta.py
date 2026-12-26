"""Delta mode: how does a change affect code health?

For each changed supported file, the *before* and *after* contents are
scored, then findings are
paired by (level, symbol, smell). Functions pair by qualname, so a rename
shows up as fixed-on-old-name plus new-on-new-name.

Duplication is looked for within each file, and between the changed files and
the files elsewhere in the project they may share code with (`copies.py`):
the before side against the project at the base, the after side against it now.

Per-file verdict:
- ``degraded``  the net regression (penalty of new and worsened smells minus
  that of fixed and improved ones) reaches ``delta.min_regression``; or, with
  no smell new or worse, the score dropped by more than ``delta.tolerance``
- ``improved``  score rose, or smells were fixed/reduced
- ``unchanged`` otherwise; smaller regressions are still listed
Two things never count as an improvement, since the code didn't get better:
- a smell hidden by a new `aihealth: disable=` comment: the before version is
  judged with the same smells off, and the suppression is reported
- anything in a file with more syntax errors than before: functions the
  parser lost take their smells with them
Overall: degraded if any file degraded, else improved if any improved.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from aihealth import gitutil
from aihealth.config import CONFIG_FILE, Config
from aihealth.copies import Versions, find_partners
from aihealth.duplication import Clone
from aihealth.engine import (
    find_clones,
    is_excluded,
    parse,
    score_module,
    skip_as_generated,
    too_large,
    without_smells,
)
from aihealth.gitutil import ChangedFile, Revisions
from aihealth.lang import is_supported, may_be_script
from aihealth.model import Module
from aihealth.scoring import FileScore, suppressions_json
from aihealth.smells import Finding

EPS = 1e-6
OUTSIDE = "symlink outside the project"
DEGRADED, IMPROVED, UNCHANGED = "degraded", "improved", "unchanged"


@dataclass
class Change:
    kind: str  # new | worsened | improved | fixed
    finding: Finding  # after-finding (before-finding for `fixed`)
    severity_before: float | None = None
    value_before: float | None = None

    @property
    def regression(self) -> float:
        """The penalty this change adds (negative: takes away), before the
        file's size and the per-symbol cap soften it."""
        penalty = self.finding.penalty
        if self.kind == "new":
            return penalty
        if self.kind == "fixed":
            return -penalty
        return penalty * (1 - (self.severity_before or 0.0) / self.finding.severity)

    def to_dict(self) -> dict:
        d = {"kind": self.kind, **self.finding.to_dict()}
        d["severity_before"] = self.severity_before
        d["value_before"] = self.value_before
        return d


@dataclass
class FileDelta:
    path: str
    old_path: str | None
    status: str  # added | modified | renamed | deleted
    before: FileScore | None
    after: FileScore | None
    changes: list[Change] = field(default_factory=list)
    verdict: str = UNCHANGED
    # `before` with the newly suppressed smells off: what `after` is judged by
    baseline: FileScore | None = None

    @property
    def new_suppressions(self) -> list[str]:
        """Smells an `aihealth: disable=` comment switches off only now."""
        return _new_suppressions(self.before, self.after)

    @property
    def broke_syntax(self) -> bool:
        """More syntax errors than before: gains may be functions the parser lost."""
        if self.before is None or self.after is None:
            return False
        return self.after.parse_errors > self.before.parse_errors

    @property
    def score_before(self) -> float | None:
        return self.before.score if self.before else None

    @property
    def score_after(self) -> float | None:
        return self.after.score if self.after else None

    @property
    def score_delta(self) -> float | None:
        if self.before is None or self.after is None:
            return None
        return round(self.after.score - self.before.score, 2)

    @property
    def judged_delta(self) -> float:
        """The score change the verdict is based on: `score_delta` without the
        effect of new suppressions."""
        if self.baseline is None or self.after is None:
            return 0.0
        return round(self.after.score - self.baseline.score, 2)

    @property
    def regression(self) -> float:
        """Net penalty added by all changes: what `delta.min_regression` limits."""
        return round(sum(c.regression for c in self.changes), 3)

    def of_kind(self, *kinds: str) -> list[Change]:
        return [c for c in self.changes if c.kind in kinds]

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "old_path": self.old_path,
            "status": self.status,
            "verdict": self.verdict,
            "score_before": self.score_before,
            "score_after": self.score_after,
            "score_delta": self.score_delta,
            "regression": self.regression,
            "parse_errors": self.after.parse_errors if self.after else 0,
            "new_suppressions": self.new_suppressions,
            "unknown_suppressions": suppressions_json(
                self.after.unknown_suppressions if self.after else []
            ),
            "changes": [c.to_dict() for c in self.changes],
        }


@dataclass
class DeltaResult:
    root: str
    base: str | None
    head: str  # "worktree" | "index" | rev
    files: list[FileDelta]
    skipped: list[tuple[str, str]] = field(default_factory=list)
    config_changed: bool = False  # `.aihealth.toml` is part of the change

    @property
    def verdict(self) -> str:
        verdicts = {f.verdict for f in self.files}
        if DEGRADED in verdicts:
            return DEGRADED
        if IMPROVED in verdicts:
            return IMPROVED
        return UNCHANGED

    def to_dict(self) -> dict:
        return {
            "root": self.root,
            "base": self.base,
            "head": self.head,
            "verdict": self.verdict,
            "config_changed": self.config_changed,
            "files": [f.to_dict() for f in self.files],
            "skipped": [{"path": p, "reason": r} for p, r in self.skipped],
        }


def _new_suppressions(before: FileScore | None, after: FileScore | None) -> list[str]:
    if after is None:
        return []
    return sorted(after.disabled - (before.disabled if before else set()))


def _key(f: Finding) -> tuple:
    return (f.level, f.symbol, f.smell)


_ORDER = {"new": 0, "worsened": 1, "improved": 2, "fixed": 3}


def _classify(prev: Finding | None, cur: Finding) -> Change | None:
    if prev is None:
        return Change("new", cur)
    if cur.severity > prev.severity + EPS:
        return Change("worsened", cur, prev.severity, prev.value)
    if cur.severity < prev.severity - EPS:
        return Change("improved", cur, prev.severity, prev.value)
    return None


def compare(before: FileScore | None, after: FileScore | None) -> list[Change]:
    """Pair findings and classify. Sorted most important first."""
    old = {_key(f): f for f in before.findings} if before else {}
    new = {_key(f): f for f in after.findings} if after else {}
    changes = [c for k, f in new.items() if (c := _classify(old.get(k), f)) is not None]
    changes += [Change("fixed", f, f.severity) for k, f in old.items() if k not in new]
    changes.sort(key=lambda c: (_ORDER[c.kind], -c.finding.penalty, c.finding.line))
    return changes


def file_verdict(fd: FileDelta, min_regression: float, tolerance: float) -> str:
    """See the module docstring. The regression is judged by penalty, not by
    score: in a big file a function that doubles hardly moves the score."""
    gained = fd.judged_delta > EPS and not fd.broke_syntax
    if fd.of_kind("new", "worsened"):
        if fd.regression >= min_regression - EPS:
            return DEGRADED
        return IMPROVED if gained and fd.regression < 0 else UNCHANGED
    if fd.judged_delta < -tolerance - EPS:
        return DEGRADED
    return IMPROVED if gained or fd.changes else UNCHANGED


def _baseline(
    before: FileScore | None, after: FileScore | None, config: Config
) -> FileScore | None:
    """``before`` with the smells off that ``after`` newly suppresses, so
    hiding one doesn't pass as fixing it."""
    hidden = set(_new_suppressions(before, after))
    return without_smells(before, hidden, config) if before and hidden else before


def _counted_changes(fd: FileDelta) -> list[Change]:
    """The changes since the baseline; no gains when the syntax got worse."""
    changes = compare(fd.baseline, fd.after)
    if fd.broke_syntax:
        return [c for c in changes if c.kind in ("new", "worsened")]
    return changes


@dataclass
class _Versions:
    """A changed file's content on both sides (None = absent)."""

    change: ChangedFile
    before: bytes | None
    after: bytes | None

    @property
    def before_path(self) -> str:
        """The old content is scored under the new path (same language) so
        findings, which carry the path, pair across a rename."""
        path, old_path = self.change.path, self.change.old_path
        if old_path and Path(old_path).suffix.lower() != Path(path).suffix.lower():
            return old_path
        return path


@dataclass
class _Side:
    """One side of the change: its files parsed, and the clones they are in."""

    modules: dict[str, Module]
    clones: list[Clone]

    def score(self, path: str, config: Config) -> FileScore | None:
        module = self.modules.get(path)
        return score_module(module, config, self.clones) if module else None


def _side(files: dict[str, bytes | None], partners: dict[str, bytes], config: Config) -> _Side:
    sources = {path: src for path, src in files.items() if src is not None}
    parsed = {path: parse(src, path, config) for path, src in (partners | sources).items()}
    modules = {path: module for path, module in parsed.items() if module is not None}
    return _Side(modules, _clones(list(modules.values()), config))


def _clones(modules: list[Module], config: Config) -> list[Clone]:
    if config.section("duplication")["cross_file"]:
        return find_clones(modules, config)
    return [clone for module in modules for clone in find_clones([module], config)]


def _judge(v: _Versions, before: _Side, after: _Side, config: Config) -> FileDelta:
    sb, sa = before.score(v.before_path, config), after.score(v.change.path, config)
    status = v.change.status if sb is not None else "added"
    fd = FileDelta(
        v.change.path, v.change.old_path, status, sb, sa, baseline=_baseline(sb, sa, config)
    )
    fd.changes = _counted_changes(fd)
    fd.verdict = file_verdict(fd, **config.section("delta"))
    return fd


def delta_for_contents(
    path: str, before: bytes | None, after: bytes | None, config: Config
) -> FileDelta:
    """Delta of one file on its own, given both contents (None = absent)."""
    return _delta_of(path, (before, after), {}, config)


def delta_in_project(project: Path, path: str, after: bytes, config: Config) -> FileDelta:
    """Delta of writing ``after`` to ``path``, with the code it shares with
    other files of the project on disk."""
    before = gitutil.read_file(project, gitutil.WORKTREE, path)
    partners = find_partners(project, gitutil.WORKTREE, {path: (before, after)}, config)
    return _delta_of(path, (before, after), partners, config)


def _delta_of(
    path: str, versions: Versions, partners: dict[str, bytes], config: Config
) -> FileDelta:
    before, after = versions
    change = ChangedFile("modified" if before is not None else "added", path, path)
    sides = [_side({path: content}, partners, config) for content in versions]
    return _judge(_Versions(change, before, after), *sides, config)


def _judge_all(
    root: Path, revs: Revisions, changed: list[_Versions], config: Config
) -> list[FileDelta]:
    """The deltas of all changed files, with the code they share with each
    other and with the rest of the project."""
    contents = {v.change.path: (v.before, v.after) for v in changed}
    partners = find_partners(root, revs.head, contents, config)
    base = _side({v.before_path: v.before for v in changed}, _at_base(root, revs, partners), config)
    head = _side({v.change.path: v.after for v in changed}, partners, config)
    return [_judge(v, base, head, config) for v in changed]


def _at_base(root: Path, revs: Revisions, partners: dict[str, bytes]) -> dict[str, bytes]:
    """The partners as they were at the base: one can be part of the change
    too, when the delta is limited to some paths."""
    if revs.base is None or not partners:
        return {}
    at_base = dict(partners)
    for ch in gitutil.changed_files(root, revs):
        if ch.path in at_base:
            old = gitutil.read_file(root, revs.base, ch.old_path) if ch.old_path else None
            del at_base[ch.path]
            if old is not None:
                at_base[ch.path] = old
    return at_base


def _resolve_revisions(root: Path, revs: Revisions) -> Revisions:
    """Check both revisions exist. A repository without commits has no HEAD:
    compare against nothing."""
    head_is_rev = revs.head not in (gitutil.WORKTREE, gitutil.INDEX)
    if head_is_rev and not gitutil.has_revision(root, revs.head):
        raise gitutil.GitError(f"unknown revision: {revs.head}")
    if revs.base is None or gitutil.has_revision(root, revs.base):
        return revs
    if revs.base != "HEAD":
        raise gitutil.GitError(f"unknown revision: {revs.base}")
    return Revisions(None, revs.head)


def _skip_reason(ch: ChangedFile, config: Config) -> str | None:
    """Why a changed file is not scored ("" = silently ignored)."""
    if ch.status == "deleted":
        return ""  # removing code never degrades health
    if not is_supported(ch.path) and not may_be_script(ch.path):
        return ""  # extensionless files are checked by content in _read
    if is_excluded(ch.path, config.excludes):
        return "excluded"
    return None


def _read(root: Path, ch: ChangedFile, revs: Revisions, config: Config) -> _Versions | str:
    """The file's content on both sides, or why it is skipped."""
    reason = _precheck(root, ch, revs, config)
    if reason is not None:
        return reason
    after = gitutil.read_file(root, revs.head, ch.path)
    if after is None:
        return "unreadable"
    if skip_as_generated(after, config):
        return "generated"
    before = gitutil.read_file(root, revs.base, ch.old_path) if _has_before(ch, revs) else None
    return _Versions(ch, before, after)


def _not_a_script(root: Path, ch: ChangedFile, revs: Revisions) -> bool:
    """Extensionless, and its first bytes hold no shell shebang."""
    head = gitutil.read_head(root, revs.head, ch.path) if may_be_script(ch.path) else None
    return head is not None and not is_supported(ch.path, head)


def _has_before(ch: ChangedFile, revs: Revisions) -> bool:
    return revs.base is not None and bool(ch.old_path)


def _precheck(root: Path, ch: ChangedFile, revs: Revisions, config: Config) -> str | None:
    """Why the file is skipped, decided before reading it in full: from its
    size (either version) and, for an extensionless file, its first bytes."""
    if revs.head is gitutil.WORKTREE and not gitutil.within_root(root, ch.path):
        return OUTSIDE
    size = gitutil.file_size(root, revs.head, ch.path)
    if size is None:
        return "unreadable"
    if _not_a_script(root, ch, revs):
        return ""  # an extensionless file without a shell shebang
    before = gitutil.file_size(root, revs.base, ch.old_path) if _has_before(ch, revs) else None
    return too_large(max(size, before or 0), config)


def run_delta(
    repo: str | Path,
    config: Config,
    revs: Revisions | None = None,
    paths: list[str] | None = None,
) -> DeltaResult:
    """Delta of every changed supported file between ``revs.base`` and ``revs.head``."""
    root = gitutil.repo_root(repo)
    revs = _resolve_revisions(root, revs or Revisions())
    rel_paths = [_rel(root, p) for p in paths] if paths else None
    result = DeltaResult(str(root), revs.base, revs.head_label, [])
    result.config_changed = bool(gitutil.changed_files(root, revs, [CONFIG_FILE]))
    changed: list[_Versions] = []
    for ch in gitutil.changed_files(root, revs, rel_paths):
        reason = _skip_reason(ch, config)
        outcome = _read(root, ch, revs, config) if reason is None else reason
        if isinstance(outcome, _Versions):
            changed.append(outcome)
        elif outcome:
            result.skipped.append((ch.path, outcome))
    result.files = _judge_all(root, revs, changed, config)
    result.files.sort(key=lambda f: ({DEGRADED: 0, IMPROVED: 1}.get(f.verdict, 2), f.path))
    return result


def _rel(root: Path, p: str) -> str:
    path = Path(p)
    if not path.is_absolute():
        path = Path.cwd() / path
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return p
