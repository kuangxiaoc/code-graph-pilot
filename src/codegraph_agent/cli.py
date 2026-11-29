from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Sequence

from dotenv import load_dotenv

from codegraph_agent.manifest import ManifestError, load_manifest
from codegraph_agent.runner import run_gate_a
from codegraph_agent.runtime_config import build_mini_config


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codegraph-agent",
        description="Validate or run the Gate A coding-agent slice.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser(
        "validate",
        help="Validate a Gate A manifest without starting a container.",
    )
    validate.add_argument("manifest", type=Path)

    run = subparsers.add_parser(
        "run",
        help="Run or dry-run a validated Gate A manifest.",
    )
    run.add_argument("manifest", type=Path)
    run.add_argument("--runs-dir", type=Path, default=Path("runs"))
    run.add_argument("--env-file", type=Path, default=Path(".env"))
    run.add_argument("--dry-run", action="store_true")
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


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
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
                    },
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
    except (ManifestError, FileExistsError, OSError, ValueError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
