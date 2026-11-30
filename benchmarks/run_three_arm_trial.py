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

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROTOCOL = ROOT / "examples" / "gate-b" / "three-arm" / "manifest-three-arm.yaml"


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


def _load_protocol(path: Path) -> dict[str, Any]:
    protocol = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(protocol, dict):
        raise ValueError("protocol must be a YAML object")
    if protocol.get("status") != "frozen_pre_model":
        raise ValueError("protocol is not frozen_pre_model")
    if protocol.get("repetitions") != 1:
        raise ValueError("protocol must schedule exactly one repetition")
    runs = protocol.get("run_order")
    if not isinstance(runs, list) or len(runs) != 72:
        raise ValueError("protocol must contain exactly 72 scheduled runs")

    source = _repo_path(protocol["source_manifest"])
    if _sha256(source) != protocol["source_manifest_sha256"]:
        raise ValueError("source manifest hash does not match protocol")

    expected_arms = {"bash_only", "mcp_one_hop", "mcp_ppr"}
    run_ids = set()
    grouped: dict[str, set[str]] = {}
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

    if len(grouped) != 24 or any(arms != expected_arms for arms in grouped.values()):
        raise ValueError("protocol must contain 24 complete three-arm tasks")
    return protocol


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

    runs_dir = args.runs_dir.resolve()
    if runs_dir.exists():
        raise FileExistsError(f"runs directory already exists: {runs_dir}")
    logs_dir = runs_dir / "_orchestrator" / "logs"
    logs_dir.mkdir(parents=True)
    state_path = runs_dir / "_orchestrator" / "state.json"
    state: dict[str, Any] = {
        "protocol": str(args.protocol.resolve()),
        "protocol_sha256": _sha256(args.protocol.resolve()),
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

    env_file = args.env_file.resolve()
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
            try:
                state["runs"][run_id] = {
                    "status": "finished",
                    **future.result(),
                }
            except Exception as exc:
                state["runs"][run_id] = {
                    "status": "worker_error",
                    "error": f"{type(exc).__name__}: {exc}",
                    "finished_at": _now(),
                }
            _write_json(state_path, state)

    unfinished = [
        run_id
        for run_id, result in state["runs"].items()
        if result["status"] != "finished"
    ]
    state["finished_at"] = _now()
    state["status"] = "completed" if not unfinished else "completed_with_errors"
    state["finished_runs"] = sum(
        result["status"] == "finished"
        for result in state["runs"].values()
    )
    state["unfinished_run_ids"] = unfinished
    _write_json(state_path, state)
    print(
        json.dumps(
            {
                "state": str(state_path),
                "status": state["status"],
                "finished_runs": state["finished_runs"],
                "unfinished_runs": len(unfinished),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if not unfinished else 1


if __name__ == "__main__":
    raise SystemExit(main())
