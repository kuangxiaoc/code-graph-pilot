from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from codegraph_agent.graph_index import GraphNode, GraphSnapshot

_BACKTICK = re.compile(r"`([^`\n]{1,300})`")
_FILE_PATH = re.compile(r"(?<![\w./-])(?:[\w.-]+/)+[\w.-]+\.py\b")
_TRACEBACK = re.compile(
    r'File\s+["\']([^"\']+\.py)["\'],\s*line\s*([0-9]+)',
    re.IGNORECASE,
)
_TEST_REFERENCE = re.compile(
    r"\b((?:[\w.-]+/)*[\w.-]+\.py)::"
    r"([A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)*)"
)
_EXCEPTION = re.compile(
    r"\b[A-Z][A-Za-z0-9_]*(?:Error|Exception|Warning)\b"
)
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
_TEXT_SEED_SCALE = 0.58
_MAX_TEXT_SEEDS = 32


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


@dataclass(frozen=True)
class QueryMentions:
    identifiers: tuple[str, ...]
    file_paths: tuple[str, ...]
    file_lines: tuple[tuple[str, int], ...]
    test_names: tuple[str, ...]
    exception_terms: tuple[str, ...]
    tokens: tuple[str, ...]


@dataclass(frozen=True)
class SeedIndex:
    terms_by_uid: dict[str, frozenset[str]]
    document_frequency: dict[str, int]

    @classmethod
    def build(
        cls,
        snapshot: GraphSnapshot,
        repo_root: str | Path,
    ) -> "SeedIndex":
        root = Path(repo_root).expanduser().resolve()
        file_hashes = {item["path"]: item["sha256"] for item in snapshot.files}
        sources: dict[str, list[str]] = {}
        terms_by_uid: dict[str, frozenset[str]] = {}

        for node in snapshot.nodes:
            metadata = " ".join(
                (
                    node.name,
                    node.qualname,
                    node.module,
                    node.file or "",
                )
            )
            source_text = ""
            if (
                node.file is not None
                and node.lineno is not None
                and not node.external
            ):
                if node.file not in file_hashes:
                    raise RetrievalError(
                        f"context node references unindexed file: {node.file}"
                    )
                if node.file not in sources:
                    source_path = _safe_source(root, node.file)
                    try:
                        raw = source_path.read_bytes()
                    except OSError as exc:
                        raise RetrievalError(
                            f"cannot read context source {node.file}: {exc}"
                        ) from exc
                    if hashlib.sha256(raw).hexdigest() != file_hashes[node.file]:
                        raise RetrievalError(
                            "context source hash does not match snapshot: "
                            + node.file
                        )
                    try:
                        sources[node.file] = raw.decode("utf-8").splitlines()
                    except UnicodeError as exc:
                        raise RetrievalError(
                            f"cannot decode context source {node.file}: {exc}"
                        ) from exc
                source_lines = sources[node.file]
                start = max(1, node.lineno)
                node_end = max(start, node.end_lineno or start)
                end = min(len(source_lines), node_end, start + 399)
                source_text = "\n".join(source_lines[start - 1 : end])
            terms_by_uid[node.uid] = frozenset(
                _tokenize(" ".join((metadata, source_text)))
            )

        document_frequency: Counter[str] = Counter()
        for terms in terms_by_uid.values():
            document_frequency.update(terms)
        return cls(
            terms_by_uid=terms_by_uid,
            document_frequency=dict(document_frequency),
        )


def _clean_candidate(value: str) -> str:
    return value.strip().strip(".,;:()[]{}<>\"'")


def _tokenize(value: str) -> list[str]:
    tokens: list[str] = []
    for raw in re.findall(r"[A-Za-z][A-Za-z0-9_]*", value):
        expanded = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", raw)
        for item in re.split(r"[_\W]+", expanded.lower()):
            if len(item) < 3 or item in _COMMON_WORDS:
                continue
            tokens.append(item)
    return tokens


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


def extract_query_mentions(query: str) -> QueryMentions:
    identifiers = tuple(extract_code_identifiers(query))
    file_lines = tuple(
        sorted(
            {
                (match.group(1), int(match.group(2)))
                for match in _TRACEBACK.finditer(query)
            }
        )
    )
    test_names = tuple(
        sorted({match.group(2) for match in _TEST_REFERENCE.finditer(query)})
    )
    file_paths = {
        value
        for value in identifiers
        if _FILE_PATH.fullmatch(value)
    }
    file_paths.update(path for path, _ in file_lines)
    file_paths.update(
        match.group(1) for match in _TEST_REFERENCE.finditer(query)
    )
    exception_terms = tuple(
        sorted({match.group(0) for match in _EXCEPTION.finditer(query)})
    )
    return QueryMentions(
        identifiers=identifiers,
        file_paths=tuple(sorted(file_paths)),
        file_lines=file_lines,
        test_names=test_names,
        exception_terms=exception_terms,
        tokens=tuple(dict.fromkeys(_tokenize(query))),
    )


