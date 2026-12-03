# Code Graph Pilot

项目仓库：
[`github.com/kuangxiaoc/code-graph-pilot`](https://github.com/kuangxiaoc/code-graph-pilot)。

本项目已从 Python-only Code Knowledge Graph 原型转入受控 Coding Agent 阶段。

新会话继续工作前先读 [`HANDOFF.md`](HANDOFF.md)，其中记录了当前真实进度、失败实验
边界、禁止重复的操作和下一阶段起点。

## 当前状态

- 旧 CKG 原型代码、测试、评测、图片和历史文档已移动到本机
  `archive/2026-11-04-code-graph-pilot/`。该目录按要求由 `.gitignore` 排除，
  不进入仓库；Git 历史继续作为远端可追溯来源。
- 当前主线决策：[ADR 0006](docs/decisions/0006-sandbox-coding-agent-harness.md)。
- 首个实施目标：[Coding Agent Gate A 规格](docs/specs/SPEC-coding-agent-gate-a.md)。
- Gate B 数据与安全边界：[ADR 0007](docs/decisions/0007-graph-context-tool-boundary.md)。
- MCP 传输边界：[ADR 0008](docs/decisions/0008-mcp-graph-context-transport.md)。
- Gate B 实验协议：[图上下文工具规格](docs/specs/SPEC-gate-b-retrieval.md)。
- 主运行时采用 `mini-SWE-agent` 和 SWE-bench。
- Gate A 首个固定模型采用百炼北京地域的
  `qwen3.7-flash-2026-07-15`。
- 新运行链路不使用 LangGraph、SWEGemma 或 ADK 竞赛栈。
- 首个 Gate A 切片已固定为 SWE-bench Verified 的 `psf__requests-5414`，
  最终验收清单和证据见
  [`examples/gate-a/psf__requests-5414/README.md`](examples/gate-a/psf__requests-5414/README.md)。
- 十分钟项目总览：[`docs/demo/index.html`](docs/demo/index.html)。
- 面试问答：[`docs/knowledge/interview-guide.md`](docs/knowledge/interview-guide.md)。

## 当前实验状态

单实例 Gate A 已完成：Agent 在禁网容器中生成 patch，独立验证容器执行官方测试
得到 `7 passed`。Gate B 已冻结 `bash_only`、`one_hop`、`ppr` 三臂。B1 离线检索
和最初的三臂宿主机工具边界已完成；历史 B3 在 `psf__requests-5414` 上使用进程内
图网关完成三臂各一次接口 smoke，三次独立验证均为 `7 passed`，且未检出 Secret
泄漏或遗留容器。该结果不能证明 MCP transport。

用户确定以 MCP 为交付边界后，图调用已改为宿主机独立 MCP stdio server，进程内
网关不再作为模型可见传输或回退路径。新增的 `ppr` 单臂 MCP smoke 完成 51 steps、
2 次 `codegraph_context` 调用，两次 seed 均为 `matched`，独立验证通过；证据见
[`mcp_agent_smoke.json`](benchmarks/results/mcp_agent_smoke.json)。当前没有三臂
MCP smoke，不能把历史 B3 的结果记成 MCP 证据。

B4 已完成 6 个任务、`one_hop`/`ppr` 两臂、每任务每臂 2 次，共 24 个探索性 run：
15 次独立验证通过、5 次验证失败、4 次验证前失败。结果、失败分类、工具调用和
资源数据见 [`gate-b-results.md`](docs/knowledge/gate-b-results.md)。样本少于 8 个
任务，没有 `bash_only` 对照，不能作 H2 或统计显著性声明；pilot 在首次模型运行前
未纳入 Git，选择脚本和量化 kill criteria 也未满足原计划。B4 当时的下一步是由
用户在 Checkpoint B4 决定扩大、调整或停止 PPR 路线。

用户已收束项目目标为“通过 MCP 接入 Coding Agent 的 PPR 代码检索系统”。作为该
决策后的最小真实试用，已完成 6 个预筛任务的 `bash_only`/`ppr` 配对，共 12 个
独立 run：两臂均为 4/6，5 次实际图调用全部通过 MCP stdio，0 次 Secret 泄漏。
配对结果为 3 题都通过、PPR 独赢 xarray、bash 独赢 pytest、seaborn 双失败；
xarray 的 PPR 调用返回 `no_seed`，不能把该结果归因给 PPR 检索。该样本不支持
统计显著性或效果声明。完整矩阵和限制见
[`mcp-agent-trial-results.md`](docs/knowledge/mcp-agent-trial-results.md)。

MCP PPR v1 随后增加了独立服务包、多源 seed 和预算前文件聚合。固定离线消融现为
6 条完整 issue 加 5 条真实 Agent 轨迹查询，共 11-query / 22-run。issue 层
PPR 的 File F1 为 `0.689`、one-hop 为 `0.544`；轨迹层 one-hop 为 `0.400`、
PPR 为 `0.293`，PPR 较好 1、持平 2、较差 2。该集合有上游 gold-file 预筛偏差，
结果只作内部回归。证据和边界见
[`mcp-ppr-v1.md`](docs/knowledge/mcp-ppr-v1.md)。

Task 16 又在模型运行前把真实 Agent 试用扩大到 8 个任务、`bash_only` /
`mcp_ppr` 两臂各 1 次，共 16 个固定 run。最终为 bash 通过 4/8、MCP PPR 通过
3/8；配对结果为 MCP 独赢 1、bash 独赢 2、双方都过 2、双方都未过 3。10 次实际
图调用全部走 MCP stdio，seed 全部为 `matched`，无图调用错误、无 Secret 泄漏。
Sphinx 两臂均在镜像 clean-worktree 检查处失败，不能把该配对用于 Agent 行为归因；
另外 7 次失败都是 patch 可应用但官方测试返回 1。完整矩阵和限制见
[`task16-agent-trial-results.md`](docs/knowledge/task16-agent-trial-results.md)。
Task 16 之后已验证该 Sphinx 镜像的 tracked 改动可在一次性容器内安全归一化到
manifest commit；使用官方 gold patch 和 test patch 的 fresh-container smoke 返回
`1 passed`。运行器现已记录镜像归一化摘要，并为未进入验证阶段的 run 写入结构化
`verification.status=not_run`。

2026-12-01 又在 12 个新任务上完成一次冻结的三臂工程验证：
8 个 random 任务加 4 个 exception 任务，每任务 `bash_only`、`mcp_one_hop`、
`mcp_ppr` 各运行一次，共 36/36 个 run 完成。三臂通过数分别为 6/12、6/12 和
7/12；12 个任务中 11 个三臂结果相同，唯一差异是
`django__django-15161` 只有 `mcp_ppr` 通过。两个图臂的 24 个 run 全部实际调用
MCP 图工具，共 48 次调用，工具错误和格式错误均为 0。该结果支持 MCP 集成和
可观测链路已经可用，不支持稳定的 PPR 效果声明。完整矩阵、失败分类、工具采用和
解释边界见
[`three-arm-new12-results.md`](docs/knowledge/three-arm-new12-results.md)。

2026-11-30 曾尝试把真实 Agent 试用扩展到 23 个任务、3 个实验臂、共 69 个 run。
由于 WSL/Docker 生命周期反复中断，该扩展在形成 40 个结果后暂停，剩余 29 个没有
形成可验证结果。该批次不能构成完整的 69-run 矩阵，也不用于三臂效果比较。终止原因
和证据边界见
[`three-arm-attempt-2026-11-30.md`](docs/knowledge/three-arm-attempt-2026-11-30.md)。

本机归档内容用于历史追溯和按需迁移，不是当前活动代码，也不是仓库交付内容。

## 轻量本地与服务器运行

Mac 不下载固定任务源码和 SWE-bench 镜像，只保留代码、Python 环境和轻量 MCP
自检。新 clone 建议使用 sparse checkout，完整命令见
[`docs/RUNBOOK.md`](docs/RUNBOOK.md)；服务器从零启动直接按
[`SERVER_START.md`](SERVER_START.md) 执行。

```bash
./scripts/bootstrap.sh
```

Linux 服务器从 Git clone 后，先完成不需要 `.env` 的轻量基础自检；需要完整
Agent 实验时再重建 `source/`、填写 `.env` 并拉取镜像：

```bash
./scripts/bootstrap.sh --server

# 需要完整 Agent 实验时再执行：
cp .env.example .env
${EDITOR:-vi} .env
./scripts/bootstrap.sh --server --prepare-experiment --pull-images
```

`bootstrap.sh` 不会自动启动长批次实验。2026-12-01 的 36-run 三臂工程验证已经
完成；后续是否增加 Agent 批次由新的证据缺口和停止线单独决定。

## 通过 MCP 接入外部 Coding Agent

仓库已验证独立 MCP server、`prepare-mcp`、`validate-mcp` 和自研 Mini-SWE
client 的实际调用。本轮没有使用 Codex、Claude Code 或其他第三方 Agent 完成接入
smoke，因此不把第三方兼容性写成已验证结论。

外部 Coding Agent 不需要图数据库或模型 API key。准备机器必须具备 Git、Python
3.12 和本项目环境，并持有目标仓库一个干净、已提交的 checkout。

```bash
uv sync --frozen --all-groups
uv run --frozen codegraph-agent prepare-mcp \
  --repo-root /absolute/path/to/clean-checkout \
  --repo-url https://github.com/example/project.git \
  --commit <40-character-commit> \
  --method ppr \
  --output-dir /absolute/path/to/codegraph-service
```

命令会在输出目录生成：

- `snapshot.json`：与仓库、commit、源码 hash 绑定的只读图快照；
- `service.yaml`：独立 MCP 服务配置；
- `mcp-config.json`：可直接交给支持 stdio MCP 的 Coding Agent；
- `prepare-result.json`：文件、节点、边、残差和全部 hash。

先做单服务预检：

```bash
uv run --frozen codegraph-agent validate-mcp \
  --manifest /absolute/path/to/codegraph-service/service.yaml
```

预检完成 MCP initialize、`tools/list` 和 schema 校验，不启动 Docker、不读取模型
key、不执行目标仓库代码。把 `mcp-config.json` 复制到 Agent 配置即可；配置中的
可执行文件和 manifest 都是绝对路径。

服务只暴露一个工具：

```text
codegraph_context(query: string)
```

检索方法、快照、源码根目录和输出预算由 `service.yaml` 固定。`no_seed` 是正常
检索结果，不是 MCP 故障。MCP server 在宿主机运行，Agent 容器仍应保持禁网且不挂载
模型密钥、SSH key、项目 `.env` 或 Docker socket。

一个从零创建小仓库、生成服务并完成预检的示例见
[`examples/mcp-service/README.md`](examples/mcp-service/README.md)。

## 仓库布局

```text
archive/                          本机历史归档（Git 忽略）
docs/decisions/0006-*             当前主决策
docs/decisions/0007-*             Gate B 工具边界
docs/decisions/0008-*             MCP stdio 传输边界
docs/specs/SPEC-coding-agent-*    当前实施规格
docs/specs/SPEC-gate-b-*          Gate B 协议
src/codegraph_agent/agent.py       工具路由 Agent
src/codegraph_agent/graph_gateway.py 宿主机图工具网关
src/codegraph_agent/mcp_service.py   外部 MCP 服务包与校验
src/codegraph_agent/mcp_server.py   MCP stdio 图检索服务
src/codegraph_agent/mcp_client.py   Coding Agent MCP 客户端适配
AGENTS.md                         开发规则
CONSTRAINTS.md                    当前质量契约
```
