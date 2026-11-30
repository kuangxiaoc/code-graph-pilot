from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Annotated, Sequence

import yaml
from mcp.server.mcpserver import MCPServer
from pydantic import Field

from codegraph_agent.graph_gateway import GraphContextGateway
from codegraph_agent.manifest import LoadedManifest, load_manifest
from codegraph_agent.mcp_service import LoadedMCPService, load_mcp_service
from codegraph_agent.tool_protocol import (
    CODEGRAPH_CONTEXT_TOOL,
    MAX_QUERY_BYTES,
)

_QUERY_DESCRIPTION = (
    CODEGRAPH_CONTEXT_TOOL["function"]["parameters"]["properties"]["query"][
        "description"
    ]
)


def _load_service_config(
    path: str | Path,
) -> LoadedManifest | LoadedMCPService:
    manifest_path = Path(path).expanduser().resolve()
    try:
        payload = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        payload = None
    if isinstance(payload, dict) and payload.get("kind") == "codegraph_mcp_service":
        return load_mcp_service(manifest_path)
    return load_manifest(manifest_path)


def build_server(manifest_path: str | Path) -> MCPServer:
    manifest = _load_service_config(manifest_path)
    gateway = GraphContextGateway.from_manifest(manifest)
    function = CODEGRAPH_CONTEXT_TOOL["function"]
    server = MCPServer(
        name="code-graph-pilot",
        title="Code Graph Pilot",
        description=(
            "Retrieve ranked source context from an immutable code graph "
            "snapshot."
        ),
        instructions=(
            "Call codegraph_context with a focused issue, symbol, file, or "
            "behavior query. The retrieval method and output budget are fixed "
            "by the server manifest."
        ),
        version="0.1.0",
        log_level="ERROR",
    )

    @server.tool(
        name=function["name"],
        description=function["description"],
        structured_output=False,
    )
    def codegraph_context(
        query: Annotated[
            str,
            Field(
                min_length=1,
                max_length=MAX_QUERY_BYTES,
                description=_QUERY_DESCRIPTION,
            ),
        ],
    ) -> str:
        result = gateway.execute(
            {
                "tool": function["name"],
                "query": query,
            }
        )
        return json.dumps(
            result,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )

    # MCPServer 2.3.0 omits this object-level Pydantic setting from tools/list.
    registered = server._tool_manager.get_tool(function["name"])
    if registered is None:
        raise RuntimeError("codegraph_context was not registered")
    registered.parameters["additionalProperties"] = False

    return server


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Serve a manifest-bound code graph retrieval tool over MCP."
    )
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args(argv)
    build_server(args.manifest).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
