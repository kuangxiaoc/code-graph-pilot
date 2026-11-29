# Code Graph Pilot

本项目已从 Python-only Code Knowledge Graph 原型转入受控 Coding Agent 阶段。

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

本机归档内容用于历史追溯和按需迁移，不是当前活动代码，也不是仓库交付内容。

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
src/codegraph_agent/mcp_server.py   MCP stdio 图检索服务
src/codegraph_agent/mcp_client.py   Coding Agent MCP 客户端适配
AGENTS.md                         开发规则
CONSTRAINTS.md                    当前质量契约
```
