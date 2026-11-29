from pathlib import Path

from codegraph_agent.manifest import load_manifest
from codegraph_agent.runtime_config import build_mini_config


def test_build_mini_config_uses_proxy_and_secure_docker_args(
    tmp_path: Path,
) -> None:
    prompt = tmp_path / "issue.md"
    prompt.write_text("Fix it.\n", encoding="utf-8")
    manifest_file = tmp_path / "manifest.yaml"
    manifest_file.write_text(
        f"""
schema_version: 1
run_id: gate-a-local-001
task:
  id: local-parser-001
  repo_url: https://github.com/example/project.git
  base_commit: {"a" * 40}
  image: example/project@sha256:{"b" * 64}
  workspace: /testbed
  prompt_file: issue.md
  test_command: pytest -q
model:
  id: qwen3.7-flash-2026-07-15
  base_url_env: QWEN_BASE_URL
  api_key_env: QWEN_API_KEY
  reasoning_effort: high
limits:
  max_steps: 40
  cost_limit_usd: 3.0
  agent_timeout_seconds: 1800
  command_timeout_seconds: 120
  container_timeout: 30m
  cpus: 2
  memory: 4g
  pids_limit: 512
""".lstrip(),
        encoding="utf-8",
    )
    manifest = load_manifest(manifest_file)

    config = build_mini_config(
        manifest,
        proxy_url="http://127.0.0.1:4567/v1",
        proxy_token="".join(("token", "-for-tests")),
    )

    assert config["model"]["model_name"] == (
        "openai/qwen3.7-flash-2026-07-15"
    )
    assert config["model"]["model_kwargs"]["api_base"] == (
        "http://127.0.0.1:4567/v1"
    )
    assert config["model"]["model_kwargs"]["api_key"] == "".join(
        ("token", "-for-tests")
    )
    assert config["model"]["cost_tracking"] == "ignore_errors"
    assert config["environment"]["environment_class"] == "docker"
    assert config["environment"]["image"] == manifest.task.image
    assert "--network" in config["environment"]["run_args"]
    assert "none" in config["environment"]["run_args"]
    assert "--privileged" not in config["environment"]["run_args"]
    assert config["environment"]["forward_env"] == []


def test_serializability_never_requires_real_api_key(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("QWEN_API_KEY", "real-secret")
    prompt = tmp_path / "issue.md"
    prompt.write_text("Fix it.\n", encoding="utf-8")
    manifest_file = tmp_path / "manifest.yaml"
    manifest_file.write_text(
        f"""
schema_version: 1
run_id: gate-a-local-002
task:
  id: local-parser-002
  repo_url: https://github.com/example/project.git
  base_commit: {"c" * 40}
  image: example/project@sha256:{"d" * 64}
  workspace: /testbed
  prompt_file: issue.md
  test_command: pytest -q
model:
  id: qwen3.7-flash-2026-07-15
  base_url_env: QWEN_BASE_URL
  api_key_env: QWEN_API_KEY
  reasoning_effort: high
limits:
  max_steps: 40
  cost_limit_usd: 3.0
  agent_timeout_seconds: 1800
  command_timeout_seconds: 120
  container_timeout: 30m
  cpus: 2
  memory: 4g
  pids_limit: 512
""".lstrip(),
        encoding="utf-8",
    )

    config = build_mini_config(
        load_manifest(manifest_file),
        proxy_url="http://127.0.0.1:4567/v1",
        proxy_token="".join(("token", "-for-tests")),
    )

    assert "real-secret" not in repr(config)
    assert "QWEN_API_KEY" not in repr(config["environment"]["env"])
