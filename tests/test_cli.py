import json
from pathlib import Path

from codegraph_agent import cli


def write_manifest(tmp_path: Path) -> Path:
    prompt = tmp_path / "issue.md"
    prompt.write_text("Fix it.\n", encoding="utf-8")
    path = tmp_path / "manifest.yaml"
    path.write_text(
        f"""
schema_version: 1
run_id: gate-a-cli-001
task:
  id: parser-bug-001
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
  max_steps: 20
  cost_limit_usd: 1.0
  agent_timeout_seconds: 600
  command_timeout_seconds: 30
  container_timeout: 10m
  cpus: 1
  memory: 2g
  pids_limit: 128
""".lstrip(),
        encoding="utf-8",
    )
    return path


def test_validate_reports_manifest_without_starting_a_run(
    tmp_path: Path,
    capsys,
) -> None:
    exit_code = cli.main(["validate", str(write_manifest(tmp_path))])

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "validated"
    assert payload["run_id"] == "gate-a-cli-001"


def test_dry_run_never_prints_api_key(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.setenv("QWEN_BASE_URL", "https://example.test/v1")
    monkeypatch.setenv("QWEN_API_KEY", "super-secret")
    monkeypatch.setenv("QWEN_MODEL", "qwen3.7-flash-2026-07-15")

    exit_code = cli.main(
        [
            "run",
            str(write_manifest(tmp_path)),
            "--dry-run",
            "--env-file",
            str(tmp_path / "missing.env"),
        ]
    )

    assert exit_code == 0
    output = capsys.readouterr().out
    assert "super-secret" not in output
    payload = json.loads(output)
    assert payload["status"] == "dry-run"
    assert payload["model_id"] == "qwen3.7-flash-2026-07-15"
    assert "none" in payload["environment"]["run_args"]


def test_run_rejects_missing_environment(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.delenv("QWEN_BASE_URL", raising=False)
    monkeypatch.delenv("QWEN_API_KEY", raising=False)

    exit_code = cli.main(
        [
            "run",
            str(write_manifest(tmp_path)),
            "--env-file",
            str(tmp_path / "missing.env"),
        ]
    )

    assert exit_code == 2
    assert "QWEN_BASE_URL" in capsys.readouterr().err


def test_run_delegates_to_gate_a_runner(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.setenv("QWEN_BASE_URL", "https://example.test/v1")
    monkeypatch.setenv("QWEN_API_KEY", "secret")
    monkeypatch.setenv("QWEN_MODEL", "qwen3.7-flash-2026-07-15")
    calls = []

    def fake_run(manifest, **kwargs):
        calls.append((manifest, kwargs))
        return {
            "status": "pass",
            "tests_passed": True,
        }

    monkeypatch.setattr(cli, "run_gate_a", fake_run)
    exit_code = cli.main(
        [
            "run",
            str(write_manifest(tmp_path)),
            "--runs-dir",
            str(tmp_path / "runs"),
            "--env-file",
            str(tmp_path / "missing.env"),
        ]
    )

    assert exit_code == 0
    assert len(calls) == 1
    assert calls[0][1]["upstream_base_url"] == "https://example.test/v1"
    assert calls[0][1]["upstream_api_key"] == "secret"
    assert json.loads(capsys.readouterr().out)["tests_passed"] is True
