from __future__ import annotations

import json
from typing import Callable

import litellm
from jinja2 import StrictUndefined, Template
from minisweagent.exceptions import FormatError
from minisweagent.models.litellm_model import (
    LitellmModel,
    LitellmModelConfig,
)
from minisweagent.models.utils.actions_toolcall import (
    format_toolcall_observation_messages,
)

from codegraph_agent.tool_protocol import (
    CODEGRAPH_OBSERVATION_TEMPLATE,
    MAX_ACTIONS_PER_RESPONSE,
    model_tools,
    tool_contract,
)


class CodeGraphLitellmModelConfig(LitellmModelConfig):
    enable_codegraph: bool = True


class CodeGraphLitellmModel(LitellmModel):
    def __init__(
        self,
        *,
        config_class: Callable = CodeGraphLitellmModelConfig,
        **kwargs,
    ) -> None:
        super().__init__(config_class=config_class, **kwargs)

    def _query(self, messages: list[dict[str, str]], **kwargs):
        try:
            return litellm.completion(
                model=self.config.model_name,
                messages=messages,
                tools=model_tools(self.config.enable_codegraph),
                **(self.config.model_kwargs | kwargs),
            )
        except litellm.exceptions.AuthenticationError as exc:
            exc.message += (
                " You can permanently set your API key with "
                "`mini-extra config set KEY VALUE`."
            )
            raise

    def _parse_actions(self, response) -> list[dict]:
        tool_calls = response.choices[0].message.tool_calls or []
        if not tool_calls:
            self._raise_format_error(
                "No tool calls found in the response. "
                "Every response MUST include at least one tool call.",
                response,
                has_tool_calls=False,
            )
        if len(tool_calls) > MAX_ACTIONS_PER_RESPONSE:
            self._raise_format_error(
                f"At most {MAX_ACTIONS_PER_RESPONSE} tool calls are allowed "
                "per response.",
                response,
                has_tool_calls=True,
            )

        actions = []
        for tool_call in tool_calls:
            name = tool_call.function.name
            try:
                arguments = json.loads(tool_call.function.arguments)
            except Exception as exc:
                self._raise_format_error(
                    f"Error parsing tool call arguments: {exc}.",
                    response,
                    has_tool_calls=True,
                )
            if not isinstance(arguments, dict):
                self._raise_format_error(
                    f"Tool '{name}' arguments must be a JSON object.",
                    response,
                    has_tool_calls=True,
                )

            if name == "bash":
                if not isinstance(arguments.get("command"), str):
                    self._raise_format_error(
                        "Missing string 'command' argument in bash tool call.",
                        response,
                        has_tool_calls=True,
                    )
                actions.append(
                    {
                        "command": arguments["command"],
                        "tool_call_id": tool_call.id,
                    }
                )
                continue

            if name == "codegraph_context" and self.config.enable_codegraph:
                if set(arguments) != {"query"}:
                    self._raise_format_error(
                        "codegraph_context accepts only a 'query' argument.",
                        response,
                        has_tool_calls=True,
                    )
                query = arguments.get("query")
                if not isinstance(query, str) or not query.strip():
                    self._raise_format_error(
                        "codegraph_context requires a non-empty string 'query'.",
                        response,
                        has_tool_calls=True,
                    )
                actions.append(
                    {
                        "tool": "codegraph_context",
                        "query": query,
                        "tool_call_id": tool_call.id,
                    }
                )
                continue

            self._raise_format_error(
                f"Unknown tool '{name}'.",
                response,
                has_tool_calls=True,
            )
        return actions

    def _raise_format_error(
        self,
        error: str,
        response,
        *,
        has_tool_calls: bool,
    ) -> None:
        content = Template(
            self.config.format_error_template,
            undefined=StrictUndefined,
        ).render(
            error=error,
            actions=[],
            has_tool_calls=has_tool_calls,
            finish_reason=response.choices[0].finish_reason,
        )
        raise FormatError(
            {
                "role": "user",
                "content": content,
                "extra": {"interrupt_type": "FormatError"},
            }
        )

    def serialize(self) -> dict:
        data = super().serialize()
        data["info"]["config"]["tools"] = tool_contract(
            self.config.enable_codegraph
        )
        return data

    def format_observation_messages(
        self,
        message: dict,
        outputs: list[dict],
        template_vars: dict | None = None,
    ) -> list[dict]:
        if not self.config.enable_codegraph:
            return super().format_observation_messages(
                message,
                outputs,
                template_vars,
            )

        actions = message.get("extra", {}).get("actions", [])
        missing = {
            "output": "",
            "returncode": -1,
            "exception_info": "action was not executed",
        }
        padded_outputs = outputs + [missing] * (len(actions) - len(outputs))
        messages = []
        for action, output in zip(actions, padded_outputs):
            template = (
                CODEGRAPH_OBSERVATION_TEMPLATE
                if action.get("tool") == "codegraph_context"
                else self.config.observation_template
            )
            messages.extend(
                format_toolcall_observation_messages(
                    actions=[action],
                    outputs=[output],
                    observation_template=template,
                    template_vars=template_vars,
                    multimodal_regex=self.config.multimodal_regex,
                )
            )
        return messages
