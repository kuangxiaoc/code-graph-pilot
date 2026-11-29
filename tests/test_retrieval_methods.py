import json
from pathlib import Path

from codegraph_agent.graph_index import (
    GraphEdge,
    GraphNode,
    GraphSnapshot,
    build_graph_snapshot,
)
from codegraph_agent.ppr import rank_ppr
from codegraph_agent.retrieval import (
    ContextBudget,
    Seed,
    SeedResult,
    SeedStatus,
    build_context,
    rank_one_hop,
)


def make_snapshot(tmp_path: Path) -> GraphSnapshot:
    nodes = []
    for name in ("a", "b", "c", "d", "x"):
        (tmp_path / f"{name}.py").write_text(
            f"def {name}():\n    pass\n",
            encoding="utf-8",
        )
        nodes.append(
            GraphNode(
                uid=f"{name}:{name}",
                kind="function",
                name=name,
                qualname=name,
                module=name,
                file=f"{name}.py",
                lineno=1,
                end_lineno=2,
            )
        )
    edges = (
        GraphEdge("a:a", "CALLS", "b:b", 1.0),
        GraphEdge("b:b", "CALLS", "c:c", 1.0),
        GraphEdge("c:c", "CALLS", "d:d", 1.0),
        GraphEdge("x:x", "CALLS", "a:a", 1.0),
    )
    return GraphSnapshot(
        repo_url="https://example.test/project.git",
        base_commit="a" * 40,
        files=(),
        nodes=tuple(nodes),
        edges=edges,
        residual_files=(),
    )


def seed_result(uid: str = "a:a") -> SeedResult:
    return SeedResult(
        status=SeedStatus.MATCHED,
        seeds=(Seed(uid=uid, text="a", score=1.0, reason="qualified"),),
    )


def test_one_hop_includes_seed_and_neighbors_in_both_directions(
    tmp_path: Path,
) -> None:
    snapshot = make_snapshot(tmp_path)

    ranked = rank_one_hop(snapshot, seed_result(), max_nodes=10)
    uids = {item.uid for item in ranked}

    assert uids == {"a:a", "b:b", "x:x"}
    assert ranked[0].uid == "a:a"


def test_ppr_is_deterministic_and_reaches_beyond_one_hop(tmp_path: Path) -> None:
    snapshot = make_snapshot(tmp_path)
    seeds = seed_result()

    first = rank_ppr(snapshot, seeds, max_nodes=4)
    second = rank_ppr(snapshot, seeds, max_nodes=4)

    assert first == second
    assert {item.uid for item in first} == {"a:a", "b:b", "x:x", "c:c"}
    assert first[0].uid == "a:a"


def test_rankers_return_empty_for_no_seed(tmp_path: Path) -> None:
    snapshot = make_snapshot(tmp_path)
    no_seed = SeedResult(status=SeedStatus.NO_SEED, seeds=())

    assert rank_one_hop(snapshot, no_seed, max_nodes=10) == []
    assert rank_ppr(snapshot, no_seed, max_nodes=10) == []


def test_build_context_shares_schema_and_budget_across_methods() -> None:
    root = (
        Path(__file__).parent
        / "fixtures"
        / "gate_b_retrieval"
        / "ppr_better"
    )
    snapshot = build_graph_snapshot(
        root,
        repo_url="fixture://gate-b/ppr-better",
        base_commit="b" * 40,
    )
    budget = ContextBudget(max_nodes=3, max_lines=20, max_bytes=2000)

    one_hop = build_context(
        snapshot,
        root,
        issue="`step_a` does not reach the failing helper.",
        method="one_hop",
        budget=budget,
    )
    ppr = build_context(
        snapshot,
        root,
        issue="`step_a` does not reach the failing helper.",
        method="ppr",
        budget=budget,
    )
    repeated = build_context(
        snapshot,
        root,
        issue="`step_a` does not reach the failing helper.",
        method="ppr",
        budget=budget,
    )

    assert set(one_hop) == set(ppr)
    assert set(one_hop["nodes"][0]) == set(ppr["nodes"][0])
    assert one_hop["output_bytes"] <= budget.max_bytes
    assert ppr["output_bytes"] <= budget.max_bytes
    assert json.dumps(ppr, sort_keys=True) == json.dumps(
        repeated,
        sort_keys=True,
    )
