# MCP PPR Coding Agent 12-run 试用结果

日期：2026-11-29

权威机器可读结果：
[`benchmarks/results/mcp_agent_trial.json`](../../benchmarks/results/mcp_agent_trial.json)

离线消融：
[`benchmarks/results/mcp_offline_ablation.json`](../../benchmarks/results/mcp_offline_ablation.json)

单独 MCP smoke：
[`benchmarks/results/mcp_agent_smoke.json`](../../benchmarks/results/mcp_agent_smoke.json)

## 结论

12 个真实 Agent run 全部完成，`bash_only` 和通过 MCP 接入的 `ppr` 臂各为
4/6 次独立验证通过。3 个任务两臂都通过，xarray 仅 PPR 通过，pytest 仅 bash
通过，seaborn 两臂都未产出 patch。

这次结果证明 MCP 接入在真实 Coding Agent 执行链路中可用：5 个 PPR run 调用了
图工具，5 次实际调用全部走 `mcp-stdio`，工具 schema 一致，未出现 MCP 调用错误
或 Secret 泄漏。它没有证明 PPR 比纯 bash 更有效。样本是 6 个预筛任务的便利样本，
每个任务每臂只运行一次，不能作统计显著性判断。唯一仅 PPR 通过的 xarray run
虽然通过，但该次图调用返回 `no_seed`，因此不能把成功归因给 PPR 检索。

## 协议

- Agent：`mini-SWE-agent==2.4.6`。
- 模型：`qwen3.7-flash-2026-07-15`，reasoning effort 为 `high`。
- 任务：沿用 Gate B4 的 6 个预筛任务，每任务各运行一次 `bash_only` 和 `ppr`。
- 每 run 上限：60 steps、$1、agent 30 分钟、单命令 120 秒、2 CPU、4 GiB。
- bash 与验证环境：禁网 Docker；测试路径受保护，验证在新容器中独立执行。
- `bash_only` 不启动 MCP；`ppr` 每 run 启动独立宿主机 MCP stdio server。
- MCP runtime：`mcp==2.3.0`。
- 模型只看到 `codegraph_context(query)`；检索方法、图快照和输出预算由 manifest
  固定，不能由工具参数切换。
- 结果状态只分为独立验证通过、验证失败、验证前失败；所有 run 都保留在
  `/6` 分母中。

## MCP 接入证据

6 个 PPR run 的模型侧工具 contract 和 `tools/list` 返回值各自保持一致：

```text
model contract 398a8ac9b72ff45e00bb9945a573e535cce4ebfd859e02ea193fccb56e04db58
tools/list     e207ff966028a9b216c31e894248772d9ec5d880b33aabd1e616d38a993fc219
```

汇总核验结果：

| 检查 | 结果 |
| --- | --- |
| PPR run 使用 `mcp-stdio` | 6 / 6 |
| 实际图调用使用 `mcp-stdio` | 5 / 5 |
| 发生图工具调用的 PPR run | 5 / 6 |
| 模型 schema hash 一致 | 6 / 6 |
| `tools/list` schema hash 一致 | 6 / 6 |
| MCP runtime | `2.3.0` |
| 图调用错误 | 0 |
| matched seed | 4 |
| `no_seed` | 1 |
| Secret 泄漏 | 0 |

seaborn 的 PPR run 没有调用图工具。xarray 的查询
`xr.where keep_attrs IndexError list index out of range` 返回 `no_seed`；
其余 4 次查询均命中 seed。所有 PPR run 的 `result.json` 都记录了
`graph_transport=mcp-stdio`，没有回退到进程内网关。

本轮运行使用的 SDK 未在 `tools/list` 中显式输出
`additionalProperties: false`，客户端当时按语义字段完成了校验。批量运行后已把
MCP 依赖固定为 `2.3.0`，并让 server 显式发布该字段、客户端要求该字段必须为
`false`；当前源码联合验证得到的 listed-schema hash 是
`d8748562fbc51bd2a31d1b78f5a4bb7e9eaba5d816b64d4c64dd15eebc93e084`。该后置
加固不改动已有的 12 份运行证据，也不能说成已由本轮 batch 覆盖。

## 全部 12 个 run

状态缩写：`P` 为独立验证通过，`F` 为验证失败，`N` 为验证前失败。

