from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    ValidationError,
    field_validator,
)

_SHA256_DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
_GIT_SHA = re.compile(r"^[0-9a-f]{40}$")
_ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]*$")
_CONTAINER_TIMEOUT = re.compile(r"^[1-9][0-9]*[smhd]$")
_MEMORY = re.compile(r"^[1-9][0-9]*(?:m|g)$")


class ManifestError(ValueError):
    """Raised when a Gate A manifest cannot be trusted."""


class TaskSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    repo_url: str = Field(min_length=1)
    base_commit: str
    image: str
    workspace: str = Field(min_length=1)
    prompt_file: str = Field(min_length=1)
    test_patch_file: str | None = None
    test_command: str = Field(min_length=1)
    protected_paths: list[str] = Field(default_factory=lambda: ["tests/"])

    @field_validator("base_commit")
    @classmethod
    def validate_base_commit(cls, value: str) -> str:
        if not _GIT_SHA.fullmatch(value):
            raise ValueError("base_commit must be a full 40-character Git SHA")
        return value

    @field_validator("image")
    @classmethod
    def validate_image_digest(cls, value: str) -> str:
        if not _SHA256_DIGEST.search(value):
            raise ValueError("image digest must be pinned as @sha256:<64 hex>")
        return value

    @field_validator("workspace")
    @classmethod
    def validate_workspace(cls, value: str) -> str:
        if not value.startswith("/") or value == "/":
            raise ValueError("workspace must be an absolute container path below /")
        return value

    @field_validator("protected_paths")
    @classmethod
    def validate_protected_paths(cls, values: list[str]) -> list[str]:
        for value in values:
            path = Path(value)
            if (
                not value
                or path.is_absolute()
                or ".." in path.parts
                or value == "."
            ):
                raise ValueError(
                    "protected_paths must be relative paths inside the repository"
                )
        return values


class LoadedTask(TaskSpec):
    prompt: str = Field(exclude=True)
    prompt_sha256: str = Field(exclude=True)
    test_patch: str | None = Field(default=None, exclude=True)
    test_patch_sha256: str | None = Field(default=None, exclude=True)


class ModelSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    base_url_env: str
    api_key_env: str
    reasoning_effort: Literal["low", "medium", "high", "max"] = "high"

    @field_validator("base_url_env", "api_key_env")
    @classmethod
    def validate_env_name(cls, value: str) -> str:
        if not _ENV_NAME.fullmatch(value):
            raise ValueError("environment variable names must be uppercase identifiers")
        return value


class LimitsSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_steps: int = Field(gt=0)
    cost_limit_usd: float = Field(gt=0)
    agent_timeout_seconds: int = Field(gt=0)
    command_timeout_seconds: int = Field(gt=0)
    container_timeout: str
    cpus: float = Field(gt=0)
    memory: str
    pids_limit: int = Field(gt=0)

    @field_validator("container_timeout")
    @classmethod
    def validate_container_timeout(cls, value: str) -> str:
        if not _CONTAINER_TIMEOUT.fullmatch(value):
            raise ValueError("container_timeout must use Docker duration syntax")
        return value

    @field_validator("memory")
    @classmethod
    def validate_memory(cls, value: str) -> str:
        if not _MEMORY.fullmatch(value):
            raise ValueError("memory must use Docker memory syntax, e.g. 4g")
        return value


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    run_id: str
    task: TaskSpec
    model: ModelSpec
    limits: LimitsSpec

    @field_validator("run_id")
    @classmethod
    def validate_run_id(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", value):
            raise ValueError("run_id must be 1-64 lowercase letters, digits, or hyphens")
        return value


class LoadedManifest(Manifest):
    task: LoadedTask

    _manifest_path: Path = PrivateAttr()
    _manifest_dir: Path = PrivateAttr()

    @property
    def manifest_path(self) -> Path:
        return self._manifest_path

    @property
    def prompt_path(self) -> Path:
        return self._manifest_dir / self.task.prompt_file

    @property
    def manifest_dir(self) -> Path:
        return self._manifest_dir

    @property
    def test_patch_path(self) -> Path | None:
        if self.task.test_patch_file is None:
            return None
        return self._manifest_dir / self.task.test_patch_file


def load_manifest(path: str | Path) -> LoadedManifest:
    manifest_path = Path(path).expanduser().resolve()
    try:
        raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ManifestError(f"cannot read manifest: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ManifestError(f"manifest is not valid YAML: {exc}") from exc

    try:
        manifest = Manifest.model_validate(raw)
    except ValidationError as exc:
        raise ManifestError(str(exc)) from exc

    prompt_relative = Path(manifest.task.prompt_file)
    if prompt_relative.is_absolute():
        raise ManifestError("prompt_file must stay inside manifest directory")
    try:
        prompt_path = (manifest_path.parent / prompt_relative).resolve()
        prompt_path.relative_to(manifest_path.parent)
    except (OSError, ValueError) as exc:
        raise ManifestError("prompt_file must stay inside manifest directory") from exc

    try:
        prompt = prompt_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ManifestError(f"cannot read prompt_file: {exc}") from exc
    if not prompt.strip():
        raise ManifestError("prompt_file must not be empty")

    test_patch: str | None = None
    test_patch_sha256: str | None = None
    if manifest.task.test_patch_file is not None:
        test_patch_relative = Path(manifest.task.test_patch_file)
        if test_patch_relative.is_absolute():
            raise ManifestError(
                "test_patch_file must stay inside manifest directory"
            )
        try:
            test_patch_path = (
                manifest_path.parent / test_patch_relative
            ).resolve()
            test_patch_path.relative_to(manifest_path.parent)
        except (OSError, ValueError) as exc:
            raise ManifestError(
                "test_patch_file must stay inside manifest directory"
            ) from exc
        try:
            test_patch = test_patch_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ManifestError(f"cannot read test_patch_file: {exc}") from exc
        if not test_patch.strip():
            raise ManifestError("test_patch_file must not be empty")
        test_patch_sha256 = hashlib.sha256(
            test_patch.encode("utf-8")
        ).hexdigest()

    task = LoadedTask.model_validate(
        {
            **manifest.task.model_dump(),
            "prompt": prompt,
            "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "test_patch": test_patch,
            "test_patch_sha256": test_patch_sha256,
        }
    )
    loaded = LoadedManifest.model_validate(
        {
            **manifest.model_dump(),
            "task": {
                **task.model_dump(),
                "prompt": prompt,
                "prompt_sha256": hashlib.sha256(
                    prompt.encode("utf-8")
                ).hexdigest(),
                "test_patch": test_patch,
                "test_patch_sha256": test_patch_sha256,
            },
        }
    )
    loaded._manifest_path = manifest_path
    loaded._manifest_dir = manifest_path.parent
    return loaded
