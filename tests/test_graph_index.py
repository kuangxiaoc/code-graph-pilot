import json
from pathlib import Path

import pytest

from codegraph_agent.graph_index import (
    GraphSnapshotError,
    build_graph_snapshot,
    load_graph_snapshot,
    write_graph_snapshot,
)

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "gate_b_graph"


def build_fixture(tmp_path: Path):
    snapshot = build_graph_snapshot(
        FIXTURE_ROOT,
        repo_url="https://example.test/project.git",
        base_commit="a" * 40,
    )
    return snapshot


def test_snapshot_builds_all_required_edge_types() -> None:
    snapshot = build_fixture(FIXTURE_ROOT)
    uids = {node.uid for node in snapshot.nodes}
    edges = {(edge.src, edge.rel, edge.dst) for edge in snapshot.edges}

    assert "sample.service:AuthService.login" in uids
    assert (
        "sample.service:AuthService.login",
        "DEFINED_IN",
        "sample.service",
    ) in edges
    assert (
        "sample.service:AuthService.login",
        "BELONGS_TO",
        "sample.service:AuthService",
    ) in edges
    assert (
        "sample.service:AuthService",
        "INHERITS",
        "sample.base:BaseService",
    ) in edges
    assert (
        "sample.service:AuthService.login",
        "CALLS",
        "sample.base:BaseService.audit",
    ) in edges
    assert (
        "sample.service:AuthService.login",
        "CALLS",
        "sample.validators:validate_email",
    ) in edges
    assert (
        "routes:login_route",
        "CALLS",
        "sample.service:AuthService.login",
    ) in edges
    assert (
        "routes",
        "IMPORTS",
        "external:module:sample.missing_client",
    ) in edges


def test_snapshot_hash_is_deterministic() -> None:
    first_snapshot = build_graph_snapshot(
        FIXTURE_ROOT,
        repo_url="https://example.test/project.git",
        base_commit="b" * 40,
    )
    second_snapshot = build_graph_snapshot(
        FIXTURE_ROOT,
        repo_url="https://example.test/project.git",
        base_commit="b" * 40,
    )

    assert first_snapshot.sha256 == second_snapshot.sha256
    assert first_snapshot.to_dict() == second_snapshot.to_dict()


def test_syntax_errors_are_preserved_as_residuals() -> None:
    snapshot = build_graph_snapshot(
        FIXTURE_ROOT,
        repo_url="https://example.test/project.git",
        base_commit="c" * 40,
    )

    assert snapshot.residual_files == (
        {
            "file": "syntax_error.py",
            "error_type": "SyntaxError",
            "message": "invalid syntax",
        },
    )
    assert all(item["path"] != "syntax_error.py" for item in snapshot.files)
    assert any(node.uid == "routes:login_route" for node in snapshot.nodes)


def test_snapshot_builder_does_not_execute_repository_code(tmp_path: Path) -> None:
    (tmp_path / "danger.py").write_text(
        'raise RuntimeError("must not execute")\n',
        encoding="utf-8",
    )

    snapshot = build_graph_snapshot(
        tmp_path,
        repo_url="https://example.test/project.git",
        base_commit="d" * 40,
    )

    assert snapshot.residual_files == ()
    assert snapshot.nodes[0].uid == "danger"


def test_snapshot_round_trips_through_json(tmp_path: Path) -> None:
    snapshot = build_graph_snapshot(
        FIXTURE_ROOT,
        repo_url="https://example.test/project.git",
        base_commit="e" * 40,
    )
    output = tmp_path / "snapshot.json"

    write_graph_snapshot(output, snapshot)
    restored = load_graph_snapshot(output)

    assert restored.to_dict() == snapshot.to_dict()
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["snapshot_sha256"] == snapshot.sha256


def test_snapshot_rejects_hash_mismatch(tmp_path: Path) -> None:
    snapshot = build_graph_snapshot(
        FIXTURE_ROOT,
        repo_url="https://example.test/project.git",
        base_commit="f" * 40,
    )
    payload = snapshot.to_dict()
    payload["nodes"][0]["name"] = "tampered"
    output = tmp_path / "tampered.json"
    output.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(GraphSnapshotError, match="hash"):
        load_graph_snapshot(output)


def test_snapshot_rejects_invalid_commit(tmp_path: Path) -> None:
    with pytest.raises(GraphSnapshotError, match="40-character"):
        build_graph_snapshot(
            tmp_path,
            repo_url="https://example.test/project.git",
            base_commit="main",
        )