| Seq | 任务 | Arm | 状态 | 失败阶段 | Steps | Wall s | Tokens | 图调用 | Seed |
| ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | `scikit-learn__scikit-learn-14141` | bash | P | - | 25 | 64.253 | 121,215 | 0 | - |
| 2 | `pydata__xarray-6461` | PPR | P | - | 60 | 300.684 | 857,411 | 1 | no_seed |
| 3 | `psf__requests-2931` | PPR | P | - | 48 | 137.332 | 684,376 | 1 | matched |
| 4 | `pytest-dev__pytest-7324` | PPR | F | verification | 60 | 181.648 | 993,587 | 1 | matched |
| 5 | `astropy__astropy-7166` | PPR | P | - | 34 | 101.984 | 371,443 | 1 | matched |
| 6 | `pytest-dev__pytest-7324` | bash | P | - | 60 | 258.820 | 1,041,555 | 0 | - |
| 7 | `mwaskom__seaborn-3069` | PPR | N | patch | 60 | 195.467 | 1,318,928 | 0 | - |
| 8 | `scikit-learn__scikit-learn-14141` | PPR | P | - | 17 | 49.000 | 117,807 | 1 | matched |
| 9 | `mwaskom__seaborn-3069` | bash | N | patch | 60 | 166.176 | 1,051,126 | 0 | - |
| 10 | `psf__requests-2931` | bash | P | - | 60 | 297.254 | 1,256,231 | 0 | - |
| 11 | `pydata__xarray-6461` | bash | F | verification | 34 | 163.759 | 482,642 | 0 | - |
| 12 | `astropy__astropy-7166` | bash | P | - | 44 | 134.484 | 519,130 | 0 | - |

## 聚合指标

| Arm | 通过 | Steps 总计 / 均值 / 中位数 | Wall 总计 / 中位数 | API calls | Tokens | 图调用 |
| --- | ---: | --- | --- | ---: | ---: | ---: |
| `bash_only` | 4 / 6 | 283 / 47.167 / 52 | 1,084.746s / 164.967s | 283 | 4,471,899 | 0 |
| `ppr` | 4 / 6 | 279 / 46.500 / 54 | 966.115s / 159.490s | 279 | 4,343,552 | 5 |

Token 数值来自模型 API 返回的 usage，不是供应商账单。时间和 token 只作描述，
不能隔离任务难度、模型服务波动、失败 run 和 60 步截断的影响。

## 配对结果

| 任务 | bash | PPR | 方向 |
| --- | --- | --- | --- |
| `astropy__astropy-7166` | 通过 | 通过 | 持平 |
| `mwaskom__seaborn-3069` | 空 patch | 空 patch | 都未通过 |
| `psf__requests-2931` | 通过 | 通过 | 持平 |
| `pydata__xarray-6461` | 验证失败 | 通过 | 仅 PPR |
| `pytest-dev__pytest-7324` | 通过 | 验证失败 | 仅 bash |
| `scikit-learn__scikit-learn-14141` | 通过 | 通过 | 持平 |

配对计数为：两臂都通过 3、仅 PPR 通过 1、仅 bash 通过 1、都未通过 1。

## 离线消融

离线 fixture 使用相同图预算 `max_nodes=12`、`max_lines=240`、`max_bytes=24000`，
比较 `one_hop` 与 `ppr`：

| Case | One-hop F1 | PPR F1 | 观察 |
| --- | ---: | ---: | --- |
| `ppr_better` | 0.000 | 0.667 | PPR 沿链扩展到 gold symbols |
| `equal` | 1.000 | 1.000 | 两方法一致 |
| `ppr_worse` | 0.500 | 0.167 | PPR 引入 hub 邻域噪声 |

这 3 个 fixture 验证了检索实现能产生有利、持平和不利结果，属于回归证据，
不是真实仓库上的效果估计。

## 失败和限制

- seaborn 两臂都在达到 60 步后产生空 patch，失败发生在验证前。
- pytest 的 PPR patch 可应用、test patch 可应用，但官方测试命令返回 1；bash
  run 通过。
- xarray 的 bash patch 可应用、test patch 可应用，但官方测试命令返回 1；PPR
  run 通过，但该次图工具返回 `no_seed`。
- 6 个任务是先前用 gold-file 覆盖条件筛出的便利样本，不能估计 SWE-bench
  Verified 总体通过率。
- 每任务每臂只有一个 run；不能把 6 次重复当作独立样本计算置信区间或 p 值。
- 工具采用率是 5/6。模型未调用工具时，不能事后把结果归因为 PPR。
- `no_seed` 仍会直接阻断 PPR：xarray 的 issue 文本包含目标行为词，但当前 seed
  识别没有建立起点。下一轮应优先改善语义实体链接和图覆盖率，而不是增加消融
  数量。
- 聚合文件保存每次 run 的结果、验证返回码、指标、trace hash，以及脱敏的逐次图
  工具事件（参数/输出 hash、schema、seed、截断和返回码）；完整原始远端 trace
  仍保存在 `lab` 的 WSL 临时目录，不属于仓库交付内容。

## 当前判断

MCP 传输和 Coding Agent 集成已经达到可展示程度。PPR 检索效果仍未达到可宣称
优于 bash 的程度；当前证据适合支持“系统已跑通、存在少量正反案例、`no_seed`
是下一瓶颈”，不适合支持效果声明。后续工作应服务于 MCP 产品化和真实 Agent
试用，优先解决语义 seed、图覆盖以及图结果对 Agent 决策的实际影响。
