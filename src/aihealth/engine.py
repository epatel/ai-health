"""Engine facade: score sources, files, and whole trees.

Everything user-facing (CLI, MCP, dashboard, delta) goes through here.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from aihealth import gitutil
from aihealth.config import Config
from aihealth.duplication import Clone, DuplicationIndex
from aihealth.lang import adapter_for, file_head, is_supported, may_be_script
from aihealth.lang.base import is_generated
from aihealth.metrics import function_metrics
from aihealth.model import Module
from aihealth.overrides import path_matches
from aihealth.scoring import FileScore, ScoreParams, file_score, project_score
from aihealth.smells import Detector, unknown_suppressions


def score_module(module: Module, config: Config, clones=None) -> FileScore:
    config = config.for_path(module.path)
    adapter = adapter_for(module.path, config, module.source)
    metrics = [function_metrics(fn, adapter) for fn in module.all_functions()]
    detector = Detector(module, adapter, config)
    findings = detector.detect(metrics, clones)
    return FileScore(
        path=module.path,
        language=module.language,
        loc=module.loc,
        score=file_score(findings, module.loc, score_params(config)),
        findings=findings,
        functions=metrics,
        parse_errors=module.error_count,
        unknown_suppressions=unknown_suppressions(module, adapter),
        disabled=detector.disabled,
    )


def score_params(config: Config) -> ScoreParams:
    return ScoreParams(**config.section("score"))


def without_smells(fs: FileScore, smells: set[str], config: Config) -> FileScore:
    """The file as if an `aihealth: disable=` comment named ``smells`` too."""
    findings = [f for f in fs.findings if f.smell not in smells]
    score = file_score(findings, fs.loc, score_params(config.for_path(fs.path)))
    return replace(fs, findings=findings, score=score, disabled=fs.disabled | smells)


def parse(source: bytes, path: str, config: Config) -> Module | None:
    adapter = adapter_for(path, config, source)
    return adapter.parse(source, path) if adapter else None


def score_source(source: bytes, path: str, config: Config | None = None) -> FileScore | None:
    """Score one file's content in isolation (duplication within the file only)."""
    config = config or Config()
    module = parse(source, path, config)
    if module is None:
        return None
    return score_module(module, config, find_clones([module], config))


def find_clones(modules: list[Module], config: Config) -> list[Clone]:
    """The clones within and across ``modules``."""
    dup = config.section("duplication")
    if not config.weight_anywhere("code_duplication"):
        return []
    index = DuplicationIndex(dup["min_tokens"], dup["min_lines"], dup["normalize"])
    for m in modules:
        index.add(m, adapter_for(m.path, config, m.source))
    return index.clones()


# --- paths -------------------------------------------------------------------


def project_root(path: Path) -> Path:
    """Git work tree root containing ``path``, else the directory itself (or
    the file's directory). Config (`.aihealth.toml`) is read from here."""
    directory = path if path.is_dir() else path.parent
    try:
        return gitutil.repo_root(directory)
    except gitutil.GitError:
        return directory


def project_path(path: str | Path) -> tuple[Path, str]:
    """(project root, path relative to it) for a file anywhere on disk."""
    absolute = Path(path).expanduser().resolve()
    root = project_root(absolute)
    try:
        return root, absolute.relative_to(root).as_posix()
    except ValueError:
        return root, absolute.name


# --- tree scan ----------------------------------------------------------------


def is_excluded(rel_path: str, patterns: Iterable[str]) -> bool:
    """See `config.path_matches`."""
    return path_matches(rel_path, patterns)


def too_large(size: int, config: Config) -> str | None:
    """Why a file of ``size`` bytes isn't scored, or None. `scan.max_file_kb`
    bounds parse time in scan, delta, the hooks and the MCP tools."""
    limit_kb = config.section("scan")["max_file_kb"]
    if size <= limit_kb * 1024:
        return None
    return f"over scan.max_file_kb: {-(-size // 1024)} KB > {limit_kb} KB"


def skip_as_generated(source: bytes, config: Config) -> bool:
    """A generated file (see `is_generated`), unless `scan.skip_generated`
    is off."""
    return config.section("scan")["skip_generated"] and is_generated(source)