def _node_at_line(
    nodes: list[GraphNode],
    file_path: str,
    line: int | None,
) -> list[GraphNode]:
    in_file = [
        node
        for node in nodes
        if node.file == file_path and not node.external and node.kind != "module"
    ]
    if line is None:
        return in_file
    containing = [
        node
        for node in in_file
        if node.lineno is not None
        and node.end_lineno is not None
        and node.lineno <= line <= node.end_lineno
    ]
    if not containing:
        return in_file
    smallest = min(
        (node.end_lineno or node.lineno or line)
        - (node.lineno or line)
        for node in containing
    )
    return [
        node
        for node in containing
        if (node.end_lineno or node.lineno or line)
        - (node.lineno or line)
        == smallest
    ]


def _text_seed_scores(
    mentions: QueryMentions,
    index: SeedIndex,
) -> dict[str, tuple[float, str]]:
    if not mentions.tokens:
        return {}
    total_nodes = max(1, len(index.terms_by_uid))
    token_weights = {
        token: math.log(
            1.0
            + (total_nodes - index.document_frequency.get(token, 0) + 0.5)
            / (index.document_frequency.get(token, 0) + 0.5)
        )
        for token in mentions.tokens
    }
    total_weight = sum(token_weights.values())
    if total_weight <= 0.0:
        return {}

    scored: list[tuple[float, str, str]] = []
    for uid, terms in index.terms_by_uid.items():
        matched = [token for token in mentions.tokens if token in terms]
        if not matched:
            continue
        coverage = sum(token_weights[token] for token in matched) / total_weight
        if len(matched) < 2 and not (
            mentions.test_names
            or mentions.exception_terms
            or mentions.identifiers
        ):
            continue
        score = _TEXT_SEED_SCALE * coverage
        if score <= 0.0:
            continue
        reason = "text:" + "+".join(matched[:3])
        scored.append((score, uid, reason))

    return {
        uid: (score, reason)
        for score, uid, reason in scored
    }


def find_seeds(
    snapshot: GraphSnapshot,
    query: str,
    seed_index: SeedIndex | None = None,
) -> SeedResult:
    mentions = extract_query_mentions(query)
    identifiers = mentions.identifiers

    real_nodes = [
        node
        for node in snapshot.nodes
        if (
            not node.external
            and node.kind != "module"
            or node.external
            and node.kind == "exception"
        )
    ]
    nodes_by_uid = {node.uid: node for node in real_nodes}
    matched: dict[str, Seed] = {}

    def add_match(node: GraphNode, text: str, score: float, reason: str) -> None:
        current = matched.get(node.uid)
        if current is None or score > current.score:
            matched[node.uid] = Seed(node.uid, text, score, reason)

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
                add_match(node, text, score, reason)
                break
        identifier_tokens = set(_tokenize(text))
        for node in real_nodes:
            if node.name.lower() in identifier_tokens:
                add_match(node, text, 0.68, "name_text")

    line_by_path = dict(mentions.file_lines)
    for file_path in mentions.file_paths:
        for node in _node_at_line(
            real_nodes,
            file_path,
            line_by_path.get(file_path),
        ):
            reason = "file_line" if file_path in line_by_path else "file"
            add_match(node, file_path, 0.9 if reason == "file_line" else 0.8, reason)

    for test_name in mentions.test_names:
        leaf = test_name.rsplit("::", 1)[-1]
        for node in real_nodes:
            if node.name == leaf or node.qualname == test_name:
                add_match(node, test_name, 0.78, "test_name")

    if seed_index is not None:
        text_scores = _text_seed_scores(
            mentions,
            seed_index,
        )
        for uid, (score, reason) in text_scores.items():
            current = matched.get(uid)
            if current is not None:
                matched[uid] = Seed(
                    uid=uid,
                    text=current.text,
                    score=min(0.99, current.score + score),
                    reason=current.reason + "+" + reason,
                )
        text_only = sorted(
            (
                (score, uid, reason)
                for uid, (score, reason) in text_scores.items()
                if uid not in matched
            ),
            key=lambda item: (-item[0], item[1]),
        )
        for score, uid, reason in text_only[:_MAX_TEXT_SEEDS]:
            node = nodes_by_uid.get(uid)
            if node is not None:
                add_match(node, reason, score, reason)

    seeds = tuple(
        sorted(matched.values(), key=lambda item: (-item.score, item.uid))
    )
    status = SeedStatus.MATCHED if seeds else SeedStatus.NO_SEED
    return SeedResult(status, seeds, identifiers)


