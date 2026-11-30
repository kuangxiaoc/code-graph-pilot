from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values

from benchmarks.prepare_three_arm_trial import _tree_sha256

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROTOCOL = ROOT / "examples" / "gate-b" / "three-arm" / "manifest-three-arm.yaml"
SOURCE_PROVENANCE = ".codegraph-source.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _repo_path(value: str) -> Path:
    path = (ROOT / value).resolve()
    path.relative_to(ROOT)
    return path


def _git(*args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def _check_runtime_revision(revision: str) -> None:
    _git("merge-base", "--is-ancestor", revision, "HEAD")
    changed = _git(
        "diff",
        "--name-only",
        revision,
        "HEAD",
        "--",
        "src",
        "benchmarks",
        "pyproject.toml",
        "uv.lock",
    )
    if changed:
        raise ValueError("runtime code differs from frozen revision")
    if _git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("runtime worktree is not clean")


def _load_protocol(path: Path) -> dict[str, Any]:
    protocol = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(protocol, dict):
        raise ValueError("protocol must be a YAML object")
    if protocol.get("status") != "frozen_pre_model":
        raise ValueError("protocol is not frozen_pre_model")
    if protocol.get("repetitions") != 1:
        raise ValueError("protocol must schedule exactly one repetition")
    runs = protocol.get("run_order")
    budget = protocol.get("budget")
    if not isinstance(budget, dict):
        raise ValueError("protocol budget must be an object")
    task_count = budget.get("tasks")
    run_count = budget.get("runs")
    if not isinstance(task_count, int) or not isinstance(run_count, int):
        raise ValueError("protocol budget counts must be integers")
    if run_count != task_count * 3:
        raise ValueError("protocol budget must schedule three runs per task")
    if not isinstance(runs, list) or len(runs) != run_count:
        raise ValueError(
            f"protocol must contain exactly {run_count} scheduled runs"
        )

    source = _repo_path(protocol["source_manifest"])
    if _sha256(source) != protocol["source_manifest_sha256"]:
        raise ValueError("source manifest hash does not match protocol")
    source_payload = json.loads(source.read_text(encoding="utf-8"))
    tasks = {
        task["instance_id"]: task
        for task in source_payload.get("tasks", [])
    }
    if len(tasks) < task_count:
        raise ValueError("source manifest does not contain enough tasks")
    _check_runtime_revision(protocol["runtime_revision"])

    expected_arms = {"bash_only", "mcp_one_hop", "mcp_ppr"}
    run_ids = set()
    grouped: dict[str, set[str]] = {}
    validated_tasks = set()
    for sequence, row in enumerate(runs, 1):
        if row.get("sequence") != sequence:
            raise ValueError("run sequence must be contiguous and ordered")
        run_id = row["run_id"]
        if run_id in run_ids:
            raise ValueError(f"duplicate run_id: {run_id}")
        run_ids.add(run_id)
        grouped.setdefault(row["instance_id"], set()).add(row["arm"])
        manifest = _repo_path(row["manifest"])
        if _sha256(manifest) != row["manifest_sha256"]:
            raise ValueError(f"manifest hash mismatch: {run_id}")
        if row["instance_id"] not in validated_tasks:
            task = tasks.get(row["instance_id"])
            if task is None:
                raise ValueError(f"missing task record: {row['instance_id']}")
            task_dir = manifest.parent
            expected_files = {
                "issue.md": task["issue_sha256"],
                "test.patch": task["test_patch_sha256"],
                "test-ids.json": task["test_ids_sha256"],
                "snapshot.json": task["snapshot_file_sha256"],
            }
            for name, expected_sha256 in expected_files.items():
                if _sha256(task_dir / name) != expected_sha256:
                    raise ValueError(
                        f"frozen input hash mismatch: {task_dir / name}"
                    )
            source_root = _repo_path(task["source_root"])
            marker = json.loads(
                (source_root / SOURCE_PROVENANCE).read_text(encoding="utf-8")
            )
            if (
                marker.get("repo") != task["repo"]
                or marker.get("base_commit") != task["base_commit"]
                or marker.get("tree_sha256") != task["source_tree_sha256"]
                or _tree_sha256(source_root) != task["source_tree_sha256"]
            ):
                raise ValueError(f"source tree hash mismatch: {source_root}")
            validated_tasks.add(row["instance_id"])

    if len(grouped) != task_count or any(
        arms != expected_arms for arms in grouped.values()
    ):
        raise ValueError(
            f"protocol must contain {task_count} complete three-arm tasks"
        )
    return protocol


def _check_env_file(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"environment file does not exist: {path}")
    values = dotenv_values(path)
    missing = [
        name
        for name in ("QWEN_BASE_URL", "QWEN_API_KEY")
        if not str(values.get(name, "")).strip()
    ]
    if missing:
        raise ValueError(
            "environment file is missing non-empty values: "
            + ", ".join(missing)
        )


def _run_one(
    row: dict[str, Any],
    *,
    runs_dir: Path,
    logs_dir: Path,
    env_file: Path,
) -> dict[str, Any]:
    run_id = row["run_id"]
    started_at = _now()
    command = [
        sys.executable,
        "-m",
        "codegraph_agent.cli",
        "run",
        row["manifest"],
        "--runs-dir",
        str(runs_dir),
        "--env-file",
        str(env_file),
    ]
    environment = os.environ.copy()
    environment["PYTHONUNBUFFERED"] = "1"
    with (logs_dir / f"{row['sequence']:03d}-{run_id}.log").open(
        "w",
        encoding="utf-8",
    ) as log:
        completed = subprocess.run(
            command,
            cwd=ROOT,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )

    result_path = runs_dir / run_id / "result.json"
    result: dict[str, Any] | None = None
    if result_path.is_file():
        result = json.loads(result_path.read_text(encoding="utf-8"))
    return {
        "sequence": row["sequence"],
        "instance_id": row["instance_id"],
        "arm": row["arm"],
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": _now(),
        "command_returncode": completed.returncode,
        "artifact_status": result.get("status") if result else None,
        "tests_passed": result.get("tests_passed") if result else None,
        "failure_stage": result.get("failure_stage") if result else None,
        "worker_status": "finished" if result else "finished_without_result",
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument(
        "--runs-dir",
        type=Path,
        default=ROOT / "runs" / "three-arm",
    )
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument("--workers", type=int, default=3)
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.workers != 3:
        raise ValueError("this frozen protocol requires exactly 3 workers")
    protocol = _load_protocol(args.protocol.resolve())
    env_file = args.env_file.resolve()
    _check_env_file(env_file)

    runs_dir = args.runs_dir.resolve()
    if runs_dir.exists():
        raise FileExistsError(f"runs directory already exists: {runs_dir}")
    logs_dir = runs_dir / "_orchestrator" / "logs"
    logs_dir.mkdir(parents=True)
    state_path = runs_dir / "_orchestrator" / "state.json"
    state: dict[str, Any] = {
        "protocol": str(args.protocol.resolve()),
        "protocol_sha256": _sha256(args.protocol.resolve()),
        "runtime_revision": protocol["runtime_revision"],
        "runtime_head": _git("rev-parse", "HEAD"),
        "runtime_worktree_clean": True,
        "workers": args.workers,
        "started_at": _now(),
        "status": "running",
        "runs": {
            row["run_id"]: {
                "sequence": row["sequence"],
                "instance_id": row["instance_id"],
                "arm": row["arm"],
                "status": "pending",
            }
            for row in protocol["run_order"]
        },
    }
    _write_json(state_path, state)

    security_stop = False
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                _run_one,
                row,
                runs_dir=runs_dir,
                logs_dir=logs_dir,
                env_file=env_file,
            ): row["run_id"]
            for row in protocol["run_order"]
        }
        for future in as_completed(futures):
            run_id = futures[future]
            if future.cancelled():
                continue
            try:
                completed = future.result()
                status = completed.pop("worker_status")
                state["runs"][run_id] = {"status": status, **completed}
                if (
                    completed.get("artifact_status") == "fail"
                    and completed.get("failure_stage") == "security"
                ):
                    security_stop = True
                    state["security_stop_triggered_by"] = run_id
                    for pending, pending_run_id in futures.items():
                        if not pending.done() and pending.cancel():
                            state["runs"][pending_run_id] = {
                                "status": "stopped_by_security",
                                "security_stop_triggered_by": run_id,
                            }
            except Exception as exc:
                state["runs"][run_id] = {
                    "status": "worker_error",
                    "error": f"{type(exc).__name__}: {exc}",
                    "finished_at": _now(),
                }
            _write_json(state_path, state)

    incomplete = [
        run_id
        for run_id, result in state["runs"].items()
        if result["status"] != "finished"
    ]
    state["finished_at"] = _now()
    if security_stop:
        state["status"] = "stopped_by_security"
    elif not incomplete:
        state["status"] = "completed"
    else:
        state["status"] = "completed_with_errors"
    state["finished_runs"] = sum(
        result["status"] == "finished"
        for result in state["runs"].values()
    )
    state["incomplete_run_ids"] = incomplete
    _write_json(state_path, state)
    print(
        json.dumps(
            {
                "state": str(state_path),
                "status": state["status"],
                "finished_runs": state["finished_runs"],
                "incomplete_runs": len(incomplete),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if not incomplete and not security_stop else 1


if __name__ == "__main__":
    raise SystemExit(main())
