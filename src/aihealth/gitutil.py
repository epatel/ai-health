"""Minimal git plumbing for delta mode (subprocess, no dependencies)."""

from __future__ import annotations

import posixpath
import subprocess
from dataclasses import dataclass
from pathlib import Path

# Every git call starts with this. A scanned directory's own .git/config can
# set core.fsmonitor to a shell command, which git runs on ls-files, status
# and diff; command-line config overrides the repo's (AUDIT-REPORT.md #11).
GIT = ("git", "-c", "core.fsmonitor=false")

WORKTREE = None  # sentinel "revision" meaning the files on disk
INDEX = ":"  # the staging area


class GitError(RuntimeError):
    pass


def _git(cwd: Path, *args: str, check: bool = True) -> bytes:
    try:
        res = subprocess.run([*GIT, *args], cwd=cwd, capture_output=True, check=False)
    except OSError as e:
        raise GitError(f"git not available: {e}") from e
    if check and res.returncode != 0:
        msg = res.stderr.decode("utf-8", "replace").strip()
        raise GitError(f"git {' '.join(args)}: {msg}")
    return res.stdout


def _rev(rev: str) -> str:
    """A revision safe to pass to git: one starting with `-` would be read
    as an option (`--output=FILE` makes `git diff` write a file)."""
    if rev.startswith("-"):
        raise GitError(f"invalid revision: {rev}")
    return rev


def repo_root(path: str | Path) -> Path:
    out = _git(Path(path), "rev-parse", "--show-toplevel").decode().strip()
    return Path(out)


