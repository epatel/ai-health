"""Engine facade: score sources, files, and whole trees.

Everything user-facing (CLI, MCP, dashboard, delta) goes through here.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from aihealth import gitutil
from aihealth.config import Config
from aihealth.duplication import DuplicationIndex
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
    findings = Detector(module, adapter, config).detect(metrics, clones)
    return FileScore(
        path=module.path,
        language=module.language,
        loc=module.loc,
        score=file_score(findings, module.loc, ScoreParams(**config.section("score"))),
        findings=findings,
        functions=metrics,
        parse_errors=module.error_count,
        unknown_suppressions=unknown_suppressions(module, adapter),
    )


def parse(source: bytes, path: str, config: Config) -> Module | None:
    adapter = adapter_for(path, config, source)
    return adapter.parse(source, path) if adapter else None


def score_source(source: bytes, path: str, config: Config | None = None) -> FileScore | None:
    """Score one file's content in isolation (duplication within the file only)."""
    config = config or Config()
    module = parse(source, path, config)
    if module is None:
        return None
    return score_module(module, config, _clones([module], config))


def _clones(modules: list[Module], config: Config):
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


def scan(root: str | Path, config: Config) -> ScanResult:
    root = Path(root).resolve()
    modules: list[Module] = []
    wanted, outside = _discover(root, config)
    skipped = [(rel, "symlink outside the project") for rel in outside]
    for rel in wanted:
        try:
            source = (root / rel).read_bytes()
        except OSError as e:
            skipped.append((rel, str(e)))
            continue
        if skip_as_generated(source, config):
            skipped.append((rel, "generated"))
            continue
        module = parse(source, rel, config)
        if module is not None:
            modules.append(module)
    cross = config.section("duplication")["cross_file"]
    if cross:
        clones = _clones(modules, config)
        files = [score_module(m, config, clones) for m in modules]
    else:
        files = [score_module(m, config, _clones([m], config)) for m in modules]
    return ScanResult(root=str(root), files=files, skipped=skipped)
