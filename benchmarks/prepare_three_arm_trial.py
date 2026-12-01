from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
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
CURRENT_SOURCE_MANIFEST = (
    ROOT / "examples" / "gate-b" / "three-arm" / "source-three-arm.json"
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
SWE_BENCH_VERSION = "3.0.17"
SWE_BENCH_WHEEL_SHA256 = (
    "5a2f6c6d6df164d81474e6901275e73802dc5817905c82902438928544c593b3"
)
TEST_PARSERS = {
    "astropy/astropy": "pytest_v2",
    "django/django": "django",
    "matplotlib/matplotlib": "matplotlib",
    "mwaskom/seaborn": "seaborn",
    "pallets/flask": "pytest",
    "psf/requests": "pytest_options",
    "pydata/xarray": "pytest",
    "pylint-dev/pylint": "pytest_options",
    "pytest-dev/pytest": "pytest",
    "scikit-learn/scikit-learn": "pytest_v2",
    "sphinx-doc/sphinx": "pytest_v2",
    "sympy/sympy": "sympy",
}
DJANGO_TEST_COMMAND = (
    "./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1"
)
PYTEST_COMMAND = "pytest -rA"
SYMPY_TEST_COMMAND = (
    "PYTHONWARNINGS='ignore::UserWarning,ignore::SyntaxWarning' "
    "bin/test -C --verbose"
)
TEST_COMMANDS = {
    ("astropy/astropy", "4.3"): PYTEST_COMMAND,
    ("astropy/astropy", "5.2"): PYTEST_COMMAND,
    ("django/django", "3.0"): DJANGO_TEST_COMMAND,
    ("django/django", "3.2"): DJANGO_TEST_COMMAND,
    ("django/django", "4.1"): DJANGO_TEST_COMMAND,
    ("django/django", "4.2"): DJANGO_TEST_COMMAND,
    ("matplotlib/matplotlib", "3.4"): PYTEST_COMMAND,
    ("matplotlib/matplotlib", "3.5"): PYTEST_COMMAND,
    ("mwaskom/seaborn", "0.12"): "pytest --no-header -rA",
    ("pallets/flask", "2.3"): PYTEST_COMMAND,
    ("psf/requests", "2.0"): PYTEST_COMMAND,
    ("pydata/xarray", "2022.03"): PYTEST_COMMAND,
    ("pydata/xarray", "2022.09"): PYTEST_COMMAND,
    ("pylint-dev/pylint", "2.10"): PYTEST_COMMAND,
    ("pytest-dev/pytest", "4.6"): PYTEST_COMMAND,
    ("pytest-dev/pytest", "5.4"): PYTEST_COMMAND,
    ("scikit-learn/scikit-learn", "0.21"): PYTEST_COMMAND,
    ("scikit-learn/scikit-learn", "0.22"): PYTEST_COMMAND,
    ("sphinx-doc/sphinx", "3.1"): "tox --current-env -epy39 -v --",
    ("sphinx-doc/sphinx", "3.5"): "tox --current-env -epy39 -v --",
    ("sympy/sympy", "1.1"): SYMPY_TEST_COMMAND,
    ("sympy/sympy", "1.2"): SYMPY_TEST_COMMAND,
    ("sympy/sympy", "1.12"): SYMPY_TEST_COMMAND,
}
DJANGO_LOCALE_COMMANDS = [
    "sed -i '/en_US.UTF-8/s/^# //g' /etc/locale.gen && locale-gen",
    "export LANG=en_US.UTF-8",
    "export LANGUAGE=en_US:en",
    "export LC_ALL=en_US.UTF-8",
]
REQUESTS_TEST_COMMANDS = [
    "export REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt",
]
INSTALL_COMMANDS = {
    "astropy/astropy": "python -m pip install -e .[test] --verbose",
    "django/django": "python -m pip install -e .",
    "matplotlib/matplotlib": "python -m pip install -e .",
    "mwaskom/seaborn": "python -m pip install -e .[dev]",
    "pallets/flask": "python -m pip install -e .",
    "psf/requests": "python -m pip install .",
    "pydata/xarray": "python -m pip install -e .",
    "pylint-dev/pylint": "python -m pip install -e .",
    "pytest-dev/pytest": "python -m pip install -e .",
    "scikit-learn/scikit-learn": (
        "python -m pip install -v --no-use-pep517 --no-build-isolation -e ."
    ),
    "sphinx-doc/sphinx": "python -m pip install -e .[test]",
    "sympy/sympy": "python -m pip install -e .",
}
NON_TEST_EXTS = [
    ".json",
    ".png",
    "csv",
    ".txt",
    ".md",
    ".jpg",
    ".jpeg",
    ".pkl",
    ".yml",
    ".yaml",
    ".toml",
]
SOURCE_PROVENANCE = ".codegraph-source.json"


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_revision() -> str:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def _rank(instance_id: str, seed: str = SELECTION_SEED) -> str:
    return _sha(f"{seed}:{instance_id}")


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


def _select_frozen_rows(
    rows: list[dict[str, str]],
    selection_file: Path,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    selection_file = selection_file.resolve()
    selection = json.loads(selection_file.read_text(encoding="utf-8"))
    if selection.get("schema_version") != 1:
        raise ValueError("selection file schema_version must be 1")
    entries = selection.get("tasks")
    if not isinstance(entries, list) or not entries:
        raise ValueError("selection file must contain a non-empty task list")
    by_id = {row["instance_id"]: row for row in rows}
    excluded = {
        *(task["instance_id"] for task in json.loads(
            DEFAULT_SOURCE_MANIFEST.read_text(encoding="utf-8")
        )["tasks"]),
        *(task["instance_id"] for task in json.loads(
            CURRENT_SOURCE_MANIFEST.read_text(encoding="utf-8")
        )["tasks"]),
        "psf__requests-5414",
    }
    selected = []
    ids = set()
    category_by_id = {}
    for entry in entries:
        instance_id = entry.get("instance_id")
        category = entry.get("category")
        if not isinstance(instance_id, str) or not isinstance(category, str):
            raise ValueError("selection task entries require strings")
        if instance_id in ids:
            raise ValueError(f"duplicate selected task: {instance_id}")
        if instance_id in excluded:
            raise ValueError(f"selected task was already used: {instance_id}")
        if instance_id not in by_id:
            raise ValueError(f"selected task is absent from dataset: {instance_id}")
        ids.add(instance_id)
        category_by_id[instance_id] = category
        selected.append(by_id[instance_id])
    categories: dict[str, int] = {}
    for category in category_by_id.values():
        categories[category] = categories.get(category, 0) + 1
    metadata = {
        "file": selection_file.relative_to(ROOT).as_posix(),
        "sha256": _file_sha(selection_file),
        "seed": selection["selection_seed"],
        "purpose": selection["purpose"],
        "method": selection["selection_method"],
        "categories": dict(sorted(categories.items())),
        "category_by_id": category_by_id,
    }
    return selected, metadata


def _query(row: dict[str, str]) -> str:
    return row["problem_statement"].replace("\r\n", "\n").replace("\r", "\n")


def _patch_files(patch: str) -> list[str]:
    paths = set()
    for line in patch.splitlines():
        if line.startswith("+++ b/") and line != "+++ /dev/null":
            paths.add(line[6:])
    return sorted(paths)


def _test_directives(row: dict[str, str]) -> list[str]:
    directives = re.findall(r"diff --git a/.* b/(.*)", row["test_patch"])
    directives = [
        item
        for item in directives
        if not any(item.endswith(ext) for ext in NON_TEST_EXTS)
    ]
    if row["repo"] == "django/django":
        directives = [
            item.removeprefix("tests/").removesuffix(".py").replace("/", ".")
            for item in directives
        ]
    return directives


def _test_contract(row: dict[str, str]) -> dict[str, Any]:
    key = (row["repo"], row["version"])
    if key not in TEST_COMMANDS or row["repo"] not in TEST_PARSERS:
        raise ValueError(f"missing SWE-bench test contract: {key}")
    eval_commands = (
        DJANGO_LOCALE_COMMANDS
        if row["repo"] == "django/django"
        and row["version"] in {"3.0", "3.2"}
        else []
    )
    if row["repo"] == "psf/requests":
        eval_commands = [*eval_commands, *REQUESTS_TEST_COMMANDS]
    return {
        "schema_version": 1,
        "instance_id": row["instance_id"],
        "repo": row["repo"],
        "version": row["version"],
        "swebench_compatibility": SWE_BENCH_VERSION,
        "swebench_wheel_sha256": SWE_BENCH_WHEEL_SHA256,
        "test_command": TEST_COMMANDS[key],
        "test_directives": _test_directives(row),
        "eval_commands": eval_commands,
        "install_command": INSTALL_COMMANDS[row["repo"]],
        "log_parser": TEST_PARSERS[row["repo"]],
        "fail_to_pass": json.loads(row["FAIL_TO_PASS"]),
        "pass_to_pass": json.loads(row["PASS_TO_PASS"]),
    }


def _tree_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if ".git" in relative.parts or relative.as_posix() == SOURCE_PROVENANCE:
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


def _write_source_provenance(
    destination: Path,
    row: dict[str, str],
) -> dict[str, str]:
    payload = {
        "repo": row["repo"],
        "base_commit": row["base_commit"],
        "tree_sha256": _tree_sha256(destination),
    }
    (destination / SOURCE_PROVENANCE).write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return payload


def _validate_source_provenance(
    destination: Path,
    row: dict[str, str],
) -> None:
    marker = destination / SOURCE_PROVENANCE
    try:
        payload = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"source directory lacks valid provenance: {destination}"
        ) from exc
    if (
        payload.get("repo") != row["repo"]
        or payload.get("base_commit") != row["base_commit"]
        or payload.get("tree_sha256") != _tree_sha256(destination)
    ):
        raise ValueError(f"source provenance mismatch: {destination}")


def _fetch_source(
    row: dict[str, str],
    source_root: Path,
    archive_root: Path,
) -> Path:
    destination = source_root / row["instance_id"]
    if destination.is_dir():
        _validate_source_provenance(destination, row)
        return destination

    source_root.mkdir(parents=True, exist_ok=True)
    temporary = Path(
        tempfile.mkdtemp(
            prefix=f".{row['instance_id']}-",
            dir=source_root,
        )
    )
    subprocess.run(
        ["git", "init", "-q", str(temporary)],
        check=True,
        capture_output=True,
        text=True,
    )
    fetched = subprocess.run(
        [
            "git",
            "-C",
            str(temporary),
            "fetch",
            "--depth=1",
            f"git@github.com:{row['repo']}.git",
            row["base_commit"],
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if fetched.returncode == 0:
        subprocess.run(
            [
                "git",
                "-C",
                str(temporary),
                "checkout",
                "-q",
                "--detach",
                "FETCH_HEAD",
            ],
            check=True,
        )
        shutil.rmtree(temporary / ".git")
        _write_source_provenance(temporary, row)
        os.replace(temporary, destination)
        return destination
    shutil.rmtree(temporary)

    archive_root.mkdir(parents=True, exist_ok=True)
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

    temporary = Path(
        tempfile.mkdtemp(
            prefix=f".{row['instance_id']}-archive-",
            dir=source_root,
        )
    )
    with tarfile.open(archive, "r:gz") as bundle:
        bundle.extractall(temporary, filter="data")
    children = [path for path in temporary.iterdir() if path.is_dir()]
    if len(children) != 1:
        raise ValueError(f"unexpected archive layout: {archive}")
    extracted = children[0]
    shutil.rmtree(temporary / ".git", ignore_errors=True)
    _write_source_provenance(extracted, row)
    os.replace(extracted, destination)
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
    test_command: str,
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
        "test_command": test_command,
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
    selection_file: Path | None = None,
) -> dict[str, Any]:
    output = output.resolve()
    source_root = source_root.resolve()
    archive_root = archive_root.resolve()
    runtime_revision = _git_revision()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if dirty:
        raise ValueError("runtime worktree must be clean before freezing")

    dataset_rows = _load_rows(dataset)
    if selection_file is None:
        rows = select_rows(dataset_rows)
        selection_seed = SELECTION_SEED
        selection_metadata = None
    else:
        selection_file = selection_file.resolve()
        rows, selection_metadata = _select_frozen_rows(
            dataset_rows,
            selection_file,
        )
        selection_seed = selection_metadata["seed"]
    image_map = json.loads(image_map_path.read_text(encoding="utf-8"))
    if set(image_map) != {row["instance_id"] for row in rows}:
        raise ValueError("image map must match the selected tasks")

    output.mkdir(parents=True, exist_ok=True)
    task_records = []
    for row in rows:
        task_dir = output / row["instance_id"]
        task_dir.mkdir(parents=True, exist_ok=True)
        query = _query(row)
        test_contract = _test_contract(row)
        fail_to_pass = test_contract["fail_to_pass"]
        pass_to_pass = test_contract["pass_to_pass"]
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
                test_contract,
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
        expected_image = (
            "ghcr.io/epoch-research/swe-bench.eval.x86_64."
            f"{row['instance_id']}@sha256:"
        )
        if not image.startswith(expected_image) or not IMAGE_RE.search(image):
            raise ValueError(
                f"image does not match task and digest: {row['instance_id']}"
            )
        manifests = {}
        for arm, manifest_arm in ARMS:
            payload = _manifest(
                row,
                arm=arm,
                manifest_arm=manifest_arm,
                image=image,
                test_command=test_contract["test_command"],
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
                "gold_patch_sha256": _sha(row["patch"]),
                "test_patch_sha256": _sha(row["test_patch"]),
                "test_ids_sha256": _sha(test_ids_payload),
                "test_contract": {
                    "swebench_version": test_contract["swebench_compatibility"],
                    "swebench_wheel_sha256": (
                        test_contract["swebench_wheel_sha256"]
                    ),
                    "test_command": test_contract["test_command"],
                    "test_directives": test_contract["test_directives"],
                    "eval_commands": test_contract["eval_commands"],
                    "install_command": test_contract["install_command"],
                    "log_parser": test_contract["log_parser"],
                },
                "fail_to_pass": fail_to_pass,
                "pass_to_pass_count": len(pass_to_pass),
                "snapshot_sha256": snapshot.sha256,
                "snapshot_file_sha256": _file_sha(task_dir / "snapshot.json"),
                "snapshot_source_rebuild_matches": True,
                "source_tree_sha256": json.loads(
                    (source / SOURCE_PROVENANCE).read_text(encoding="utf-8")
                )["tree_sha256"],
                "source_root": str(
                    source.relative_to(ROOT)
                ),
                "graph": {
                    "files": len(snapshot.files),
                    "nodes": len(snapshot.nodes),
                    "edges": len(snapshot.edges),
                    "residual_files": len(snapshot.residual_files),
                },
                "gold_files": gold_files,
                "protected_paths": protected_paths,
                "selection_category": (
                    selection_metadata["category_by_id"][row["instance_id"]]
                    if selection_metadata is not None
                    else "default"
                ),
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

    if selection_metadata is None:
        selection_record = {
            "seed": SELECTION_SEED,
            "rule": (
                "Exclude Task 16 and Gate A. Within every repository, rank "
                "sha256(seed + ':' + instance_id) and select the repository "
                "quota. All 12 repositories are represented. Retrieval "
                "preflight outcomes do not affect selection."
            ),
            "quotas": QUOTAS,
            "selection_script_sha256": _file_sha(Path(__file__)),
        }
    else:
        selection_record = {
            "seed": selection_seed,
            "purpose": selection_metadata["purpose"],
            "method": selection_metadata["method"],
            "categories": selection_metadata["categories"],
            "selection_file": selection_metadata["file"],
            "selection_file_sha256": selection_metadata["sha256"],
            "selection_script_sha256": _file_sha(Path(__file__)),
        }
    source_manifest = {
        "schema_version": 1,
        "dataset": {
            "official": "princeton-nlp/SWE-bench_Verified",
            "mirror": "harrywang/swe-bench-verified",
            "mirror_version": 1,
            "csv_sha256": _file_sha(dataset),
        },
        "selection": selection_record,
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
            f"{selection_seed}:run-order:{row['instance_id']}:{row['arm']}"
        )
    )
    for sequence, row in enumerate(run_rows, 1):
        row["sequence"] = sequence

    purpose = (
        selection_metadata["purpose"]
        if selection_metadata is not None
        else "Engineering validation of bash_only, mcp_one_hop, and mcp_ppr."
    )
    protocol = {
        "schema_version": 1,
        "status": "frozen_pre_model",
        "runtime_revision": runtime_revision,
        "purpose": purpose,
        "selection_seed": selection_seed,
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
            "tasks": len(task_records),
            "runs": len(run_rows),
            "total_configured_cap_usd": float(len(run_rows)),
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
    parser.add_argument("--selection-file", type=Path)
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
        selection_file=args.selection_file,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
