# 服务器启动命令卡

最后更新：2026-11-30

这份文档给服务器上的执行者使用。按顺序复制命令即可完成 clone、依赖安装、
离线测试和 MCP 自检；默认不会下载固定任务源码，也不会启动 Agent 长批次。

## 先给结论

- 8 vCPU / 32 GiB 内存足够当前 M1 交付和冻结协议的 3-worker 批次。
- 每个 Agent/验证容器上限为 2 CPU、4 GiB，3 个 worker 合计约 6 CPU、
  12 GiB，剩余内存留给 Docker 和宿主机。
- 比内存更需要注意的是磁盘、Docker 是否可用和网络。基础档至少预留 100 GB，
  完整实验推荐 200 GB 以上可用空间。
- 当前阶段不需要恢复 69-run；三臂扩展已经暂停。

支持环境：原生 Linux x86_64（Ubuntu 22.04/24.04 或 Debian 12）。
不要使用 ARM 服务器运行固定的 SWE-bench x86_64 镜像。

## 1. 服务器基础工具

确认架构：

```bash
uname -s
uname -m
```

期望看到 `Linux` 和 `x86_64`。然后安装 Git、curl 和证书：

```bash
sudo apt-get update
sudo apt-get install -y git curl ca-certificates
```

如果服务器还没有 `uv`：

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source "$HOME/.local/bin/env"
uv --version
```

完整的 Agent 实验还需要可用的 Docker Engine。只做 M1 的 MCP 交付时，Docker
不是必需项。检查 Docker：

```bash
docker info --format '{{.ServerVersion}}'
```

## 2. Clone 并完成基础自检

```bash
cd "$HOME"
git clone https://github.com/kuangxiaoc/code-graph-pilot.git
cd code-graph-pilot

git rev-parse --abbrev-ref HEAD
git rev-parse HEAD

./scripts/bootstrap.sh --server
```

基础档会执行：

1. 校验 Linux x86_64；
2. `uv sync --frozen --all-groups`；
3. 运行仓库测试；
4. 在临时小仓库上运行独立 MCP demo。

成功时应看到测试通过，以及：

```text
status: validated-mcp
transport: mcp-stdio
mcp_version: 2.3.0
MCP_DEMO_OK
```

这一步不会读取模型 key、不会下载 `source/`、不会拉取 Docker 镜像，也不会启动
真实 Agent。基础档不需要先创建 `.env`。

### 保留一个可检查的 MCP 配置

```bash
scripts/mcp_demo.sh --keep
```

输出会给出 `service.yaml`、`mcp-config.json` 和临时目录的绝对路径。把
`mcp-config.json` 合并到支持 stdio MCP 的 Coding Agent 即可；服务只暴露
`codegraph_context(query: string)` 一个工具。

`no_seed` 是检索结果，不是安装失败。源码在生成快照后发生变化时，查询会返回
`source_drift`。

## 3. 为真实目标仓库生成 MCP 服务

准备一个干净、已提交的 checkout。下面只替换 `REPO_ROOT`、`REPO_URL` 和
`SERVICE_ROOT`，不要把目标仓库的密钥或 `.env` 带进服务配置：

```bash
REPO_ROOT="$HOME/src/my-repo"
REPO_URL="https://github.com/example/project.git"
SERVICE_ROOT="$HOME/codegraph-service/my-repo"

COMMIT="$(git -C "$REPO_ROOT" rev-parse HEAD)"
test -n "$COMMIT"
```

生成服务：

```bash
cd "$HOME/code-graph-pilot"

uv run --frozen codegraph-agent prepare-mcp \
  --repo-root "$REPO_ROOT" \
  --repo-url "$REPO_URL" \
  --commit "$COMMIT" \
  --method ppr \
  --output-dir "$SERVICE_ROOT"
```

预检：

```bash
uv run --frozen codegraph-agent validate-mcp \
  --manifest "$SERVICE_ROOT/service.yaml"
```

成功后，客户端配置位于：

```text
$SERVICE_ROOT/mcp-config.json
```

也可以先看仓库内的完整小仓库示例：

```bash
sed -n '1,220p' examples/mcp-service/README.md
```

## 4. 只恢复完整 Agent 实验时

以下步骤是可选的，当前 M1 不需要执行。固定任务源码约 1 GB，Docker 镜像会额外
占用磁盘；`bootstrap.sh` 不会自动启动实验。

先填写模型配置：

```bash
cd "$HOME/code-graph-pilot"
cp .env.example .env
${EDITOR:-vi} .env
```

`.env` 至少需要非空的 `QWEN_BASE_URL` 和 `QWEN_API_KEY`。不要提交、复制或
打印该文件。

下载并校验 23 个冻结任务源码，同时拉取固定 digest 镜像：

```bash
./scripts/bootstrap.sh --server --prepare-experiment --pull-images
```

如果只想先准备源码、不拉镜像：

```bash
./scripts/bootstrap.sh --server --prepare-experiment
```

已有源码时可单独复核：

```bash
uv run --frozen python scripts/prepare_server.py \
  --check-env \
  --verify-only
```

该命令只校验 repo、commit 和 tree hash，不静默覆盖已有目录。协议会排除
`psf__requests-1766`，实际准备 23 个任务；调试排除项时才加
`--include-excluded`。

再用冻结的三臂 manifest 做结构预检：

```bash
uv run --frozen codegraph-agent validate-gate-b \
  examples/gate-b/three-arm/pytest-dev__pytest-5809/manifest-bash-only.yaml \
  examples/gate-b/three-arm/pytest-dev__pytest-5809/manifest-mcp-one-hop.yaml \
  examples/gate-b/three-arm/pytest-dev__pytest-5809/manifest-mcp-ppr.yaml
```

## 5. 当前边界

- 当前只做 M1：安装、`prepare-mcp`、`validate-mcp`、演示和结果边界。
- 不启动 69-run，不把失败或 pending run 从分母删除。
- 不把 Agent 自测当作独立验证。
- 不宣称 PPR 优于 bash 或 one-hop；现有结果不支持该结论。
- 不把 `.env`、`source/`、`runs/`、`traces/` 或 Docker 镜像导出文件提交到
  Git。

需要继续工作时，先读：

```bash
sed -n '1,220p' HANDOFF.md
sed -n '1,220p' docs/RUNBOOK.md
```
