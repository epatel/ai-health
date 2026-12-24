"""Delta mode (M5): git plumbing, pairing, verdicts and CLI."""

import json
from pathlib import Path

import pytest
from helpers import git

from aihealth import gitutil
from aihealth.cli import main
from aihealth.config import Config
from aihealth.delta import compare, delta_for_contents, run_delta
from aihealth.engine import scan
from aihealth.gitutil import Revisions

CLEAN = "def f(x):\n    return x + 1\n"
NESTED = (
    "def f(x):\n"
    "    if x:\n"
    "        for y in x:\n"
    "            if y:\n"
    "                while y:\n"
    "                    y -= 1\n"
    "    return x\n"
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "app.py").write_text(CLEAN)
    (tmp_path / "keep.py").write_text(CLEAN)
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


def _by_path(result):
    return {f.path: f for f in result.files}


# --- pure comparison ------------------------------------------------------------


def test_delta_for_contents_new_smell():
    fd = delta_for_contents("a.py", CLEAN.encode(), NESTED.encode(), Config())
    assert fd.verdict == "degraded"
    assert [c.finding.smell for c in fd.of_kind("new")] == ["deep_nesting"]
    assert fd.score_delta < 0


def test_delta_for_contents_fix_and_unchanged():
    fd = delta_for_contents("a.py", NESTED.encode(), CLEAN.encode(), Config())
    assert fd.verdict == "improved"
    assert [c.kind for c in fd.changes] == ["fixed"]
    same = delta_for_contents("a.py", CLEAN.encode(), (CLEAN + "\n").encode(), Config())
    assert same.verdict == "unchanged" and same.changes == []


def test_worsened_and_improved_severity():
    deeper = NESTED.replace("y -= 1", "if y > 2:\n                        y -= 1")
    fd = delta_for_contents("a.py", NESTED.encode(), deeper.encode(), Config())
    assert [(c.kind, c.finding.smell) for c in fd.changes] == [("worsened", "deep_nesting")]
    assert fd.changes[0].severity_before < fd.changes[0].finding.severity
    back = compare(fd.after, fd.before)
    assert [c.kind for c in back] == ["improved"]


def _strict() -> Config:
    cfg = Config()
    cfg.data["delta"]["min_regression"] = 0
    return cfg


FIVE_ARGS = "def f(a, b, c, d, e):\n    return a\n"  # one mild smell


def test_small_regression_is_listed_but_does_not_fail():
    fd = delta_for_contents("a.py", CLEAN.encode(), FIVE_ARGS.encode(), Config())
    assert [c.finding.smell for c in fd.of_kind("new")] == ["excess_arguments"]
    assert 0 < fd.regression < 1 and fd.verdict == "unchanged"
    new_file = delta_for_contents("a.py", None, FIVE_ARGS.encode(), Config())
    assert new_file.verdict == "unchanged" and new_file.of_kind("new")


def test_min_regression_zero_fails_on_any_new_smell():
    fd = delta_for_contents("a.py", CLEAN.encode(), FIVE_ARGS.encode(), _strict())
    assert fd.verdict == "degraded"


def test_small_regressions_add_up():
    three = "\n\n".join(FIVE_ARGS.replace("def f", f"def {n}") for n in "fgh")
    fd = delta_for_contents("a.py", CLEAN.encode(), three.encode(), Config())
    assert fd.regression >= 1 and fd.verdict == "degraded"


def test_regression_counts_even_when_the_score_hardly_moves():
    # a big file dampens the score, not the regression
    filler = "\n\n".join(f"def g{i}(x):\n    y = x\n    return y + {i}" for i in range(2000))
    many = NESTED + "\n\n" + NESTED.replace("def f", "def h")
    before, after = f"{filler}\n", f"{filler}\n\n\n{many}"
    fd = delta_for_contents("a.py", before.encode(), after.encode(), Config())
    assert fd.score_delta > -0.25 and fd.verdict == "degraded"


