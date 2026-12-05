"""scripts/release.py: version bump, doc pins, and the publish checks."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import release
from release import Release, ReleaseError

PIN = 'uv tool install "git+https://github.com/epatel/ai-health@v{v}"\n'


def _checkout(tmp_path: Path, changelog: str = "## 1.3.0 (2026-12-05)\n\n- New.\n") -> Path:
    (tmp_path / "src/aihealth").mkdir(parents=True)
    (tmp_path / "src/aihealth/__init__.py").write_text('"""aihealth."""\n\n__version__ = "1.2.3"\n')
    (tmp_path / "CHANGELOG.md").write_text(f"# Changelog\n\n{changelog}\n## 1.2.3 (2026-12-01)\n")
    for doc in release.PINNED_DOCS:
        (tmp_path / doc).write_text(PIN.format(v="1.2.3") + "`git checkout v1.2.3`, not v1.2.30\n")
    return tmp_path


def test_repin_moves_install_and_checkout_pins_only():
    text, count = release.repin("@v1.2.3 git checkout v1.2.3 v1.2.3 @v1.2.30", "1.2.3", "1.3.0")
    assert (text, count) == ("@v1.3.0 git checkout v1.3.0 v1.2.3 @v1.2.30", 2)


def test_prepare_bumps_version_and_pins(tmp_path):
    root = _checkout(tmp_path)
    changed = Release(root, "1.3.0").prepare()
    assert changed[0] == "src/aihealth/__init__.py"
    assert '__version__ = "1.3.0"' in (root / "src/aihealth/__init__.py").read_text()
    for doc in release.PINNED_DOCS:
        assert (root / doc).read_text() == PIN.format(v="1.3.0") + (
            "`git checkout v1.3.0`, not v1.2.30\n"
        )


@pytest.mark.parametrize(
    ("version", "changelog", "message"),
    [
        ("1.2.3", "## 1.2.3 (2026-12-05)\n", "not newer"),
        ("1.3.0", "", "no `## 1.3.0 (YYYY-MM-DD)` section"),
    ],
)
def test_prepare_refuses_and_changes_nothing(tmp_path, version, changelog, message):
    root = _checkout(tmp_path, changelog)
    with pytest.raises(ReleaseError, match=re.escape(message)):
        Release(root, version).prepare()
    assert '"1.2.3"' in (root / "src/aihealth/__init__.py").read_text()


def test_publish_checks_version_branch_and_clean_tree(tmp_path):
    root = _checkout(tmp_path)
    with pytest.raises(ReleaseError, match="run prepare 1.3.0 first"):
        Release(root, "1.3.0").check_publishable()
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git, "init", "-q", "-b", "main"], cwd=root, check=True)
    subprocess.run([*git, "add", "."], cwd=root, check=True)
    subprocess.run([*git, "commit", "-qm", "init"], cwd=root, check=True)
    Release(root, "1.2.3").check_publishable()
    (root / "CHANGELOG.md").write_text("changed")
    with pytest.raises(ReleaseError, match="uncommitted changes"):
        Release(root, "1.2.3").check_publishable()


def test_publish_commands_tag_push_and_release(tmp_path):
    notes = tmp_path / "notes.md"
    cmds = Release(tmp_path, "1.3.0").publish_commands(notes)
    assert cmds[0] == ["git", "tag", "v1.3.0"]
    assert cmds[1] == ["git", "push", "--atomic", "origin", "main", "v1.3.0"]
    assert cmds[2][:4] == ["gh", "release", "create", "v1.3.0"]
    assert "aihealth 1.3.0" in cmds[2] and str(notes) in cmds[2]


def test_usage_needs_a_command_and_a_version():
    assert release.main(["prepare"]) == 2
    assert release.main(["ship", "1.3.0"]) == 2
    assert release.main(["prepare", "1.3"]) == 2
