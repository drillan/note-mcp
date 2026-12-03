"""scripts/merge-pr.sh merges only a checked, unchanged PR and never discards local work (Issue #495).

git is real and works on a bare repository in tmp_path. gh is a fake, so GitHub is never reached.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent.parent / "scripts" / "merge-pr.sh"
BRANCH = "feat/1-sample"

# "pr merge" moves main of the bare repository to the squash commit, as GitHub does.
_FAKE_GH = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_CALLS"
case "$1 $2" in
  "pr view")
    if [ -n "${FAKE_VIEW_ERROR:-}" ]; then echo "no pull request" >&2; exit 1; fi
    printf '%s\\t%s\\t%s\\t%s\\t%s\\t%s\\n' "$FAKE_STATE" "$FAKE_DRAFT" "$FAKE_CROSS" "$FAKE_BASE" \
      "$FAKE_BRANCH" "$FAKE_HEAD"
    ;;
  "pr checks")
    if [ -n "${FAKE_DIRTY_DURING_CHECKS:-}" ]; then echo late > "$FAKE_DIRTY_DURING_CHECKS"; fi
    exit "${FAKE_CHECKS_EXIT:-0}"
    ;;
  "pr merge")
    if [ -n "${FAKE_MERGE_EXIT:-}" ]; then echo "head changed" >&2; exit "$FAKE_MERGE_EXIT"; fi
    git --git-dir="$FAKE_REMOTE" update-ref refs/heads/main "$FAKE_SQUASH"
    ;;
  *) echo "unexpected gh call: $*" >&2; exit 99 ;;
esac
"""


@dataclass
class Repo:
    """A main checkout, a worktree of the PR branch and their bare remote."""

    main: Path
    worktree: Path
    remote: Path
    env: dict[str, str]

    def git(self, cwd: Path, *args: str) -> str:
        result = subprocess.run(["git", *args], cwd=cwd, env=self.env, capture_output=True, text=True, check=True)
        return result.stdout.strip()

    def run(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(SCRIPT), *args], cwd=cwd or self.worktree, env=self.env, capture_output=True, text=True, check=False
        )

    def calls(self) -> list[str]:
        path = Path(self.env["FAKE_CALLS"])
        return path.read_text().splitlines() if path.exists() else []

    def merge_calls(self) -> list[str]:
        return [call for call in self.calls() if call.startswith("pr merge")]

    def remote_branches(self) -> list[str]:
        return self.git(self.remote, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()

    def local_branches(self) -> list[str]:
        return self.git(self.main, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_gh = bin_dir / "gh"
    fake_gh.write_text(_FAKE_GH)
    fake_gh.chmod(0o755)
    remote = tmp_path / "remote.git"
    main = tmp_path / "main"
    worktree = tmp_path / "worktree"
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "FAKE_CALLS": str(tmp_path / "gh-calls.txt"),
        "FAKE_REMOTE": str(remote),
        "FAKE_STATE": "OPEN",
        "FAKE_DRAFT": "false",
        "FAKE_CROSS": "false",
        "FAKE_BASE": "main",
        "FAKE_BRANCH": BRANCH,
    }
    repo = Repo(main=main, worktree=worktree, remote=remote, env=env)
    repo.git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    repo.git(tmp_path, "init", "-b", "main", str(main))
    (main / "file.txt").write_text("base\n")
    repo.git(main, "add", ".")
    repo.git(main, "commit", "-m", "base")
    repo.git(main, "remote", "add", "origin", str(remote))
    repo.git(main, "push", "origin", "main")
    repo.git(main, "worktree", "add", "-b", BRANCH, str(worktree))
    (worktree / "file.txt").write_text("changed\n")
    repo.git(worktree, "commit", "-am", "change")
    repo.git(worktree, "push", "origin", BRANCH)
    env["FAKE_HEAD"] = repo.git(worktree, "rev-parse", "HEAD")
    env["FAKE_SQUASH"] = repo.git(worktree, "commit-tree", "HEAD^{tree}", "-p", "main", "-m", "squash")
    repo.git(worktree, "push", "origin", f"{env['FAKE_SQUASH']}:refs/test/squash")
    return repo


class TestRefusesToMerge:
    @pytest.mark.parametrize("args", [(), ("abc",), ("1", "2"), ("--admin",)])
    def test_wrong_arguments(self, repo: Repo, args: tuple[str, ...]) -> None:
        result = repo.run(*args)

        assert result.returncode == 2
        assert "PR" in result.stderr
        assert repo.calls() == []

    def test_unreadable_pr(self, repo: Repo) -> None:
        repo.env["FAKE_VIEW_ERROR"] = "1"

        result = repo.run("1")

        assert result.returncode != 0
        assert "no pull request" in result.stderr
        assert repo.merge_calls() == []

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("FAKE_STATE", "MERGED"),
            ("FAKE_STATE", "CLOSED"),
            ("FAKE_DRAFT", "true"),
            ("FAKE_CROSS", "true"),
            ("FAKE_BASE", "develop"),
        ],
    )
    def test_pr_that_is_not_ready(self, repo: Repo, name: str, value: str) -> None:
        repo.env[name] = value

        result = repo.run("1")

        assert result.returncode == 2
        assert value in result.stderr
        assert repo.merge_calls() == []

    def test_local_branch_differs_from_the_pr_head(self, repo: Repo) -> None:
        repo.git(repo.worktree, "commit", "--allow-empty", "-m", "not pushed")

        result = repo.run("1")

        assert result.returncode == 2
        assert BRANCH in result.stderr
        assert repo.merge_calls() == []

    @pytest.mark.parametrize("file_name", ["file.txt", "untracked.txt"])
    @pytest.mark.parametrize("place", ["worktree", "main"])
    def test_uncommitted_changes(self, repo: Repo, place: str, file_name: str) -> None:
        checkout = repo.worktree if place == "worktree" else repo.main
        (checkout / file_name).write_text("work in progress\n")

        result = repo.run("1")

        assert result.returncode == 2
        assert str(checkout) in result.stderr
        assert repo.merge_calls() == []
        assert (checkout / file_name).read_text() == "work in progress\n"

    def test_main_checkout_on_another_branch(self, repo: Repo) -> None:
        repo.git(repo.main, "switch", "-c", "other")

        result = repo.run("1")

        assert result.returncode == 2
        assert "other" in result.stderr
        assert repo.merge_calls() == []

    @pytest.mark.parametrize("exit_code", ["1", "8"])
    def test_failed_or_missing_checks(self, repo: Repo, exit_code: str) -> None:
        repo.env["FAKE_CHECKS_EXIT"] = exit_code

        result = repo.run("1")

        assert result.returncode == int(exit_code)
        assert repo.merge_calls() == []

    def test_changes_made_while_waiting_for_the_checks(self, repo: Repo) -> None:
        late = repo.worktree / "late.txt"
        repo.env["FAKE_DIRTY_DURING_CHECKS"] = str(late)

        result = repo.run("1")

        assert result.returncode == 2
        assert repo.merge_calls() == []
        assert late.exists()


