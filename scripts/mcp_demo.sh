#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KEEP=0

case "${1:-}" in
    "")
        ;;
    --keep)
        KEEP=1
        ;;
    *)
        printf 'usage: %s [--keep]\n' "$0" >&2
        exit 2
        ;;
esac

command -v git >/dev/null 2>&1 || {
    printf 'error: git is required\n' >&2
    exit 2
}
command -v uv >/dev/null 2>&1 || {
    printf 'error: uv is required\n' >&2
    exit 2
}

DEMO_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/codegraph-mcp-demo.XXXXXX")"
cleanup() {
    if [[ "$KEEP" -eq 0 ]]; then
        rm -rf "$DEMO_ROOT"
    fi
}
trap cleanup EXIT

DEMO_REPO="$DEMO_ROOT/demo-repo"
SERVICE_DIR="$DEMO_ROOT/codegraph-service"
VALIDATION_FILE="$DEMO_ROOT/validation.json"

mkdir -p "$DEMO_REPO/demo"
cat > "$DEMO_REPO/demo/core.py" <<'PY'
def validate_name(value: str) -> bool:
    """Return whether a display name is non-empty."""
    return bool(value.strip())
PY

git -C "$DEMO_REPO" init -q
git -C "$DEMO_REPO" config user.name "MCP Demo"
git -C "$DEMO_REPO" config user.email "mcp-demo@example.test"
git -C "$DEMO_REPO" add .
git -C "$DEMO_REPO" commit -q -m "initial"

COMMIT="$(git -C "$DEMO_REPO" rev-parse HEAD)"

cd "$ROOT"
uv run --frozen codegraph-agent prepare-mcp \
    --repo-root "$DEMO_REPO" \
    --repo-url https://example.test/demo.git \
    --commit "$COMMIT" \
    --method ppr \
    --output-dir "$SERVICE_DIR"

uv run --frozen codegraph-agent validate-mcp \
    --manifest "$SERVICE_DIR/service.yaml" | tee "$VALIDATION_FILE"

uv run --frozen python - "$VALIDATION_FILE" <<'PY'
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
required = {
    "status": "validated-mcp",
    "transport": "mcp-stdio",
    "mcp_version": "2.3.0",
}
for key, expected in required.items():
    if payload.get(key) != expected:
        raise SystemExit(
            f"unexpected {key}: {payload.get(key)!r} != {expected!r}"
        )
for key in (
    "tool_schema_sha256",
    "listed_tool_schema_sha256",
    "snapshot_sha256",
):
    if not payload.get(key):
        raise SystemExit(f"missing {key}")
print("MCP_DEMO_OK")
PY

if [[ "$KEEP" -eq 1 ]]; then
    printf '\nMCP demo passed; temporary service retained.\n'
    printf 'service:   %s\n' "$SERVICE_DIR/service.yaml"
    printf 'client:    %s\n' "$SERVICE_DIR/mcp-config.json"
    printf 'retained:  %s\n' "$DEMO_ROOT"
else
    printf '\nMCP demo passed; temporary service removed.\n'
fi
