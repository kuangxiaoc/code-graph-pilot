from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any, Sequence

from codegraph_agent.graph_index import load_graph_snapshot
from codegraph_agent.manifest import load_manifest
from codegraph_agent.ppr import (
    ALPHA,
    MAX_ITER,
    TOL,
    _EDGE_WEIGHTS,
)
from codegraph_agent.retrieval import ContextBudget, SeedIndex, build_context

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROTOCOL = REPO_ROOT / "benchmarks" / "real_offline" / "protocol.json"
METHODS = ("one_hop", "ppr")
_RELATION_EPSILON = 1e-12


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _canonical_sha256(value: Any) -> str:
    return _sha256_bytes(
        json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    )


def _file_sha256(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _safe_repo_path(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or value == ".":
        raise ValueError(f"protocol path must stay inside repository: {value}")
    resolved = (REPO_ROOT / path).resolve()
    resolved.relative_to(REPO_ROOT)
    return resolved


def _normalized_query(path: Path) -> str:
    raw = path.read_bytes()
    normalized = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return normalized.decode("utf-8")


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def _f1(precision: float, recall: float) -> float:
    return (
        2.0 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )


def _git(*args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(REPO_ROOT), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _code_inputs() -> dict[str, Any]:
    files = (
        "benchmarks/real_offline_ablation.py",
        "src/codegraph_agent/graph_index.py",
        "src/codegraph_agent/ppr.py",
        "src/codegraph_agent/retrieval.py",
    )
    return {
        "git_revision": _git("rev-parse", "HEAD"),
        "worktree_dirty": bool(
            _git("status", "--porcelain=v1", "--untracked-files=all")
        ),
        "files_sha256": {
            relative: _file_sha256(REPO_ROOT / relative)
            for relative in files
        },
    }


def _validate_retrieval_config(protocol: dict[str, Any]) -> ContextBudget:
    if tuple(protocol["methods"]) != METHODS:
        raise ValueError("protocol methods must be one_hop followed by ppr")
    budget_payload = protocol["budget"]
    budget = ContextBudget(
        max_nodes=int(budget_payload["max_nodes"]),
        max_lines=int(budget_payload["max_lines"]),
        max_bytes=int(budget_payload["max_bytes"]),
    )
    expected_ppr = protocol["ppr"]
    actual_ppr = {
        "alpha": ALPHA,
        "max_iter": MAX_ITER,
        "tol": TOL,
        "edge_weights": _EDGE_WEIGHTS,
    }
    if actual_ppr != expected_ppr:
        raise ValueError("PPR implementation does not match frozen protocol")
    return budget


def _query_text(query: dict[str, Any]) -> str:
    source = query["source"]
    kind = source["kind"]
    if kind == "file":
        return _normalized_query(_safe_repo_path(source["path"]))
    if kind == "inline":
        value = source["text"]
        if not isinstance(value, str):
            raise ValueError("inline query text must be a string")
        return value.replace("\r\n", "\n").replace("\r", "\n")
    raise ValueError(f"unsupported query source kind: {kind}")


def _evaluate(
    snapshot,
    source_root: Path,
    seed_index: SeedIndex,
    query: str,
    method: str,
    budget: ContextBudget,
) -> dict[str, Any]:
    context = build_context(
        snapshot,
        source_root,
        issue=query,
        method=method,
        budget=budget,
        seed_index=seed_index,
    )
    encoded = json.dumps(
        context,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return {
        "seed_status": context["seed_status"],
        "returned_files": _ordered_files(context["nodes"]),
        "returned_symbols": [item["uid"] for item in context["nodes"]],
        "context_bytes": context["output_bytes"],
        "estimated_tokens": context["estimated_tokens"],
        "truncated": context["truncated"],
        "context_sha256": _sha256_bytes(encoded),
    }


def _ordered_files(nodes: list[dict[str, Any]]) -> list[str]:
    seen: set[str] = set()
    result = []
    for node in nodes:
        file = node["file"]
        if file not in seen:
            seen.add(file)
            result.append(file)
    return result


def _file_metrics(
    returned_files: list[str],
    gold_files: list[str],
) -> dict[str, float]:
    returned = set(returned_files)
    gold = set(gold_files)
    hits = len(returned & gold)
    recall = _ratio(hits, len(gold))
    precision = _ratio(hits, len(returned))
    reciprocal_ranks = [
        1.0 / (returned_files.index(file) + 1) if file in returned else 0.0
        for file in gold_files
    ]
    return {
        "file_recall": round(recall, 6),
        "file_precision": round(precision, 6),
        "file_f1": round(_f1(precision, recall), 6),
        "file_mrr": round(
            sum(reciprocal_ranks) / len(reciprocal_ranks)
            if reciprocal_ranks
            else 0.0,
            6,
        ),
    }


def _summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    by_tier_method: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    by_query_method: dict[tuple[str, str], dict[str, Any]] = {}
    for result in results:
        by_tier_method[(result["tier"], result["method"])].append(result)
        by_query_method[(result["query_id"], result["method"])] = result

    summary: dict[str, Any] = {}
    for tier in ("issue", "trace"):
        rows = results and {
            method: by_tier_method.get((tier, method), [])
            for method in METHODS
        }
        if not rows or not all(rows.values()):
            continue
        tier_summary: dict[str, Any] = {"queries": len(rows["one_hop"])}
        for method in METHODS:
            method_rows = rows[method]
            tier_summary[method] = {
                metric: round(
                    sum(row[metric] for row in method_rows) / len(method_rows),
                    6,
                )
                for metric in (
                    "file_recall",
                    "file_precision",
                    "file_f1",
                    "file_mrr",
                )
            }
            tier_summary[method].update(
                {
                    "no_seed": sum(
                        row["seed_status"] == "no_seed" for row in method_rows
                    ),
                    "context_bytes": sum(
                        row["context_bytes"] for row in method_rows
                    ),
                    "estimated_tokens": sum(
                        row["estimated_tokens"] for row in method_rows
                    ),
                }
            )

        deltas = {
            metric: round(
                tier_summary["ppr"][metric]
                - tier_summary["one_hop"][metric],
                6,
            )
            for metric in (
                "file_recall",
                "file_precision",
                "file_f1",
                "file_mrr",
            )
        }
        outcomes = {"ppr_better": 0, "tie": 0, "ppr_worse": 0}
        query_ids = sorted(
            query_id
            for query_id, method in by_query_method
            if method == "one_hop"
            and by_query_method[(query_id, "one_hop")]["tier"] == tier
        )
        for query_id in query_ids:
            delta = (
                by_query_method[(query_id, "ppr")]["file_f1"]
                - by_query_method[(query_id, "one_hop")]["file_f1"]
            )
            if delta > _RELATION_EPSILON:
                outcomes["ppr_better"] += 1
            elif delta < -_RELATION_EPSILON:
                outcomes["ppr_worse"] += 1
            else:
                outcomes["tie"] += 1
        tier_summary["paired_delta_ppr_minus_one_hop"] = deltas
        tier_summary["file_f1_outcomes"] = outcomes
        summary[tier] = tier_summary
    return summary


def run_ablation(protocol_path: Path) -> dict[str, Any]:
    protocol_bytes = protocol_path.read_bytes()
    protocol = json.loads(protocol_bytes)
    if protocol.get("schema_version") != 1:
        raise ValueError("unsupported protocol schema_version")
    budget = _validate_retrieval_config(protocol)
    tasks = {task["id"]: task for task in protocol["tasks"]}
    if len(tasks) != len(protocol["tasks"]):
        raise ValueError("protocol task ids must be unique")

    query_inputs: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    sources: dict[str, tuple[Any, Any, SeedIndex]] = {}
    for query in protocol["queries"]:
        query_id = query["id"]
        task_id = query["task_id"]
        if query_id in query_inputs:
            raise ValueError(f"duplicate query id: {query_id}")
        task = tasks.get(task_id)
        if task is None:
            raise ValueError(f"query references unknown task: {task_id}")

        manifest = load_manifest(_safe_repo_path(task["manifest"]))
        if manifest.task.id != task_id:
            raise ValueError(f"manifest task id mismatch: {task_id}")
        if manifest.experiment is None or manifest.experiment.graph is None:
            raise ValueError(f"manifest does not select a graph arm: {task_id}")
        snapshot_path = manifest.graph_snapshot_path
        source_root = manifest.graph_source_root
        if snapshot_path is None or source_root is None:
            raise ValueError(f"manifest graph binding is incomplete: {task_id}")

        source_key = str(manifest.manifest_path)
        if source_key not in sources:
            snapshot = load_graph_snapshot(snapshot_path)
            if snapshot.repo_url != task["repo_url"]:
                raise ValueError(f"snapshot repo_url mismatch: {task_id}")
            if snapshot.base_commit != task["base_commit"]:
                raise ValueError(f"snapshot base_commit mismatch: {task_id}")
            sources[source_key] = (
                snapshot,
                source_root,
                SeedIndex.build(snapshot, source_root),
            )
        snapshot, source_root, seed_index = sources[source_key]

        query_text = _query_text(query)
        query_sha256 = _sha256_bytes(query_text.encode("utf-8"))
        if query_sha256 != query["query_sha256"]:
            raise ValueError(f"query hash mismatch: {query_id}")
        gold_files = list(task["gold_files"])
        query_inputs[query_id] = {
            "query_id": query_id,
            "tier": query["tier"],
            "task_id": task_id,
            "query_sha256": query_sha256,
            "snapshot_file_sha256": _file_sha256(snapshot_path),
            "snapshot_content_sha256": snapshot.sha256,
            "repo_url": snapshot.repo_url,
            "base_commit": snapshot.base_commit,
            "gold_files": gold_files,
            "unretrievable_gold_files": sorted(
                set(gold_files)
                - {item["path"] for item in snapshot.files}
            ),
        }

        for method in METHODS:
            method_result = _evaluate(
                snapshot,
                source_root,
                seed_index,
                query_text,
                method,
                budget,
            )
            metrics = _file_metrics(
                method_result["returned_files"],
                gold_files,
            )
            results.append(
                {
                    "query_id": query_id,
                    "tier": query["tier"],
                    "method": method,
                    **method_result,
                    **metrics,
                }
            )

    retrieval_config = {
        "methods": list(METHODS),
        "budget": protocol["budget"],
        "ppr": protocol["ppr"],
    }
    return {
        "schema_version": 1,
        "benchmark": protocol["benchmark"],
        "status": "exploratory_internal_regression",
        "inputs": {
            "protocol_sha256": _sha256_bytes(protocol_bytes),
            "source_manifest_sha256": _file_sha256(
                _safe_repo_path(protocol["source_manifest"])
            ),
            "source_selection_sha256": _file_sha256(
                _safe_repo_path(protocol["source_selection"])
            ),
            "trial_results_sha256": _file_sha256(
                _safe_repo_path(protocol["deferred_trace_source"])
            ),
            "retrieval_config_sha256": _canonical_sha256(retrieval_config),
            "code": _code_inputs(),
        },
        "queries": list(query_inputs.values()),
        "results": results,
        "summary": _summarize(results),
        "limitations": protocol["limitations"],
    }


def _write_report(path: Path, report: dict[str, Any]) -> None:
    output = path.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, output)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the frozen real-repository offline retrieval ablation."
    )
    parser.add_argument(
        "--protocol",
        type=Path,
        default=DEFAULT_PROTOCOL,
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    report = run_ablation(args.protocol.expanduser().resolve())
    output = json.dumps(
        report,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    print(output)
    if args.output is not None:
        _write_report(args.output, report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
