from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from codegraph_agent.graph_index import GraphSnapshot, build_graph_snapshot
from codegraph_agent.retrieval import ContextBudget, build_context

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = REPO_ROOT / "tests" / "fixtures" / "gate_b_retrieval"
DEFAULT_BUDGET = ContextBudget()
_RELATION_EPSILON = 1e-12


@dataclass(frozen=True)
class RetrievalCase:
    id: str
    fixture: str
    issue: str
    gold_symbols: frozenset[str]
    gold_files: frozenset[str]
    expected_relation: str


CASES = (
    RetrievalCase(
        id="ppr_better",
        fixture="ppr_better",
        issue="`step_a` fails after three helper calls.",
        gold_symbols=frozenset({"chain.c:step_c", "chain.d:step_d"}),
        gold_files=frozenset({"chain/c.py", "chain/d.py"}),
        expected_relation="ppr_better",
    ),
    RetrievalCase(
        id="equal",
        fixture="equal",
        issue="`only_target` returns the wrong result.",
        gold_symbols=frozenset({"equal.isolated:only_target"}),
        gold_files=frozenset({"equal/isolated.py"}),
        expected_relation="equal",
    ),
    RetrievalCase(
        id="ppr_worse",
        fixture="ppr_worse",
        issue="`entry` calls the wrong branch before returning.",
        gold_symbols=frozenset({"worse.target:fix_me"}),
        gold_files=frozenset({"worse/target.py"}),
        expected_relation="ppr_worse",
    ),
)


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def _f1(precision: float, recall: float) -> float:
    return (
        2.0 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )


def _evaluate_method(
    snapshot: GraphSnapshot,
    fixture_root: Path,
    case: RetrievalCase,
    method: str,
) -> dict[str, Any]:
    started = time.perf_counter_ns()
    context = build_context(
        snapshot,
        fixture_root,
        issue=case.issue,
        method=method,
        budget=DEFAULT_BUDGET,
    )
    elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000

    returned_symbols = {
        item["uid"] for item in context["nodes"]
    }
    returned_files = {
        item["file"] for item in context["nodes"]
    }
    symbol_hits = len(returned_symbols & case.gold_symbols)
    file_hits = len(returned_files & case.gold_files)
    symbol_precision = _ratio(symbol_hits, len(returned_symbols))
    symbol_coverage = _ratio(symbol_hits, len(case.gold_symbols))
    file_precision = _ratio(file_hits, len(returned_files))
    file_coverage = _ratio(file_hits, len(case.gold_files))
    return {
        "seed_status": context["seed_status"],
        "returned_symbols": sorted(returned_symbols),
        "returned_files": sorted(returned_files),
        "file_coverage": round(file_coverage, 6),
        "file_precision": round(file_precision, 6),
        "symbol_coverage": round(symbol_coverage, 6),
        "symbol_precision": round(symbol_precision, 6),
        "symbol_f1": round(_f1(symbol_precision, symbol_coverage), 6),
        "output_bytes": context["output_bytes"],
        "estimated_tokens": context["estimated_tokens"],
        "query_ms": round(elapsed_ms, 3),
        "truncated": context["truncated"],
    }


def _observed_relation(
    one_hop_f1: float,
    ppr_f1: float,
) -> str:
    difference = ppr_f1 - one_hop_f1
    if difference > _RELATION_EPSILON:
        return "ppr_better"
    if difference < -_RELATION_EPSILON:
        return "ppr_worse"
    return "equal"


def _run_case(case: RetrievalCase) -> dict[str, Any]:
    fixture_root = FIXTURE_ROOT / case.fixture
    snapshot = build_graph_snapshot(
        fixture_root,
        repo_url=f"fixture://gate-b-retrieval/{case.fixture}",
        base_commit="b" * 40,
    )
    methods = {
        method: _evaluate_method(snapshot, fixture_root, case, method)
        for method in ("one_hop", "ppr")
    }
    observed = _observed_relation(
        methods["one_hop"]["symbol_f1"],
        methods["ppr"]["symbol_f1"],
    )
    if observed != case.expected_relation:
        raise RuntimeError(
            f"{case.id}: expected {case.expected_relation}, observed {observed}"
        )
    return {
        "id": case.id,
        "issue_sha256": hashlib.sha256(
            case.issue.encode("utf-8")
        ).hexdigest(),
        "gold_symbols": sorted(case.gold_symbols),
        "gold_files": sorted(case.gold_files),
        "expected_relation": case.expected_relation,
        "observed_relation": observed,
        "snapshot_sha256": snapshot.sha256,
        "methods": methods,
    }


def run_benchmark() -> dict[str, Any]:
    return {
        "benchmark": "gate_b_retrieval",
        "budget": {
            "max_nodes": DEFAULT_BUDGET.max_nodes,
            "max_lines": DEFAULT_BUDGET.max_lines,
            "max_bytes": DEFAULT_BUDGET.max_bytes,
        },
        "cases": [_run_case(case) for case in CASES],
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Gate B Offline Retrieval Benchmark",
        "",
        (
            "Shared budget: "
            f"{report['budget']['max_nodes']} nodes, "
            f"{report['budget']['max_lines']} lines, "
            f"{report['budget']['max_bytes']} bytes."
        ),
        "",
        "| case | relation | method | file cov | file prec | symbol cov | symbol prec | symbol F1 | bytes | est. tokens | query ms |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for case in report["cases"]:
        for method in ("one_hop", "ppr"):
            metrics = case["methods"][method]
            lines.append(
                "| {case} | {relation} | {method} | {file_cov:.3f} | "
                "{file_prec:.3f} | {symbol_cov:.3f} | {symbol_prec:.3f} | "
                "{f1:.3f} | {bytes} | {tokens} | {query_ms:.3f} |".format(
                    case=case["id"],
                    relation=case["observed_relation"],
                    method=method,
                    file_cov=metrics["file_coverage"],
                    file_prec=metrics["file_precision"],
                    symbol_cov=metrics["symbol_coverage"],
                    symbol_prec=metrics["symbol_precision"],
                    f1=metrics["symbol_f1"],
                    bytes=metrics["output_bytes"],
                    tokens=metrics["estimated_tokens"],
                    query_ms=metrics["query_ms"],
                )
            )
    return "\n".join(lines)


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
        description="Run the deterministic Gate B retrieval benchmark."
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="optional JSON report path",
    )
    args = parser.parse_args(argv)

    report = run_benchmark()
    print(render_markdown(report))
    if args.output is not None:
        _write_report(args.output, report)
        print(f"\nJSON report: {args.output.expanduser().resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
