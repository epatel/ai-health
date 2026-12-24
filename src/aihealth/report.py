"""Render scan and delta results as text (humans), markdown (agents) or json.

The markdown formats are written for an AI coding agent reading tool
output. They lead with the verdict, give `path:line` locations it can
open, put the fix hint next to each finding, and are capped so they don't
flood its context.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from aihealth.scoring import band

if TYPE_CHECKING:
    from aihealth.delta import Change, DeltaResult, FileDelta
    from aihealth.engine import ScanResult
    from aihealth.model import Suppression
    from aihealth.scoring import FileScore
    from aihealth.smells import Finding

FORMATS = ("text", "markdown", "json")
SCAN_FORMATS = (*FORMATS, "badge")  # badge: shields.io endpoint JSON, scan only

BADGE_COLORS = {"healthy": "brightgreen", "warning": "yellow", "alert": "red"}

# after the unknown `aihealth: disable=` names in every format
SUPPRESSION_HELP = "names as in [weights], comma-separated; a reason goes after ` -- `"


@dataclass(frozen=True)
class ReportOptions:
    top: int = 10  # files listed in scan output
    max_findings: int = 10  # findings listed in markdown
    verbose: bool = False  # text: list every finding / improvement
    functions: bool = False  # json scan: include per-function metrics


def render_scan(result: ScanResult, fmt: str, opts: ReportOptions | None = None) -> str:
    opts = opts or ReportOptions()
    if fmt == "badge":
        return badge_json(result.score)
    if fmt == "json":
        return json.dumps(result.to_dict(with_functions=opts.functions), indent=2)
    if fmt == "markdown":
        return scan_markdown(result, opts)
    return scan_text(result, opts)


def badge_json(score: float | None) -> str:
    """A shields.io endpoint badge (https://shields.io/badges/endpoint-badge):
    the score, coloured by band; grey when nothing was scored."""
    badge = {"schemaVersion": 1, "label": "code health", "message": "n/a", "color": "lightgrey"}
    if score is not None:
        badge.update(message=f"{score:.2f}", color=BADGE_COLORS[band(score)])
    return json.dumps(badge)


def render_delta(result: DeltaResult, fmt: str, opts: ReportOptions | None = None) -> str:
    opts = opts or ReportOptions()
    if fmt == "json":
        return json.dumps(result.to_dict(), indent=2)
    if fmt == "markdown":
        return delta_markdown(result, opts)
    return delta_text(result, opts)


def render_file(fs: FileScore, fmt: str, opts: ReportOptions | None = None) -> str:
    """One file's score and findings (`aihealth scan FILE`, MCP score_file)."""
    opts = opts or ReportOptions()
    if fmt == "badge":
        return badge_json(fs.score)
    if fmt == "json":
        return json.dumps(fs.to_dict(with_functions=opts.functions), indent=2)
    if fmt == "text":
        return file_text(fs, opts)
    out = [
        f"## {fs.path}: {_fmt_score(fs.score)}",
        "",
        f"{fs.loc} LoC, {len(fs.findings)} finding(s)",
    ]
    if fs.parse_errors:
        out.append(f"⚠ {fs.parse_errors} syntax error(s): score may be partial.")
    out += _unknown_markdown([(fs.path, s) for s in fs.unknown_suppressions])
    groups = _group_by_symbol(fs.findings)
    if not groups:
        return "\n".join([*out, "", "No code smells found."])
    shown = groups[: opts.max_findings]
    out += ["", *_numbered(shown, lambda f: f.label)]
    out += _more(len(groups), len(shown), "functions with findings")
    return "\n".join(out)


def render_history(scans: list[dict], fmt: str, db: str = "") -> str:
    """Saved scans, oldest first, with score change and config-change marks."""
    if fmt == "json":
        return json.dumps({"db": db, "scans": scans}, indent=2)
    if not scans:
        return f"no scans in {db}"
    out = [
        f"aihealth history ({db})",
        "",
        "    #  date              commit   score   Δ      files    LoC",
    ]
    prev = None
    for s in scans:
        out.append(_history_row(s, prev))
        prev = s
    return "\n".join(out)


def _history_row(s: dict, prev: dict | None) -> str:
    score = "  n/a" if s["score"] is None else f"{s['score']:5.2f}"
    commit = (s.get("git_commit") or "-")[:7]
    when = s["created_at"][:16].replace("T", " ")
    notes = _history_notes(s, prev)
    note = f"  ({', '.join(notes)})" if notes else ""
    change = _score_change(s, prev)
    return f"{s['id']:5}  {when}  {commit:7}  {score}  {change:6} {s['file_count']:6} {s['loc']:7}{note}"


def _score_change(s: dict, prev: dict | None) -> str:
    scores = [s["score"], prev["score"] if prev else None]
    if None in scores:
        return ""
    return f"{scores[0] - scores[1]:+.2f}"


def _history_notes(s: dict, prev: dict | None) -> list[str]:
    notes = []
    if s.get("git_dirty"):
        notes.append("uncommitted changes")
    if prev is not None and prev["config_hash"] != s["config_hash"]:
        notes.append("config changed")
    if changed_since(prev, s, "tool_version"):
        notes.append(f"aihealth changed: {s['tool_version']}")
    if changed_since(prev, s, "parser_versions"):
        notes.append(f"parsers changed: {s['parser_versions']}")
    return notes


def changed_since(prev: dict | None, s: dict, key: str) -> bool:
    """Did ``key`` (a version) change since ``prev``? Unknown (scans saved
    before it was recorded) counts as no change."""
    if prev is None:
        return False
    before, after = prev.get(key), s.get(key)
    return None not in (before, after) and before != after


# --- shared helpers -------------------------------------------------------------

_BACKTICKS = re.compile(r"`+")


def code(text: str) -> str:
    """``text`` as a markdown code span, also when it holds backticks: the
    fence is one backtick longer than the longest run inside (CommonMark).
    Names come from scanned code (a shell block is named by its first line)."""
    text = text.replace("\n", " ")
    fence = "`" * (max(map(len, _BACKTICKS.findall(text)), default=0) + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def cell(text: str) -> str:
    """``text`` safe in a table cell: a `|` would split it, even in code."""
    return text.replace("|", "\\|")


def _fmt_score(score: float | None) -> str:
    return "n/a" if score is None else f"{score:.2f} ({band(score)})"


def _band_counts(result: ScanResult) -> dict[str, int]:
    counts = {"healthy": 0, "warning": 0, "alert": 0}
    for f in result.files:
        counts[f.band] += 1
    return counts


def _by_penalty(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=lambda f: (-f.penalty, f.line))


def _symbol(f: Finding) -> str:
    return f" {code(f.symbol)}" if f.symbol else ""


def _more(total: int, shown: int, what: str) -> list[str]:
    return [f"_…and {total - shown} more {what}._"] if total > shown else []


# --- scan -----------------------------------------------------------------------------


def _worst_files(result: ScanResult, top: int):
    files = sorted(result.files, key=lambda f: (f.score, -f.loc))
    return [f for f in files if f.findings][:top]


def _finding_lines(findings: list[Finding], verbose: bool, indent: int) -> list[str]:
    """Text lines for findings, worst first; top 5 unless verbose."""
    ordered = _by_penalty(findings)
    shown = ordered if verbose else ordered[:5]
    pad = " " * indent
    out = [f"{pad}L{f.line:<5} {f.label}: {f.message}" for f in shown]
    if len(ordered) > len(shown):
        out.append(f"{pad}... {len(ordered) - len(shown)} more (use -v)")
    return out


def file_text(fs: FileScore, opts: ReportOptions) -> str:
    out = [
        f"aihealth scan {fs.path}",
        f"file score: {_fmt_score(fs.score)}  ({fs.loc} LoC, {len(fs.findings)} findings)",
    ]
    if fs.parse_errors:
        out.append(f"! {fs.parse_errors} syntax error(s): results may be partial")
    out += _unknown_text([(fs.path, s) for s in fs.unknown_suppressions], with_path=False)
    out += _finding_lines(fs.findings, opts.verbose, indent=2)
    return "\n".join(out)


def scan_text(result: ScanResult, opts: ReportOptions) -> str:
    counts = _band_counts(result)
    out = [
        f"aihealth scan {result.root}",
        (
            f"project score: {_fmt_score(result.score)}  "
            f"({len(result.files)} files, {result.loc} LoC, LoC-weighted)"
        ),
        f"files: {counts['healthy']} healthy, {counts['warning']} warning, {counts['alert']} alert",
    ]
    out += _unknown_text(_all_unknown(result.files))
    out += _not_scored(result.skipped)
    worst = _worst_files(result, opts.top)
    if not worst:
        return "\n".join([*out, "", "no code smells found"])
    out += ["", f"worst {len(worst)} files:"]
    for fs in worst:
        out += ["", f"  {fs.score:5.2f}  {fs.path}  ({fs.loc} LoC)"]
        out += _finding_lines(fs.findings, opts.verbose, indent=9)
    return "\n".join(out)


def scan_markdown(result: ScanResult, opts: ReportOptions) -> str:
    counts = _band_counts(result)
    out = [
        f"## Code health: {_fmt_score(result.score)}",
        "",
        (
            f"{len(result.files)} files · {result.loc} LoC · {counts['healthy']} healthy / "
            f"{counts['warning']} warning / {counts['alert']} alert "
            "(scores 1-10, LoC-weighted; healthy ≥ 9, alert < 4)"
        ),
    ]
    out += _unknown_markdown(_all_unknown(result.files))
    out += ["", *_not_scored(result.skipped)] if result.skipped else []
    worst = _worst_files(result, opts.top)
    if not worst:
        return "\n".join([*out, "", "No code smells found."])
    out += [
        "",
        "### Worst files",
        "",
        "| Score | File | LoC | Main issues |",
        "|---:|---|---:|---|",
    ]
    for fs in worst:
        labels = list(dict.fromkeys(f.label for f in _by_penalty(fs.findings)))
        issues = ", ".join(labels[:3]) + (", …" if len(labels) > 3 else "")
        out.append(f"| {fs.score:.2f} | {cell(code(fs.path))} | {fs.loc} | {issues} |")
    targets = _group_by_symbol([f for fs in result.files for f in fs.findings])
    shown = targets[: opts.max_findings]
    out += ["", "### Top refactoring targets", ""]
    out += _numbered(shown, lambda f: f.label)
    out += _more(len(targets), len(shown), "functions/files with findings (use --max-findings)")
    return "\n".join(out)


def _group_by_symbol(findings: list[Finding]) -> list[list[Finding]]:
    """One group per (file, symbol), most total penalty first; file-level
    findings (no symbol) stay one per group."""
    groups: dict[tuple, list[Finding]] = {}
    for f in findings:
        key = (f.path, f.symbol) if f.symbol else (f.path, f.smell, f.line)
        groups.setdefault(key, []).append(f)
    ordered = [_by_penalty(g) for g in groups.values()]
    return sorted(ordered, key=lambda g: (-sum(f.penalty for f in g), g[0].path, g[0].line))


def _numbered(groups: list[list[Finding]], label) -> list[str]:
    """Numbered entries: location, symbol, smells; messages; up to 3 distinct fix hints."""
    out = []
    for i, group in enumerate(groups, 1):
        top = group[0]
        line = min(f.line for f in group)
        labels = ", ".join(label(f) for f in group)
        out.append(f"{i}. **{top.path}:{line}**{_symbol(top)}: {labels}")
        out += [f"   - {f.message}" for f in group]
        hints = list(dict.fromkeys(f.hint for f in group))[:3]
        out += [f"   - Fix: {h}" for h in hints]
    return out


# --- delta ------------------------------------------------------------------------------

_HEAD_LABEL = {"worktree": "working tree", "index": "staged changes"}
_MARK = {
    "new": "+ new     ",
    "worsened": "↑ worse   ",
    "improved": "↓ better  ",
    "fixed": "✓ fixed   ",
}


def _compared(result: DeltaResult) -> str:
    head = _HEAD_LABEL.get(result.head, result.head)
    return f"{head} vs {result.base or '(empty repository)'}"


def _score_label(fd: FileDelta) -> str:
    if fd.score_before is None:
        return f"new file, {fd.score_after:.2f}"
    return f"{fd.score_before:.2f} → {fd.score_after:.2f} ({fd.score_delta:+.2f})"


def delta_text(result: DeltaResult, opts: ReportOptions) -> str:
    out = [f"aihealth delta: {_compared(result)}: {result.verdict.upper()}"]
    if not result.files:
        out.append(_nothing_scored(result).lower().rstrip("."))
    for fd in result.files:
        out += _file_delta_text(fd, opts.verbose)
    out += [f"! {CONFIG_CHANGED}"] if result.config_changed else []
    out += [f"  not scored: {path} ({reason})" for path, reason in result.skipped]
    return "\n".join(out)


def _nothing_scored(result: DeltaResult) -> str:
    return "No changed files were scored." if result.skipped else "No changed supported files."


def _skipped_note(result: DeltaResult) -> list[str]:
    """Changed files left out (too large, generated, excluded), so a missing
    file isn't mistaken for a clean one."""
    if not result.skipped:
        return []
    items = ", ".join(f"{code(path)} ({reason})" for path, reason in result.skipped)
    return ["", f"Not scored: {items}."]


def _file_delta_text(fd: FileDelta, verbose: bool) -> list[str]:
    rename = f" (from {fd.old_path})" if fd.status == "renamed" else ""
    out = ["", f"  {fd.verdict:9} {fd.path}{rename}  {_score_label(fd)}"]
    out += ["            " + line for line in _caveats_text(fd) + _after_notes(fd.after)]
    shown = fd.changes if verbose else fd.of_kind("new", "worsened")
    for ch in shown:
        out += _change_text(ch)
    hidden = len(fd.changes) - len(shown)
    if hidden:
        out.append(f"    ({hidden} improvement(s), -v to list)")
    return out


CONFIG_CHANGED = (
    ".aihealth.toml changed too: both sides are scored with the same config, "
    "so a loosened setting does not show here"
)


def _caveats_text(fd: FileDelta) -> list[str]:
    """Why a higher score isn't counted as an improvement."""
    out = []
    if fd.new_suppressions:
        names = ", ".join(fd.new_suppressions)
        out.append(f"! newly suppressed: {names} (not counted as fixed)")
    if fd.broke_syntax:
        out.append("! more syntax errors than before: improvements not counted")
    return out


def _caveats_markdown(result: DeltaResult) -> list[str]:
    out = []
    for fd in result.files:
        if fd.new_suppressions:
            names = ", ".join(code(s) for s in fd.new_suppressions)
            out += ["", f"⚠ Newly suppressed in {code(fd.path)}: {names} (not counted as fixed)."]
    broken = ", ".join(code(fd.path) for fd in result.files if fd.broke_syntax)
    if broken:
        out += ["", f"⚠ More syntax errors than before in {broken}: improvements not counted."]
    return out


def _config_note(result: DeltaResult) -> list[str]:
    return ["", f"⚠ {CONFIG_CHANGED}."] if result.config_changed else []


def _after_notes(after: FileScore | None) -> list[str]:
    """Syntax errors and unknown suppression names in a changed file."""
    if after is None:
        return []
    out = [f"! {after.parse_errors} syntax error(s): results may be partial"]
    out = out if after.parse_errors else []
    unknown = [(after.path, s) for s in after.unknown_suppressions]
    return out + _unknown_text(unknown, with_path=False)


def _was(ch: Change) -> str:
    return f" (was {ch.value_before:g})" if ch.kind in ("worsened", "improved") else ""


def _change_text(ch: Change) -> list[str]:
    f = ch.finding
    line = "" if ch.kind == "fixed" else f"L{f.line}"
    out = [f"    {_MARK[ch.kind]}{line:6} {f.label}: {f.message}{_was(ch)}"]
    if ch.kind in ("new", "worsened"):
        out.append(f"                     → {f.hint}")
    return out


SMALL_REGRESSIONS = (
    "**UNCHANGED**: only small regressions, below `[delta] min_regression`. "
    "Fix them if it is cheap."
)

_VERDICT_LINE = {
    "degraded": "**DEGRADED**: this change makes the code harder to maintain. "
    "Fix the issues below before finishing.",
    "improved": "**IMPROVED**: this change makes the code healthier.",
    "unchanged": "**UNCHANGED**: no code health regressions.",
}


def _verdict_line(result: DeltaResult) -> str:
    small = any(fd.of_kind("new", "worsened") for fd in result.files)
    return (
        SMALL_REGRESSIONS
        if result.verdict == "unchanged" and small
        else (_VERDICT_LINE[result.verdict])
    )


def delta_markdown(result: DeltaResult, opts: ReportOptions) -> str:
    out = [f"## Code health delta ({_compared(result)})", "", _verdict_line(result)]
    if not result.files:
        notes = _skipped_note(result) + _config_note(result)
        return "\n".join([*out, "", _nothing_scored(result), *notes])
    out += ["", "| File | Before | After | Δ | Verdict |", "|---|---:|---:|---:|---|"]
    out += [_delta_row(fd) for fd in result.files]
    out += _partial_parse_note(result)
    out += _caveats_markdown(result)
    out += _config_note(result)
    out += _unknown_markdown(_all_unknown([fd.after for fd in result.files if fd.after]))
    out += _skipped_note(result)
    failing = [fd for fd in result.files if fd.verdict == "degraded"]
    small = [fd for fd in result.files if fd.verdict != "degraded"]
    out += _regressions_section("Fix before finishing", failing, opts.max_findings)
    out += _regressions_section("Small regressions (not failing)", small, opts.max_findings)
    out += _improvements_section(result, opts.max_findings)
    return "\n".join(out)


def _regressions_section(title: str, files: list[FileDelta], limit: int) -> list[str]:
    bad = [ch for fd in files for ch in fd.of_kind("new", "worsened")]
    if not bad:
        return []
    bad.sort(key=lambda ch: (ch.kind != "new", -ch.finding.penalty))
    groups = _group_by_symbol([ch.finding for ch in bad])
    shown = groups[:limit]
    out = ["", f"### {title}", ""]
    out += _numbered(shown, _change_label(bad))
    return out + _more(len(groups), len(shown), "places with regressions (use --max-findings)")


def _improvements_section(result: DeltaResult, limit: int) -> list[str]:
    good = [ch for fd in result.files for ch in fd.of_kind("fixed", "improved")]
    if not good:
        return []
    shown = good[:limit]
    out = ["", "### Improvements", ""]
    out += [
        f"- {code(ch.finding.path)}{_symbol(ch.finding)}: {ch.kind} {ch.finding.label}"
        for ch in shown
    ]
    return out + _more(len(good), len(shown), "improvements")


def _delta_row(fd: FileDelta) -> str:
    before = "new" if fd.score_before is None else f"{fd.score_before:.2f}"
    delta = "" if fd.score_delta is None else f"{fd.score_delta:+.2f}"
    return f"| {cell(code(fd.path))} | {before} | {fd.score_after:.2f} | {delta} | {fd.verdict} |"


def _partial_parse_note(result: DeltaResult) -> list[str]:
    broken = [fd.path for fd in result.files if fd.after and fd.after.parse_errors]
    if not broken:
        return []
    names = ", ".join(code(p) for p in broken)
    return ["", f"⚠ Syntax errors in {names}: scores may be partial."]


def _change_label(changes: list[Change]):
    """Label function for a finding: 'Deep Nesting (new)' / '(worse, was 4)'."""
    by_finding = {id(ch.finding): ch for ch in changes}

    def label(f: Finding) -> str:
        ch = by_finding[id(f)]
        if ch.kind == "new":
            return f"{f.label} (new)"
        return f"{f.label} (worse, was {ch.value_before:g})"

    return label


def _all_unknown(files: list[FileScore]) -> list[tuple[str, Suppression]]:
    return [(fs.path, s) for fs in files for s in fs.unknown_suppressions]


def _unknown_text(items: list[tuple[str, Suppression]], with_path: bool = True) -> list[str]:
    """`! L12 "x because y" in aihealth: disable= is no smell, ignored`."""
    if not items:
        return []
    out = [
        f'! {f"{path}:" if with_path else "L"}{s.line} "{s.name}" in aihealth: disable= '
        "is no smell, ignored"
        for path, s in items
    ]
    return [*out, f"  ({SUPPRESSION_HELP})"]


def _unknown_markdown(items: list[tuple[str, Suppression]]) -> list[str]:
    """The same as a markdown note: a typo'd suppression switches nothing off."""
    if not items:
        return []
    names = ", ".join(f"{code(f'{path}:{s.line}')} {code(s.name)}" for path, s in items)
    note = f"⚠ Unknown names in `aihealth: disable=` switch nothing off: {names}"
    return ["", f"{note} ({SUPPRESSION_HELP})."]


def _not_scored(skipped: list[tuple[str, str]]) -> list[str]:
    """`not scored: 3 files (2 generated, 1 symlink outside the project)`;
    JSON lists each path."""
    if not skipped:
        return []
    reasons: dict[str, int] = {}
    for _, reason in skipped:
        reasons[reason] = reasons.get(reason, 0) + 1
    parts = ", ".join(f"{n} {reason}" for reason, n in reasons.items())
    return [f"not scored: {len(skipped)} file(s) ({parts}; --format json lists them)"]
