from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import threading
import time
from copy import deepcopy
from importlib.metadata import version
from typing import Any

from mcp import ClientSession, types
from mcp.client.stdio import StdioServerParameters, stdio_client

from codegraph_agent.manifest import LoadedManifest
from codegraph_agent.mcp_service import LoadedMCPService
from codegraph_agent.tool_protocol import (
    CODEGRAPH_CONTEXT_TOOL,
    MAX_QUERY_BYTES,
)

_START_TIMEOUT_SECONDS = 30.0
_STOP_GRACE_SECONDS = 2.0
_STOP_TIMEOUT_SECONDS = 10.0
_MCP_VERSION = version("mcp")


class MCPGraphClientError(RuntimeError):
    """Raised when the MCP graph transport cannot satisfy its contract."""


class MCPGraphContextClient:
    def __init__(
        self,
        manifest: LoadedManifest | LoadedMCPService,
    ) -> None:
        if isinstance(manifest, LoadedManifest) and (
            manifest.experiment is None
            or manifest.experiment.graph is None
            or manifest.experiment.arm == "bash_only"
        ):
            raise MCPGraphClientError("manifest does not select a graph arm")
        self.manifest = manifest
        self.timeout_seconds = (
            float(manifest.limits.command_timeout_seconds)
            if isinstance(manifest, LoadedManifest)
            else 30.0
        )
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None
        self._session: ClientSession | None = None
        self._stop_event: asyncio.Event | None = None
        self._ready = threading.Event()
        self._startup_error: BaseException | None = None
        self._tool_schema_sha256 = ""
        self._listed_schema_sha256 = ""
        self._tool_definition: dict[str, Any] | None = None
        self._startup_ms = 0.0
        self._closed = False

    @classmethod
    def from_manifest(
        cls,
        manifest: LoadedManifest,
    ) -> "MCPGraphContextClient":
        return cls(manifest)

    @classmethod
    def from_service(
        cls,
        service: LoadedMCPService,
    ) -> "MCPGraphContextClient":
        return cls(service)

    @property
    def metadata(self) -> dict[str, Any]:
        return {
            "transport": "mcp-stdio",
            "mcp_version": _MCP_VERSION,
            "server_module": "codegraph_agent.mcp_server",
            "tool_name": "codegraph_context",
            "tool_schema_sha256": self._tool_schema_sha256,
            "listed_tool_schema_sha256": self._listed_schema_sha256,
            "tool_definition": self._tool_definition,
            "startup_ms": round(self._startup_ms, 3),
        }

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._thread_main,
            name="codegraph-mcp-client",
            daemon=True,
        )
        self._thread.start()
        if not self._ready.wait(timeout=_START_TIMEOUT_SECONDS):
            try:
                self.stop()
            except Exception as exc:
                raise MCPGraphClientError(
                    "MCP startup timed out and cleanup failed: "
                    f"{exc}"
                ) from exc
            raise MCPGraphClientError(
                f"MCP startup exceeded {_START_TIMEOUT_SECONDS:.0f}s"
            )
        if self._startup_error is not None:
            raise MCPGraphClientError(
                f"MCP startup failed: {self._startup_error}"
            ) from self._startup_error

    def execute(self, action: dict[str, Any]) -> dict[str, Any]:
        if action.get("tool") != "codegraph_context":
            return self._error(
                "invalid_action",
                "MCP graph client only accepts codegraph_context",
            )
        query = action.get("query")
        if not isinstance(query, str) or not query.strip():
            return self._error(
                "invalid_query",
                "query must be a non-empty string",
            )
        if len(query.encode("utf-8")) > MAX_QUERY_BYTES:
            return self._error(
                "invalid_query",
                f"query exceeds {MAX_QUERY_BYTES} UTF-8 bytes",
            )
        if (
            self._loop is None
            or self._session is None
            or self._thread is None
            or not self._thread.is_alive()
        ):
            raise MCPGraphClientError("MCP graph client is not running")

        future = asyncio.run_coroutine_threadsafe(
            self._call_tool(query),
            self._loop,
        )
        try:
            return future.result(timeout=self.timeout_seconds)
        except TimeoutError:
            future.cancel()
            return self._error(
                "mcp_timeout",
                f"MCP tool call exceeded {self.timeout_seconds:.0f}s",
            )

    def stop(self) -> None:
        if self._closed:
            return
        loop = self._loop
        stop_event = self._stop_event
        task = self._task
        thread = self._thread
        if loop is not None:
            if stop_event is not None:
                loop.call_soon_threadsafe(stop_event.set)
            else:
                loop.call_soon_threadsafe(self._cancel_task)
        if thread is not None:
            thread.join(timeout=_STOP_GRACE_SECONDS)
            if thread.is_alive() and loop is not None and task is not None:
                loop.call_soon_threadsafe(task.cancel)
                thread.join(timeout=_STOP_TIMEOUT_SECONDS - _STOP_GRACE_SECONDS)
            if thread.is_alive():
                raise MCPGraphClientError("MCP server did not stop cleanly")
        self._closed = True

    def _thread_main(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            self._task = loop.create_task(self._serve())
            loop.run_until_complete(self._task)
        except asyncio.CancelledError:
            pass
        except BaseException as exc:
            self._startup_error = exc
        finally:
            self._session = None
            self._task = None
            self._loop = None
            self._ready.set()
            loop.close()

    def _cancel_task(self) -> None:
        if self._task is not None:
            self._task.cancel()

    async def _serve(self) -> None:
        started = time.perf_counter_ns()
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "codegraph_agent.mcp_server",
                "--manifest",
                str(self.manifest.manifest_path),
            ],
            env=self._safe_environment(),
            cwd=self.manifest.manifest_dir,
        )
        async with stdio_client(parameters) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                self._validate_tools(tools)
                self._startup_ms = (
                    time.perf_counter_ns() - started
                ) / 1_000_000
                self._session = session
                self._stop_event = asyncio.Event()
                self._ready.set()
                await self._stop_event.wait()

    async def _call_tool(self, query: str) -> dict[str, Any]:
        if self._session is None:
            raise MCPGraphClientError("MCP session is not initialized")
        result = await self._session.call_tool(
            "codegraph_context",
            {"query": query},
            read_timeout_seconds=self.timeout_seconds,
        )
        if not isinstance(result, types.CallToolResult):
            raise MCPGraphClientError("unexpected MCP tool result type")
        text_blocks = [
            item.text
            for item in result.content
            if isinstance(item, types.TextContent)
        ]
        if result.is_error:
            raise MCPGraphClientError(
                text_blocks[0] if text_blocks else "MCP tool returned an error"
            )
        if len(text_blocks) != 1:
            raise MCPGraphClientError(
                "MCP graph tool must return exactly one text content block"
            )
        payload = json.loads(text_blocks[0])
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("output"), str)
            or "returncode" not in payload
        ):
            raise MCPGraphClientError("invalid MCP graph result envelope")
        metadata = payload.get("extra")
        if not isinstance(metadata, dict):
            metadata = {}
        payload["extra"] = {
            **metadata,
            "transport": "mcp-stdio",
            "mcp_tool_schema_sha256": self._tool_schema_sha256,
        }
        return payload

    def _validate_tools(self, tools: list[types.Tool]) -> None:
        if len(tools) != 1 or tools[0].name != "codegraph_context":
            raise MCPGraphClientError(
                "MCP server must expose exactly one codegraph_context tool"
            )
        tool = tools[0]
        expected = CODEGRAPH_CONTEXT_TOOL["function"]
        if tool.description != expected["description"]:
            raise MCPGraphClientError(
                "MCP codegraph_context description differs from model contract"
            )
        schema = tool.input_schema
        properties = schema.get("properties", {})
        query = properties.get("query", {})
        expected_query = expected["parameters"]["properties"]["query"]
        if (
            set(properties) != {"query"}
            or schema.get("required") != ["query"]
            or schema.get("additionalProperties") is not False
            or query.get("type") != "string"
            or query.get("minLength") != 1
            or query.get("maxLength") != MAX_QUERY_BYTES
            or query.get("description") != expected_query["description"]
        ):
            raise MCPGraphClientError(
                "MCP codegraph_context input schema differs from model contract"
            )
        listed_schema = json.dumps(
            schema,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        self._listed_schema_sha256 = hashlib.sha256(
            listed_schema
        ).hexdigest()
        self._tool_definition = deepcopy(CODEGRAPH_CONTEXT_TOOL)
        encoded = json.dumps(
            self._tool_definition,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        self._tool_schema_sha256 = hashlib.sha256(encoded).hexdigest()

    def _safe_environment(self) -> dict[str, str]:
        names = (
            "LANG",
            "LC_ALL",
            "PATH",
            "PYTHONPATH",
            "VIRTUAL_ENV",
        )
        return {
            name: os.environ[name]
            for name in names
            if name in os.environ
        }

    def _error(self, error_type: str, message: str) -> dict[str, Any]:
        output = json.dumps(
            {
                "status": "error",
                "error_type": error_type,
                "message": message,
            },
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        return {
            "output": output,
            "returncode": 1,
            "exception_info": message,
            "extra": {
                "error_type": error_type,
                "transport": "mcp-stdio",
                "mcp_tool_schema_sha256": self._tool_schema_sha256,
            },
        }
