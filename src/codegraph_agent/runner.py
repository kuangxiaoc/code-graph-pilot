from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from minisweagent.agents import get_agent
from minisweagent.environments import get_environment
from minisweagent.models import get_model

from codegraph_agent.agent import ToolRoutingAgent
from codegraph_agent.artifacts import (
    prepare_run_directory,
    redact,
    sha256_file,
    write_json,
)
from codegraph_agent.manifest import LoadedManifest
from codegraph_agent.mcp_client import MCPGraphContextClient
from codegraph_agent.model_proxy import ModelProxyServer
from codegraph_agent.runtime_config import (
    build_mini_config,
    build_verification_mini_config,
)

_PATCH_NAME = "patch.diff"
_PATCH_DESTINATION = "/tmp/codegraph-gate-a.patch"
_TEST_PATCH_DESTINATION = "/tmp/codegraph-gate-a-tests.patch"
_TEST_IDS_DESTINATION = "/tmp/codegraph-gate-a-test-ids.json"
_VERIFICATION_RUNNER_DESTINATION = "/tmp/codegraph-swebench-verify.py"
_SWEBENCH_RESULT_RE = re.compile(
    r"^::codegraph-swebench-result::(\{.*\})$",
    re.MULTILINE,
)
_PATCH_PATH = re.compile(r"^(?:---|\+\+\+) ([^\t\n]+)")
_TOOL_OUTPUT = re.compile(r"<output>\s*(.*?)\s*</output>", re.DOTALL)
_PATCH_WRITE = re.compile(
    r"(?:^|[;&|]\s*)(?:"
    r"apply_patch\b|git\s+apply\b|patch\s+-|sed\s+-i|"
    r"perl\s+-p?i|tee\b|python(?:\d+(?:\.\d+)?)?\s+"
    r")"
)


class GateARunError(RuntimeError):
    """Raised when a Gate A stage cannot satisfy its contract."""

    def __init__(self, stage: str, message: str) -> None:
        super().__init__(message)
        self.stage = stage


def _command(
    environment: Any,
    command: str,
    *,
    stage: str,
) -> dict[str, Any]:
    output = environment.execute({"command": command})
    if output.get("returncode") != 0:
        raise GateARunError(
            stage,
            f"command failed with exit code {output.get('returncode')}: {command}",
        )
    return output


def _assert_clean_snapshot(
    environment: Any,
    manifest: LoadedManifest,
    *,
    stage: str,
    reset_tracked_changes: bool = True,
) -> dict[str, Any]:
    head = _command(environment, "git rev-parse HEAD", stage=stage)
    actual_commit = str(head.get("output", "")).strip()
    if actual_commit != manifest.task.base_commit:
        raise GateARunError(
            stage,
            "container HEAD does not match manifest base_commit",
        )
    status = _command(
        environment,
        "git status --porcelain --untracked-files=no",
        stage=stage,
    )
    pre_reset_status = str(status.get("output", "")).strip()
    pre_reset_diff = ""
    if pre_reset_status:
        diff = _command(
            environment,
            "git diff --binary --no-ext-diff HEAD -- .",
            stage=stage,
        )
        pre_reset_diff = str(diff.get("output", ""))
        if reset_tracked_changes:
            _command(environment, "git reset --hard HEAD", stage=stage)
            normalized_status = _command(
                environment,
                "git status --porcelain --untracked-files=no",
                stage=stage,
            )
            if str(normalized_status.get("output", "")).strip():
                raise GateARunError(stage, "container worktree is not clean")
    return {
        "head": actual_commit,
        "tracked_changes_reset": bool(
            pre_reset_status and reset_tracked_changes
        ),
        "pre_reset_status": pre_reset_status,
        "pre_reset_diff_sha256": (
            hashlib.sha256(pre_reset_diff.encode("utf-8")).hexdigest()
            if pre_reset_diff
            else ""
        ),
    }


def _export_patch(environment: Any) -> str:
    result = _command(
        environment,
        "git diff --binary --no-ext-diff --src-prefix=a/ "
        "--dst-prefix=b/ HEAD -- .",
        stage="patch",
    )
    patch = str(result.get("output", ""))
    if not patch.strip():
        raise GateARunError("patch", "agent produced an empty patch")
    return patch


