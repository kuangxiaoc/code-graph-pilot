# Standalone MCP Service Example

这个示例从一个临时小仓库生成可运行的 MCP 服务。以下命令使用 POSIX shell，并在
code-graph-pilot checkout 根目录执行。

```bash
DEMO_ROOT=$(mktemp -d)
DEMO_REPO="$DEMO_ROOT/demo-repo"
mkdir -p "$DEMO_REPO/demo"

cat > "$DEMO_REPO/demo/core.py" <<'PY'
def validate_name(value: str) -> bool:
    """Return whether a display name is non-empty."""
    return bool(value.strip())
PY

git -C "$DEMO_REPO" init
git -C "$DEMO_REPO" config user.name "MCP Demo"
git -C "$DEMO_REPO" config user.email "mcp-demo@example.test"
git -C "$DEMO_REPO" add .
git -C "$DEMO_REPO" commit -m "initial"

COMMIT=$(git -C "$DEMO_REPO" rev-parse HEAD)
uv run codegraph-agent prepare-mcp \
  --repo-root "$DEMO_REPO" \
  --repo-url https://example.test/demo.git \
  --commit "$COMMIT" \
  --method ppr \
  --output-dir "$DEMO_ROOT/codegraph-service"

uv run codegraph-agent validate-mcp \
  --manifest "$DEMO_ROOT/codegraph-service/service.yaml"
```

成功时 `validate-mcp` 输出 `status: validated-mcp`，并给出：

- `transport: mcp-stdio`；
- `mcp_version: 2.3.0`；
- model contract 与 `tools/list` 的 schema hash；
- snapshot hash、repo URL 和 base commit。

把 `$DEMO_ROOT/codegraph-service/mcp-config.json` 合并到 Coding Agent 的 MCP
配置后，应只看到 `codegraph_context` 一个工具。可用查询：

```text
Which function validates a display name?
```

`no_seed` 是正常结果，表示当前 snapshot 没有建立可信 seed。服务不会静默切换方法
或放宽预算。目标仓库必须保持干净；源码文件哈希变化后，查询会返回
`source_drift`。