def discover(root: Path, config: Config) -> list[str]:
    """Supported source files under root (relative posix paths), honouring
    .gitignore when root is inside a git work tree, plus config excludes."""
    return _discover(root, config)[0]


def _discover(root: Path, config: Config) -> tuple[list[str], list[str]]:
    """(files to score, supported-looking symlinks pointing out of root):
    those are never read, only reported."""
    files = _candidates(root, config)
    inside = [rel for rel in files if gitutil.within_root(root, rel)]
    outside = sorted(set(files) - set(inside))
    wanted = sorted(rel for rel in inside if _wanted(root, rel, config))
    return wanted, [rel for rel in outside if is_supported(rel)]


def _candidates(root: Path, config: Config) -> list[str]:
    """Every file under root (git's list, or a walk), virtual environments
    left out with the default excludes."""
    files = _git_files(root)
    if files is None:
        files = _walk_files(root)
    venvs = _venv_dirs(files) if config.section("scan")["use_default_excludes"] else ()
    return [rel for rel in files if not rel.startswith(venvs)]


def _wanted(root: Path, rel: str, config: Config) -> bool:
    """A supported, not excluded, regular file of acceptable size."""
    head = file_head(root / rel) if may_be_script(rel) else None
    if not is_supported(rel, head) or is_excluded(rel, config.excludes):
        return False
    p = root / rel
    try:
        return p.is_file() and not too_large(p.stat().st_size, config)
    except OSError:
        return False


def _blob_candidates(entries: dict[str, gitutil.Blob], config: Config) -> list[str]:
    """The paths worth reading at a commit, virtual environments left out
    with the default excludes (as `_candidates` does on disk)."""
    use_default = config.section("scan")["use_default_excludes"]
    venvs = _venv_dirs(list(entries)) if use_default else ()
    wanted = (rel for rel, blob in entries.items() if _wanted_blob(rel, blob, config))
    return sorted(rel for rel in wanted if not rel.startswith(venvs))


_MAX_LINK_HOPS = 40  # like the kernel's limit on nested symlinks


def _follow_links(
    root: Path, entries: dict[str, gitutil.Blob]
) -> tuple[dict[str, gitutil.Blob], list[str]]:
    """Symlinks at a commit replaced by the file they lead to inside
    ``root``, as reading them on disk would (files, links leading out).
    Links to a folder or to nothing are dropped."""
    links = {rel: blob for rel, blob in entries.items() if blob.link}
    files = {rel: blob for rel, blob in entries.items() if not blob.link}
    targets = gitutil.read_blobs(root, list({blob.oid for blob in links.values()}))
    outside = []
    for rel in sorted(links):
        target = _link_end(rel, links, targets)
        if target is None:
            outside.append(rel)
        elif target in files:
            files[rel] = files[target]
    return files, outside


def _link_end(rel: str, links: dict[str, gitutil.Blob], targets: dict[str, bytes]) -> str | None:
    """The path a chain of symlinks starting at ``rel`` ends at, or None if it
    leaves the root. A loop ends at a link, which is no file, so it is
    dropped (Python 3.13+ drops it on disk too; older versions report it as
    outside)."""
    path: str | None = rel
    for _ in range(_MAX_LINK_HOPS):
        raw = targets.get(links[path].oid, b"").decode("utf-8", "replace")
        path = gitutil.link_target(path, raw)
        if path not in links:
            return path
    return path


def _wanted_blob(rel: str, blob: gitutil.Blob, config: Config) -> bool:
    """Like `_wanted` for a file at a commit; a script's shebang is checked
    once its content is read."""
    if not (is_supported(rel) or may_be_script(rel)):
        return False
    return not is_excluded(rel, config.excludes) and not too_large(blob.size, config)


def _venv_dirs(files: list[str]) -> tuple[str, ...]:
    """Folders holding a `pyvenv.cfg`: virtual environments, whatever their
    name (`.venv/` and `venv/` are excluded anyway). Their `bin/` holds
    generated scripts with Python shebangs."""
    return tuple(rel.removesuffix("pyvenv.cfg") for rel in files if rel.endswith("/pyvenv.cfg"))