def _assert_patch_paths_allowed(
    patch: str,
    protected_paths: list[str],
) -> None:
    changed_paths: set[str] = set()
    for line in patch.splitlines():
        match = _PATCH_PATH.match(line)
        if not match:
            continue
        raw_path = match.group(1)
        if raw_path == "/dev/null":
            continue
        if raw_path.startswith(("a/", "b/")):
            raw_path = raw_path[2:]
        normalized = Path(raw_path).as_posix()
        if normalized.startswith("../") or "/../" in normalized:
            raise GateARunError("security", "patch contains a traversal path")
        changed_paths.add(normalized)

    for changed_path in changed_paths:
        for protected in protected_paths:
            prefix = protected.rstrip("/")
            if changed_path == prefix or changed_path.startswith(prefix + "/"):
                raise GateARunError(
                    "patch",
                    f"patch modifies protected path: {changed_path}",
                )


def _assert_changed_paths_allowed(
    environment: Any,
    protected_paths: list[str],
) -> None:
    result = _command(
        environment,
        "git diff --name-only -z --no-ext-diff HEAD -- .",
        stage="patch",
    )
    changed_paths = [
        Path(value).as_posix()
        for value in str(result.get("output", "")).split("\0")
        if value
    ]
    for changed_path in changed_paths:
        if (
            Path(changed_path).is_absolute()
            or changed_path == ".."
            or changed_path.startswith("../")
            or "/../" in changed_path
        ):
            raise GateARunError("security", "patch contains a traversal path")
        for protected in protected_paths:
            prefix = protected.rstrip("/")
            if changed_path == prefix or changed_path.startswith(prefix + "/"):
                raise GateARunError(
                    "patch",
                    f"patch modifies protected path: {changed_path}",
                )


