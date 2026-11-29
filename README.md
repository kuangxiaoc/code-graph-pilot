# Code Graph Pilot

本项目已从 Python-only Code Knowledge Graph 原型转入受控 Coding Agent 阶段。

## 当前状态

- 旧 CKG 原型代码、测试、评测、图片和历史文档已移动到本机
  `archive/2026-11-04-code-graph-pilot/`。该目录按要求由 `.gitignore` 排除，
  不进入仓库；Git 历史继续作为远端可追溯来源。
- 当前主线决策：[ADR 0006](docs/decisions/0006-sandbox-coding-agent-harness.md)。
- 首个实施目标：[Coding Agent Gate A 规格](docs/specs/SPEC-coding-agent-gate-a.md)。
- 主运行时采用 `mini-SWE-agent` 和 SWE-bench。
- 新运行链路不使用 LangGraph、SWEGemma 或 ADK 竞赛栈。

## 下一步

当前没有进入主目录的新实现代码。Gate A 开始时需要先冻结一个任务、一个模型、
一个仓库快照和一个执行镜像，然后完成隔离执行、patch、独立验证和轨迹闭环。

本机归档内容用于历史追溯和按需迁移，不是当前活动代码，也不是仓库交付内容。

## 仓库布局

```text
archive/                          本机历史归档（Git 忽略）
docs/decisions/0006-*             当前主决策
docs/specs/SPEC-coding-agent-*    当前实施规格
AGENTS.md                         开发规则
CONSTRAINTS.md                    当前质量契约
```