def _git_files(root: Path) -> list[str] | None:
    """Files git knows about (tracked + untracked, honouring .gitignore), or
    None when git can't tell: not a work tree, or `root` itself is ignored
    (e.g. a dependency inside .venv the user explicitly asked to scan)."""
    ignored = subprocess.run(
        [*gitutil.GIT, "check-ignore", "-q", "."], cwd=root, capture_output=True, check=False
    )
    if ignored.returncode == 0:
        return None
    try:
        res = subprocess.run(
            [*gitutil.GIT, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return [p for p in res.stdout.decode("utf-8", "replace").split("\0") if p]


_SKIP_DIRS = {".git", ".hg", ".venv", "venv", "node_modules", ".dart_tool", "build", "__pycache__"}


def _walk_files(root: Path) -> list[str]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            out.append(Path(dirpath, name).relative_to(root).as_posix())
    return out


@dataclass
class ScanResult:
    root: str
    files: list[FileScore]
    skipped: list[tuple[str, str]]  # (path, reason)

    @property
    def score(self) -> float | None:
        return project_score(self.files)

    @property
    def loc(self) -> int:
        return sum(f.loc for f in self.files)

    def to_dict(self, with_functions: bool = False) -> dict:
        from aihealth.scoring import band

        score = self.score
        return {
            "root": self.root,
            "score": score,
            "band": band(score) if score is not None else None,
            "loc": self.loc,
            "file_count": len(self.files),
            "files": [
                f.to_dict(with_functions)
                for f in sorted(self.files, key=lambda f: (f.score, -f.loc))
            ],
            "skipped": [{"path": p, "reason": r} for p, r in self.skipped],
        }


def scan(root: str | Path, config: Config, rev: str | None = gitutil.WORKTREE) -> ScanResult:
    """Score the supported files under ``root``: on disk, or as committed at
    ``rev`` (tracked files only, scored with ``config`` all the same)."""
    root = Path(root).resolve()
    skipped: list[tuple[str, str]] = []
    sources = project_sources(root, rev, config, skipped)
    modules: list[Module] = []
    for rel, source in sources:
        if skip_as_generated(source, config):
            skipped.append((rel, "generated"))
            continue
        module = parse(source, rel, config)
        if module is not None:
            modules.append(module)
    cross = config.section("duplication")["cross_file"]
    if cross:
        clones = find_clones(modules, config)
        files = [score_module(m, config, clones) for m in modules]
    else:
        files = [score_module(m, config, find_clones([m], config)) for m in modules]
    return ScanResult(root=str(root), files=files, skipped=skipped)


def project_sources(
    root: Path,
    rev: str | None,
    config: Config,
    skipped: list[tuple[str, str]] | None = None,
) -> Iterator[tuple[str, bytes]]:
    """(path, content) of the files a scan of ``root`` reads: on disk, in the
    index, or at a commit. Files left out are added to ``skipped``."""
    skipped = [] if skipped is None else skipped
    if rev is gitutil.WORKTREE:
        return _worktree_sources(root, config, skipped)
    return _revision_sources(root, rev, config, skipped)


def _worktree_sources(
    root: Path, config: Config, skipped: list[tuple[str, str]]
) -> Iterator[tuple[str, bytes]]:
    """(path, content) of the files `discover` picks; unreadable files and
    symlinks out of the project go to ``skipped``."""
    wanted, outside = _discover(root, config)
    skipped.extend((rel, "symlink outside the project") for rel in outside)
    for rel in wanted:
        try:
            yield rel, (root / rel).read_bytes()
        except OSError as e:
            skipped.append((rel, str(e)))


def _revision_sources(
    root: Path, rev: str, config: Config, skipped: list[tuple[str, str]]
) -> Iterator[tuple[str, bytes]]:
    """(path, content) of the files under ``root`` that `discover` would pick
    at commit ``rev``, read from git in one batch."""
    entries, outside = _follow_links(root, gitutil.tree_files(root, rev))
    skipped.extend((rel, "symlink outside the project") for rel in outside if is_supported(rel))
    candidates = _blob_candidates(entries, config)
    blobs = gitutil.read_blobs(root, [entries[rel].oid for rel in candidates])
    for rel in candidates:
        source = blobs.get(entries[rel].oid)
        if source is not None and is_supported(rel, source):
            yield rel, source
