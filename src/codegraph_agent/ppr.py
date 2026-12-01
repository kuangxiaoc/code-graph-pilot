from __future__ import annotations

from codegraph_agent.graph_index import GraphSnapshot
from codegraph_agent.retrieval import ScoredNode, SeedStatus, SeedResult

ALPHA = 0.85
MAX_ITER = 100
TOL = 1e-8

_EDGE_WEIGHTS = {
    "CALLS": 1.0,
    "TESTS": 0.9,
    "RAISES": 0.9,
    "HANDLES": 0.6,
    "INHERITS": 0.8,
    "BELONGS_TO": 0.6,
    "IMPORTS": 0.3,
    "DEFINED_IN": 0.1,
}


def rank_ppr(
    snapshot: GraphSnapshot,
    seeds: SeedResult,
    *,
    max_nodes: int | None = None,
    alpha: float = ALPHA,
    max_iter: int = MAX_ITER,
    tol: float = TOL,
) -> list[ScoredNode]:
    if seeds.status is SeedStatus.NO_SEED or not seeds.seeds:
        return []
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha must be between 0 and 1")
    if max_iter <= 0 or tol <= 0.0 or (
        max_nodes is not None and max_nodes <= 0
    ):
        raise ValueError("PPR iteration, tolerance, and node limit must be positive")

    nodes = {node.uid for node in snapshot.nodes}
    personalization: dict[str, float] = {}
    for seed in seeds.seeds:
        if seed.uid in nodes:
            personalization[seed.uid] = max(
                personalization.get(seed.uid, 0.0),
                seed.score,
            )
    total_seed = sum(personalization.values())
    if total_seed <= 0.0:
        return []
    personalization = {
        uid: score / total_seed
        for uid, score in personalization.items()
    }

    adjacency: dict[str, list[tuple[str, float]]] = {}
    for edge in snapshot.edges:
        weight = edge.weight * _EDGE_WEIGHTS[edge.rel]
        adjacency.setdefault(edge.src, []).append((edge.dst, weight))
        adjacency.setdefault(edge.dst, []).append((edge.src, weight))
    for neighbors in adjacency.values():
        neighbors.sort()

    scores = dict(personalization)
    for _ in range(max_iter):
        next_scores = {
            uid: (1.0 - alpha) * personalization.get(uid, 0.0)
            for uid in nodes
        }
        dangling = 0.0
        for src in sorted(nodes):
            current = scores.get(src, 0.0)
            neighbors = adjacency.get(src, [])
            total_weight = sum(weight for _, weight in neighbors)
            if total_weight <= 0.0:
                dangling += current
                continue
            for dst, weight in neighbors:
                next_scores[dst] += (
                    alpha * current * weight / total_weight
                )
        if dangling:
            for uid, weight in personalization.items():
                next_scores[uid] += alpha * dangling * weight
        difference = sum(
            abs(next_scores.get(uid, 0.0) - scores.get(uid, 0.0))
            for uid in nodes
        )
        scores = next_scores
        if difference <= tol:
            break

    node_by_uid = {node.uid: node for node in snapshot.nodes}
    ranked = [
        ScoredNode(uid, round(score, 15))
        for uid, score in scores.items()
        if score > 0.0
        and uid in node_by_uid
        and not node_by_uid[uid].external
        and node_by_uid[uid].kind != "module"
    ]
    ranked.sort(key=lambda item: (-item.score, item.uid))
    return ranked[:max_nodes] if max_nodes is not None else ranked
