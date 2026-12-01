# 新 12 任务三臂真实 Agent 试用结果

日期：2026-12-01

## 结论

本批在 12 个此前未进入当前实验的任务上完成
`bash_only`、`mcp_one_hop`、`mcp_ppr` 三臂各一次，共 36 个 run。36 个 run
全部完成，其中 33 个生成 patch 的 run 均记录独立验证结果；3 个空 patch run
保留在分母中，未出现 Secret 泄漏。

工程链路通过：

- 两个图臂的 24 个 run 全部实际调用了 `codegraph_context`；
- 48 次图工具调用全部通过宿主机 MCP stdio，工具错误和格式错误均为 0；
- 可判定的 18 个 run 均在首次源码修改前调用图工具，没有反向案例；
- 图工具分别返回了函数、方法、类、测试和异常节点。

效果层面只有描述性差异：

| arm | random | exception | 总计 |
| --- | ---: | ---: | ---: |
| `bash_only` | 5/8 | 1/4 | 6/12 |
| `mcp_one_hop` | 5/8 | 1/4 | 6/12 |
| `mcp_ppr` | 6/8 | 1/4 | 7/12 |

12 个任务中有 11 个任务的三臂结果相同：6 个任务三臂全通过，5 个任务三臂全失败。
唯一差异是 `django__django-15161`：只有 `mcp_ppr` 通过。该 run 的
`context_hit=false`，返回文件不包含最终修改的
`django/db/models/expressions.py`，因此不能把这次通过归因于 PPR 命中了正确文件。

这批数据支持“MCP 图工具已接入真实 Agent 并产生可审计调用”，不支持
“PPR 已稳定优于 bash 或 one-hop”、统计显著性或 SWE-bench 总体通过率声明。

## 协议

| 项目 | 冻结值 |
| --- | --- |
| 选择种子 | `20261201-new12-typed-v2` |
| 任务 | 8 个 random + 4 个 exception |
| Agent | `mini-SWE-agent==2.4.6` |
| 模型 | `qwen3.7-flash-2026-07-15` |
| MCP | `mcp==2.3.0` |
| 图 schema | typed graph v2 |
| run 数 | `12 tasks × 3 arms × 1 repetition = 36` |
| 并行 worker | 3 |
| 独立验证 | 官方 SWE-bench 测试命令和全新验证容器 |

任务选择规范在
[`selection.json`](../../examples/gate-b/three-arm-new12/selection.json)。协议
manifest SHA-256 为
`592f468803410ec97e75684ff49dfd1ff1fbd0ceb8e51149cd68ea720d52d44a`，source
manifest SHA-256 为
`56633abac618130f27be39665c73d9062a9835d7fb9aa92f417ab61b1b608a4f`。

## 完整任务矩阵

| task | category | bash | one-hop | PPR |
| --- | --- | --- | --- | --- |
| `astropy__astropy-13033` | exception | FAIL | FAIL | FAIL |
| `django__django-10554` | exception | FAIL | FAIL | FAIL |
| `django__django-15161` | random | FAIL | FAIL | PASS |
| `matplotlib__matplotlib-23314` | random | PASS | PASS | PASS |
| `pydata__xarray-7393` | random | PASS | PASS | PASS |
| `pylint-dev__pylint-4661` | random | FAIL | FAIL | FAIL |
| `pytest-dev__pytest-7432` | random | PASS | PASS | PASS |
| `scikit-learn__scikit-learn-13439` | random | PASS | PASS | PASS |
| `scikit-learn__scikit-learn-14629` | exception | FAIL | FAIL | FAIL |
| `sphinx-doc__sphinx-8721` | random | PASS | PASS | PASS |
| `sympy__sympy-13372` | exception | PASS | PASS | PASS |
| `sympy__sympy-13798` | random | FAIL | FAIL | FAIL |

## 失败分布

17 个失败 run 全部保留在 36-run 分母中：

- 14 个 run 生成了可应用 patch，但官方验证测试返回 1；
- 3 个 run 没有产生 patch。

按 arm 分：

| arm | PASS | 验证失败 | 空 patch |
| --- | ---: | ---: | ---: |
| `bash_only` | 6 | 5 | 1 |
| `mcp_one_hop` | 6 | 5 | 1 |
| `mcp_ppr` | 7 | 4 | 1 |

`django__django-10554` 的三臂均产生空 patch；其余失败均进入独立验证阶段。

## 图工具采用与归因

| 指标 | `mcp_one_hop` | `mcp_ppr` |
| --- | ---: | ---: |
| 完成 run | 12 | 12 |
| 实际调用图工具 | 12 | 12 |
| 图调用总数 | 27 | 21 |
| 工具错误 | 0 | 0 |
| 格式错误 | 0 | 0 |
| patch 文件命中 | 8 | 5 |
| 返回测试上下文 | 9 | 5 |
| 返回异常上下文 | 1 | 1 |
| 首次修改前调用 | 10 | 8 |
| 无首次修改可判定 | 2 | 4 |

`context_hit` 只表示工具返回的文件是否出现在最终 patch 中，不表示 Agent 实际阅读、
理解或采用了返回内容。一次图调用即使未命中 patch 文件，也可能通过测试或异常上下文
提供线索；当前记录还没有建立这种轨迹级因果归因。

## 解释边界

- 每个任务每臂只运行一次，不能估计模型输出方差。
- 8 个 random 任务是在冻结测试命令约束下按 seed 选择的仓库内样本，4 个 exception
  任务是定向样本；整体不能代表 SWE-bench Verified 总体。
- 四个 exception 任务的三臂均为 1/4，当前没有观察到异常节点的端到端增量。
- 模型 token usage 可记录，但供应商没有返回可核对的逐项账单。
- 本批不是论文式效果实验；继续扩大前应先解决 seed 覆盖、无预筛离线评测和轨迹归因。

## 机器可读结果

完整 36-run 表、三臂和任务类型汇总、任务矩阵、图工具归因和每 run 原始字段见
[`three_arm_new12_typed_v2_20261201.json`](../../benchmarks/results/three_arm_new12_typed_v2_20261201.json)。

服务器运行目录：

```text
/home/nianlong/code-graph-pilot-v1/runs/three-arm-new12-typed-v2-20261201
```
