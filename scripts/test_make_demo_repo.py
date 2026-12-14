import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_demo_repo  # noqa: E402


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def test_two_branches_and_the_pr_diff(tmp_path):
    repo = make_demo_repo.make(tmp_path / "billing-demo")
    assert set(git(repo, "branch", "--format=%(refname:short)").split()) == {"main", "feature/discount"}
    diff = git(repo, "diff", "main...feature/discount")
    assert "+def calculate_discount(amount: float, is_member: bool) -> float:" in diff
    assert "+def log_non_member_purchase" in diff
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip() == "main"


def test_refuses_a_non_empty_target(tmp_path):
    (tmp_path / "x").write_text("keep me")
    with pytest.raises(SystemExit, match="not empty"):
        make_demo_repo.make(tmp_path)
    assert (tmp_path / "x").read_text() == "keep me"


def test_target_where_copied_files_look_executable(tmp_path, monkeypatch):
    """On WSL's /mnt/c every copied file reads as 100755, which blocked `git checkout main`."""
    real_copytree = make_demo_repo.shutil.copytree

    def copytree_like_drvfs(src, dst, *args, **kwargs):
        result = real_copytree(src, dst, *args, **kwargs)
        for path in Path(dst).glob("*.py"):
            path.chmod(0o755)
        return result

    monkeypatch.setattr(make_demo_repo.shutil, "copytree", copytree_like_drvfs)
    repo = make_demo_repo.make(tmp_path / "billing-demo")
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip() == "main"
    assert git(repo, "status", "--porcelain") == ""


@pytest.fixture(autouse=True)
def identity(tmp_path, monkeypatch):
    """A git identity for the person running the script; CI runners have none."""
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\n\tname = Real Person\n\temail = real@example.org\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    return cfg


def authors(repo):
    return set(git(repo, "log", "--all", "--format=%an <%ae> | %cn <%ce>").strip().splitlines())


def test_commits_are_made_by_the_person_running_it_not_the_fixture(tmp_path, identity):
    repo = make_demo_repo.make(tmp_path / "billing-demo")
    assert authors(repo) == {"Real Person <real@example.org> | Real Person <real@example.org>"}


def test_no_git_identity_stops_before_building_anything(tmp_path, monkeypatch):
    empty = tmp_path / "empty-gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    with pytest.raises(SystemExit, match="user.name"):
        make_demo_repo.make(tmp_path / "billing-demo")
    assert not (tmp_path / "billing-demo").exists()


@pytest.mark.parametrize("demo, head, module", [
    ("inventory", "feature/stock-tools", "inventory.py"),
    ("textkit", "feature/text-tools", "textkit.py"),
])
def test_seeded_demos_give_a_pr_between_two_branches(tmp_path, identity, demo, head, module):
    repo = make_demo_repo.make(tmp_path / f"{demo}-demo", demo=demo)
    assert set(git(repo, "branch", "--format=%(refname:short)").split()) == {"main", head}
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip() == "main"
    assert git(repo, "status", "--porcelain") == ""
    assert module in git(repo, "diff", "--name-only", f"main...{head}").split()
    assert authors(repo) == {"Real Person <real@example.org> | Real Person <real@example.org>"}


def test_unknown_demo_is_refused(tmp_path, identity):
    with pytest.raises(SystemExit, match="unknown demo"):
        make_demo_repo.make(tmp_path / "x", demo="nope")