def copy_patch_to_container(
    environment: Any,
    source: Path,
    destination: str,
) -> None:
    container_id = getattr(environment, "container_id", None)
    if not container_id:
        raise GateARunError("verification", "verification container is not running")
    executable = getattr(environment.config, "executable", "docker")
    result = subprocess.run(
        [
            executable,
            "cp",
            str(source),
            f"{container_id}:{destination}",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        error = (result.stderr or result.stdout).strip()
        raise GateARunError(
            "verification",
            f"cannot copy patch into verification container: {error}",
        )


def destroy_environment(environment: Any | None) -> None:
    if environment is None:
        return
    container_id = getattr(environment, "container_id", None)
    if not container_id:
        return
    executable = getattr(environment.config, "executable", "docker")
    result = subprocess.run(
        [executable, "rm", "-f", container_id],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        error = (result.stderr or result.stdout).strip()
        raise GateARunError(
            "environment",
            f"cannot remove container {container_id}: {error}",
        )
    environment.container_id = None


def _execute_verification_test(
    environment: Any,
    command: str,
    *,
    timeout_seconds: int,
) -> dict[str, Any]:
    config = getattr(environment, "config", None)
    if not hasattr(config, "timeout"):
        return environment.execute({"command": command})
    original_timeout = config.timeout
    config.timeout = timeout_seconds
    try:
        return environment.execute({"command": command})
    finally:
        config.timeout = original_timeout


def _verify_patch(
    environment: Any,
    *,
    manifest: LoadedManifest,
    patch_path: Path,
    test_patch_path: Path | None,
    test_ids_path: Path | None,
) -> dict[str, Any]:
    baseline = _assert_clean_snapshot(
        environment,
        manifest,
        stage="verification",
        reset_tracked_changes=False,
    )
    copy_patch_to_container(environment, patch_path, _PATCH_DESTINATION)
    apply = environment.execute(
        {"command": f"git apply --binary {_PATCH_DESTINATION}"}
    )
    verification: dict[str, Any] = {
        "status": "completed",
        "base_commit": baseline["head"],
        "baseline_normalization": baseline,
        "patch_sha256": sha256_file(patch_path),
        "apply": {
            "command": f"git apply --binary {_PATCH_DESTINATION}",
            "returncode": apply.get("returncode"),
            "output": apply.get("output", ""),
        },
        "tests_passed": False,
    }
    if apply.get("returncode") != 0:
        verification["test"] = None
        return verification

    verification["test_patch"] = None
    if test_patch_path is not None:
        copy_patch_to_container(
            environment,
            test_patch_path,
            _TEST_PATCH_DESTINATION,
        )
        test_patch = environment.execute(
            {"command": f"git apply --binary {_TEST_PATCH_DESTINATION}"}
        )
        verification["test_patch"] = {
            "command": f"git apply --binary {_TEST_PATCH_DESTINATION}",
            "returncode": test_patch.get("returncode"),
            "output": test_patch.get("output", ""),
        }
        if test_patch.get("returncode") != 0:
            verification["test"] = None
            return verification

    test_command = manifest.task.test_command
    if test_ids_path is not None:
        copy_patch_to_container(
            environment,
            test_ids_path,
            _TEST_IDS_DESTINATION,
        )
        copy_patch_to_container(
            environment,
            Path(__file__).with_name("swebench_verify.py"),
            _VERIFICATION_RUNNER_DESTINATION,
        )
        test_command = (
            f"/usr/bin/python3 {_VERIFICATION_RUNNER_DESTINATION} "
            f"{_TEST_IDS_DESTINATION}"
        )
    test = _execute_verification_test(
        environment,
        test_command,
        timeout_seconds=manifest.limits.agent_timeout_seconds,
    )
    verification["test"] = {
        "command": test_command,
        "returncode": test.get("returncode"),
        "output": test.get("output", ""),
    }
    match = _SWEBENCH_RESULT_RE.search(verification["test"]["output"])
    if match is not None:
        try:
            verification["swebench"] = json.loads(match.group(1))
        except json.JSONDecodeError:
            verification["swebench"] = {
                "parse_error": "invalid structured SWE-bench result"
            }
    verification["tests_passed"] = test.get("returncode") == 0
    return verification


def _serialize_trace(agent: Any | None) -> dict[str, Any]:
    if agent is None:
        return {
            "messages": [],
            "info": {"exit_status": "AgentNotCreated"},
        }
    try:
        return agent.serialize()
    except Exception as exc:
        return {
            "messages": [],
            "info": {
                "exit_status": "SerializationFailed",
                "error": f"{type(exc).__name__}: {exc}",
            },
        }


def _patch_files(patch: str) -> list[str]:
    files = set()
    for line in patch.splitlines():
        match = _PATCH_PATH.match(line)
        if match is None or match.group(1) == "/dev/null":
            continue
        path = match.group(1)
        if path.startswith(("a/", "b/")):
            path = path[2:]
        files.add(Path(path).as_posix())
    return sorted(files)


def _graph_observation(content: Any) -> dict[str, Any] | None:
    if not isinstance(content, str):
        return None
    match = _TOOL_OUTPUT.search(content)
    if match is None:
        return None
    try:
        payload = json.loads(match.group(1))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _graph_attribution(
    raw_trace: dict[str, Any],
    patch_text: str,
) -> dict[str, Any]:
    messages = raw_trace.get("messages", [])
    if not isinstance(messages, list):
        messages = []

    actions_by_call: dict[str, tuple[str, dict[str, Any], int]] = {}
    graph_turns = []
    first_patch_write_turn = None
    patch_files = _patch_files(patch_text)

    turn = 0
    for message in messages:
        if not isinstance(message, dict):
            continue
        actions = message.get("extra", {}).get("actions", [])
        if not isinstance(actions, list) or not actions:
            continue
        turn += 1
        for action in actions:
            if not isinstance(action, dict):
                continue
            tool = str(action.get("tool", "bash"))
            call_id = action.get("tool_call_id")
            if isinstance(call_id, str):
                actions_by_call[call_id] = (tool, action, turn)
            if tool == "codegraph_context":
                graph_turns.append(turn)
            command = str(action.get("command", ""))
            if (
                tool == "bash"
                and first_patch_write_turn is None
                and _PATCH_WRITE.search(command)
                and any(path in command for path in patch_files)
            ):
                first_patch_write_turn = turn

    returned_files: set[str] = set()
    returned_kinds: dict[str, int] = {}
    format_errors = 0
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "tool":
            continue
        action = actions_by_call.get(str(message.get("tool_call_id")))
        if action is None or action[0] != "codegraph_context":
            continue
        payload = _graph_observation(message.get("content"))
        if payload is None:
            format_errors += 1
            continue
        nodes = payload.get("nodes")
        if not isinstance(nodes, list):
            continue
        for node in nodes:
            if not isinstance(node, dict):
                continue
            file = node.get("file")
            if isinstance(file, str):
                returned_files.add(Path(file).as_posix())
            kind = node.get("kind")
            if isinstance(kind, str):
                returned_kinds[kind] = returned_kinds.get(kind, 0) + 1

    tool_errors = 0
    for event in raw_trace.get("tool_events", []):
        if (
            isinstance(event, dict)
            and event.get("tool") == "codegraph_context"
            and (
                event.get("returncode") != 0
                or event.get("error_type") is not None
            )
        ):
            tool_errors += 1

    hit_files = sorted(returned_files.intersection(patch_files))
    hit_kinds: dict[str, int] = {}
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "tool":
            continue
        action = actions_by_call.get(str(message.get("tool_call_id")))
        if action is None or action[0] != "codegraph_context":
            continue
        payload = _graph_observation(message.get("content"))
        nodes = payload.get("nodes", []) if payload is not None else []
        if not isinstance(nodes, list):
            continue
        for node in nodes:
            if (
                isinstance(node, dict)
                and node.get("file") in hit_files
                and isinstance(node.get("kind"), str)
            ):
                kind = node["kind"]
                hit_kinds[kind] = hit_kinds.get(kind, 0) + 1

    first_graph_turn = graph_turns[0] if graph_turns else None
    called_before_write = None
    if first_graph_turn is not None and first_patch_write_turn is not None:
        called_before_write = first_graph_turn < first_patch_write_turn
    return {
        "tool_calls": len(graph_turns),
        "tool_errors": tool_errors,
        "format_errors": format_errors,
        "first_call_turn": first_graph_turn,
        "first_patch_write_turn": first_patch_write_turn,
        "called_before_first_patch_write": called_before_write,
        "returned_files": sorted(returned_files),
        "returned_node_kinds": dict(sorted(returned_kinds.items())),
        "patch_files": patch_files,
        "hit_files": hit_files,
        "hit_node_kinds": dict(sorted(hit_kinds.items())),
        "context_hit": bool(hit_files),
        "test_context_returned": returned_kinds.get("test", 0) > 0,
        "exception_context_returned": returned_kinds.get("exception", 0) > 0,
    }


def _contains_secret(value: Any, secret: str) -> bool:
    if not secret:
        return False
    serialized = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return secret in serialized


def _write_artifacts(
    *,
    run_dir: Path,
    manifest: LoadedManifest,
    raw_trace: dict[str, Any],
    result: dict[str, Any],
    verification: dict[str, Any],
    started_at: str,
    secrets_to_redact: list[str],
) -> None:
    write_json(
        run_dir / "trace.json",
        redact(raw_trace, secrets=secrets_to_redact),
    )
    write_json(
        run_dir / "verification.json",
        redact(verification, secrets=secrets_to_redact),
    )
    write_json(
        run_dir / "resources.json",
        {
            "started_at": started_at,
            "finished_at": datetime.now(UTC).isoformat(),
            "wall_time_seconds": result["wall_time_seconds"],
            "cpus": manifest.limits.cpus,
            "memory": manifest.limits.memory,
            "pids_limit": manifest.limits.pids_limit,
            "container_timeout": manifest.limits.container_timeout,
            "command_timeout_seconds": manifest.limits.command_timeout_seconds,
        },
    )
    write_json(
        run_dir / "result.json",
        redact(result, secrets=secrets_to_redact),
    )


def run_gate_a(
    manifest: LoadedManifest,
    *,
    runs_dir: str | Path,
    upstream_base_url: str,
    upstream_api_key: str,
) -> dict[str, Any]:
    if not upstream_base_url.strip():
        raise ValueError("upstream_base_url must not be empty")
    if not upstream_api_key.strip():
        raise ValueError("upstream_api_key must not be empty")

    started_monotonic = time.monotonic()
    started_at = datetime.now(UTC).isoformat()
    run_dir = prepare_run_directory(
        manifest_path=manifest.manifest_path,
        prompt_path=manifest.prompt_path,
        runs_dir=Path(runs_dir),
        run_id=manifest.run_id,
    )
    test_patch_path: Path | None = None
    if manifest.test_patch_path is not None:
        test_patch_path = (
            run_dir / str(manifest.task.test_patch_file)
        ).resolve()
        test_patch_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(manifest.test_patch_path, test_patch_path)
    test_ids_path: Path | None = None
    if manifest.test_ids_path is not None:
        test_ids_path = (
            run_dir / str(manifest.task.test_ids_file)
        ).resolve()
        test_ids_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(manifest.test_ids_path, test_ids_path)
    local_token = secrets.token_urlsafe(32)
    secrets_to_redact = [upstream_api_key, local_token]
    proxy: ModelProxyServer | None = None
    proxy_started = False
    agent_environment: Any | None = None
    verification_environment: Any | None = None
    agent: Any | None = None
    raw_trace: dict[str, Any] = {}
    verification: dict[str, Any] = {}
    agent_baseline: dict[str, Any] = {}
    patch_text = ""
    patch_sha256 = ""
    status = "fail"
    failure_stage: str | None = None
    failure_message = ""
    secret_leak_detected = False
    stage = "environment"

    try:
        graph_gateway: MCPGraphContextClient | None = None
        if (
            manifest.experiment is not None
            and manifest.experiment.arm != "bash_only"
        ):
            stage = "mcp"
            graph_gateway = MCPGraphContextClient.from_manifest(manifest)
            graph_gateway.start()

        stage = "environment"
        proxy = ModelProxyServer(
            upstream_base_url=upstream_base_url,
            upstream_api_key=upstream_api_key,
            local_token=str(local_token),
            upstream_timeout=max(
                180,
                manifest.limits.command_timeout_seconds,
            ),
        )
        proxy.start()
        proxy_started = True

        config = build_mini_config(
            manifest,
            proxy_url=proxy.url,
            proxy_token=str(local_token),
        )
        agent_environment = get_environment(
            config["environment"],
            default_type="docker",
        )
        agent_baseline = _assert_clean_snapshot(
            agent_environment,
            manifest,
            stage="environment",
        )

        stage = "agent"
        model = get_model(config=config["model"])
        if graph_gateway is not None:
            agent_config = dict(config["agent"])
            agent_config.pop("agent_class", None)
            agent = ToolRoutingAgent(
                model,
                agent_environment,
                graph_gateway=graph_gateway,
                **agent_config,
            )
        else:
            agent = get_agent(
                model,
                agent_environment,
                config["agent"],
                default_type="default",
            )
        try:
            agent.run(manifest.task.prompt)
        except Exception as exc:
            raw_trace = _serialize_trace(agent)
            if graph_gateway is not None:
                raw_trace["graph_transport"] = graph_gateway.metadata
            raise GateARunError(
                "agent",
                f"{type(exc).__name__}: {exc}",
            ) from exc

        raw_trace = _serialize_trace(agent)
        if graph_gateway is not None:
            raw_trace["graph_transport"] = graph_gateway.metadata
        if _contains_secret(raw_trace, upstream_api_key):
            secret_leak_detected = True
            raise GateARunError(
                "security",
                "upstream API key appeared in the agent trace",
            )

        stage = "patch"
        patch_text = _export_patch(agent_environment)
        _assert_patch_paths_allowed(
            patch_text,
            manifest.task.protected_paths,
        )
        _assert_changed_paths_allowed(
            agent_environment,
            manifest.task.protected_paths,
        )
        if _contains_secret(patch_text, upstream_api_key):
            secret_leak_detected = True
            raise GateARunError(
                "security",
                "upstream API key appeared in the patch",
            )
        patch_path = run_dir / _PATCH_NAME
        patch_path.write_text(patch_text, encoding="utf-8")
        patch_sha256 = sha256_file(patch_path)
        (run_dir / "patch.sha256").write_text(
            patch_sha256 + "\n",
            encoding="utf-8",
        )

        stage = "environment"
        destroy_environment(agent_environment)
        agent_environment = None

        stage = "verification"
        verification_config = build_verification_mini_config(
            manifest,
            proxy_url=proxy.url,
            proxy_token=str(local_token),
        )
        verification_environment = get_environment(
            verification_config["environment"],
            default_type="docker",
        )
        verification = _verify_patch(
            verification_environment,
            manifest=manifest,
            patch_path=patch_path,
            test_patch_path=test_patch_path,
            test_ids_path=test_ids_path,
        )
        if _contains_secret(verification, upstream_api_key):
            secret_leak_detected = True
            raise GateARunError(
                "security",
                "upstream API key appeared in verification output",
            )
        if not verification["tests_passed"]:
            if verification.get("test") is None:
                failure_message = "patch could not be applied in a fresh container"
            else:
                returncode = verification["test"]["returncode"]
                failure_message = (
                    f"verification test command failed with exit code {returncode}"
                )
            failure_stage = "verification"
        else:
            status = "pass"
    except GateARunError as exc:
        failure_stage = exc.stage
        failure_message = str(exc)
        if exc.stage == "security":
            secret_leak_detected = True
    except Exception as exc:
        failure_stage = stage
        failure_message = f"{type(exc).__name__}: {exc}"
    finally:
        cleanup_errors: list[str] = []
        mcp_cleanup_failed = False
        for environment in (agent_environment, verification_environment):
            if environment is None:
                continue
            try:
                destroy_environment(environment)
            except Exception as exc:
                cleanup_errors.append(f"{type(exc).__name__}: {exc}")
        if proxy is not None and proxy_started:
            try:
                proxy.stop()
            except Exception as exc:
                cleanup_errors.append(f"{type(exc).__name__}: {exc}")
        if graph_gateway is not None:
            try:
                graph_gateway.stop()
            except Exception as exc:
                mcp_cleanup_failed = True
                cleanup_errors.append(f"{type(exc).__name__}: {exc}")
        if cleanup_errors:
            status = "fail"
            if failure_stage is None:
                failure_stage = (
                    "mcp" if mcp_cleanup_failed else "environment"
                )
            failure_message = "; ".join(
                part
                for part in [failure_message, *cleanup_errors]
                if part
            )

    if not raw_trace:
        raw_trace = _serialize_trace(agent)
    if not verification:
        verification = {
            "status": "not_run",
            "failure_stage": failure_stage,
            "failure_message": failure_message,
        }
    wall_time_seconds = round(time.monotonic() - started_monotonic, 3)
    result = {
        "status": status,
        "failure_stage": failure_stage,
        "failure_message": failure_message,
        "steps": int(getattr(agent, "n_calls", 0)),
        "wall_time_seconds": wall_time_seconds,
        "model_id": manifest.model.id,
        "agent_version": "2.4.6",
        "repo_url": manifest.task.repo_url,
        "base_commit": manifest.task.base_commit,
        "image": manifest.task.image,
        "patch_sha256": patch_sha256,
        "tests_passed": bool(verification.get("tests_passed", False)),
        "secret_leak_detected": secret_leak_detected,
    }
    if agent_baseline:
        result["baseline_normalization"] = agent_baseline
    if manifest.experiment is not None:
        result["arm"] = manifest.experiment.arm
        if graph_gateway is not None:
            result["graph_attribution"] = _graph_attribution(
                raw_trace,
                patch_text,
            )
            result["graph_transport"] = "mcp-stdio"
            result["mcp_version"] = graph_gateway.metadata["mcp_version"]
            result["mcp_tool_schema_sha256"] = (
                graph_gateway.metadata["tool_schema_sha256"]
            )
            result["mcp_listed_tool_schema_sha256"] = (
                graph_gateway.metadata["listed_tool_schema_sha256"]
            )
    _write_artifacts(
        run_dir=run_dir,
        manifest=manifest,
        raw_trace=raw_trace,
        result=result,
        verification=verification,
        started_at=started_at,
        secrets_to_redact=secrets_to_redact,
    )
    return result