def has_revision(root: Path, rev: str) -> bool:
    if rev.startswith("-"):
        return False
    res = subprocess.run(
        [*GIT, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"],
        check=False,
        cwd=root,
        capture_output=True,
    )
    return res.returncode == 0


@dataclass
class ChangedFile:
    status: str  # added | modified | renamed | deleted
    path: str  # path after (or the deleted path)
    old_path: str | None  # path before, None if added


_STATUS = {
    "A": "added",
    "M": "modified",
    "R": "renamed",
    "C": "added",
    "D": "deleted",
    "T": "modified",
}


@dataclass(frozen=True)
class Revisions:
    """What to compare. ``base`` None means "no commits yet" (all added);
    ``head`` is WORKTREE (files on disk incl. untracked), INDEX, or a rev."""

    base: str | None = "HEAD"
    head: str | None = WORKTREE

    @property
    def head_label(self) -> str:
        if self.head is WORKTREE:
            return "worktree"
        return "index" if self.head == INDEX else str(self.head)


def changed_files(root: Path, revs: Revisions, paths: list[str] | None = None) -> list[ChangedFile]:
    """Files changed between ``revs.base`` and ``revs.head``."""
    spec = ["--", *paths] if paths else []
    if revs.base is None:
        return [ChangedFile("added", p, None) for p in _all_files(root, revs.head, spec)]
    result = _parse_name_status(_split(_git(root, *_diff_args(revs), *spec)))
    if revs.head is WORKTREE:
        untracked = _split(_git(root, "ls-files", "-z", "--others", "--exclude-standard", *spec))
        result.extend(ChangedFile("added", p, None) for p in untracked)
    return result


def _all_files(root: Path, head: str | None, spec: list[str]) -> list[str]:
    if head is WORKTREE:
        args = ["ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    elif head == INDEX:
        args = ["ls-files", "-z", "--cached"]
    else:
        args = ["ls-tree", "-r", "-z", "--name-only", "--end-of-options", _rev(head)]
    return _split(_git(root, *args, *spec))


def _diff_args(revs: Revisions) -> list[str]:
    args = ["diff", "--name-status", "-z", "-M", "--no-ext-diff"]
    if revs.head == INDEX:
        return [*args, "--cached", "--end-of-options", _rev(revs.base)]
    if revs.head is WORKTREE:
        return [*args, "--end-of-options", _rev(revs.base)]
    return [*args, "--end-of-options", _rev(revs.base), _rev(revs.head)]


def _parse_name_status(fields: list[str]) -> list[ChangedFile]:
    """`git diff --name-status -z` output: CODE NUL path [NUL new-path] ..."""
    result: list[ChangedFile] = []
    i = 0
    while i < len(fields):
        code = fields[i][0]
        if code in ("R", "C"):
            old, new = fields[i + 1], fields[i + 2]
            result.append(ChangedFile(_STATUS[code], new, old if code == "R" else None))
            i += 3
            continue
        status = _STATUS.get(code, "modified")
        path = fields[i + 1]
        result.append(ChangedFile(status, path, None if status == "added" else path))
        i += 2
    return result


def _blob(rev: str | None, path: str) -> str:
    """The object name of ``path`` in the index or at a commit."""
    return f":{path}" if rev == INDEX else f"{_rev(rev)}:{path}"


def within_root(root: Path, path: str) -> bool:
    """``root / path`` resolves inside ``root``. A symlink pointing out of the
    project is not followed: a scanned repository must not make aihealth read
    other files on the machine (SECURITY.md)."""
    try:
        return (root / path).resolve().is_relative_to(root.resolve())
    except (OSError, RuntimeError):  # unreadable, or a symlink loop
        return False


def _worktree_file(root: Path, path: str) -> Path | None:
    """``root / path`` if it is a regular file inside the project."""
    p = root / path
    return p if p.is_file() and within_root(root, path) else None


def read_file(root: Path, rev: str | None, path: str) -> bytes | None:
    """Content of ``path`` at ``rev`` (WORKTREE, INDEX or a commit); None if absent."""
    if rev is WORKTREE:
        p = _worktree_file(root, path)
        return p.read_bytes() if p else None
    res = subprocess.run(
        [*GIT, "show", "--end-of-options", _blob(rev, path)],
        cwd=root,
        capture_output=True,
        check=False,
    )
    return res.stdout if res.returncode == 0 else None


def file_size(root: Path, rev: str | None, path: str) -> int | None:
    """Size in bytes of ``path`` at ``rev`` without reading it; None if absent."""
    if rev is WORKTREE:
        p = _worktree_file(root, path)
        return p.stat().st_size if p else None
    res = subprocess.run(
        [*GIT, "cat-file", "-s", "--end-of-options", _blob(rev, path)],
        cwd=root,
        capture_output=True,
        check=False,
    )
    return int(res.stdout) if res.returncode == 0 else None


def read_head(root: Path, rev: str | None, path: str, size: int = 128) -> bytes | None:
    """The first ``size`` bytes of ``path`` at ``rev`` (enough for a shebang),
    without reading the rest; None if absent."""
    if rev is WORKTREE:
        p = _worktree_file(root, path)
        if p is None:
            return None
        with p.open("rb") as f:
            return f.read(size)
    args = [*GIT, "cat-file", "blob", "--end-of-options", _blob(rev, path)]
    with subprocess.Popen(
        args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        head = proc.stdout.read(size)
        if head:
            proc.kill()  # don't make git write the rest
    if head:
        return head
    return b"" if proc.returncode == 0 else None  # an empty file, or no such file


@dataclass(frozen=True)
class Blob:
    oid: str
    size: int
    link: bool = False  # a symlink: the blob holds the path it points to


_FILE_MODES = {"100644": False, "100755": False, "120000": True}  # not submodules (160000)


def tree_files(cwd: Path, rev: str) -> dict[str, Blob]:
    """Files and symlinks under ``cwd`` at commit ``rev`` or in the INDEX,
    relative to ``cwd``."""
    if rev == INDEX:
        return _index_files(cwd)
    out = _git(cwd, "ls-tree", "-r", "-l", "-z", "--end-of-options", _rev(rev))
    files: dict[str, Blob] = {}
    for entry in _split(out):
        meta, _, path = entry.partition("\t")
        mode, _type, oid, size = meta.split()
        if mode in _FILE_MODES:
            files[path] = Blob(oid, int(size), _FILE_MODES[mode])
    return files


def _index_files(cwd: Path) -> dict[str, Blob]:
    staged = []
    for entry in _split(_git(cwd, "ls-files", "-s", "-z")):
        meta, _, path = entry.partition("\t")
        mode, oid, _stage = meta.split()
        if mode in _FILE_MODES:
            staged.append((path, oid, _FILE_MODES[mode]))
    sizes = _blob_sizes(cwd, [oid for _, oid, _ in staged])
    return {path: Blob(oid, sizes[oid], link) for path, oid, link in staged if oid in sizes}


def _blob_sizes(cwd: Path, oids: list[str]) -> dict[str, int]:
    out = subprocess.run(
        [*GIT, "cat-file", "--batch-check=%(objectname) %(objectsize)"],
        cwd=cwd,
        input="".join(f"{oid}\n" for oid in oids).encode(),
        capture_output=True,
        check=False,
    ).stdout
    pairs = (line.split() for line in out.decode().splitlines())
    return {oid: int(size) for oid, size in pairs if size != "missing"}


def link_target(link: str, target: str) -> str | None:
    """Where a symlink at ``link`` pointing to ``target`` leads, relative to
    the same root; None if that is outside it (as `within_root` decides on
    disk)."""
    if posixpath.isabs(target):
        return None
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(link), target))
    return None if resolved == ".." or resolved.startswith("../") else resolved


def read_blobs(cwd: Path, oids: list[str]) -> dict[str, bytes]:
    """Contents of blobs by object id, read by one `git cat-file --batch`."""
    if not oids:
        return {}
    out = subprocess.run(
        [*GIT, "cat-file", "--batch"],
        cwd=cwd,
        input="".join(f"{oid}\n" for oid in oids).encode(),
        capture_output=True,
        check=False,
    ).stdout
    blobs: dict[str, bytes] = {}
    pos = 0
    while pos < len(out):
        end = out.index(b"\n", pos)
        header = out[pos:end].split()
        pos = end + 1
        if len(header) != 3:  # "<oid> missing"
            continue
        size = int(header[2])
        blobs[header[0].decode()] = out[pos : pos + size]
        pos += size + 1
    return blobs


def _split(out: bytes) -> list[str]:
    return [p for p in out.decode("utf-8", "replace").split("\0") if p]


def head_commit(root: Path) -> str | None:
    out = _git(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False).decode().strip()
    return out or None


def current_branch(root: Path) -> str | None:
    out = _git(root, "branch", "--show-current", check=False).decode().strip()
    return out or None  # None when detached


def is_dirty(root: Path) -> bool:
    return bool(_git(root, "status", "--porcelain", check=False).strip())
