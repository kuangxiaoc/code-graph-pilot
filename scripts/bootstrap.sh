#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVER=0
PREPARE_EXPERIMENT=0
PULL_IMAGES=0
SKIP_TESTS=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --server)
            SERVER=1
            ;;
        --prepare-experiment)
            PREPARE_EXPERIMENT=1
            ;;
        --pull-images)
            PREPARE_EXPERIMENT=1
            PULL_IMAGES=1
            ;;
        --skip-tests)
            SKIP_TESTS=1
            ;;
        -h|--help)
            cat <<'EOF'
usage: scripts/bootstrap.sh [--server] [--prepare-experiment]
                           [--pull-images] [--skip-tests]

  --server              Validate a native Linux x86_64 host.
  --prepare-experiment  Download and verify the 23 fixed task sources.
  --pull-images         Pull fixed Docker images (implies prepare-experiment).
  --skip-tests          Skip the pytest run.
EOF
            exit 0
            ;;
        *)
            printf 'error: unknown argument: %s\n' "$1" >&2
            exit 2
            ;;
    esac
    shift
done

command -v uv >/dev/null 2>&1 || {
    printf 'error: uv is required: https://docs.astral.sh/uv/\n' >&2
    exit 2
}
command -v git >/dev/null 2>&1 || {
    printf 'error: git is required\n' >&2
    exit 2
}

if [[ "$SERVER" -eq 1 ]]; then
    if [[ "$(uname -s)" != "Linux" ]]; then
        printf 'error: --server requires native Linux, not %s\n' \
            "$(uname -s)" >&2
        exit 2
    fi
    if [[ "$(uname -m)" != "x86_64" && "$(uname -m)" != "amd64" ]]; then
        printf 'error: the fixed SWE-bench images require x86_64\n' >&2
        exit 2
    fi
    if [[ "$PREPARE_EXPERIMENT" -eq 1 ]]; then
        command -v docker >/dev/null 2>&1 || {
            printf 'error: Docker Engine is required for experiment prep\n' >&2
            exit 2
        }
    fi
elif [[ "$PREPARE_EXPERIMENT" -eq 1 ]]; then
    printf 'error: --prepare-experiment requires --server\n' >&2
    exit 2
fi

cd "$ROOT"

printf '[1/4] Syncing Python dependencies\n'
uv sync --frozen --all-groups

if [[ "$SKIP_TESTS" -eq 0 ]]; then
    printf '[2/4] Running tests\n'
    uv run --frozen pytest -q
else
    printf '[2/4] Tests skipped\n'
fi

printf '[3/4] Running standalone MCP demo\n'
scripts/mcp_demo.sh

if [[ "$SERVER" -eq 1 && "$PREPARE_EXPERIMENT" -eq 1 ]]; then
    if [[ ! -f .env ]]; then
        cp .env.example .env
        printf 'error: created .env; fill QWEN_API_KEY, then rerun\n' >&2
        exit 2
    fi

    printf '[4/4] Preparing fixed sources and validating external host\n'
    if [[ "$PULL_IMAGES" -eq 1 ]]; then
        uv run --frozen python scripts/prepare_server.py \
            --check-env \
            --pull-images
    else
        uv run --frozen python scripts/prepare_server.py --check-env
    fi

    uv run --frozen codegraph-agent validate-gate-b \
        examples/gate-b/three-arm/pytest-dev__pytest-5809/manifest-bash-only.yaml \
        examples/gate-b/three-arm/pytest-dev__pytest-5809/manifest-mcp-one-hop.yaml \
        examples/gate-b/three-arm/pytest-dev__pytest-5809/manifest-mcp-ppr.yaml
elif [[ "$SERVER" -eq 1 ]]; then
    printf '[4/4] Server base bootstrap complete; experiment assets not installed\n'
    printf '      next: scripts/mcp_demo.sh --keep\n'
else
    printf '[4/4] Local bootstrap complete; no source or Docker assets installed\n'
fi
