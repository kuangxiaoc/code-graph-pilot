from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Sequence

from dotenv import load_dotenv

from codegraph_agent.manifest import (
    LoadedManifest,
    ManifestError,
    load_manifest,
)
from codegraph_agent.mcp_client import (
    MCPGraphClientError,
    MCPGraphContextClient,
)
from codegraph_agent.mcp_service import (
    MCPServiceError,
    load_mcp_service,
    prepare_mcp_service,
)
from codegraph_agent.runner import run_gate_a
from codegraph_agent.runtime_config import (
    build_mini_config,
    build_tool_contract,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codegraph-agent",
        description="Validate or run a controlled coding-agent manifest.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser(
        "validate",
        help="Validate a Gate A manifest without starting a container.",
    )
    validate.add_argument("manifest", type=Path)

    validate_gate_b = subparsers.add_parser(
        "validate-gate-b",
        help="Validate the bash_only, one_hop, and ppr manifests together.",
    )
    validate_gate_b.add_argument(
        "manifests",
        type=Path,
        nargs=3,
    )

    run = subparsers.add_parser(
        "run",
        help="Run or dry-run a validated Gate A manifest.",
    )
    run.add_argument("manifest", type=Path)
    run.add_argument("--runs-dir", type=Path, default=Path("runs"))
    run.add_argument("--env-file", type=Path, default=Path(".env"))
    run.add_argument("--dry-run", action="store_true")

    prepare_mcp = subparsers.add_parser(
        "prepare-mcp",
        help="Build an immutable MCP service bundle from a clean Git checkout.",
    )
    prepare_mcp.add_argument("--repo-root", type=Path, required=True)
    prepare_mcp.add_argument("--repo-url", required=True)
    prepare_mcp.add_argument("--commit", required=True)
    prepare_mcp.add_argument(
        "--method",
        choices=("one_hop", "ppr"),
        default="ppr",
    )
    prepare_mcp.add_argument("--output-dir", type=Path, required=True)
    prepare_mcp.add_argument("--print-config", action="store_true")

    validate_mcp = subparsers.add_parser(
        "validate-mcp",
        help="Validate a standalone MCP service manifest and stdio handshake.",
    )
    validate_mcp.add_argument("--manifest", type=Path, required=True)
    return parser


def _emit(payload: dict, *, stream=None) -> None:
    destination = stream or sys.stdout
    destination.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def _load_runtime_environment(manifest, env_file: Path) -> tuple[str, str]:
    load_dotenv(dotenv_path=env_file, override=False)
    base_url = os.getenv(manifest.model.base_url_env, "").strip()
    api_key = os.getenv(manifest.model.api_key_env, "").strip()
    missing = [
        name
        for name, value in (
            (manifest.model.base_url_env, base_url),
            (manifest.model.api_key_env, api_key),
        )
        if not value
    ]
    if missing:
        raise ValueError(
            "missing environment variables: " + ", ".join(sorted(missing))
        )

    configured_model = os.getenv("QWEN_MODEL", "").strip()
    if configured_model and configured_model != manifest.model.id:
        raise ValueError(
            "QWEN_MODEL does not match manifest model.id: "
            f"{configured_model!r} != {manifest.model.id!r}"
        )
    return base_url, api_key


