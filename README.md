# Code Graph Pilot

本项目已从 Python-only Code Knowledge Graph 原型转入受控 Coding Agent 阶段。

## 当前状态

- 旧 CKG 原型代码、测试、评测、图片和历史文档已移动到本机
  `archive/2026-11-04-code-graph-pilot/`。该目录按要求由 `.gitignore` 排除，
  不进入仓库；Git 历史继续作为远端可追溯来源。
- 当前主线决策：[ADR 0006](docs/decisions/0006-sandbox-coding-agent-harness.md)。
- 首个实施目标：[Coding Agent Gate A 规格](docs/specs/SPEC-coding-agent-gate-a.md)。
- Gate B 工具边界：[ADR 0007](docs/decisions/0007-graph-context-tool-boundary.md)。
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
得到 `7 passed`。Gate B 已冻结 `bash_only`、`one_hop`、`ppr` 三臂和宿主机内存
图网关。B1 离线检索和 B2 工具协议已实现：`one_hop`/`ppr` 向模型暴露相同的
`codegraph_context(query)`，bash 仍进入禁网容器，图查询由宿主机执行。B3 已在
`psf__requests-5414` 上完成三臂各一次接口 smoke，三次独立验证均为 `7 passed`，
且未检出 Secret 泄漏或遗留容器。

B4 已完成 6 个任务、`one_hop`/`ppr` 两臂、每任务每臂 2 次，共 24 个探索性 run：
15 次独立验证通过、5 次验证失败、4 次验证前失败。结果、失败分类、工具调用和
资源数据见 [`gate-b-results.md`](docs/knowledge/gate-b-results.md)。样本少于 8 个
任务，没有 `bash_only` 对照，不能作 H2 或统计显著性声明；pilot 在首次模型运行前
未纳入 Git，选择脚本和量化 kill criteria 也未满足原计划。下一步由用户在
Checkpoint B4 决定扩大、调整或停止 PPR 路线。

本机归档内容用于历史追溯和按需迁移，不是当前活动代码，也不是仓库交付内容。

## 仓库布局

```text
archive/                          本机历史归档（Git 忽略）
docs/decisions/0006-*             当前主决策
docs/decisions/0007-*             Gate B 工具边界
docs/specs/SPEC-coding-agent-*    当前实施规格
docs/specs/SPEC-gate-b-*          Gate B 协议
src/codegraph_agent/agent.py       工具路由 Agent
src/codegraph_agent/graph_gateway.py 宿主机图工具网关
AGENTS.md                         开发规则
CONSTRAINTS.md                    当前质量契约
```
