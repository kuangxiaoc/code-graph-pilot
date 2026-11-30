# 本地轻量开发与服务器运行

最后更新：2026-11-30

这份手册固定两件事：

1. Mac 只保留代码、Python 环境和少量示例，不在本地下载固定任务源码或
   SWE-bench Docker 镜像；
2. Linux 服务器从 Git clone 后，用固定命令重建源码并验证环境。

服务器从零启动的复制粘贴命令卡见 [`SERVER_START.md`](../SERVER_START.md)。

## 资产边界

| 资产 | 是否进 Git | 放在哪里 | 如何获得 |
| --- | --- | --- | --- |
| Python 代码、测试、manifest、图快照 | 是 | 仓库 | `git clone` |
| `uv.lock` | 是 | 仓库 | `git clone` |
| `.env` | 否 | 仅服务器 | 从 `.env.example` 填写 |
| `source/` 任务 checkout | 否 | 仅服务器 | `scripts/prepare_server.py` 按固定 commit 下载并校验 |
| SWE-bench Docker 镜像 | 否 | 仅服务器 | `docker pull` 固定 digest |
| `runs/`、`traces/` | 否 | 仅运行主机 | 运行时生成 |

源码目录约 984 MB，且可以按 `source-three-arm.json` 中固定的 repo、commit 和
tree hash 重建，因此不提交到 Git。Docker 镜像同理，必须使用 manifest 中的
digest，不从浮动标签拉取。

`source-three-arm.json` 保留 24 个预备任务；冻结的 69-run 协议排除了官方
PASS_TO_PASS 预检失败的 `psf__requests-1766`，实际只运行 23 个任务。服务器准备
默认只下载这 23 个任务；需要调试被排除任务时显式加 `--include-excluded`。

## Mac：轻量开发

### 新 clone 只取代码

不要完整 checkout 所有大快照。可以使用 partial clone 和 sparse checkout：

```bash
git clone --filter=blob:none --sparse \
  https://github.com/kuangxiaoc/code-graph-pilot.git
cd code-graph-pilot
git sparse-checkout set --no-cone \
  '/*' \
  '!/examples/gate-b/three-arm/*/' \
  '!/examples/gate-b/pilot/*/'
```

这样本地保留源码、测试、manifest 和小示例，但不展开 24 个任务的图快照。
完整仓库仍可通过 `git sparse-checkout disable` 恢复。

实测 sparse checkout 约 25 MB；完整 Python 环境约 500 MB。轻量本地总量约
0.55 GB，不包含 `source/`、`runs/` 和 Docker 镜像。

### 已有完整 clone 时

执行同样的 `git sparse-checkout set ...` 会让被排除目录从工作树消失，但不会从
Git 历史删除。确认它们没有被本地修改后再执行：

```bash
git status --short examples/gate-b/three-arm examples/gate-b/pilot
```

### 本地安装与自检

```bash
./scripts/bootstrap.sh
```

该命令只做三件事：

1. `uv sync --frozen --all-groups`；
2. 运行现有 pytest；
3. 在一个临时小仓库上完成 `prepare-mcp` 和 `validate-mcp`。

它不会启动 Docker、不会下载 `source/`、不会读取模型 key，也不会执行真实 Agent
任务。成功时最后应看到 `MCP_DEMO_OK`。

本地可删除的仅是按需重建物：

- `source/`：服务器准备完成后可不在 Mac 保留；
- `runs/`：历史运行产物，需要归档时先备份；
- `.venv/`：可重建，但会重新占用约 500 MB。

不要删除未提交的代码、manifest 或用户文档。

## Linux 服务器：clone 后准备

服务器要求：

- 原生 Linux x86_64；8 vCPU / 32 GiB 内存足够 M1 和冻结协议的 3-worker 批次；
- Python 3.12 由 `uv` 管理（`uv` 建议 0.12 或更新）；
- Docker Engine 可运行（完整 Agent 实验必需）；
- 至少 100 GB 可用磁盘，推荐 200 GB 以上；
- 可访问 GitHub、GHCR 和模型服务 endpoint。

当前协议的每个容器上限是 2 CPU、4 GiB。3 个 worker 合计约 6 CPU、12 GiB，
其余内存留给 Docker 和宿主机；比内存更常见的问题是磁盘不足或 Docker daemon
不可用。

### 第一次准备

```bash
git clone https://github.com/kuangxiaoc/code-graph-pilot.git
cd code-graph-pilot
```

基础自检不需要 `.env`：

```bash
./scripts/bootstrap.sh --server
```

服务器基础自检执行顺序：

1. 校验 Linux x86_64；
2. `uv sync --frozen --all-groups`；
3. 运行现有测试；
4. 运行独立 MCP demo。

基础档不检查 Docker daemon；Docker 只在 `--prepare-experiment` /
`--pull-images` 档位校验。

这一档不会下载 `source/` 或 Docker 镜像，适合直接开始 MCP 交付任务。

需要恢复完整 Agent 实验时再运行：

```bash
cp .env.example .env
${EDITOR:-vi} .env
./scripts/bootstrap.sh --server --prepare-experiment
```

在 `.env` 中填写 `QWEN_API_KEY`，不要提交该文件。没有 `.env` 时，准备实验会
明确失败，而不会静默生成假配置。

该命令会下载并校验 69-run 协议实际使用的 23 个源码，但不拉镜像。需要镜像时：

```bash
./scripts/bootstrap.sh --server --prepare-experiment --pull-images
```

### 只验证已有源码

```bash
uv run --frozen python scripts/prepare_server.py \
  --check-env \
  --verify-only
```

该命令不回写源码，只校验每个 `.codegraph-source.json` 中的 repo、commit 和
tree hash。缺少或 hash 不匹配会直接失败，不会静默覆盖。

## MCP 演示

```bash
scripts/mcp_demo.sh
```

需要保留临时服务和 `mcp-config.json` 时：

```bash
scripts/mcp_demo.sh --keep
```

成功输出必须包含：

```text
status: validated-mcp
transport: mcp-stdio
mcp_version: 2.3.0
MCP_DEMO_OK
```

`no_seed` 是检索结果，不是安装失败。

## 当前边界

- 本手册只负责把运行环境变成可重复状态；
- 23 任务三臂扩展仍处于暂停状态，不由 bootstrap 自动启动；
- 不把 Agent 自测结果当作独立验证；
- 不把局部结果写成 PPR 优于 bash 或 one-hop；
- 不在 Mac 上拉取 24 个 SWE-bench 镜像；
- 不提交 `.env`、`source/`、`runs/` 或 Docker 镜像导出文件。
