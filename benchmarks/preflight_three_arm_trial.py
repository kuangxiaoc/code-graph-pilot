from __future__ import annotations

import argparse
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from minisweagent.environments import get_environment

from benchmarks.prepare_three_arm_trial import _load_rows
from benchmarks.run_three_arm_trial import DEFAULT_PROTOCOL, _load_protocol
from codegraph_agent.artifacts import write_json
from codegraph_agent.manifest import load_manifest
from codegraph_agent.runner import _verify_patch, destroy_environment
from codegraph_agent.runtime_config import build_verification_mini_config

ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _gold_patch_path(
    task: dict[str, Any],
    row: dict[str, str],
    gold_dir: Path,
) -> Path:
    path = gold_dir / f"{task['instance_id']}.patch"
    if not path.is_file() or _sha256(path) != task["gold_patch_sha256"]:
        temporary = path.with_suffix(".patch.tmp")
        temporary.write_bytes(row["patch"].encode("utf-8"))
        os.replace(temporary, path)
    if _sha256(path) != task["gold_patch_sha256"]:
        raise ValueError(f"gold patch hash mismatch: {task['instance_id']}")
    return path


def _preflight_one(
    task: dict[str, Any],
    row: dict[str, str],
    *,
    output: Path,
    gold_dir: Path,
    manifest_root: Path,
) -> dict[str, Any]:
    task_output = output / task["instance_id"]
    task_output.mkdir(parents=True, exist_ok=False)
    manifest = load_manifest(manifest_root / task["manifests"]["bash_only"])
    config = build_verification_mini_config(
        manifest,
        proxy_url="http://127.0.0.1:0/v1",
        proxy_token="preflight-only",
    )
    environment = None
    try:
        environment = get_environment(
            config["environment"],
            default_type="docker",
        )
        verification = _verify_patch(
            environment,
            manifest=manifest,
            patch_path=_gold_patch_path(task, row, gold_dir),
            test_patch_path=manifest.test_patch_path,
            test_ids_path=manifest.test_ids_path,
        )
        result = {
            "status": "pass" if verification["tests_passed"] else "fail",
            "instance_id": task["instance_id"],
            "verification": verification,
        }
    except Exception as exc:
        result = {
            "status": "fail",
            "instance_id": task["instance_id"],
            "failure": f"{type(exc).__name__}: {exc}",
        }
    finally:
        try:
            destroy_environment(environment)
        except Exception as exc:
            result["cleanup_failure"] = f"{type(exc).__name__}: {exc}"
            result["status"] = "fail"
    write_json(task_output / "result.json", result)
    if "verification" in result:
        write_json(task_output / "verification.json", result["verification"])
    return result


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path("/private/tmp/swe-bench-verified.csv"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "runs" / "three-arm-preflight",
    )
    parser.add_argument(
        "--gold-dir",
        type=Path,
        default=Path("/private/tmp/codegraph-three-arm-gold"),
    )
    parser.add_argument("--workers", type=int, default=3)
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.workers != 3:
        raise ValueError("gold preflight requires exactly 3 workers")
    protocol = _load_protocol(args.protocol.resolve())
    source_path = ROOT / protocol["source_manifest"]
    source = json.loads(source_path.read_text(encoding="utf-8"))
    manifest_root = source_path.parent
    rows = {
        row["instance_id"]: row
        for row in _load_rows(args.dataset)
    }
    tasks = source["tasks"]
    if set(rows) & {task["instance_id"] for task in tasks} != {
        task["instance_id"] for task in tasks
    }:
        raise ValueError("dataset does not contain every frozen task")

    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"preflight output already exists: {output}")
    output.mkdir(parents=True)
    args.gold_dir.mkdir(parents=True, exist_ok=True)
    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                _preflight_one,
                task,
                rows[task["instance_id"]],
                output=output,
                gold_dir=args.gold_dir,
                manifest_root=manifest_root,
            ): task["instance_id"]
            for task in tasks
        }
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            print(
                f"{result['status'].upper()} {result['instance_id']}",
                flush=True,
            )

    summary = {
        "status": (
            "pass"
            if all(result["status"] == "pass" for result in results)
            else "fail"
        ),
        "tasks": len(results),
        "passed": sum(result["status"] == "pass" for result in results),
        "failed": sum(result["status"] == "fail" for result in results),
    }
    write_json(output / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
