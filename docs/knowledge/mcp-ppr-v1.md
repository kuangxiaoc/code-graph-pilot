# MCP PPR v1 交付证据

日期：2026-11-30

本轮交付把项目从单个内部实验推进到可被外部 Coding Agent 接入的 MCP 服务，并用
固定真实的 issue 集合比较同一图上的 `one_hop` 与 `ppr`。结果只用于内部回归和
失败定位。

Task 16 随后完成了 8 个任务、`bash_only`/`mcp_ppr` 两臂各 1 次的冻结真实 Agent
试用。16 个预定 run 均保留：bash 通过 4/8，MCP PPR 通过 3/8；配对为 MCP 独赢
1、bash 独赢 2、双方都过 2、双方都未过 3。PPR 的 8 个 run 中有 6 个实际调用了
图工具，10 次调用全部走 MCP stdio、seed 全部为 `matched`，无图错误或 Secret
泄漏。该结果不支持把 PPR 描述为优于 bash。完整证据见
[`task16-agent-trial-results.md`](task16-agent-trial-results.md)。

## 外部 MCP 接入

`codegraph-agent prepare-mcp` 从干净 Git checkout 生成：

- `snapshot.json`；
- `service.yaml`；
- `mcp-config.json`；
- `prepare-result.json`。

`codegraph-agent validate-mcp` 完成 MCP stdio initialize、`tools/list` 和共享
schema 校验。临时小仓库实测结果：

```text
prepare status: prepared
validate status: validated-mcp
transport: mcp-stdio
mcp version: 2.3.0
tool name: codegraph_context
```

实际 `codegraph_context(query="`validate_name`")` 调用通过 MCP 返回
`seed_status=matched`，目标文件为 `demo/core.py`。

同一分支在实验室 WSL 的 fresh clone 中重新安装依赖后，现有测试为 `42 passed`；
另一个全新临时 Git 仓库完成 `prepare-mcp` 和 `validate-mcp`，得到：

```text
prepared validated-mcp mcp-stdio 2.3.0
```

## 检索改进

图节点和边种类未改变。检索链现在使用：

1. 精确标识符、限定名、文件路径和 traceback 行号；
2. 测试名和异常类型；
3. 快照内源码 span 的词面证据，使用文件 SHA-256 校验；
4. 相对融合 seed 分数；
5. one-hop/PPR 全量正分排名；
6. span 去重、文件聚合，再执行 `max_nodes` 预算。

词面 seed 只称为相对分数，不声明为校准概率。

## 真实离线消融

权威机器可读结果：
[`real_offline_ablation.json`](../../benchmarks/results/real_offline_ablation.json)

命令：

```bash
.venv/bin/python -m benchmarks.real_offline_ablation \
  --protocol benchmarks/real_offline/protocol.json \
  --output benchmarks/results/real_offline_ablation.json
```

固定集合包含 6 条完整 issue 和 5 条 MCP 试用中实际发生的 Agent 轨迹查询。两种
方法使用同一 snapshot、seed、预算和 renderer，共 11-query / 22-run。

Task 17 修正 `truncated` 口径后，在 clean commit `e729f0c` 上重新生成了该结果文件；
全部检索指标不变，22 个 case 中有 10 个 `truncated=false`、12 个为 true。结果文件
SHA-256 为
`394b8046bac73af487017421b1fc915690f8bc64530f101612f73a2d575cb65e`。

| 层级 | 方法 | File Recall | File Precision | File F1 | File MRR | no_seed |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| issue | `one_hop` | 1.000 | 0.417 | 0.544 | 0.917 | 0/6 |
| issue | `ppr` | 1.000 | 0.583 | 0.689 | 0.792 | 0/6 |
| trace | `one_hop` | 1.000 | 0.250 | 0.400 | 0.900 | 0/5 |
| trace | `ppr` | 0.600 | 0.200 | 0.293 | 0.500 | 0/5 |

issue 层 PPR 相对 one-hop：F1 `+0.144`、Precision `+0.167`、MRR `-0.125`，
逐题结果为 PPR 更好 3、持平 3、更差 0。trace 层 PPR 相对 one-hop：F1
`-0.107`、Recall `-0.400`、MRR `-0.400`，逐题为 PPR 更好 1、持平 2、更差 2。
两组结果方向不一致，不能合并成稳定的效果声明。

这六个任务此前因 one-hop 和 PPR 都能返回 gold file 而入选，因此该集合存在上游
筛选偏差。上表不能估计 SWE-bench 总体表现，不能计算显著性，也不能单独支持
“PPR 更好”的对外声明。

## 轨迹查询来源

12-run MCP 试用中的五次图调用在
`benchmarks/results/mcp_agent_trial.json` 中保留了参数 hash。原始 query 文本已从
本机 Codex rollout 日志恢复；五条文本均满足
`sha256(query.encode("utf-8")) == argument_sha256`，现已作为 inline query 固定在
协议中。seaborn 的 PPR run 没有调用图工具，因此没有可恢复的 trace query。

## 解释边界

- 合成 fixture 仍包含 PPR 更好、持平和更差的场景；
- xarray 的 `no_seed` trace query 在当前 seed 实现下返回 `matched`；
- trace 层记录的是 Agent 在看过任务后生成的查询，且只覆盖实际调用图工具的五次
  run；它不衡量工具采用率，也不替代独立测试通过率；
- 检索改进仍需要新的、未按 gold-file 结果预筛的离线集合；
- 真实 Agent 效果必须由新的预注册配对试验验证，离线结果不能替代独立测试通过率。
