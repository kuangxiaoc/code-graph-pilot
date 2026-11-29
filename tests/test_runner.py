import json
from pathlib import Path

from codegraph_agent import runner
from codegraph_agent.manifest import load_manifest


def write_manifest(
    tmp_path: Path,
    *,
    test_command: str = "python -m pytest -q",
) -> Path:
    prompt = tmp_path / "issue.md"
    prompt.write_text("Fix the parser bug.\n", encoding="utf-8")
    (tmp_path / "test.patch").write_text(
        "diff --git a/tests/test_parser.py b/tests/test_parser.py\n",
        encoding="utf-8",
    )
    path = tmp_path / "manifest.yaml"
    path.write_text(
        f"""
schema_version: 1
run_id: gate-a-runner-001
task:
  id: parser-bug-001
  repo_url: https://github.com/example/project.git
  base_commit: {"a" * 40}
  image: example/project@sha256:{"b" * 64}
  workspace: /testbed
  prompt_file: issue.md
  test_patch_file: test.patch
  test_command: {test_command!r}
  protected_paths:
    - tests/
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


def install_fakes(
    monkeypatch,
    *,
    test_returncode: int = 0,
    agent_error: Exception | None = None,
    patch_output: str = (
        "diff --git a/src.py b/src.py\n"
        "--- a/src.py\n"
        "+++ b/src.py\n"
    ),
    changed_paths: list[str] | None = None,
) -> dict:
    state = {
        "environments": [],
        "destroyed": [],
        "proxy": None,
        "agent": None,
        "copied": [],
    }

    class FakeProxy:
        def __init__(
            self,
            *,
            upstream_base_url: str,
            upstream_api_key: str,
            local_token: str,
            **kwargs,
        ) -> None:
            self.url = "http://127.0.0.1:4567/v1"
            self.upstream_base_url = upstream_base_url
            self.upstream_api_key = upstream_api_key
            self.local_token = str(local_token)
            self.started = False
            self.stopped = False
            state["proxy"] = self

        def start(self) -> None:
            self.started = True

        def stop(self) -> None:
            self.stopped = True

    class FakeModel:
        def __init__(self, config: dict) -> None:
            self.config = config

    class FakeEnvironment:
        def __init__(self, config: dict) -> None:
            self.config = config
            self.container_id = f"container-{len(state['environments']) + 1}"
            self.commands = []
            state["environments"].append(self)

        def execute(self, action: dict, cwd: str = "") -> dict:
            command = action["command"]
            self.commands.append(command)
            if command == "git rev-parse HEAD":
                output = "a" * 40 + "\n"
                returncode = 0
            elif command.startswith("git status --porcelain"):
                output = ""
                returncode = 0
            elif command.startswith("git diff --binary"):
                output = patch_output
                returncode = 0
            elif command.startswith("git diff --name-only -z"):
                output = "\0".join(
                    changed_paths if changed_paths is not None else ["src.py"]
                )
                returncode = 0
            elif command.startswith("git apply --binary"):
                output = ""
                returncode = 0
            elif command == "python -m pytest -q":
                output = "2 passed\n" if test_returncode == 0 else "1 failed\n"
                returncode = test_returncode
            else:
                raise AssertionError(f"unexpected command: {command}")
            return {
                "output": output,
                "returncode": returncode,
                "exception_info": "",
            }

        def serialize(self) -> dict:
            return {"environment": {"container_id": self.container_id}}

    class FakeAgent:
        def __init__(self, model, env, config: dict) -> None:
            self.model = model
            self.env = env
            self.config = config
            self.n_calls = 4
            self.prompt = ""
            state["agent"] = self

        def run(self, prompt: str) -> dict:
            self.prompt = prompt
            if agent_error is not None:
                raise agent_error
            return {
                "exit_status": "Submitted",
                "submission": "summary",
            }

        def serialize(self) -> dict:
            return {
                "model": {
                    "api_key": self.model.config["model_kwargs"]["api_key"],
                },
                "messages": [
                    {
                        "role": "assistant",
                        "content": "ordinary agent output",
                    }
                ],
                "exit_status": "Submitted",
            }

    def fake_model_factory(*, config: dict):
        return FakeModel(config)

    def fake_environment_factory(config: dict, *, default_type: str):
        assert default_type == "docker"
        return FakeEnvironment(config)

    def fake_agent_factory(model, env, config: dict, *, default_type: str):
        assert default_type == "default"
        return FakeAgent(model, env, config)

    def fake_destroy(environment) -> None:
        state["destroyed"].append(environment.container_id)
        environment.container_id = None

    def fake_copy(environment, source: Path, destination: str) -> None:
        state["copied"].append((environment.container_id, source, destination))

    monkeypatch.setattr(runner, "ModelProxyServer", FakeProxy)
    monkeypatch.setattr(runner, "get_model", fake_model_factory)
    monkeypatch.setattr(runner, "get_environment", fake_environment_factory)
    monkeypatch.setattr(runner, "get_agent", fake_agent_factory)
    monkeypatch.setattr(runner, "destroy_environment", fake_destroy)
    monkeypatch.setattr(runner, "copy_patch_to_container", fake_copy)
    return state


def test_runner_uses_clean_verification_container_and_redacts_secrets(
    tmp_path: Path,
    monkeypatch,
) -> None:
    state = install_fakes(monkeypatch)
    manifest_path = write_manifest(tmp_path)
    versioned_manifest = manifest_path.with_name("manifest-v2.yaml")
    manifest_path.rename(versioned_manifest)

    result = runner.run_gate_a(
        load_manifest(versioned_manifest),
        runs_dir=tmp_path / "runs",
        upstream_base_url="https://example.test/v1",
        upstream_api_key="test-upstream-key",
    )

    run_dir = tmp_path / "runs" / "gate-a-runner-001"
    assert result["status"] == "pass"
    assert result["tests_passed"] is True
    assert result["steps"] == 4
    assert state["agent"].prompt == "Fix the parser bug.\n"
    assert len(state["environments"]) == 2
    assert state["destroyed"] == ["container-1", "container-2"]
    assert state["copied"][0][0] == "container-2"
    assert [item[2] for item in state["copied"]] == [
        "/tmp/codegraph-gate-a.patch",
        "/tmp/codegraph-gate-a-tests.patch",
    ]
    assert state["proxy"].started is True
    assert state["proxy"].stopped is True
    for name in (
        "manifest.yaml",
        "task.md",
        "trace.json",
        "patch.diff",
        "patch.sha256",
        "verification.json",
        "resources.json",
        "result.json",
    ):
        assert (run_dir / name).is_file()

    assert (run_dir / "manifest.yaml").read_text(encoding="utf-8") == (
        versioned_manifest.read_text(encoding="utf-8")
    )
    trace = (run_dir / "trace.json").read_text(encoding="utf-8")
    assert "real-secret" not in trace
    assert state["proxy"].local_token not in trace
    assert "[REDACTED]" in trace
    assert json.loads((run_dir / "result.json").read_text())["status"] == "pass"


def test_runner_records_verification_failure(
    tmp_path: Path,
    monkeypatch,
) -> None:
    install_fakes(monkeypatch, test_returncode=1)

    result = runner.run_gate_a(
        load_manifest(write_manifest(tmp_path)),
        runs_dir=tmp_path / "runs",
        upstream_base_url="https://example.test/v1",
        upstream_api_key="test-upstream-key",
    )

    assert result["status"] == "fail"
    assert result["failure_stage"] == "verification"
    assert result["tests_passed"] is False


def test_runner_cleans_agent_container_when_agent_raises(
    tmp_path: Path,
    monkeypatch,
) -> None:
    state = install_fakes(monkeypatch, agent_error=RuntimeError("model failed"))

    result = runner.run_gate_a(
        load_manifest(write_manifest(tmp_path)),
        runs_dir=tmp_path / "runs",
        upstream_base_url="https://example.test/v1",
        upstream_api_key="test-upstream-key",
    )

    assert result["status"] == "fail"
    assert result["failure_stage"] == "agent"
    assert len(state["environments"]) == 1
    assert state["destroyed"] == ["container-1"]
    assert state["proxy"].stopped is True
    assert "RuntimeError" in result["failure_message"]


def test_runner_rejects_patch_that_edits_protected_tests(
    tmp_path: Path,
    monkeypatch,
) -> None:
    state = install_fakes(
        monkeypatch,
        patch_output=(
            "diff --git a/tests/test_parser.py b/tests/test_parser.py\n"
            "--- a/tests/test_parser.py\n"
            "+++ b/tests/test_parser.py\n"
        ),
    )

    result = runner.run_gate_a(
        load_manifest(write_manifest(tmp_path)),
        runs_dir=tmp_path / "runs",
        upstream_base_url="https://example.test/v1",
        upstream_api_key="test-upstream-key",
    )

    assert result["status"] == "fail"
    assert result["failure_stage"] == "patch"
    assert len(state["environments"]) == 1
    assert state["copied"] == []


def test_runner_rejects_protected_path_without_text_hunks(
    tmp_path: Path,
    monkeypatch,
) -> None:
    state = install_fakes(
        monkeypatch,
        patch_output=(
            "diff --git a/tests/test_parser.py b/tests/test_parser.py\n"
            "old mode 100644\n"
            "new mode 100755\n"
        ),
        changed_paths=["tests/test_parser.py"],
    )

    result = runner.run_gate_a(
        load_manifest(write_manifest(tmp_path)),
        runs_dir=tmp_path / "runs",
        upstream_base_url="https://example.test/v1",
        upstream_api_key="test-upstream-key",
    )

    assert result["status"] == "fail"
    assert result["failure_stage"] == "patch"
    assert len(state["environments"]) == 1
    assert state["copied"] == []