class TestMerges:
    @pytest.mark.parametrize("place", ["worktree", "main"])
    def test_merges_the_checked_head_and_cleans_up(self, repo: Repo, place: str) -> None:
        cwd = repo.worktree if place == "worktree" else repo.main

        result = repo.run("1", cwd=cwd)

        assert result.returncode == 0, result.stderr
        assert repo.merge_calls() == [f"pr merge 1 --squash --match-head-commit {repo.env['FAKE_HEAD']}"]
        assert repo.git(repo.main, "rev-parse", "main") == repo.env["FAKE_SQUASH"]
        assert not repo.worktree.exists()
        assert repo.local_branches() == ["main"]
        assert repo.remote_branches() == ["main"]

    def test_pr_without_a_local_branch(self, repo: Repo) -> None:
        repo.git(repo.main, "worktree", "remove", str(repo.worktree))
        repo.git(repo.main, "branch", "-D", BRANCH)

        result = repo.run("1", cwd=repo.main)

        assert result.returncode == 0, result.stderr
        assert repo.remote_branches() == ["main"]

    def test_failed_merge_keeps_everything(self, repo: Repo) -> None:
        repo.env["FAKE_MERGE_EXIT"] = "1"

        result = repo.run("1")

        assert result.returncode == 1
        assert "head changed" in result.stderr
        assert repo.worktree.exists()
        assert BRANCH in repo.local_branches()
        assert BRANCH in repo.remote_branches()

    def test_failed_cleanup_is_reported_by_the_exit_code(self, repo: Repo) -> None:
        repo.git(repo.main, "worktree", "lock", str(repo.worktree))

        result = repo.run("1")

        assert result.returncode != 0
        assert "マージ済み" in result.stderr
        assert len(repo.merge_calls()) == 1
        assert repo.worktree.exists()
        assert BRANCH in repo.local_branches()
