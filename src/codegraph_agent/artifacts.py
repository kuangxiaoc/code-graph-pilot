from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any

_SENSITIVE_KEYS = {
    "api_key",
    "apikey",
    "authorization",
    "password",
    "secret",
    "token",
}


def prepare_run_directory(
    *,
    manifest_path: Path,
    prompt_path: Path,
    runs_dir: Path,
    run_id: str,
) -> Path:
    run_dir = runs_dir.resolve() / run_id
    if run_dir.exists():
        raise FileExistsError(f"run directory already exists: {run_dir}")
    run_dir.mkdir(parents=True)
    shutil.copy2(manifest_path, run_dir / "manifest.yaml")
    shutil.copy2(prompt_path, run_dir / "task.md")
    return run_dir


def redact(value: Any, *, secrets: list[str] | None = None) -> Any:
    secret_values = [item for item in (secrets or []) if item]
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            if str(key).lower() in _SENSITIVE_KEYS:
                redacted[key] = "[REDACTED]"
            else:
                redacted[key] = redact(item, secrets=secret_values)
        return redacted
    if isinstance(value, list):
        return [redact(item, secrets=secret_values) for item in value]
    if isinstance(value, tuple):
        return [redact(item, secrets=secret_values) for item in value]
    if isinstance(value, str):
        result = value
        for secret in secret_values:
            result = result.replace(secret, "[REDACTED]")
        return result
    return value


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
