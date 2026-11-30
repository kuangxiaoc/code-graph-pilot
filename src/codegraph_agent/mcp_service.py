from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    ValidationError,
    field_validator,
)

from codegraph_agent.graph_index import (
    GraphSnapshotError,
    build_graph_snapshot,
    load_graph_snapshot,
    write_graph_snapshot,
)


class MCPServiceError(ValueError):
    """Raised when an external MCP service bundle cannot be trusted."""


class MCPServiceSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    kind: Literal["codegraph_mcp_service"]
    repo_url: str = Field(min_length=1)
    base_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    method: Literal["one_hop", "ppr"]
    source_root: str = Field(min_length=1)
    snapshot_file: str = Field(min_length=1)
    snapshot_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    max_nodes: int = Field(default=12, gt=0)
    max_lines: int = Field(default=240, gt=0)
    max_bytes: int = Field(default=24000, gt=0)

    @field_validator("source_root")
    @classmethod
    def validate_source_root(cls, value: str) -> str:
        if not Path(value).is_absolute():
            raise ValueError("source_root must be an absolute path")
        return value

    @field_validator("snapshot_file")
    @classmethod
    def validate_snapshot_file(cls, value: str) -> str:
        path = Path(value)
        if path.is_absolute() or ".." in path.parts or value == ".":
            raise ValueError("snapshot_file must stay inside the manifest directory")
        return value


class LoadedMCPService(MCPServiceSpec):
    _manifest_path: Path = PrivateAttr()
    _manifest_dir: Path = PrivateAttr()

    @property
    def manifest_path(self) -> Path:
        return self._manifest_path

    @property
    def manifest_dir(self) -> Path:
        return self._manifest_dir

    @property
    def graph_snapshot_path(self) -> Path:
        return (self.manifest_dir / self.snapshot_file).resolve()

    @property
    def graph_source_root(self) -> Path:
        return Path(self.source_root).expanduser().resolve()


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise MCPServiceError(f"cannot read MCP service manifest: {exc}") from exc
    except yaml.YAMLError as exc:
        raise MCPServiceError(
            f"MCP service manifest is not valid YAML: {exc}"
        ) from exc
    if not isinstance(payload, dict):
        raise MCPServiceError("MCP service manifest root must be an object")
    return payload


def load_mcp_service(path: str | Path) -> LoadedMCPService:
    manifest_path = Path(path).expanduser().resolve()
    try:
        service = MCPServiceSpec.model_validate(_read_yaml(manifest_path))
    except ValidationError as exc:
        raise MCPServiceError(str(exc)) from exc

    snapshot_path = (manifest_path.parent / service.snapshot_file).resolve()
    try:
        snapshot_path.relative_to(manifest_path.parent)
    except ValueError as exc:
        raise MCPServiceError(
            "snapshot_file must stay inside the manifest directory"
        ) from exc
    if not snapshot_path.is_file():
        raise MCPServiceError(f"graph snapshot does not exist: {snapshot_path}")
    if not Path(service.source_root).is_dir():
        raise MCPServiceError(
            f"graph source root is not a directory: {service.source_root}"
        )
    try:
        snapshot = load_graph_snapshot(snapshot_path)
    except GraphSnapshotError as exc:
        raise MCPServiceError(f"cannot load graph snapshot: {exc}") from exc
    if snapshot.sha256 != service.snapshot_sha256:
        raise MCPServiceError(
            "graph snapshot hash does not match the MCP service manifest"
        )
    if snapshot.repo_url != service.repo_url:
        raise MCPServiceError(
            "graph snapshot repo_url does not match the MCP service manifest"
        )
    if snapshot.base_commit != service.base_commit:
        raise MCPServiceError(
            "graph snapshot base_commit does not match the MCP service manifest"
        )
    try:
        _validate_git_checkout(Path(service.source_root), service.base_commit)
    except MCPServiceError as exc:
        raise MCPServiceError(
            f"MCP service source checkout cannot be trusted: {exc}"
        ) from exc

    loaded = LoadedMCPService.model_validate(service.model_dump())
    loaded._manifest_path = manifest_path
    loaded._manifest_dir = manifest_path.parent
    return loaded


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip()
        raise MCPServiceError(f"git {' '.join(args)} failed: {message}")
    return result.stdout.strip()


