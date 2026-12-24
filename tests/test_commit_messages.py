"""The commit message check covers exactly the commits a pull request adds."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
JOB = yaml.safe_load((ROOT / ".github/workflows/commit-messages.yml").read_text())["jobs"]["commit-messages"]
(STEP,) = [s for s in JOB["steps"] if "cz check" in s.get("run", "")]

needs_uvx = pytest.mark.skipif(shutil.which("uvx") is None, reason="uvx not on PATH")


def _git(repo: Path, *args: str) -> str:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")
    # A hooksPath without hooks keeps the developer's own git template hooks out of the fixture.
    command = ["git", "-C", str(repo), *identity, "-c", "core.hooksPath=/dev/null", *args]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, message: str) -> None:
    _git(repo, "commit", "--allow-empty", "-m", message)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A branch `pr` off a main whose own history is not conventional."""
    _git(tmp_path, "init", "-b", "main")
    _commit(tmp_path, "old unconventional commit")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(tmp_path, "switch", "-c", "pr")
    return tmp_path


def _check(repo: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ | {
        "BASE_REF": "main",
        "HEAD_SHA": _git(repo, "rev-parse", "HEAD"),
        "COMMITIZEN_VERSION": JOB["env"]["COMMITIZEN_VERSION"],
    }
    return subprocess.run(["bash", "-c", STEP["run"]], cwd=repo, env=env, capture_output=True, text=True)


@needs_uvx
def test_conventional_commits_pass_whatever_the_base_holds(repo):
    _commit(repo, "feat: one")
    _commit(repo, "fix(api)!: two")
    result = _check(repo)
    assert result.returncode == 0, result.stdout + result.stderr


@needs_uvx
def test_one_bad_commit_among_good_ones_fails(repo):
    _commit(repo, "added a thing")
    _commit(repo, "feat: one")
    result = _check(repo)
    assert result.returncode != 0
    assert "added a thing" in result.stdout + result.stderr


@needs_uvx
def test_merging_the_base_in_does_not_check_the_base(repo):
    _commit(repo, "feat: one")
    _git(repo, "switch", "main")
    _commit(repo, "another unconventional commit")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(repo, "switch", "pr")
    _git(repo, "merge", "--no-edit", "main")
    result = _check(repo)
    assert result.returncode == 0, result.stdout + result.stderr


def test_no_new_commits_passes(repo):
    result = _check(repo)
    assert result.returncode == 0, result.stdout + result.stderr


def test_checkout_fetches_the_whole_history():
    (checkout,) = [s for s in JOB["steps"] if s.get("uses", "").startswith("actions/checkout")]
    assert checkout["with"]["fetch-depth"] == 0


def test_ci_and_the_hook_run_the_same_commitizen():
    for config in (ROOT / ".pre-commit-config.yaml", *(ROOT / "pre-commit").glob("*.yaml")):
        (hook,) = [r for r in yaml.safe_load(config.read_text())["repos"] if r["repo"].endswith("/commitizen")]
        assert hook["rev"] == f"v{JOB['env']['COMMITIZEN_VERSION']}", config.name
