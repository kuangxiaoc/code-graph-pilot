from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from codegraph_agent.graph_index import GraphSnapshot

_BACKTICK = re.compile(r"`([^`\n]{1,300})`")
_FILE_PATH = re.compile(r"(?<![\w./-])(?:[\w.-]+/)+[\w.-]+\.py\b")
_IDENTIFIER = re.compile(
    r"(?<![\w.])(?:[A-Za-z_][A-Za-z0-9_]*"
    r"(?:\.[A-Za-z_][A-Za-z0-9_]*)*)"
    r"(?!(?:\w|\.(?=[A-Za-z_])))"
)
_COMMON_WORDS = {
    "and",
    "are",
    "but",
    "can",
    "does",
    "error",
    "for",
    "from",
    "http",
    "https",
    "incorrect",
    "invalid",
    "not",
    "requests",
    "results",
    "should",
    "test",
    "that",
    "the",
    "this",
    "url",
    "when",
    "with",
}
_ONE_HOP_NEIGHBOR_SCALE = 0.9


class RetrievalError(ValueError):
    """Raised when graph context cannot be produced safely."""


class SeedStatus(str, Enum):
    MATCHED = "matched"
    NO_SEED = "no_seed"


@dataclass(frozen=True)
class Seed:
    uid: str
    text: str
    score: float
    reason: str


@dataclass(frozen=True)
class SeedResult:
    status: SeedStatus
    seeds: tuple[Seed, ...]
    identifiers: tuple[str, ...] = ()


@dataclass(frozen=True)
class ContextBudget:
    max_nodes: int = 12
    max_lines: int = 240
    max_bytes: int = 24000

    def __post_init__(self) -> None:
        if self.max_nodes <= 0 or self.max_lines <= 0 or self.max_bytes <= 0:
            raise RetrievalError("context budget values must be positive")


@dataclass(frozen=True)
class ScoredNode:
    uid: str
    score: float


def _clean_candidate(value: str) -> str:
    return value.strip().strip(".,;:()[]{}<>\"'")


def _looks_like_code(value: str) -> bool:
    if value.startswith(("http://", "https://")):
        return True
    if _FILE_PATH.fullmatch(value):
        return True
    if "_" in value or "." in value:
        return True
    if re.search(r"[a-z][A-Z]", value):
        return True
    return value.isupper() and len(value) >= 3


def extract_code_identifiers(query: str) -> list[str]:
    """Extract code-shaped identifiers in stable first-seen order."""
    candidates: list[tuple[int, str]] = []
    occupied: list[tuple[int, int]] = []
    for match in _BACKTICK.finditer(query):
        value = _clean_candidate(match.group(1))
        if value and not any(character.isspace() for character in value):
            candidates.append((match.start(), value))
            occupied.append((match.start(), match.end()))

    for pattern in (_FILE_PATH, _IDENTIFIER):
        for match in pattern.finditer(query):
            if any(
                match.start() >= start and match.end() <= end
                for start, end in occupied
            ):
                continue
            value = _clean_candidate(match.group(0))
            if (
                value
                and value.lower() not in _COMMON_WORDS
                and _looks_like_code(value)
            ):
                candidates.append((match.start(), value))
                occupied.append((match.start(), match.end()))

    seen = set()
    result = []
    for _, value in sorted(candidates):
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def find_seeds(snapshot: GraphSnapshot, query: str) -> SeedResult:
    identifiers = tuple(extract_code_identifiers(query))
    if not identifiers:
        return SeedResult(SeedStatus.NO_SEED, (), identifiers)

    real_nodes = [
        node
        for node in snapshot.nodes
        if not node.external and node.kind != "module"
    ]
    matched: dict[str, Seed] = {}
    for text in identifiers:
        lowered = text.lower()
        for node in real_nodes:
            scores = (
                (node.uid == text, 1.0, "uid"),
                (node.qualname == text, 0.95, "qualified"),
                (
                    f"{node.module}:{node.qualname}" == text,
                    0.95,
                    "module_qualified",
                ),
                (node.file == text, 0.8, "file"),
                (node.name == text, 0.7, "name"),
                (node.name.lower() == lowered, 0.55, "casefold_name"),
            )
            for does_match, score, reason in scores:
                if not does_match:
                    continue
                current = matched.get(node.uid)
                if current is None or score > current.score:
                    matched[node.uid] = Seed(node.uid, text, score, reason)
                break

    seeds = tuple(
        sorted(matched.values(), key=lambda item: (-item.score, item.uid))
    )
    status = SeedStatus.MATCHED if seeds else SeedStatus.NO_SEED
    return SeedResult(status, seeds, identifiers)


def rank_one_hop(
    snapshot: GraphSnapshot,
    seeds: SeedResult,
    *,
    max_nodes: int,
) -> list[ScoredNode]:
    if seeds.status is SeedStatus.NO_SEED or not seeds.seeds:
        return []
    nodes = {node.uid: node for node in snapshot.nodes}
    scores = {
        seed.uid: seed.score
        for seed in seeds.seeds
        if seed.uid in nodes and not nodes[seed.uid].external
    }
    if not scores:
        return []

    adjacency: dict[str, list[tuple[str, float]]] = {}
    for edge in snapshot.edges:
        adjacency.setdefault(edge.src, []).append((edge.dst, edge.weight))
        adjacency.setdefault(edge.dst, []).append((edge.src, edge.weight))
    for neighbors in adjacency.values():
        neighbors.sort()

    for seed in seeds.seeds:
        for neighbor, weight in adjacency.get(seed.uid, []):
            node = nodes.get(neighbor)
            if node is None or node.external or node.kind == "module":
                continue
            scores[neighbor] = max(
                scores.get(neighbor, 0.0),
                seed.score * weight * _ONE_HOP_NEIGHBOR_SCALE,
            )

    ranked = [
        ScoredNode(uid, score)
        for uid, score in scores.items()
        if score > 0.0
    ]
    ranked.sort(key=lambda item: (-item.score, item.uid))
    return ranked[:max_nodes]