def _validate_git_checkout(repo_root: Path, base_commit: str) -> None:
    if not repo_root.is_dir():
        raise MCPServiceError(f"repository root is not a directory: {repo_root}")
    try:
        top_level = Path(_git(repo_root, "rev-parse", "--show-toplevel")).resolve()
    except MCPServiceError as exc:
        raise MCPServiceError(
            f"repository root is not a Git checkout: {repo_root}"
        ) from exc
    if top_level != repo_root:
        raise MCPServiceError(
            f"repository root must be the Git checkout root: {top_level}"
        )
    head = _git(repo_root, "rev-parse", "HEAD")
    if head != base_commit:
        raise MCPServiceError(
            f"repository HEAD {head} does not match base_commit {base_commit}"
        )
    if _git(repo_root, "status", "--porcelain=v1", "--untracked-files=all"):
        raise MCPServiceError("repository worktree must be clean")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _mcp_server_command() -> tuple[str, list[str]]:
    executable = shutil.which("codegraph-mcp")
    if executable:
        return executable, []
    adjacent = Path(sys.executable).with_name("codegraph-mcp")
    if adjacent.is_file():
        return str(adjacent.resolve()), []
    return sys.executable, ["-m", "codegraph_agent.mcp_server"]


def prepare_mcp_service(
    *,
    repo_root: str | Path,
    repo_url: str,
    base_commit: str,
    method: Literal["one_hop", "ppr"],
    output_dir: str | Path,
) -> dict[str, Any]:
    source_root = Path(repo_root).expanduser().resolve()
    output = Path(output_dir).expanduser().resolve()
    if output == source_root or source_root in output.parents:
        raise MCPServiceError("output directory must be outside the source checkout")
    if output.exists():
        raise MCPServiceError(f"output directory already exists: {output}")
    _validate_git_checkout(source_root, base_commit)

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(
        tempfile.mkdtemp(prefix=f".{output.name}-", dir=output.parent)
    )
    try:
        snapshot = build_graph_snapshot(
            source_root,
            repo_url=repo_url,
            base_commit=base_commit,
        )
        snapshot_path = temporary / "snapshot.json"
        write_graph_snapshot(snapshot_path, snapshot)
        reloaded = load_graph_snapshot(snapshot_path)
        if reloaded.sha256 != snapshot.sha256:
            raise MCPServiceError("snapshot canonical hash changed after writing")

        service_path = temporary / "service.yaml"
        service_payload = {
            "schema_version": 1,
            "kind": "codegraph_mcp_service",
            "repo_url": repo_url,
            "base_commit": base_commit,
            "method": method,
            "source_root": str(source_root),
            "snapshot_file": "snapshot.json",
            "snapshot_sha256": snapshot.sha256,
            "max_nodes": 12,
            "max_lines": 240,
            "max_bytes": 24000,
        }
        service_path.write_text(
            yaml.safe_dump(
                service_payload,
                allow_unicode=True,
                sort_keys=False,
            ),
            encoding="utf-8",
        )

        command, command_args = _mcp_server_command()
        config_path = temporary / "mcp-config.json"
        final_manifest = output / "service.yaml"
        mcp_config = {
            "mcpServers": {
                f"codegraph-{method}": {
                    "command": command,
                    "args": [*command_args, "--manifest", str(final_manifest)],
                }
            }
        }
        _write_json(config_path, mcp_config)

        load_mcp_service(service_path)
        snapshot_file_sha256 = hashlib.sha256(
            snapshot_path.read_bytes()
        ).hexdigest()
        result = {
            "status": "prepared",
            "repo_url": repo_url,
            "base_commit": base_commit,
            "method": method,
            "source_root": str(source_root),
            "snapshot_sha256": snapshot.sha256,
            "snapshot_file_sha256": snapshot_file_sha256,
            "files": len(snapshot.files),
            "nodes": len(snapshot.nodes),
            "edges": len(snapshot.edges),
            "residual_files": len(snapshot.residual_files),
            "service_manifest_sha256": hashlib.sha256(
                service_path.read_bytes()
            ).hexdigest(),
            "mcp_servers": mcp_config["mcpServers"],
        }
        _write_json(temporary / "prepare-result.json", result)
        os.replace(temporary, output)
        return result
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
