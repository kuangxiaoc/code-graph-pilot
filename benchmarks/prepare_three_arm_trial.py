from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import tarfile
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

from codegraph_agent.graph_index import (
    build_graph_snapshot,
    load_graph_snapshot,
    write_graph_snapshot,
)
from codegraph_agent.retrieval import ContextBudget, SeedIndex, build_context

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = Path("/private/tmp/swe-bench-verified.csv")
DEFAULT_SOURCE_MANIFEST = (
    ROOT / "examples" / "gate-b" / "pilot" / "source-task16.json"
)
DEFAULT_OUTPUT = ROOT / "examples" / "gate-b" / "three-arm"
SELECTION_SEED = "20261130-three-arm-v1"
QUOTAS = {
    "django/django": 5,
    "sympy/sympy": 3,
    "sphinx-doc/sphinx": 2,
    "matplotlib/matplotlib": 2,
    "scikit-learn/scikit-learn": 2,
    "astropy/astropy": 2,
    "pydata/xarray": 2,
    "pytest-dev/pytest": 2,
    "pylint-dev/pylint": 1,
    "psf/requests": 1,
    "mwaskom/seaborn": 1,
    "pallets/flask": 1,
}
ARMS = (
    ("bash_only", "bash_only"),
    ("mcp_one_hop", "one_hop"),
    ("mcp_ppr", "ppr"),
)
IMAGE_RE = re.compile(r"@sha256:[0-9a-f]{64}$")


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rank(instance_id: str) -> str:
    return _sha(f"{SELECTION_SEED}:{instance_id}")


def _load_rows(path: Path) -> list[dict[str, str]]:
    csv.field_size_limit(2**31 - 1)
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _excluded_tasks() -> set[str]:
    source = json.loads(DEFAULT_SOURCE_MANIFEST.read_text(encoding="utf-8"))
    return {
        *(task["instance_id"] for task in source["tasks"]),
        "psf__requests-5414",
    }


def select_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    excluded = _excluded_tasks()
    by_repo: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        if row["instance_id"] not in excluded:
            by_repo[row["repo"]].append(row)
    if set(by_repo) != set(QUOTAS):
        raise ValueError("dataset repository set changed")

    selected = []
    for repo, quota in QUOTAS.items():
        ranked = sorted(by_repo[repo], key=lambda row: _rank(row["instance_id"]))
        if len(ranked) < quota:
            raise ValueError(f"not enough candidates for {repo}")
        selected.extend(ranked[:quota])
    if len(selected) != 24:
        raise ValueError("selection must contain 24 tasks")
    return sorted(selected, key=lambda row: _rank(row["instance_id"]))


def _query(row: dict[str, str]) -> str:
    return row["problem_statement"].replace("\r\n", "\n").replace("\r", "\n")


def _patch_files(patch: str) -> list[str]:
    paths = set()
    for line in patch.splitlines():
        if line.startswith("+++ b/") and line != "+++ /dev/null":
            paths.add(line[6:])
    return sorted(paths)


def _fetch_source(
    row: dict[str, str],
    source_root: Path,
    archive_root: Path,
) -> Path:
    destination = source_root / row["instance_id"]
    if destination.is_dir():
        return destination

    archive_root.mkdir(parents=True, exist_ok=True)
    source_root.mkdir(parents=True, exist_ok=True)
    archive = archive_root / f"{row['instance_id']}.tar.gz"
    if not archive.is_file():
        url = (
            f"https://github.com/{row['repo']}/archive/"
            f"{row['base_commit']}.tar.gz"
        )
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "code-graph-pilot-three-arm-trial"},
        )
        with urllib.request.urlopen(request, timeout=180) as response:
            archive.write_bytes(response.read())

    temporary = archive_root / f".extract-{row['instance_id']}"
    shutil.rmtree(temporary, ignore_errors=True)
    temporary.mkdir()
    with tarfile.open(archive, "r:gz") as bundle:
        bundle.extractall(temporary, filter="data")
    children = [path for path in temporary.iterdir() if path.is_dir()]
    if len(children) != 1:
        raise ValueError(f"unexpected archive layout: {archive}")
    shutil.move(children[0], destination)
    shutil.rmtree(temporary)
    return destination


def _preflight(
    snapshot,
    source_root: Path,
    query: str,
    gold_files: list[str],
) -> dict[str, Any]:
    index = SeedIndex.build(snapshot, source_root)
    budget = ContextBudget(max_nodes=12, max_lines=240, max_bytes=24000)
    result = {}
    for method in ("one_hop", "ppr"):
        context = build_context(
            snapshot,
            source_root,
            issue=query,
            method=method,
            budget=budget,
            seed_index=index,
        )
        files = list(dict.fromkeys(node["file"] for node in context["nodes"]))
        result[method] = {
            "seed_status": context["seed_status"],
            "returns_gold_file": bool(set(files) & set(gold_files)),
            "output_bytes": context["output_bytes"],
            "estimated_tokens": context["estimated_tokens"],
            "truncated": context["truncated"],
        }
    return result


def _run_id(instance_id: str, arm: str) -> str:
    return f"three-arm-{instance_id.replace('_', '-')}-{arm.replace('_', '-')}"


