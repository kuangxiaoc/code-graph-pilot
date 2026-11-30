# MCP PPR v1 交付证据

日期：2026-11-30

本轮交付把项目从单个内部实验推进到可被外部 Coding Agent 接入的 MCP 服务，并用
固定真实的 issue 集合比较同一图上的 `one_hop` 与 `ppr`。结果只用于内部回归和
失败定位。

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

固定集合为 Gate B pilot 中保留的六个真实 issue。两种方法使用同一 snapshot、
seed、预算和 renderer，共 6-query / 12-run。

| 方法 | File Recall | File Precision | File F1 | File MRR | no_seed |
| --- | ---: | ---: | ---: | ---: | ---: |
| `one_hop` | 1.000 | 0.417 | 0.544 | 0.917 | 0/6 |
| `ppr` | 1.000 | 0.583 | 0.689 | 0.792 | 0/6 |

PPR 相对 one-hop：F1 `+0.144`、Precision `+0.167`、MRR `-0.125`。逐题结果为
PPR 更好 3、持平 3、更差 0。

这六个任务此前因 one-hop 和 PPR 都能返回 gold file 而入选，因此该集合存在上游
筛选偏差。上表不能估计 SWE-bench 总体表现，不能计算显著性，也不能单独支持
“PPR 更好”的对外声明。

## 未完成输入

12-run MCP 试用中的五次图调用只保留了脱敏参数 hash，原始 query 文本不在仓库或
当前主机。协议把五条事件固定列为延期项；脚本不会根据 hash 猜测查询，也不允许
临时改写文本。恢复原始 trace 后，应逐条校验
`sha256(query.encode("utf-8")) == argument_sha256`，再加入同一协议。

## 解释边界

- 合成 fixture 仍包含 PPR 更好、持平和更差的场景；
- xarray 的 `no_seed` trace query 在当前 seed 实现下返回 `matched`；
- 检索改进仍需要新的、未按 gold-file 结果预筛的离线集合；
- 真实 Agent 效果必须由新的预注册配对试验验证，离线结果不能替代独立测试通过率。
