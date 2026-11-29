import shutil
from pathlib import Path

import pytest

from codegraph_agent.graph_index import (
    GraphNode,
    GraphSnapshot,
    build_graph_snapshot,
)
from codegraph_agent.retrieval import (
    ContextBudget,
    RetrievalError,
    SeedStatus,
    ScoredNode,
    build_context,
    extract_code_identifiers,
    find_seeds,
    render_context,
)

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "gate_b_graph"


def snapshot_for_retrieval() -> GraphSnapshot:
    return build_graph_snapshot(
        FIXTURE_ROOT,
        repo_url="https://example.test/project.git",
        base_commit="a" * 40,
    )


def test_extract_code_identifiers_prefers_code_shapes() -> None:
    identifiers = extract_code_identifiers(
        "`PreparedRequest.prepare_url` breaks for `http://.example.com`. "
        "See requests/models.py and UNSAFE_HOST. It should not return common words."
    )

    assert identifiers == [
        "PreparedRequest.prepare_url",
        "http://.example.com",
        "requests/models.py",
        "UNSAFE_HOST",
    ]


def test_find_seeds_matches_qualified_name_and_reports_no_seed(
) -> None:
    snapshot = snapshot_for_retrieval()

    matched = find_seeds(snapshot, "Fix `AuthService.login`.")
    missing = find_seeds(snapshot, "The documentation is unclear.")

    assert matched.status is SeedStatus.MATCHED
    assert [seed.uid for seed in matched.seeds] == [
        "sample.service:AuthService.login"
    ]
    assert missing.status is SeedStatus.NO_SEED
    assert missing.seeds == ()


def test_find_seeds_supports_multiple_seeds_and_keeps_ambiguous_names() -> None:
    snapshot = snapshot_for_retrieval()

    multiple = find_seeds(
        snapshot,
        "`AuthService` reaches process through `validate_email`.",
    )
    ambiguous = find_seeds(snapshot, "`process` loses input.")

    assert {seed.uid for seed in multiple.seeds} == {
        "sample.service:AuthService",
        "sample.validators:validate_email",
    }
    assert {seed.uid for seed in ambiguous.seeds} == {
        "sample.ambiguous:process",
        "sample.other:process",
    }


def test_find_seeds_matches_every_symbol_in_an_explicit_file_path() -> None:
    snapshot = snapshot_for_retrieval()

    result = find_seeds(snapshot, "Inspect sample/service.py before fixing login.")

    assert result.status is SeedStatus.MATCHED
    assert {seed.uid for seed in result.seeds} == {
        "sample.service:AuthService",
        "sample.service:AuthService.login",
    }
    assert {seed.reason for seed in result.seeds} == {"file"}


def test_render_context_enforces_shared_budget_and_is_deterministic(
) -> None:
    snapshot = snapshot_for_retrieval()
    seeds = find_seeds(snapshot, "`AuthService.login`")
    ranked = [
        ScoredNode("sample.service:AuthService.login", 1.0),
        ScoredNode("sample.validators:validate_email", 0.9),
    ]
    budget = ContextBudget(max_nodes=1, max_lines=3, max_bytes=300)

    first = render_context(
        snapshot,
        ranked,
        FIXTURE_ROOT,
        method="one_hop",
        query="`AuthService.login`",
        seeds=seeds,
        budget=budget,
    )
    second = render_context(
        snapshot,
        ranked,
        FIXTURE_ROOT,
        method="one_hop",
        query="`AuthService.login`",
        seeds=seeds,
        budget=budget,
    )

    assert first == second
    assert first["method"] == "one_hop"
    assert first["seed_status"] == "matched"
    assert len(first["nodes"]) == 1
    assert first["nodes"][0]["uid"] == "sample.service:AuthService.login"
    assert first["output_bytes"] <= budget.max_bytes
    assert first["truncated"] is True


def test_render_context_rejects_source_that_changed_after_snapshot(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    shutil.copytree(FIXTURE_ROOT, root)
    snapshot = build_graph_snapshot(
        root,
        repo_url="https://example.test/project.git",
        base_commit="b" * 40,
    )
    seeds = find_seeds(snapshot, "`validate_email`")
    source = root / "sample" / "validators.py"
    source.write_text(source.read_text(encoding="utf-8") + "\n# drift\n", encoding="utf-8")

    with pytest.raises(RetrievalError, match="hash"):
        render_context(
            snapshot,
            [ScoredNode("sample.validators:validate_email", 1.0)],
            root,
            method="one_hop",
            query="`validate_email`",
            seeds=seeds,
            budget=ContextBudget(),
        )


def test_render_context_rejects_paths_outside_repo(tmp_path: Path) -> None:
    node = GraphNode(
        uid="bad:escape",
        kind="function",
        name="escape",
        qualname="escape",
        module="bad",
        file="../secret.py",
        lineno=1,
        end_lineno=1,
    )
    snapshot = GraphSnapshot(
        repo_url="https://example.test/project.git",
        base_commit="b" * 40,
        files=(),
        nodes=(node,),
        edges=(),
        residual_files=(),
    )

    with pytest.raises(RetrievalError, match="outside repository"):
        render_context(
            snapshot,
            [ScoredNode(node.uid, 1.0)],
            tmp_path,
            method="ppr",
            query="escape",
            seeds=find_seeds(snapshot, "escape"),
            budget=ContextBudget(),
        )


def test_build_context_rejects_unknown_method() -> None:
    snapshot = snapshot_for_retrieval()

    with pytest.raises(RetrievalError, match="method"):
        build_context(
            snapshot,
            FIXTURE_ROOT,
            issue="Fix validate_url",
            method="bm25",
            budget=ContextBudget(),
        )


def test_build_context_no_seed_does_not_fall_back() -> None:
    snapshot = snapshot_for_retrieval()

    result = build_context(
        snapshot,
        FIXTURE_ROOT,
        issue="The text alone is ambiguous.",
        method="ppr",
    )

    assert result["seed_status"] == "no_seed"
    assert result["nodes"] == []