def test_renaming_a_smelly_function_is_unchanged():
    renamed = NESTED.replace("def f", "def renamed")
    fd = delta_for_contents("a.py", NESTED.encode(), renamed.encode(), Config())
    assert {c.kind for c in fd.changes} == {"new", "fixed"}
    assert fd.regression == 0 and fd.verdict == "unchanged"


def test_fix_that_outweighs_a_new_smell_is_improved():
    fd = delta_for_contents("a.py", NESTED.encode(), FIVE_ARGS.encode(), Config())
    assert fd.of_kind("new") and fd.regression < 0 and fd.verdict == "improved"


def test_worsened_smell_counts_only_what_it_added():
    deeper = NESTED.replace("y -= 1", "if y > 2:\n                        y -= 1")
    fd = delta_for_contents("a.py", NESTED.encode(), deeper.encode(), Config())
    (change,) = fd.changes
    assert 0 < change.regression < change.finding.penalty
    back = compare(fd.after, fd.before)[0]
    assert back.kind == "improved" and back.regression < 0


def test_new_file_judged_on_own_findings():
    assert delta_for_contents("n.py", None, NESTED.encode(), Config()).verdict == ("degraded")
    assert delta_for_contents("n.py", None, CLEAN.encode(), Config()).verdict == ("unchanged")


def test_tolerance_absorbs_small_score_drops():
    cfg = Config()
    # file shrinks around an unchanged smell: its share rises -> penalty rises,
    # no new or worse smell
    big_before = NESTED.replace("    return x\n", "    return x\n\n" + CLEAN * 20)
    fd = delta_for_contents("a.py", big_before.encode(), NESTED.encode(), cfg)
    assert fd.score_delta < 0 and not fd.of_kind("new", "worsened")
    cfg.data["delta"]["tolerance"] = 0.0  # strict: any drop fails
    strict = delta_for_contents("a.py", big_before.encode(), NESTED.encode(), cfg)
    assert strict.verdict == "degraded"
    cfg.data["delta"]["tolerance"] = 5.0
    assert delta_for_contents("a.py", big_before.encode(), NESTED.encode(), cfg).verdict == (
        "unchanged"
    )


# --- git modes ------------------------------------------------------------------------


def test_worktree_includes_untracked(repo):
    (repo / "app.py").write_text(NESTED)
    (repo / "fresh.py").write_text(CLEAN)
    (repo / "notes.md").write_text("ignored")
    files = _by_path(run_delta(repo, Config()))
    assert set(files) == {"app.py", "fresh.py"}
    assert files["app.py"].verdict == "degraded"
    assert files["fresh.py"].status == "added"


def test_staged_ignores_unstaged(repo):
    (repo / "app.py").write_text(NESTED)
    assert run_delta(repo, Config(), Revisions(head=gitutil.INDEX)).files == []
    git(repo, "add", "app.py")
    (repo / "app.py").write_text(CLEAN)  # unstaged revert
    result = run_delta(repo, Config(), Revisions(head=gitutil.INDEX))
    assert result.verdict == "degraded"


def test_commit_range_and_path_filter(repo):
    (repo / "app.py").write_text(NESTED)
    (repo / "keep.py").write_text(NESTED)
    git(repo, "commit", "-qam", "nest")
    result = run_delta(repo, Config(), Revisions("HEAD~1", "HEAD"))
    assert {f.path for f in result.files} == {"app.py", "keep.py"}
    only = run_delta(repo, Config(), Revisions("HEAD~1", "HEAD"), [str(repo / "keep.py")])
    assert [f.path for f in only.files] == ["keep.py"]


def test_rename_pairs_findings(repo):
    (repo / "app.py").write_text(NESTED)
    git(repo, "commit", "-qam", "nest")
    git(repo, "mv", "app.py", "moved.py")
    fd = run_delta(repo, Config(), Revisions(head=gitutil.INDEX)).files[0]
    assert (fd.status, fd.old_path, fd.path) == ("renamed", "app.py", "moved.py")
    assert fd.changes == [] and fd.verdict == "unchanged"