def rank_one_hop(
    snapshot: GraphSnapshot,
    seeds: SeedResult,
    *,
    max_nodes: int | None = None,
) -> list[ScoredNode]:
    if seeds.status is SeedStatus.NO_SEED or not seeds.seeds:
        return []
    nodes = {node.uid: node for node in snapshot.nodes}
    scores = {
        seed.uid: seed.score
        for seed in seeds.seeds
        if seed.uid in nodes
        and not nodes[seed.uid].external
        and nodes[seed.uid].kind != "module"
    }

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
    return ranked[:max_nodes] if max_nodes is not None else ranked


def _deduplicate_context_nodes(
    snapshot: GraphSnapshot,
    ranked: list[ScoredNode],
) -> list[ScoredNode]:
    nodes = {node.uid: node for node in snapshot.nodes}
    candidates = [
        item
        for item in ranked
        if (
            item.uid in nodes
            and not nodes[item.uid].external
            and nodes[item.uid].kind != "module"
            and nodes[item.uid].file is not None
            and nodes[item.uid].lineno is not None
        )
    ]
    candidates.sort(key=lambda item: (-item.score, item.uid))

    unique_spans: dict[tuple[str, int, int], ScoredNode] = {}
    for item in candidates:
        node = nodes[item.uid]
        key = (
            node.file or "",
            node.lineno or 1,
            max(node.lineno or 1, node.end_lineno or node.lineno or 1),
        )
        unique_spans.setdefault(key, item)

    spans_by_file: dict[str, list[tuple[int, int, ScoredNode]]] = {}
    for (file, start, end), item in unique_spans.items():
        spans_by_file.setdefault(file, []).append((start, end, item))

    kept = []
    for file in sorted(spans_by_file):
        spans = spans_by_file[file]
        spans.sort(
            key=lambda item: (
                item[1] - item[0],
                -item[2].score,
                item[0],
                item[2].uid,
            )
        )
        retained: list[tuple[int, int, ScoredNode]] = []
        for start, end, item in spans:
            if any(
                start <= retained_start and retained_end <= end
                for retained_start, retained_end, _ in retained
            ):
                continue
            retained.append((start, end, item))
        kept.extend(item for _, _, item in retained)
    return kept


def aggregate_context_nodes(
    snapshot: GraphSnapshot,
    ranked: list[ScoredNode],
    *,
    max_nodes: int,
) -> list[ScoredNode]:
    if max_nodes <= 0:
        raise RetrievalError("context node budget must be positive")
    nodes = {node.uid: node for node in snapshot.nodes}
    by_file: dict[str, list[ScoredNode]] = {}
    for item in _deduplicate_context_nodes(snapshot, ranked):
        file = nodes[item.uid].file
        if file is not None:
            by_file.setdefault(file, []).append(item)
    for items in by_file.values():
        items.sort(key=lambda item: (-item.score, item.uid))

    def file_score(items: list[ScoredNode]) -> float:
        return items[0].score + 0.25 * sum(
            item.score for item in items[1:3]
        )

    files_with_scores = sorted(
        (
            (file_score(items), file)
            for file, items in by_file.items()
        ),
        key=lambda item: (-item[0], item[1]),
    )
    max_files = max(1, min(4, max_nodes // 3))
    top_file_score = files_with_scores[0][0] if files_with_scores else 0.0
    files = [
        file
        for score, file in files_with_scores[:max_files]
        if score >= top_file_score * 0.3
    ]
    selected: list[ScoredNode] = []
    round_index = 0
    while len(selected) < max_nodes:
        added = False
        for file in files:
            items = by_file[file]
            if round_index >= len(items):
                continue
            selected.append(items[round_index])
            added = True
            if len(selected) >= max_nodes:
                break
        if not added:
            break
        round_index += 1
    return selected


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
    candidate_count: int | None = None,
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
                "kind": node.kind,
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

    if len(rendered) < (candidate_count if candidate_count is not None else len(ranked)):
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
    seed_index: SeedIndex | None = None,
) -> dict[str, Any]:
    if method not in {"one_hop", "ppr"}:
        raise RetrievalError(
            "method must be one of: one_hop, ppr"
        )
    effective_budget = budget or ContextBudget()
    index = seed_index or SeedIndex.build(snapshot, repo_root)
    seeds = find_seeds(snapshot, issue, index)
    if method == "one_hop":
        ranked = rank_one_hop(
            snapshot,
            seeds,
            max_nodes=None,
        )
    else:
        from codegraph_agent.ppr import rank_ppr

        ranked = rank_ppr(
            snapshot,
            seeds,
            max_nodes=None,
        )
    selected = aggregate_context_nodes(
        snapshot,
        ranked,
        max_nodes=effective_budget.max_nodes,
    )
    return render_context(
        snapshot,
        selected,
        repo_root,
        method=method,
        query=issue,
        seeds=seeds,
        budget=effective_budget,
        candidate_count=len(selected),
    )
