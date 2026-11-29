from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Protocol

from minisweagent.agents.default import AgentConfig, DefaultAgent

from codegraph_agent.tool_protocol import MAX_GRAPH_CALLS_PER_RUN


class GraphContextExecutor(Protocol):
    def execute(self, action: dict[str, Any]) -> dict[str, Any]: ...


class ToolRoutingAgent(DefaultAgent):
    def __init__(
        self,
        model,
        env,
        *,
        graph_gateway: GraphContextExecutor | None = None,
        config_class: type = AgentConfig,
        **kwargs,
    ) -> None:
        super().__init__(
            model,
            env,
            config_class=config_class,
            **kwargs,
        )
        self.graph_gateway = graph_gateway
        self.tool_events: list[dict[str, Any]] = []
        self.graph_tool_calls = 0

    def execute_actions(self, message: dict) -> list[dict]:
        outputs = []
        for action in message.get("extra", {}).get("actions", []):
            started = time.perf_counter_ns()
            tool = action.get("tool", "bash")
            if tool == "bash":
                output = self.env.execute(action)
            elif tool == "codegraph_context" and self.graph_gateway is not None:
                if self.graph_tool_calls >= MAX_GRAPH_CALLS_PER_RUN:
                    output = self._tool_error(
                        "graph_call_budget_exceeded",
                        "graph tool call budget exceeded",
                    )
                else:
                    self.graph_tool_calls += 1
                    try:
                        output = self.graph_gateway.execute(action)
                    except Exception as exc:
                        output = self._tool_error(
                            "graph_gateway_error",
                            f"{type(exc).__name__}: {exc}",
                        )
            else:
                output = self._tool_error(
                    "unknown_tool",
                    f"tool is not available in this arm: {tool}",
                )
            self.tool_events.append(
                self._tool_event(action, tool, output, started)
            )
            outputs.append(output)
        return self.add_messages(
            *self.model.format_observation_messages(
                message,
                outputs,
                self.get_template_vars(),
            )
        )

    def _tool_error(self, error_type: str, message: str) -> dict[str, Any]:
        return {
            "output": json.dumps(
                {
                    "status": "error",
                    "error_type": error_type,
                    "message": message,
                },
                separators=(",", ":"),
                sort_keys=True,
            ),
            "returncode": 1,
            "exception_info": message,
            "extra": {"error_type": error_type},
        }

    def _tool_event(
        self,
        action: dict[str, Any],
        tool: str,
        output: dict[str, Any],
        started: int,
    ) -> dict[str, Any]:
        if tool == "bash":
            argument = str(action.get("command", ""))
        else:
            argument = str(action.get("query", ""))
        raw_output = str(output.get("output", ""))
        metadata = output.get("extra", {})
        return {
            "tool": tool,
            "argument_sha256": hashlib.sha256(
                argument.encode("utf-8")
            ).hexdigest(),
            "argument_bytes": len(argument.encode("utf-8")),
            "returncode": output.get("returncode"),
            "output_sha256": hashlib.sha256(
                raw_output.encode("utf-8")
            ).hexdigest(),
            "output_bytes": len(raw_output.encode("utf-8")),
            "elapsed_ms": round(
                (time.perf_counter_ns() - started) / 1_000_000,
                3,
            ),
            "method": metadata.get("method"),
            "snapshot_sha256": metadata.get("snapshot_sha256"),
            "seed_status": metadata.get("seed_status"),
            "truncated": metadata.get("truncated"),
            "error_type": metadata.get("error_type"),
            "transport": metadata.get("transport"),
            "mcp_tool_schema_sha256": metadata.get(
                "mcp_tool_schema_sha256"
            ),
        }

    def serialize(self, *extra_dicts) -> dict:
        data = super().serialize(*extra_dicts)
        data["tool_events"] = self.tool_events
        counts: dict[str, int] = {}
        for event in self.tool_events:
            tool = str(event["tool"])
            counts[tool] = counts.get(tool, 0) + 1
        data["info"]["tool_call_counts"] = counts
        data["info"]["graph_tool_calls"] = self.graph_tool_calls
        return data
