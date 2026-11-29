# Constraints

Last reviewed: 2026-11-29

本文件约束 ADR 0006 之后的新 Coding Agent 阶段。旧 CKG 原型的测试数量、fixture
recall 和轨迹指标作为历史基线保存在归档中，不再是主目录当前代码的门禁。

## Floor

- 不新增抑制注释：`# noqa`、`# type: ignore`、`# fmt: skip`
- 不留未实现桩：`raise NotImplementedError`、空 `except: pass`
- 不跳过或删除测试；若必须跳过，须在对应设计或提交记录中说明理由
- 不在源码、配置、轨迹或测试夹具中提交密钥
- 不靠修改分母、删除断言或放宽验收标准让结果变好
- 不把 Agent 自己报告的测试结果当作独立验证
- 不修改 `archive/` 中的历史材料来让当前实现通过

## Active acceptance gate

Gate A 的唯一验收来源是
`docs/specs/SPEC-coding-agent-gate-a.md` 中的 A1-A7。开始实现后，应把每项检查
映射为可执行命令或可机械检查的产物，再按仓库约束补入门禁表。

在 A1-A7 被映射成命令前：

- 可以开发和调试；
- 不得宣称 Gate A 已通过；
- 不得开始 Gate B 或正式 PPR 实验。

## Security invariants

- Agent 容器不得读取宿主机凭据、项目 `.env`、Docker socket 或 SSH key；
- 模型与 Neo4j 凭据只能由沙箱外代理持有；
- 网络、权限、CPU、内存、磁盘和运行时长必须受限；
- 最终 patch 必须在全新的验证环境中重新应用。

## Archive

旧原型质量契约原文保存在本机忽略目录：

```text
archive/2026-11-04-code-graph-pilot/project/CONSTRAINTS.md
```

该目录不属于 Git 仓库交付内容；需要远端追溯时以归档说明记录的 Git commit 为准。
