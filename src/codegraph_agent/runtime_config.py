from __future__ import annotations

from copy import deepcopy

from minisweagent.config import get_config_from_spec

from codegraph_agent.manifest import LoadedManifest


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
    return _merge(
        base,
        {
            "agent": {
                "step_limit": manifest.limits.max_steps,
                "cost_limit": manifest.limits.cost_limit_usd,
                "wall_time_limit_seconds": manifest.limits.agent_timeout_seconds,
                "output_path": None,
            },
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
            "model": {
                "model_class": "litellm",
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
            },
        },
    )