def _safe_source(root: Path, relative: str | None) -> Path:
    if not relative:
        raise RetrievalError("context node has no source file")
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise RetrievalError(
            f"context path is outside repository: {relative}"
        ) from exc
    return candidate


def render_context(
    snapshot: GraphSnapshot,
    ranked: list[ScoredNode],
    repo_root: str | Path,
    *,
    method: str,
    query: str,
    seeds: SeedResult,
    budget: ContextBudget,
) -> dict[str, Any]:
    root = Path(repo_root).expanduser().resolve()
    nodes = {node.uid: node for node in snapshot.nodes}
    file_hashes = {item["path"]: item["sha256"] for item in snapshot.files}
    source_cache: dict[str, list[str]] = {}
    rendered = []
    seen_ranges: set[tuple[str, int, int]] = set()
    used_lines = 0
    used_bytes = 0
    estimated_tokens = 0
    was_truncated = False

    for item in ranked:
        if len(rendered) >= budget.max_nodes or used_lines >= budget.max_lines:
            was_truncated = True
            break
        node = nodes.get(item.uid)
        if (
            node is None
            or node.external
            or node.kind == "module"
            or node.file is None
            or node.lineno is None
        ):
            continue
        start = max(1, node.lineno)
        end = max(start, node.end_lineno or start)
        range_key = (node.file, start, end)
        if range_key in seen_ranges:
            was_truncated = True
            continue

        source_path = _safe_source(root, node.file)
        if node.file not in file_hashes:
            raise RetrievalError(
                f"context node references unindexed file: {node.file}"
            )
        if node.file not in source_cache:
            try:
                raw = source_path.read_bytes()
            except OSError as exc:
                raise RetrievalError(
                    f"cannot read context source {node.file}: {exc}"
                ) from exc
            actual_hash = hashlib.sha256(raw).hexdigest()
            if actual_hash != file_hashes[node.file]:
                raise RetrievalError(
                    f"context source hash does not match snapshot: {node.file}"
                )
            try:
                source_cache[node.file] = raw.decode("utf-8").splitlines()
            except UnicodeError as exc:
                raise RetrievalError(
                    f"cannot decode context source {node.file}: {exc}"
                ) from exc
        source_lines = source_cache[node.file]
        allowed_lines = min(
            end - start + 1,
            budget.max_lines - used_lines,
        )
        snippet_lines = source_lines[start - 1 : start - 1 + allowed_lines]
        if len(snippet_lines) < end - start + 1:
            was_truncated = True

        while snippet_lines:
            snippet = "\n".join(snippet_lines)
            snippet_bytes = len(snippet.encode("utf-8"))
            if used_bytes + snippet_bytes <= budget.max_bytes:
                break
            snippet_lines.pop()
            was_truncated = True
        if not snippet_lines:
            continue

        snippet = "\n".join(snippet_lines)
        snippet_bytes = len(snippet.encode("utf-8"))
        snippet_end = start + len(snippet_lines) - 1
        seen_ranges.add((node.file, start, snippet_end))
        rendered.append(
            {
                "uid": node.uid,
                "file": node.file,
                "symbol": node.qualname,
                "score": round(item.score, 12),
                "start_line": start,
                "end_line": snippet_end,
                "snippet": snippet,
            }
        )
        used_lines += len(snippet_lines)
        used_bytes += snippet_bytes
        estimated_tokens += max(1, math.ceil(snippet_bytes / 4))

    if len(rendered) < len(ranked):
        was_truncated = True
    return {
        "method": method,
        "seed_status": seeds.status.value,
        "query_sha256": hashlib.sha256(query.encode("utf-8")).hexdigest(),
        "nodes": rendered,
        "truncated": was_truncated,
        "output_bytes": used_bytes,
        "estimated_tokens": estimated_tokens,
    }


def build_context(
    snapshot: GraphSnapshot,
    repo_root: str | Path,
    *,
    issue: str,
    method: Literal["one_hop", "ppr"],
    budget: ContextBudget | None = None,
) -> dict[str, Any]:
    if method not in {"one_hop", "ppr"}:
        raise RetrievalError(
            "method must be one of: one_hop, ppr"
        )
    effective_budget = budget or ContextBudget()
    seeds = find_seeds(snapshot, issue)
    if method == "one_hop":
        ranked = rank_one_hop(
            snapshot,
            seeds,
            max_nodes=effective_budget.max_nodes,
        )
    else:
        from codegraph_agent.ppr import rank_ppr

        ranked = rank_ppr(
            snapshot,
            seeds,
            max_nodes=effective_budget.max_nodes,
        )
    return render_context(
        snapshot,
        ranked,
        repo_root,
        method=method,
        query=issue,
        seeds=seeds,
        budget=effective_budget,
    )
