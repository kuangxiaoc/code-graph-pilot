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

Gate A 已由 `docs/specs/SPEC-coding-agent-gate-a.md` 的 A1-A7 验收。当前门禁来源
是 `docs/specs/SPEC-gate-b-retrieval.md`：

- B1 只验证离线图、one-hop、PPR、预算和确定性；
- B2 的宿主机工具协议已实现，进入 B3 前仍需人工审查工具 description、
  observation 和容器隔离配置；
- B3 是固定任务上的三臂接口 smoke，不用于推断 PPR 效果；
- B4 开跑前必须冻结样本、重复次数、总预算和停止规则，并取得用户批准。

少于 8 个任务的 B4 pilot 只能标记为探索性，不得发表显著性声明。

2026-11-29 已执行一次 6 任务、24-run 的 `one_hop`/`ppr` 探索性 pilot，结果见
`docs/knowledge/gate-b-results.md`。该执行没有 `bash_only` 对照，选择脚本和量化
kill criteria 也未满足冻结要求，因此不关闭完整 B4，也不能形成 H2 或显著性结论。

2026-11-30 起，当前交付主线是 MCP PPR v1：

- 外部 Agent 能通过独立 stdio MCP server 使用 `codegraph_context`；
- 同图、同 seed、同预算的固定真实离线消融可一条命令重放；
- 小规模 Agent 试用必须保留任务采用、`no_seed`、失败和独立验证证据；
- 预筛过 gold-file 的六任务只作内部回归集，不得用于总体效果或显著性声明。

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