def test_deleted_and_excluded_files(repo):
    (repo / "keep.py").unlink()
    (repo / "model.g.dart").write_text("int f() => 1;\n")
    result = run_delta(repo, Config())
    assert result.files == []
    assert result.skipped == [("model.g.dart", "excluded")]


def test_empty_repository(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "a.py").write_text(NESTED)
    result = run_delta(tmp_path, Config())
    assert result.base is None
    assert result.files[0].status == "added" and result.verdict == "degraded"


def test_unknown_base_raises(repo):
    with pytest.raises(gitutil.GitError, match="unknown revision"):
        run_delta(repo, Config(), Revisions("nope"))


def test_unknown_head_raises(repo):
    with pytest.raises(gitutil.GitError, match="unknown revision: nope"):
        run_delta(repo, Config(), Revisions("HEAD", "nope"))


# --- option injection (AUDIT-REPORT.md finding 1) ----------------------------------


@pytest.mark.parametrize("flag", ["--base", "--head"])
def test_cli_revision_cannot_inject_git_options(repo, tmp_path_factory, capsys, flag):
    """`--head=--output=FILE` once made `git diff` write FILE."""
    target = tmp_path_factory.mktemp("out") / "pwned.txt"
    assert main(["delta", "--repo", str(repo), f"{flag}=--output={target}"]) != 0
    assert "revision" in capsys.readouterr().err
    assert not target.exists()


def test_git_layer_rejects_option_like_revisions(repo, tmp_path_factory):
    target = tmp_path_factory.mktemp("out") / "pwned.txt"
    evil = f"--output={target}"
    calls = [
        lambda: gitutil.changed_files(repo, Revisions("HEAD", evil)),
        lambda: gitutil.changed_files(repo, Revisions(evil, gitutil.INDEX)),
        lambda: gitutil.changed_files(repo, Revisions(None, evil)),  # ls-tree path
        lambda: gitutil.read_file(repo, evil, "app.py"),
    ]
    for call in calls:
        with pytest.raises(gitutil.GitError, match="invalid revision"):
            call()
    assert not gitutil.has_revision(repo, evil)
    assert not target.exists()


# --- cli ------------------------------------------------------------------------------


