from __future__ import annotations

from copy import deepcopy

from minisweagent.config import get_config_from_spec

from codegraph_agent.manifest import LoadedManifest

_GRAPH_MODEL_CLASS = (
    "codegraph_agent.model_tools.CodeGraphLitellmModel"
)
_GRAPH_AGENT_CLASS = "codegraph_agent.agent.ToolRoutingAgent"

_CODE_CONTEXT_GUIDANCE = """\
## Code localization

If a `codegraph_context` tool is available, use it before broad shell searches
to locate code related to the issue. Send a focused issue, symbol, or behavior
query, inspect the returned files and spans, and then use bash to verify and
edit the code. If the graph result is empty or unhelpful, continue with normal
shell exploration.

"""


def _experiment_instance_template(template: str) -> str:
    replacements = (
        (
            "2. Provide one or more bash tool calls to execute",
            "2. Provide one or more available tool calls; use bash for shell execution",
        ),
        (
            "Your response MUST include AT LEAST ONE bash tool call.",
            "Your response MUST include AT LEAST ONE available tool call.",
        ),
        (
            "## Recommended Workflow",
            _CODE_CONTEXT_GUIDANCE + "## Recommended Workflow",
        ),
    )
    for old, new in replacements:
        if old not in template:
            raise ValueError("mini-SWE-agent instance template changed")
        template = template.replace(old, new, 1)
    return template


def secure_docker_run_args(manifest: LoadedManifest) -> list[str]:
    limits = manifest.limits
    return [
        "--rm",
        "--network",
        "none",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        str(limits.pids_limit),
        "--memory",
        limits.memory,
        "--cpus",
        str(limits.cpus),
    ]


def _merge(base: dict, override: dict) -> dict:
    merged = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def build_mini_config(
    manifest: LoadedManifest,
    *,
    proxy_url: str,
    proxy_token: str,
) -> dict:
    base = get_config_from_spec("swebench.yaml")
    experiment = manifest.experiment
    include_codegraph = (
        experiment is not None and experiment.arm != "bash_only"
    )
    model_config = {
        "model_class": (
            _GRAPH_MODEL_CLASS if experiment is not None else "litellm"
        ),
        "model_name": f"openai/{manifest.model.id}",
        "cost_tracking": "ignore_errors",
        "model_kwargs": {
            "api_base": proxy_url.rstrip("/"),
            "api_key": proxy_token,
            "drop_params": True,
            "parallel_tool_calls": True,
            "reasoning_effort": manifest.model.reasoning_effort,
            "timeout": manifest.limits.command_timeout_seconds,
        },
    }
    if experiment is not None:
        model_config["enable_codegraph"] = include_codegraph

    agent_config: dict = {
        "step_limit": manifest.limits.max_steps,
        "cost_limit": manifest.limits.cost_limit_usd,
        "wall_time_limit_seconds": manifest.limits.agent_timeout_seconds,
        "output_path": None,
    }
    if experiment is not None:
        agent_config["agent_class"] = _GRAPH_AGENT_CLASS
        agent_config["instance_template"] = _experiment_instance_template(
            base["agent"]["instance_template"]
        )

    return _merge(
        base,
        {
            "agent": agent_config,
            "environment": {
                "environment_class": "docker",
                "image": manifest.task.image,
                "cwd": manifest.task.workspace,
                "timeout": manifest.limits.command_timeout_seconds,
                "container_timeout": manifest.limits.container_timeout,
                "pull_timeout": max(
                    120, manifest.limits.command_timeout_seconds
                ),
                "run_args": secure_docker_run_args(manifest),
                "forward_env": [],
            },
            "model": model_config,
        },
    )


def build_verification_mini_config(
    manifest: LoadedManifest,
    *,
    proxy_url: str,
    proxy_token: str,
) -> dict:
    config = build_mini_config(
        manifest,
        proxy_url=proxy_url,
        proxy_token=proxy_token,
    )
    if not manifest.task.id.startswith("psf__requests-"):
        return config
    run_args = config["environment"]["run_args"]
    network_index = run_args.index("--network")
    del run_args[network_index : network_index + 2]
    return config


def build_tool_contract(manifest: LoadedManifest) -> dict:
    from codegraph_agent.tool_protocol import tool_contract

    experiment = manifest.experiment
    include_codegraph = (
        experiment is not None and experiment.arm != "bash_only"
    )
    return tool_contract(include_codegraph)
