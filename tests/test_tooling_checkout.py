"""The reusable workflows take their own scripts from this public repository, without a credential."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
REUSABLE = ("pre-commit", "runtime-security", "security-image", "security-source")


def _steps(name: str) -> list[dict]:
    (job,) = yaml.safe_load((WORKFLOWS / f"{name}.yml").read_text())["jobs"].values()
    return job["steps"]


@pytest.mark.parametrize("name", REUSABLE)
def test_scripts_come_from_this_repo_at_the_workflow_commit(name):
    (checkout,) = [s for s in _steps(name) if "repository" in (s.get("with") or {})]
    assert checkout["with"]["repository"] == "Gradient-DS/ci-workflows"
    assert checkout["with"]["ref"] == "${{ steps.tooling-ref.outputs.ref }}"
    assert "token" not in checkout["with"]


@pytest.mark.parametrize("name", [n for n in REUSABLE if n != "runtime-security"])
def test_only_the_runtime_workflow_mints_an_app_token(name):
    assert not [s for s in _steps(name) if "create-github-app-token" in s.get("uses", "")]
