from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any, Literal

from codegraph_agent.graph_index import (
    GraphSnapshot,
    GraphSnapshotError,
    load_graph_snapshot,
)
from codegraph_agent.manifest import LoadedManifest
from codegraph_agent.mcp_service import LoadedMCPService
from codegraph_agent.retrieval import (
    ContextBudget,
    RetrievalError,
    SeedIndex,
    build_context,
)
from codegraph_agent.tool_protocol import MAX_QUERY_BYTES


class GraphGatewayError(RuntimeError):
    """Raised when the host graph gateway cannot be initialized."""


class GraphContextGateway:
    def __init__(
        self,
        *,
        snapshot: GraphSnapshot,
        source_root: str | Path,
        method: Literal["one_hop", "ppr"],
        budget: ContextBudget,
    ) -> None:
        self.snapshot = snapshot
        self.source_root = Path(source_root).expanduser().resolve()
        self.method = method
        self.budget = budget
        if not self.source_root.is_dir():
            raise GraphGatewayError(
                f"graph source root is not a directory: {self.source_root}"
            )
        for item in self.snapshot.files:
            raw_path = item.get("path")
            digest = item.get("sha256")
            if not isinstance(raw_path, str) or not isinstance(digest, str):
                raise GraphGatewayError(
                    "graph snapshot contains an invalid source file entry"
                )
            relative = Path(raw_path)
            if (
                relative.is_absolute()
                or ".." in relative.parts
                or relative.suffix != ".py"
                or not re.fullmatch(r"[0-9a-f]{64}", digest)
            ):
                raise GraphGatewayError(
                    "graph snapshot contains an invalid source file entry"
                )
        try:
            self.seed_index = SeedIndex.build(self.snapshot, self.source_root)
        except RetrievalError as exc:
            raise GraphGatewayError(
                f"cannot build graph source index: {exc}"
            ) from exc

    @classmethod
    def from_manifest(
        cls,
        manifest: LoadedManifest | LoadedMCPService,
    ) -> "GraphContextGateway":
        if isinstance(manifest, LoadedMCPService):
            try:
                snapshot = load_graph_snapshot(manifest.graph_snapshot_path)
            except GraphSnapshotError as exc:
                raise GraphGatewayError(
                    f"cannot load graph snapshot: {exc}"
                ) from exc
            if snapshot.sha256 != manifest.snapshot_sha256:
                raise GraphGatewayError(
                    "graph snapshot hash does not match MCP service manifest"
                )
            return cls(
                snapshot=snapshot,
                source_root=manifest.graph_source_root,
                method=manifest.method,
                budget=ContextBudget(
                    max_nodes=manifest.max_nodes,
                    max_lines=manifest.max_lines,
                    max_bytes=manifest.max_bytes,
                ),
            )

        if (
            manifest.experiment is None
            or manifest.experiment.graph is None
            or manifest.experiment.arm == "bash_only"
        ):
            raise GraphGatewayError("manifest does not select a graph arm")
        snapshot_path = manifest.graph_snapshot_path
        source_root = manifest.graph_source_root
        if snapshot_path is None or source_root is None:
            raise GraphGatewayError("manifest graph paths are missing")
        try:
            snapshot = load_graph_snapshot(snapshot_path)
        except GraphSnapshotError as exc:
            raise GraphGatewayError(f"cannot load graph snapshot: {exc}") from exc
        expected = manifest.experiment.graph.snapshot_sha256
        if snapshot.sha256 != expected:
            raise GraphGatewayError(
                "graph snapshot hash does not match manifest"
            )
        graph = manifest.experiment.graph
        return cls(
            snapshot=snapshot,
            source_root=source_root,
            method=manifest.experiment.arm,
            budget=ContextBudget(
                max_nodes=graph.max_nodes,
                max_lines=graph.max_lines,
                max_bytes=graph.max_bytes,
            ),
        )

    def execute(self, action: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter_ns()
        query = action.get("query")
        query_sha256 = (
            hashlib.sha256(query.encode("utf-8")).hexdigest()
            if isinstance(query, str)
            else ""
        )

        if action.get("tool") != "codegraph_context":
            return self._error(
                "invalid_action",
                "graph gateway only accepts codegraph_context",
                started,
                query_sha256=query_sha256,
            )
        if not isinstance(query, str) or not query.strip():
            return self._error(
                "invalid_query",
                "query must be a non-empty string",
                started,
                query_sha256=query_sha256,
            )
        if len(query.encode("utf-8")) > MAX_QUERY_BYTES:
            return self._error(
                "invalid_query",
                f"query exceeds {MAX_QUERY_BYTES} UTF-8 bytes",
                started,
                query_sha256=query_sha256,
            )

        try:
            context = build_context(
                self.snapshot,
                self.source_root,
                issue=query,
                method=self.method,
                budget=self.budget,
                seed_index=self.seed_index,
            )
        except RetrievalError as exc:
            message = str(exc)
            if "hash" in message:
                error_type = "source_drift"
            elif "outside repository" in message:
                error_type = "path_escape"
            else:
                error_type = "retrieval_error"
            return self._error(
                error_type,
                message,
                started,
                query_sha256=query_sha256,
            )
        except Exception as exc:
            return self._error(
                "internal_error",
                f"{type(exc).__name__}: {exc}",
                started,
                query_sha256=query_sha256,
            )

        return self._result(
            context,
            started,
            extra={
                "seed_status": context["seed_status"],
                "truncated": context["truncated"],
            },
        )

    def _error(
        self,
        error_type: str,
        message: str,
        started: int,
        *,
        query_sha256: str,
    ) -> dict[str, Any]:
        context = {
            "status": "error",
            "error_type": error_type,
            "message": message,
            "method": self.method,
            "query_sha256": query_sha256,
        }
        return self._result(
            context,
            started,
            returncode=1,
            extra={"error_type": error_type},
        )

    def _result(
        self,
        payload: dict[str, Any],
        started: int,
        *,
        returncode: int = 0,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        output = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        encoded = output.encode("utf-8")
        elapsed_ms = round(
            (time.perf_counter_ns() - started) / 1_000_000,
            3,
        )
        metadata = {
            "tool": "codegraph_context",
            "method": self.method,
            "snapshot_sha256": self.snapshot.sha256,
            "query_sha256": payload.get("query_sha256", ""),
            "output_sha256": hashlib.sha256(encoded).hexdigest(),
            "output_bytes": len(encoded),
            "elapsed_ms": elapsed_ms,
            **(extra or {}),
        }
        return {
            "output": output,
            "returncode": returncode,
            "exception_info": (
                "" if returncode == 0 else str(payload.get("message", ""))
            ),
            "extra": metadata,
        }
