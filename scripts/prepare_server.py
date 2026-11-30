#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE_MANIFEST = (
    ROOT / "examples" / "gate-b" / "three-arm" / "source-three-arm.json"
)
DEFAULT_PROTOCOL = (
    ROOT / "examples" / "gate-b" / "three-arm" / "manifest-three-arm.yaml"
)
PROVENANCE = ".codegraph-source.json"
REQUIRED_ENV = ("QWEN_BASE_URL", "QWEN_API_KEY")


def _tree_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if ".git" in relative.parts or relative.as_posix() == PROVENANCE:
            continue
        if path.is_symlink():
            kind = b"symlink"
            content = os.readlink(path).encode("utf-8")
        elif path.is_file():
            kind = b"file"
            content = path.read_bytes()
        else:
            continue
        digest.update(kind + b"\0" + relative.as_posix().encode("utf-8") + b"\0")
        digest.update(content)
        digest.update(b"\0")
    return digest.hexdigest()


def _write_provenance(destination: Path, task: dict[str, Any]) -> None:
    payload = {
        "repo": task["repo"],
        "base_commit": task["base_commit"],
        "tree_sha256": _tree_sha256(destination),
    }
    (destination / PROVENANCE).write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _validate_source(destination: Path, task: dict[str, Any]) -> bool:
    if not destination.exists():
        return False
    if not destination.is_dir():
        raise ValueError(f"source path is not a directory: {destination}")
    marker = destination / PROVENANCE
    try:
        payload = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"source directory lacks valid provenance: {destination}"
        ) from exc
    if (
        payload.get("repo") != task["repo"]
        or payload.get("base_commit") != task["base_commit"]
        or payload.get("tree_sha256") != _tree_sha256(destination)
        or payload.get("tree_sha256") != task["source_tree_sha256"]
    ):
        raise ValueError(
            f"source provenance mismatch: {destination}; "
            "remove it only after confirming it is not user work"
        )
    return True


def _materialize_source(destination: Path, task: dict[str, Any]) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    url = (
        f"https://github.com/{task['repo']}/archive/"
        f"{task['base_commit']}.tar.gz"
    )
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "code-graph-pilot-server-bootstrap"},
    )
    with tempfile.TemporaryDirectory(
        prefix=f".{task['instance_id']}-",
        dir=destination.parent,
    ) as temporary:
        temporary_path = Path(temporary)
        archive = temporary_path / "source.tar.gz"
        with urllib.request.urlopen(request, timeout=180) as response:
            archive.write_bytes(response.read())
        extracted_root = temporary_path / "extracted"
        extracted_root.mkdir()
        with tarfile.open(archive, "r:gz") as bundle:
            bundle.extractall(extracted_root, filter="data")
        children = [path for path in extracted_root.iterdir() if path.is_dir()]
        if len(children) != 1:
            raise ValueError(f"unexpected archive layout: {task['instance_id']}")
        extracted = children[0]
        shutil.rmtree(extracted / ".git", ignore_errors=True)
        _write_provenance(extracted, task)
        if destination.exists():
            raise FileExistsError(f"source destination already exists: {destination}")
        os.replace(extracted, destination)


def _read_env(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError(
            f"missing {path}; copy .env.example and fill it on the server"
        )
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key.strip()] = value
    missing = [name for name in REQUIRED_ENV if not values.get(name)]
    if missing:
        raise ValueError(f"missing non-empty values in .env: {', '.join(missing)}")


def _docker(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args],
        check=False,
        capture_output=True,
        text=True,
    )


def _check_docker_host() -> None:
    if platform.system() != "Linux" or platform.machine() not in {
        "x86_64",
        "amd64",
    }:
        raise ValueError("Docker images require a Linux x86_64 host")
    result = _docker("info", "--format", "{{.ServerVersion}}")
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"Docker daemon is unavailable: {message}")


def _image_exists(image: str) -> bool:
    return _docker("image", "inspect", image).returncode == 0


def _pull_image(image: str) -> None:
    result = _docker("pull", image)
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"docker pull failed for {image}: {message}")