def test_cli_exit_codes_and_text(repo, capsys):
    assert main(["delta", "--repo", str(repo)]) == 0
    assert "no changed" in capsys.readouterr().out
    (repo / "app.py").write_text(NESTED)
    assert main(["delta", "--repo", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "DEGRADED" in out and "Deep Nesting" in out and "→" in out


def test_cli_json(repo, capsys):
    (repo / "app.py").write_text(NESTED)
    assert main(["delta", "--repo", str(repo), "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["verdict"] == "degraded" and data["head"] == "worktree"
    change = data["files"][0]["changes"][0]
    assert change["kind"] == "new" and change["smell"] == "deep_nesting" and change["hint"]


def test_cli_errors(tmp_path, capsys):
    assert main(["delta", "--repo", str(tmp_path)]) == 2  # not a git repo
    assert "error" in capsys.readouterr().err


def test_repo_fsmonitor_command_never_runs(repo, tmp_path_factory, capsys):
    """A scanned repo's .git/config can set core.fsmonitor to a shell command,
    which git runs on ls-files/status/diff (AUDIT-REPORT.md finding 11)."""
    from aihealth import hooks

    marker = tmp_path_factory.mktemp("out") / "fsmonitor-ran"
    git(repo, "config", "core.fsmonitor", f"touch '{marker}'; false")
    (repo / "app.py").write_text(NESTED)
    db = tmp_path_factory.mktemp("db") / "health.db"
    assert main(["scan", str(repo)]) == 0
    assert main(["scan", str(repo), "--save", "--db", str(db)]) == 0
    assert main(["delta", "--repo", str(repo)]) == 1
    edit = {"cwd": str(repo), "tool_input": {"file_path": str(repo / "app.py")}}
    assert "DEGRADED" in hooks.run("post-edit", json.dumps(edit))
    capsys.readouterr()
    assert not marker.exists()


# --- size limit ---------------------------------------------------------------


def test_files_over_max_file_kb_are_skipped_with_the_reason(repo):
    config = Config()
    config.data["scan"]["max_file_kb"] = 1
    padding = "# padding\n" * 120  # over 1 KB
    (repo / "app.py").write_text(NESTED + padding)
    (repo / "keep.py").write_text(NESTED)
    result = run_delta(repo, config)
    assert [f.path for f in result.files] == ["keep.py"]
    assert result.skipped == [("app.py", "over scan.max_file_kb: 2 KB > 1 KB")]
    # a large previous version is skipped too: scoring it is just as slow
    git(repo, "commit", "-qam", "big")
    (repo / "app.py").write_text(CLEAN)
    assert [p for p, _ in run_delta(repo, config).skipped] == ["app.py"]


def test_sizes_and_heads_are_read_without_the_whole_file(repo):
    (repo / "app.py").write_text("x = 1\n" * 100)
    git(repo, "add", "app.py")
    (repo / "empty").write_text("")
    for rev in (gitutil.WORKTREE, gitutil.INDEX):
        assert gitutil.file_size(repo, rev, "app.py") == 600
        assert gitutil.read_head(repo, rev, "app.py", 10) == b"x = 1\nx = "
    assert gitutil.file_size(repo, "HEAD", "keep.py") == len(CLEAN)
    assert gitutil.read_head(repo, "HEAD", "keep.py", 5) == CLEAN[:5].encode()
    assert gitutil.read_head(repo, gitutil.WORKTREE, "empty") == b""
    for rev in (gitutil.WORKTREE, gitutil.INDEX, "HEAD"):
        assert gitutil.file_size(repo, rev, "nope.py") is None
        assert gitutil.read_head(repo, rev, "nope.py") is None


def test_files_over_the_limit_are_never_read_in_full(repo, monkeypatch):
    config = Config()
    config.data["scan"]["max_file_kb"] = 1
    (repo / "app.py").write_text(NESTED + "# padding\n" * 120)
    (repo / "blob").write_bytes(b"\0binary" * 300)  # extensionless, not a script
    (repo / "tool").write_text("#!/bin/sh\n" + "# padding\n" * 120)  # a script
    read = []
    original = gitutil.read_file
    monkeypatch.setattr(gitutil, "read_file", lambda *a: read.append(a[2]) or original(*a))
    result = run_delta(repo, config)
    assert read == []
    assert sorted(p for p, _ in result.skipped) == ["app.py", "tool"]  # `blob`: silently


# --- symlinks out of the project (SECURITY.md) ----------------------------------------

SECRET = "def secret_name():\n    return 1\n"


def _outside_link(tmp_path: Path, project: Path, name: str) -> None:
    """``project/name`` links to a Python file outside ``project``."""
    outside = tmp_path / "outside"
    outside.mkdir(exist_ok=True)
    (outside / "s.py").write_text(SECRET)
    (project / name).symlink_to(outside / "s.py")


@pytest.mark.parametrize("with_git", [True, False])
def test_scan_never_reads_a_symlink_out_of_the_project(tmp_path, with_git, capsys):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "ok.py").write_text(CLEAN)
    (project / "inside.py").symlink_to(project / "ok.py")  # inside: followed
    _outside_link(tmp_path, project, "link.py")
    if with_git:
        git(project, "init", "-q", "-b", "main")
    result = scan(project, Config())
    assert sorted(f.path for f in result.files) == ["inside.py", "ok.py"]
    assert result.skipped == [("link.py", "symlink outside the project")]
    assert main(["scan", str(project), "--format", "json", "--functions"]) == 0
    out = capsys.readouterr().out
    assert "secret_name" not in out
    assert main(["scan", str(project)]) == 0
    assert "not scored: 1 file(s) (1 symlink outside the project" in capsys.readouterr().out


def test_delta_never_reads_a_symlink_out_of_the_project(repo, tmp_path_factory):
    _outside_link(tmp_path_factory.mktemp("elsewhere"), repo, "new.py")
    result = run_delta(repo, Config())
    assert result.skipped == [("new.py", "symlink outside the project")]
    assert "secret_name" not in json.dumps(result.to_dict())
    assert gitutil.read_file(repo, gitutil.WORKTREE, "new.py") is None
    assert gitutil.read_head(repo, gitutil.WORKTREE, "new.py") is None


# --- gains that are no improvement ----------------------------------------------------

SUPPRESS = "# aihealth: disable=deep_nesting -- reason\n"


def _delta(before: str | None, after: str):
    return delta_for_contents("a.py", before and before.encode(), after.encode(), Config())


def test_new_suppression_is_reported_and_no_fix():
    fd = _delta(NESTED, SUPPRESS + NESTED)
    assert fd.verdict == "unchanged" and fd.changes == []
    assert fd.new_suppressions == ["deep_nesting"]
    assert fd.score_delta > 0  # the scores shown are the real ones
    assert fd.to_dict()["new_suppressions"] == ["deep_nesting"]


def test_new_suppression_leaves_other_smells_judged():
    many_args = NESTED.replace("def f(x):", "def f(x, a, b, c, d, e, g, h, i):")
    fd = _delta(NESTED, SUPPRESS + many_args)
    assert fd.verdict == "degraded"
    assert [(c.kind, c.finding.smell) for c in fd.changes] == [("new", "excess_arguments")]
    # a real fix next to a new suppression still counts
    fixed = _delta(many_args, SUPPRESS + NESTED)
    assert fixed.verdict == "improved"
    assert [(c.kind, c.finding.smell) for c in fixed.changes] == [("fixed", "excess_arguments")]


def test_suppression_in_new_file_is_reported_and_existing_one_is_not():
    assert _delta(None, SUPPRESS + NESTED).new_suppressions == ["deep_nesting"]
    assert _delta(SUPPRESS + NESTED, SUPPRESS + NESTED + CLEAN).new_suppressions == []


def test_broken_syntax_is_no_improvement():
    fd = _delta(NESTED, NESTED.replace("def f(x):", "def f(x:"))
    assert fd.score_delta > 0 and fd.broke_syntax
    assert fd.verdict == "unchanged" and fd.changes == []


def test_broken_syntax_does_not_excuse_new_smells():
    # f's smell is lost with its syntax; counted as fixed it would offset g's new one
    many_args = "def g(a, b, c, d, e, h, i, j, k, m, n, p, q):\n    return a\n"
    broken = many_args + "\n\n" + NESTED.replace("def f(x):", "def f(x:")
    fd = _delta(NESTED, broken)
    assert fd.broke_syntax and 1 <= fd.regression < 2
    assert fd.verdict == "degraded" and {c.kind for c in fd.changes} == {"new"}


def test_repairing_syntax_can_improve():
    broken = NESTED + "\n\ndef g(x:\n    return x\n"
    fd = _delta(broken, CLEAN)
    assert not fd.broke_syntax and fd.verdict == "improved"


def test_config_change_is_reported(repo):
    (repo / "app.py").write_text(NESTED)
    assert not run_delta(repo, Config()).config_changed
    (repo / ".aihealth.toml").write_text("[weights]\ndeep_nesting = 0\n")
    # also when the delta is limited to other paths
    assert run_delta(repo, Config(), paths=[str(repo / "app.py")]).config_changed