def _manifest(
    row: dict[str, str],
    *,
    arm: str,
    manifest_arm: str,
    image: str,
    snapshot_sha256: str,
    protected_paths: list[str],
) -> dict[str, Any]:
    task: dict[str, Any] = {
        "id": row["instance_id"],
        "repo_url": f"https://github.com/{row['repo']}.git",
        "base_commit": row["base_commit"],
        "image": image,
        "workspace": "/testbed",
        "prompt_file": "issue.md",
        "test_patch_file": "test.patch",
        "test_ids_file": "test-ids.json",
        "test_command": (
            "python /tmp/codegraph-swebench-verify.py "
            "/tmp/codegraph-gate-a-test-ids.json"
        ),
        "protected_paths": protected_paths,
    }
    experiment: dict[str, Any] = {"arm": manifest_arm}
    if manifest_arm != "bash_only":
        experiment["graph"] = {
            "snapshot_file": "snapshot.json",
            "snapshot_sha256": snapshot_sha256,
            "source_root": (
                f"../../../../source/{row['instance_id']}"
            ),
            "max_nodes": 12,
            "max_lines": 240,
            "max_bytes": 24000,
        }
    return {
        "schema_version": 1,
        "run_id": _run_id(row["instance_id"], arm),
        "task": task,
        "model": {
            "id": "qwen3.7-flash-2026-07-15",
            "base_url_env": "QWEN_BASE_URL",
            "api_key_env": "QWEN_API_KEY",
            "reasoning_effort": "high",
        },
        "limits": {
            "max_steps": 60,
            "cost_limit_usd": 1.0,
            "agent_timeout_seconds": 1800,
            "command_timeout_seconds": 120,
            "container_timeout": "30m",
            "cpus": 2,
            "memory": "4g",
            "pids_limit": 512,
        },
        "experiment": experiment,
    }