def _validate_gate_b(manifests: list[LoadedManifest]) -> dict:
    arms = {}
    for manifest in manifests:
        if manifest.experiment is None:
            raise ValueError("Gate B manifest requires an experiment section")
        arm = manifest.experiment.arm
        if arm in arms:
            raise ValueError(f"duplicate Gate B arm: {arm}")
        arms[arm] = manifest

    expected_arms = {"bash_only", "one_hop", "ppr"}
    if set(arms) != expected_arms:
        raise ValueError(
            "Gate B manifests must contain exactly: "
            + ", ".join(sorted(expected_arms))
        )

    common = {
        arm: {
            "task": {
                **manifest.task.model_dump(),
                "prompt_sha256": manifest.task.prompt_sha256,
                "test_patch_sha256": manifest.task.test_patch_sha256,
            },
            "model": manifest.model.model_dump(),
            "limits": manifest.limits.model_dump(),
        }
        for arm, manifest in arms.items()
    }
    reference = common["one_hop"]
    for arm in ("bash_only", "ppr"):
        if common[arm] != reference:
            raise ValueError(
                f"Gate B task, model, or limits differ in arm: {arm}"
            )

    one_hop_graph = arms["one_hop"].experiment.graph
    ppr_graph = arms["ppr"].experiment.graph
    if one_hop_graph is None or ppr_graph is None:
        raise ValueError("one_hop and ppr require graph configuration")
    if one_hop_graph.model_dump() != ppr_graph.model_dump():
        raise ValueError(
            "one_hop and ppr must use the same graph snapshot and budget"
        )
    if len({manifest.run_id for manifest in manifests}) != 3:
        raise ValueError("Gate B arms must use distinct run_id values")

    graph_contract = build_tool_contract(arms["one_hop"])
    if build_tool_contract(arms["ppr"]) != graph_contract:
        raise ValueError("one_hop and ppr tool schemas differ")

    clients: dict[str, MCPGraphContextClient] = {}
    try:
        for arm in ("one_hop", "ppr"):
            clients[arm] = MCPGraphContextClient.from_manifest(arms[arm])
            clients[arm].start()
        schema_hashes = {
            arm: clients[arm].metadata["tool_schema_sha256"]
            for arm in clients
        }
        if len(set(schema_hashes.values())) != 1:
            raise ValueError("MCP graph tool schemas differ between arms")
        return {
            "status": "validated-gate-b",
            "arms": {
                arm: {
                    "run_id": manifest.run_id,
                    "tools": [
                        item["function"]["name"]
                        for item in build_tool_contract(manifest)[
                            "definitions"
                        ]
                    ],
                    "graph_snapshot_sha256": (
                        manifest.experiment.graph.snapshot_sha256
                        if manifest.experiment.graph is not None
                        else None
                    ),
                    "graph_budget": (
                        {
                            "max_nodes": manifest.experiment.graph.max_nodes,
                            "max_lines": manifest.experiment.graph.max_lines,
                            "max_bytes": manifest.experiment.graph.max_bytes,
                        }
                        if manifest.experiment.graph is not None
                        else None
                    ),
                    "mcp_transport": (
                        "mcp-stdio" if arm in clients else None
                    ),
                    "mcp_version": (
                        clients[arm].metadata["mcp_version"]
                        if arm in clients
                        else None
                    ),
                    "mcp_tool_schema_sha256": schema_hashes.get(arm),
                    "mcp_listed_tool_schema_sha256": (
                        clients[arm].metadata["listed_tool_schema_sha256"]
                        if arm in clients
                        else None
                    ),
                }
                for arm, manifest in sorted(arms.items())
            },
            "shared_graph_contract_sha256": graph_contract["sha256"],
        }
    finally:
        for client in clients.values():
            client.stop()


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "prepare-mcp":
            result = prepare_mcp_service(
                repo_root=args.repo_root,
                repo_url=args.repo_url,
                base_commit=args.commit,
                method=args.method,
                output_dir=args.output_dir,
            )
            if args.print_config:
                config_path = args.output_dir.expanduser().resolve() / "mcp-config.json"
                sys.stdout.write(config_path.read_text(encoding="utf-8"))
            else:
                _emit(result)
            return 0

        if args.command == "validate-mcp":
            service = load_mcp_service(args.manifest)
            client = MCPGraphContextClient.from_service(service)
            try:
                client.start()
                metadata = client.metadata
            finally:
                client.stop()
            _emit(
                {
                    "status": "validated-mcp",
                    "repo_url": service.repo_url,
                    "base_commit": service.base_commit,
                    "method": service.method,
                    "snapshot_sha256": service.snapshot_sha256,
                    "source_root": str(service.graph_source_root),
                    "transport": metadata["transport"],
                    "mcp_version": metadata["mcp_version"],
                    "tool_schema_sha256": metadata["tool_schema_sha256"],
                    "listed_tool_schema_sha256": metadata[
                        "listed_tool_schema_sha256"
                    ],
                }
            )
            return 0

        if args.command == "validate-gate-b":
            manifests = [
                load_manifest(path) for path in args.manifests
            ]
            _emit(_validate_gate_b(manifests))
            return 0

        manifest = load_manifest(args.manifest)
        if args.command == "validate":
            _emit(
                {
                    "status": "validated",
                    "run_id": manifest.run_id,
                    "task_id": manifest.task.id,
                    "model_id": manifest.model.id,
                    "image": manifest.task.image,
                    "base_commit": manifest.task.base_commit,
                    "prompt_sha256": manifest.task.prompt_sha256,
                    "arm": (
                        manifest.experiment.arm
                        if manifest.experiment is not None
                        else None
                    ),
                }
            )
            return 0

        base_url, api_key = _load_runtime_environment(
            manifest,
            args.env_file,
        )
        if args.dry_run:
            config = build_mini_config(
                manifest,
                proxy_url="http://127.0.0.1:0/v1",
                proxy_token="dry-run-only",
            )
            contract = build_tool_contract(manifest)
            _emit(
                {
                    "status": "dry-run",
                    "run_id": manifest.run_id,
                    "model_id": manifest.model.id,
                    "base_url": base_url,
                    "environment": config["environment"],
                    "agent": {
                        "step_limit": config["agent"]["step_limit"],
                        "cost_limit": config["agent"]["cost_limit"],
                        "wall_time_limit_seconds": config["agent"][
                            "wall_time_limit_seconds"
                        ],
                        "agent_class": config["agent"].get("agent_class"),
                    },
                    "model_class": config["model"]["model_class"],
                    "enable_codegraph": config["model"].get(
                        "enable_codegraph",
                        False,
                    ),
                    "arm": (
                        manifest.experiment.arm
                        if manifest.experiment is not None
                        else None
                    ),
                    "tools": [
                        item["function"]["name"]
                        for item in contract["definitions"]
                    ],
                    "tool_contract_sha256": contract["sha256"],
                    "graph_snapshot_sha256": (
                        manifest.experiment.graph.snapshot_sha256
                        if (
                            manifest.experiment is not None
                            and manifest.experiment.graph is not None
                        )
                        else None
                    ),
                    "graph_budget": (
                        {
                            "max_nodes": manifest.experiment.graph.max_nodes,
                            "max_lines": manifest.experiment.graph.max_lines,
                            "max_bytes": manifest.experiment.graph.max_bytes,
                        }
                        if (
                            manifest.experiment is not None
                            and manifest.experiment.graph is not None
                        )
                        else None
                    ),
                }
            )
            return 0

        result = run_gate_a(
            manifest,
            runs_dir=args.runs_dir,
            upstream_base_url=base_url,
            upstream_api_key=api_key,
        )
        _emit(result)
        return 0 if result["status"] == "pass" else 1
    except (
        FileExistsError,
        MCPGraphClientError,
        MCPServiceError,
        ManifestError,
        OSError,
        ValueError,
    ) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
