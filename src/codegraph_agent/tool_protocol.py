from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any

from minisweagent.models.utils.actions_toolcall import BASH_TOOL

MAX_ACTIONS_PER_RESPONSE = 8
MAX_GRAPH_CALLS_PER_RUN = 64
MAX_QUERY_BYTES = 16000

CODEGRAPH_OBSERVATION_TEMPLATE = """\
{% if output.exception_info %}<exception>{{ output.exception_info }}</exception>
{% endif %}<returncode>{{ output.returncode }}</returncode>
<output>
{{ output.output }}</output>"""

CODEGRAPH_CONTEXT_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "codegraph_context",
        "description": (
            "Retrieve ranked source context for a query from the immutable "
            "code graph snapshot."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": MAX_QUERY_BYTES,
                    "description": "Issue, symbol, or behavior to locate",
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}


def model_tools(include_codegraph: bool) -> list[dict[str, Any]]:
    tools = [deepcopy(BASH_TOOL)]
    if include_codegraph:
        tools.append(deepcopy(CODEGRAPH_CONTEXT_TOOL))
    return tools


def tool_contract(include_codegraph: bool) -> dict[str, Any]:
    definitions = model_tools(include_codegraph)
    contract = {
        "definitions": definitions,
        "codegraph_observation_template": (
            CODEGRAPH_OBSERVATION_TEMPLATE
            if include_codegraph
            else None
        ),
        "limits": {
            "max_actions_per_response": MAX_ACTIONS_PER_RESPONSE,
            "max_graph_calls_per_run": (
                MAX_GRAPH_CALLS_PER_RUN if include_codegraph else 0
            ),
            "max_query_bytes": MAX_QUERY_BYTES if include_codegraph else 0,
        },
    }
    canonical = json.dumps(
        contract,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return {
        **contract,
        "sha256": hashlib.sha256(canonical).hexdigest(),
    }