def prepare(
    *,
    dataset: Path,
    image_map_path: Path,
    output: Path,
    source_root: Path,
    archive_root: Path,
) -> dict[str, Any]:
    rows = select_rows(_load_rows(dataset))
    image_map = json.loads(image_map_path.read_text(encoding="utf-8"))
    if set(image_map) != {row["instance_id"] for row in rows}:
        raise ValueError("image map must match the selected 24 tasks")

    output.mkdir(parents=True, exist_ok=True)
    task_records = []
    for row in rows:
        task_dir = output / row["instance_id"]
        task_dir.mkdir(parents=True, exist_ok=True)
        query = _query(row)
        fail_to_pass = json.loads(row["FAIL_TO_PASS"])
        pass_to_pass = json.loads(row["PASS_TO_PASS"])
        test_ids = {
            "fail_to_pass": fail_to_pass,
            "pass_to_pass": pass_to_pass,
        }
        gold_files = _patch_files(row["patch"])
        protected_paths = _patch_files(row["test_patch"])
        source = _fetch_source(row, source_root, archive_root)
        snapshot = build_graph_snapshot(
            source,
            repo_url=f"https://github.com/{row['repo']}.git",
            base_commit=row["base_commit"],
        )
        rebuilt = build_graph_snapshot(
            source,
            repo_url=f"https://github.com/{row['repo']}.git",
            base_commit=row["base_commit"],
        )
        if rebuilt.sha256 != snapshot.sha256:
            raise ValueError(f"snapshot rebuild mismatch: {row['instance_id']}")

        (task_dir / "issue.md").write_bytes(query.encode("utf-8"))
        (task_dir / "test.patch").write_bytes(
            row["test_patch"].encode("utf-8")
        )
        test_ids_payload = (
            json.dumps(
                test_ids,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )
        (task_dir / "test-ids.json").write_bytes(
            test_ids_payload.encode("utf-8")
        )
        write_graph_snapshot(task_dir / "snapshot.json", snapshot)
        loaded = load_graph_snapshot(task_dir / "snapshot.json")
        if loaded.sha256 != snapshot.sha256:
            raise ValueError(f"snapshot load mismatch: {row['instance_id']}")

        image = image_map[row["instance_id"]]
        if not IMAGE_RE.search(image):
            raise ValueError(f"image is not digest-pinned: {row['instance_id']}")
        manifests = {}
        for arm, manifest_arm in ARMS:
            payload = _manifest(
                row,
                arm=arm,
                manifest_arm=manifest_arm,
                image=image,
                snapshot_sha256=snapshot.sha256,
                protected_paths=protected_paths,
            )
            path = task_dir / f"manifest-{arm.replace('_', '-')}.yaml"
            path.write_text(
                yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
                encoding="utf-8",
            )
            manifests[arm] = path

        task_records.append(
            {
                "instance_id": row["instance_id"],
                "repo": row["repo"],
                "repo_url": f"https://github.com/{row['repo']}.git",
                "base_commit": row["base_commit"],
                "image": image,
                "issue_sha256": _sha(query),
                "source_problem_statement_sha256": _sha(
                    row["problem_statement"]
                ),
                "test_patch_sha256": _sha(row["test_patch"]),
                "test_ids_sha256": _sha(test_ids_payload),
                "fail_to_pass": fail_to_pass,
                "pass_to_pass_count": len(pass_to_pass),
                "snapshot_sha256": snapshot.sha256,
                "snapshot_source_rebuild_matches": True,
                "graph": {
                    "files": len(snapshot.files),
                    "nodes": len(snapshot.nodes),
                    "edges": len(snapshot.edges),
                    "residual_files": len(snapshot.residual_files),
                },
                "gold_files": gold_files,
                "protected_paths": protected_paths,
                "preflight_current_seed": _preflight(
                    snapshot,
                    source,
                    query,
                    gold_files,
                ),
                "manifests": {
                    arm: path.relative_to(output).as_posix()
                    for arm, path in manifests.items()
                },
            }
        )

    source_manifest = {
        "schema_version": 1,
        "dataset": {
            "official": "princeton-nlp/SWE-bench_Verified",
            "mirror": "harrywang/swe-bench-verified",
            "mirror_version": 1,
            "csv_sha256": _file_sha(dataset),
        },
        "selection": {
            "seed": SELECTION_SEED,
            "rule": (
                "Exclude Task 16 and Gate A. Within every repository, rank "
                "sha256(seed + ':' + instance_id) and select the repository "
                "quota. All 12 repositories are represented. Retrieval "
                "preflight outcomes do not affect selection."
            ),
            "quotas": QUOTAS,
            "selection_script_sha256": _file_sha(Path(__file__)),
        },
        "tasks": task_records,
    }
    source_path = output / "source-three-arm.json"
    source_path.write_text(
        json.dumps(source_manifest, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )

    run_rows = []
    for task in task_records:
        for arm, _ in ARMS:
            path = output / task["manifests"][arm]
            run_rows.append(
                {
                    "instance_id": task["instance_id"],
                    "arm": arm,
                    "run_id": _run_id(task["instance_id"], arm),
                    "manifest": path.relative_to(ROOT).as_posix(),
                    "manifest_sha256": _file_sha(path),
                }
            )
    run_rows.sort(
        key=lambda row: _sha(
            f"{SELECTION_SEED}:run-order:{row['instance_id']}:{row['arm']}"
        )
    )
    for sequence, row in enumerate(run_rows, 1):
        row["sequence"] = sequence

    protocol = {
        "schema_version": 1,
        "status": "frozen_pre_model",
        "purpose": "Engineering validation of bash_only, mcp_one_hop, and mcp_ppr.",
        "selection_seed": SELECTION_SEED,
        "source_manifest": source_path.relative_to(ROOT).as_posix(),
        "source_manifest_sha256": _file_sha(source_path),
        "repetitions": 1,
        "arms": [
            {"id": arm, "manifest_arm": manifest_arm}
            for arm, manifest_arm in ARMS
        ],
        "limits": {
            "max_steps": 60,
            "per_run_cost_limit_usd": 1.0,
            "agent_timeout_seconds": 1800,
            "command_timeout_seconds": 120,
            "container_timeout": "30m",
            "cpus": 2,
            "memory": "4g",
            "pids_limit": 512,
        },
        "budget": {
            "tasks": 24,
            "runs": 72,
            "total_configured_cap_usd": 72.0,
        },
        "verification_contract": (
            "Run the frozen FAIL_TO_PASS list first and, only if it passes, "
            "the frozen PASS_TO_PASS list. A task passes only when both return 0."
        ),
        "run_order": run_rows,
        "failure_policy": (
            "Every scheduled run executes once and remains in the denominator. "
            "Do not replace tasks or rerun individual arms after model execution."
        ),
        "stop_rules": [
            "Stop the queue only for a security invariant violation.",
            "Record individual model, Docker, MCP, patch, timeout, or test "
            "failures and continue the remaining schedule.",
            "Do not stop because an arm underperforms or a graph tool is unused.",
        ],
        "claim_limit": (
            "This one-repeat engineering matrix supports descriptive task-level "
            "outcomes and infrastructure diagnostics, not statistical significance."
        ),
    }
    protocol_path = output / "manifest-three-arm.yaml"
    protocol_path.write_text(
        yaml.safe_dump(protocol, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return {
        "protocol": str(protocol_path),
        "protocol_sha256": _file_sha(protocol_path),
        "source_manifest": str(source_path),
        "source_manifest_sha256": _file_sha(source_path),
        "tasks": len(task_records),
        "runs": len(run_rows),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--image-map", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--source-root",
        type=Path,
        default=ROOT / "source",
    )
    parser.add_argument(
        "--archive-root",
        type=Path,
        default=Path("/private/tmp/codegraph-three-arm-archives"),
    )
    parser.add_argument("--list-selected", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.list_selected:
        selected = select_rows(_load_rows(args.dataset))
        print("\n".join(row["instance_id"] for row in selected))
        return 0
    if args.image_map is None:
        raise ValueError("--image-map is required unless --list-selected is used")
    result = prepare(
        dataset=args.dataset,
        image_map_path=args.image_map,
        output=args.output,
        source_root=args.source_root,
        archive_root=args.archive_root,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
