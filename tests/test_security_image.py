"""Wiring of the reusable image-scan workflow's optional inputs."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/security-image.yml"


def _wf() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


def _inputs() -> dict:
    # `on` parses as the boolean True under YAML 1.1.
    return _wf()[True]["workflow_call"]["inputs"]


def _build_step() -> dict:
    steps = [s for s in _wf()["jobs"]["scan"]["steps"] if str(s.get("uses", "")).startswith("docker/build-push-action")]
    assert len(steps) == 1
    return steps[0]


def test_no_cache_filters_defaults_off_and_reaches_the_build():
    assert _inputs()["no-cache-filters"]["default"] == ""
    assert _build_step()["with"]["no-cache-filters"] == "${{ inputs.no-cache-filters }}"


def test_notify_input_is_kept_as_a_no_op():
    """Callers still pass it; removing a passed input breaks the caller."""
    assert _inputs()["notify-on-schedule-failure"]["default"] is False
    assert "Deprecated" in _inputs()["notify-on-schedule-failure"]["description"]
    assert list(_wf()["jobs"]) == ["scan"]
    assert "gh issue" not in WORKFLOW.read_text()


def test_verdict_writes_the_digest_and_failures_to_the_summary():
    steps = {s.get("id"): s for s in _wf()["jobs"]["scan"]["steps"]}
    assert '>> "$GITHUB_STEP_SUMMARY"' in steps["verdict"]["run"]


def test_scan_job_names_what_failed_even_when_it_fails():
    steps = {s.get("id"): s for s in _wf()["jobs"]["scan"]["steps"]}
    assert steps["verdict"]["if"] == "always()"
    outputs = _wf()["jobs"]["scan"]["outputs"]
    assert outputs == {"failed": "${{ steps.verdict.outputs.failed }}", "image": "${{ steps.verdict.outputs.image }}"}
    for sid in ("trivyignore", "build", "trivy"):
        assert sid in steps


def _step(name: str) -> dict:
    (step,) = [s for s in _wf()["jobs"]["scan"]["steps"] if s.get("name") == name]
    return step


def _find_registry(tmp_path: Path, **env: str) -> tuple[int, str]:
    output = tmp_path / "output"
    output.touch()
    script = _step("Find the registry of the pushed image")["run"]
    run = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script],
        env={"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(output), **env},
        capture_output=True,
        text=True,
    )
    return run.returncode, output.read_text()


def test_pushed_image_login_goes_to_the_host_of_the_image(tmp_path):
    code, output = _find_registry(
        tmp_path,
        IMAGE_REF="registry.example.test/team/app@sha256:" + "0" * 64,
        REGISTRY_USER="robot",
        REGISTRY_TOKEN="fictional",
    )
    assert (code, output) == (0, "host=registry.example.test\n")
    login = _step("Log in to the registry of the pushed image")
    assert login["if"] == "steps.registry.outputs.host != ''"
    assert login["with"]["registry"] == "${{ steps.registry.outputs.host }}"


def test_pushed_image_without_credentials_is_pulled_without_a_login(tmp_path):
    code, output = _find_registry(
        tmp_path, IMAGE_REF="registry.example.test/team/app@sha256:" + "0" * 64, REGISTRY_USER="", REGISTRY_TOKEN=""
    )
    assert (code, output) == (0, "")


def test_half_a_registry_credential_fails_the_scan(tmp_path):
    code, output = _find_registry(
        tmp_path,
        IMAGE_REF="registry.example.test/team/app@sha256:" + "0" * 64,
        REGISTRY_USER="robot",
        REGISTRY_TOKEN="",
    )
    assert code == 1 and output == ""


def test_ghcr_images_keep_their_own_login():
    assert "!startsWith(inputs.image-ref, 'ghcr.io/')" in _step("Find the registry of the pushed image")["if"]