def _load_tasks(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    tasks = payload.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("source manifest must contain a non-empty tasks list")
    return tasks


def _load_protocol_task_ids(path: Path) -> set[str]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    runs = payload.get("run_order") if isinstance(payload, dict) else None
    if not isinstance(runs, list) or not runs:
        raise ValueError("protocol must contain a non-empty run_order")
    task_ids = {
        row.get("instance_id")
        for row in runs
        if isinstance(row, dict) and row.get("instance_id")
    }
    if not task_ids:
        raise ValueError("protocol run_order does not name any tasks")
    return task_ids


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare fixed sources and validate a server host."
    )
    parser.add_argument(
        "--source-manifest",
        type=Path,
        default=DEFAULT_SOURCE_MANIFEST,
        help="frozen source manifest",
    )
    parser.add_argument(
        "--protocol",
        type=Path,
        default=DEFAULT_PROTOCOL,
        help="frozen run protocol used to select tasks",
    )
    parser.add_argument(
        "--include-excluded",
        action="store_true",
        help="include tasks excluded by the run protocol",
    )
    parser.add_argument(
        "--source-root",
        type=Path,
        default=ROOT / "source",
        help="destination for fixed source checkouts",
    )
    parser.add_argument(
        "--check-env",
        action="store_true",
        help="require non-empty model endpoint and key in .env",
    )
    parser.add_argument(
        "--pull-images",
        action="store_true",
        help="pull missing Docker images pinned by the source manifest",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="verify existing sources without downloading",
    )
    parser.add_argument(
        "--task",
        action="append",
        default=[],
        help="limit work to one task id; repeatable",
    )
    return parser


def main() -> int:
    args = _parser().parse_args()
    manifest_path = args.source_manifest.expanduser().resolve()
    source_root = args.source_root.expanduser()
    if not source_root.is_absolute():
        source_root = (ROOT / source_root).resolve()

    tasks = _load_tasks(manifest_path)
    all_task_ids = {task["instance_id"] for task in tasks}
    excluded_tasks: list[str] = []
    if not args.include_excluded:
        protocol_path = args.protocol.expanduser().resolve()
        protocol_ids = _load_protocol_task_ids(protocol_path)
        missing = protocol_ids - all_task_ids
        if missing:
            raise ValueError(
                "protocol tasks are missing from the source manifest: "
                + ", ".join(sorted(missing))
            )
        excluded_tasks = sorted(all_task_ids - protocol_ids)
        tasks = [
            task for task in tasks if task["instance_id"] in protocol_ids
        ]
    if args.task:
        requested = set(args.task)
        unavailable = requested - all_task_ids
        if unavailable:
            raise ValueError(
                f"unknown tasks: {', '.join(sorted(unavailable))}"
            )
        excluded_requested = requested - {task["instance_id"] for task in tasks}
        if excluded_requested and not args.include_excluded:
            raise ValueError(
                "tasks are excluded by the protocol: "
                + ", ".join(sorted(excluded_requested))
            )
        tasks = [task for task in tasks if task["instance_id"] in requested]

    summary: dict[str, Any] = {
        "status": "server-prepared",
        "source_manifest": str(manifest_path),
        "source_root": str(source_root),
        "tasks": len(tasks),
        "excluded_tasks": excluded_tasks,
        "sources_created": 0,
        "sources_verified": 0,
        "images_pulled": 0,
        "images_ready": 0,
        "environment_checked": False,
    }

    if args.check_env:
        _read_env(ROOT / ".env")
        summary["environment_checked"] = True

    for task in tasks:
        destination = source_root / task["instance_id"]
        if _validate_source(destination, task):
            summary["sources_verified"] += 1
            continue
        if args.verify_only:
            raise FileNotFoundError(f"source checkout is missing: {destination}")
        _materialize_source(destination, task)
        summary["sources_created"] += 1

    if args.pull_images:
        _check_docker_host()
        for task in tasks:
            image = task["image"]
            if _image_exists(image):
                summary["images_ready"] += 1
                continue
            print(f"[pull] {task['instance_id']}", file=sys.stderr, flush=True)
            _pull_image(image)
            summary["images_pulled"] += 1
            summary["images_ready"] += 1

    free_bytes = shutil.disk_usage(ROOT).free
    summary["free_disk_gb"] = round(free_bytes / 1_000_000_000, 1)
    if free_bytes < 100_000_000_000:
        summary["warnings"] = [
            "less than 100 GB free; Docker image cache may exhaust the disk"
        ]

    if args.verify_only:
        summary["status"] = "server-verified"
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def _entrypoint() -> int:
    try:
        return main()
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(_entrypoint())
