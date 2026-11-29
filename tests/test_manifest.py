from pathlib import Path

import pytest

from codegraph_agent.manifest import ManifestError, load_manifest


def write_manifest(
    tmp_path: Path,
    *,
    include_test_patch: bool = False,
    **overrides: str,
) -> Path:
    prompt = tmp_path / "issue.md"
    prompt.write_text("Fix the failing parser case.\n", encoding="utf-8")
    if include_test_patch:
        (tmp_path / "test.patch").write_text(
            "diff --git a/tests/test_parser.py b/tests/test_parser.py\n",
            encoding="utf-8",
        )
    values = {
        "schema_version": "1",
        "run_id": "gate-a-local-001",
        "task_id": "local-parser-001",
        "repo_url": "https://github.com/example/project.git",
        "base_commit": "a" * 40,
        "image": "example/project@sha256:" + "b" * 64,
        "workspace": "/testbed",
        "prompt_file": "issue.md",
        "test_command": "pytest -q",
        "model_id": "qwen3.7-flash-2026-07-15",
        "model_base_url_env": "QWEN_BASE_URL",
        "model_api_key_env": "QWEN_API_KEY",
        "max_steps": "40",
        "cost_limit_usd": "3.0",
        "agent_timeout_seconds": "1800",
        "command_timeout_seconds": "120",
        "container_timeout": "30m",
        "cpus": "2",
        "memory": "4g",
        "pids_limit": "512",
    }
    values.update(overrides)
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(
        "\n".join(
            [
                f"schema_version: {values['schema_version']}",
                f"run_id: {values['run_id']}",
                "task:",
                f"  id: {values['task_id']}",
                f"  repo_url: {values['repo_url']}",
                f"  base_commit: {values['base_commit']}",
                f"  image: {values['image']}",
                f"  workspace: {values['workspace']}",
                f"  prompt_file: {values['prompt_file']}",
                *(
                    ["  test_patch_file: test.patch"]
                    if include_test_patch
                    else []
                ),
                f"  test_command: {values['test_command']!r}",
                "model:",
                f"  id: {values['model_id']}",
                f"  base_url_env: {values['model_base_url_env']}",
                f"  api_key_env: {values['model_api_key_env']}",
                "  reasoning_effort: high",
                "limits:",
                f"  max_steps: {values['max_steps']}",
                f"  cost_limit_usd: {values['cost_limit_usd']}",
                f"  agent_timeout_seconds: {values['agent_timeout_seconds']}",
                f"  command_timeout_seconds: {values['command_timeout_seconds']}",
                f"  container_timeout: {values['container_timeout']}",
                f"  cpus: {values['cpus']}",
                f"  memory: {values['memory']}",
                f"  pids_limit: {values['pids_limit']}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return manifest


def test_load_manifest_reads_prompt_and_freezes_identity(tmp_path: Path) -> None:
    manifest = load_manifest(write_manifest(tmp_path))

    assert manifest.manifest_path == (tmp_path / "manifest.yaml").resolve()
    assert manifest.run_id == "gate-a-local-001"
    assert manifest.task.id == "local-parser-001"
    assert manifest.task.prompt == "Fix the failing parser case.\n"
    assert manifest.task.image.endswith("sha256:" + "b" * 64)
    assert len(manifest.task.prompt_sha256) == 64


def test_load_manifest_rejects_floating_image_tag(tmp_path: Path) -> None:
    path = write_manifest(tmp_path, image="python:3.12-slim")

    with pytest.raises(ManifestError, match="image digest"):
        load_manifest(path)


def test_load_manifest_rejects_prompt_path_outside_manifest_directory(
    tmp_path: Path,
) -> None:
    path = write_manifest(tmp_path, prompt_file="../outside.md")

    with pytest.raises(ManifestError, match="inside manifest directory"):
        load_manifest(path)


def test_load_manifest_rejects_unbounded_runtime(tmp_path: Path) -> None:
    path = write_manifest(tmp_path, agent_timeout_seconds="0")

    with pytest.raises(ManifestError, match="agent_timeout_seconds"):
        load_manifest(path)


def test_load_manifest_reads_hidden_test_patch(tmp_path: Path) -> None:
    manifest = load_manifest(write_manifest(tmp_path, include_test_patch=True))

    assert manifest.task.test_patch_file == "test.patch"
    assert manifest.task.test_patch == (
        "diff --git a/tests/test_parser.py b/tests/test_parser.py\n"
    )
    assert len(manifest.task.test_patch_sha256 or "") == 64
    assert manifest.test_patch_path == (tmp_path / "test.patch").resolve()


def test_load_manifest_rejects_test_patch_outside_manifest_directory(
    tmp_path: Path,
) -> None:
    path = write_manifest(tmp_path, include_test_patch=True)
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "test_patch_file: test.patch",
            "test_patch_file: ../outside.patch",
        ),
        encoding="utf-8",
    )

    with pytest.raises(ManifestError, match="test_patch_file"):
        load_manifest(path)
