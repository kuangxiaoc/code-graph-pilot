# SPEC: Gate B 图上下文工具

- 状态: B1-B3 已完成；B4 24-run 探索性执行与结果审计已完成，完整 B4 条件仍未满足
- 日期: 2026-11-29
- 上位决策: `docs/decisions/0006-sandbox-coding-agent-harness.md`
- 工具边界: `docs/decisions/0008-mcp-graph-context-transport.md`
- 目标: 在固定 Coding Agent、任务和执行边界下，验证图上下文工具的接口、公平性、
  可观测性和探索性系统效果。

## 非目标

- 不用 B3 单任务 smoke 声称 PPR 有统计收益；
- 不运行完整 SWE-bench 榜单；
- 不比较多个模型；
- 不引入 LangGraph、SWEGemma 或 ADK 竞赛栈；
- 不让模型自行选择检索算法；
- 不把离线上下文指标当作 issue 完成率。

## 研究问题

### H1: 检索方法

固定候选图、issue、种子、源码 span、排序预算和文本渲染时，PPR 相对 one-hop 是否
提高 gold file/symbol coverage，或提高 precision/F1？

H1 的机制证据来自离线 fixture 和 ContextBench 类数据。它不等于端到端任务收益。

### H2: 系统工具

固定模型、任务、容器、提示、步数、成本和输出预算时，增加
`codegraph_context(method=ppr)` 是否提高真实 Python issue 的独立验证通过率，或
降低耗时和成本？

H2 以官方测试的独立验证通过与否为主要终点。

## 实验臂

| arm | 模型可见工具 | 内部方法 | 用途 |
| --- | --- | --- | --- |
| `bash_only` | `bash` | 无 | H2 无图工具基线 |
| `one_hop` | `bash` + `codegraph_context` | `one_hop` | H1 同槽位基线 |
| `ppr` | `bash` + `codegraph_context` | `ppr` | H1 实验组，也是 H2 工具实验组 |

对 H1，`one_hop` 与 `ppr` 之间只允许内部方法不同。对 H2，正式结论比较
`bash_only` 与 `ppr`。不得交换或混用这两种比较。

## 固定输入

每次运行必须固定并记录：

- SWE-bench task id、repo URL、base commit、issue hash；
- Agent 镜像 digest 和 `mini-SWE-agent==2.4.6`；
- 模型精确快照、推理参数和服务 base URL；
- manifest、实验臂、系统/用户提示 hash 和工具 description hash；
- 图快照路径、`snapshot_sha256`、schema version；
- `max_nodes=12`、`max_lines=240`、`max_bytes=24000`；
- 最大步数、成本、CPU、内存、进程数、命令超时和总超时；
- 独立验证镜像、test patch hash 和测试命令。

base commit、镜像、模型快照、任务或工具发生变化时必须生成新 `run_id`。

## 工具协议

模型可见参数只有 `query: string`。运行清单固定 `method` 和快照，模型不能查询
其他 commit、路径或预算。

单次响应最多 8 个工具调用，每个 run 最多 64 次图查询，query 最多 16,000 UTF-8
字节。图 observation 完整传递 24,000 字节预算内的结果；bash observation 保持
mini-SWE-agent 原有限制。

成功 observation：

```json
{
  "method": "one_hop | ppr",
  "seed_status": "matched | no_seed",
  "query_sha256": "<64 hex>",
  "nodes": [
    {
      "uid": "module:qualname",
      "kind": "function",
      "file": "relative/path.py",
      "symbol": "Class.method",
      "score": 0.0,
      "start_line": 1,
      "end_line": 10,
      "snippet": "..."
    }
  ],
  "truncated": false,
  "output_bytes": 0,
  "estimated_tokens": 0
}
```

工具错误包括 `invalid_action`、`invalid_query`、`source_drift`、
`path_escape`、`retrieval_error`、`graph_call_budget_exceeded` 和
`internal_error`。错误作为 observation 返回，单次工具失败不能直接伪装成 Agent
的最终结论。

## 检索契约

图快照 schema v2 包含 `module`、`class`、`function`、`method`、`test` 和
`exception` 节点。异常节点可以代表本地异常类或外部命名异常；渲染只输出有源码
span 的本地节点，外部异常节点用于连接 `RAISES` 和 `HANDLES` 路径。

### 种子

种子证据合并以下来源：反引号代码、snake_case、CamelCase、点分名称、完整相对
文件路径、traceback 文件行号、`path.py::test_name`、异常类型，以及快照内源码
span 的词面匹配。源码 span 在使用前校验文件 SHA-256。

各来源分数是相对融合分数，不是校准概率。精确标识符优先于文件、测试、异常和
词面证据；同名节点全部保留。没有任何可信证据时返回 `no_seed`，不做无阈值
fallback，也不静默切换方法。

### one-hop

从种子开始，沿 `CALLS`、`TESTS`、`RAISES`、`HANDLES`、`IMPORTS`、
`INHERITS`、`BELONGS_TO`、`DEFINED_IN` 双向扩展一跳。种子优先；同分按
`score desc, uid asc`。

### PPR

固定参数：

```text
alpha=0.85
max_iter=100
tol=1e-8
```

边权倍数：

```text
CALLS=1.0, TESTS=0.9, RAISES=0.9, INHERITS=0.8, HANDLES=0.6,
BELONGS_TO=0.6, IMPORTS=0.3, DEFINED_IN=0.1
```

多 seed 的 personalization 按种子分数归一化。排序按 `score desc, uid asc`。
重复查询必须产生相同排序和相同 UTF-8 bytes。

### 渲染

两种方法共用路径校验、文件 hash 校验、源码 span、行数/字节截断和 token 估算。
只允许快照 `files` 中的相对 Python 路径，解析后必须位于绑定仓库根目录内。

ranker 必须返回全量正分节点，不能先截断到 `max_nodes`。预算执行前依次完成：

1. 删除 external 和不可渲染节点；
2. 合并相同 span，容器节点让其子节点；
3. 计算 `file_score = top1 + 0.25 * next_two`；
4. 最多保留 4 个文件，且文件分数不得低于 top1 的 30%；
5. 在文件之间轮转选择代码块。

`max_nodes` 在聚合后表示最大代码块数。所有候选都因行数或字节预算未渲染时，
`truncated=true`。

## 预注册终点

### 主要终点

- H1 离线：相同预算下的 file/symbol coverage 与 precision；同时报告 F1。
- H2 任务：独立验证环境中的官方测试是否通过，即 `verification_passed` 布尔值。

### 次要终点

- Agent 步数；
- wall time；
- 模型调用次数和 token；
- bash 与图工具调用次数；
- 图 observation 输出字节与估计 token；
- patch SHA-256；
- `no_seed`、工具错误和截断次数。

## 分母与失败处理

以下结果均保留在预注册分母：

- `no_seed`；
- 工具错误或格式错误；
- 没有生成 patch；
- patch 无法应用；
- 官方验证失败；
- 达到步数、时间或成本上限。

不得因结果不利、模型未调用图工具或测试失败而事后替换任务。基础设施错误必须保留
原始记录；若允许重跑，其规则须在 B4 启动前冻结，旧 run 不删除。

## 样本与解释边界

- B1 只验证离线图与检索实现；
- B3 只在 `psf__requests-5414` 各跑一次三个臂，用于接口 smoke；
- B3 不计算效果量，不声称任何算法更好；
- B4 默认 6 个任务，属于探索性 pilot；
- 少于 8 个任务不得做显著性声明或推广到 SWE-bench 总体；
- B4 的样本、重复次数、总预算和停止规则必须由用户单独批准。

## 阶段门

### B1: 离线检索

- 图快照重复构建 hash 一致；
- 语法错误进入残差；
- 两种方法 schema、预算、渲染和排序确定性一致；
- benchmark 同时包含 PPR 有利、持平和不利案例。

### B2: MCP 工具

- 三臂工具列表可机械区分；
- 图调用由宿主机 MCP stdio client/server 执行，容器仍无网络、凭据和宿主挂载；
- 混合 bash/图调用和错误 observation 有轨迹；
- Gate A 回归测试仍通过。

当前证据：Gate A 回归为 `42 passed`；人工 mock 验证了混合双调用、未知工具和坏
JSON；三臂 dry-run 均保持 `--network none`，图工具契约 hash 为
`d637cf54aeaca1b96493eb75079b2f19f7c70e9f24edcc69aed680241079df45`。

### B3: 单任务 smoke

- 三个臂只改变规定字段；
- 每个臂完成一次可审计 run；
- 图工具失败路径可观察；
- 不报告 PPR 优劣。

当前证据：`bash_only`、`one_hop`、`ppr` 在 `psf__requests-5414` 各完成一次
真实运行，完整记录见
[`benchmarks/results/gate_b_smoke.json`](../../benchmarks/results/gate_b_smoke.json)。

| arm | steps | wall time | bash calls | graph calls | graph bytes | 独立验证 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `bash_only` | 45 | 111.185s | 43 | 0 | 0 | `7 passed` |
| `one_hop` | 57 | 170.588s | 54 | 2 | 21,255 | `7 passed` |
| `ppr` | 49 | 112.670s | 47 | 1 | 10,777 | `7 passed` |

三个运行均满足 `secret_leak_detected=false`，独立验证容器中的 patch apply、
test patch apply 和测试命令返回码均为 0，且没有遗留 Agent 或验证容器。
`bash_only` 未发生图调用；`one_hop`/`ppr` 均由模型实际选择图工具，所有调用的
`seed_status=matched` 且无图错误，observation 未包含 `.env`、模型凭据或宿主源码路径。
错误 observation 路径由 B2 协议检查覆盖，本次 live smoke 没有触发图工具错误。
这些单次结果只证明接口、轨迹和独立验证链路可用，不能用于判断 PPR 优劣。

### B4: 预注册 pilot

- 任务、重复次数、随机顺序、预算和 kill criteria 已冻结；
- 所有预注册 run 出现在主表；
- 不利、持平、失败和工具未使用案例全部报告；
- 用户审阅后再决定扩大、调整或停止 PPR 路线。

当前证据：6 个任务、6 个仓库、`one_hop`/`ppr` 两臂、每臂 2 次，共 24 个 run
已全部保留。独立验证通过 15 个、验证失败 5 个、验证前失败 4 个；24 份 artifacts
的 manifest hash、patch 一致性、token usage 和安全字段已审计。完整逐 run 结果见
[`gate-b-results.md`](../knowledge/gate-b-results.md)。

本轮没有 `bash_only`，不能形成正式 H2 的图工具相对纯 bash 增量结论。pilot 在主
模型运行前尚未纳入 Git，最终选择没有可重跑的选择脚本，且没有预注册量化 kill
criteria；这些缺口不能被事后补写为冻结证据。`$24` 是 24 × `$1` 的配置上限，
供应商没有返回实际账单。少于 8 个任务的限制仍然有效。

### Task 16: 八任务真实 Agent 配对试用

Task 16 在任何模型运行前提交并推送了 8 个任务、两臂各 1 次、共 16 个 run 的冻结
协议。16 个 run 均保留了结果记录；其中 14 个有完整独立验证，Sphinx 两臂因 Agent
创建前的环境检查失败而没有验证执行记录。`bash_only` 通过 4/8，`mcp_ppr` 通过
3/8。任务配对为 MCP 独赢 1、bash 独赢 2、双方都过 2、双方都未过 3。

PPR 的 8 个 run 都启动了 MCP stdio server，其中 6 个实际调用了图工具；10 次图调用
全部记录 `transport=mcp-stdio`，seed 全部为 `matched`，无带 `error_type` 的图
错误。Sphinx 两臂都在镜像 clean-worktree 检查处失败，因此该配对不提供 Agent
行为证据。其余 14 个 run 都生成了 patch，patch 和 test patch 均可应用；其中 7 个
通过官方测试，7 个返回 1。

完整逐 run 数据、token、步骤和安全检查见
[`task16-agent-trial-results.md`](../knowledge/task16-agent-trial-results.md)。8 个
任务仍是固定便利样本，只支持描述性配对结论，不支持统计显著性、SWE-bench 总体
通过率或 PPR 效果声明。

### Task 17: 三臂扩展前的 Harness 加固

Sphinx 镜像在固定 base commit 的 `setup.py` 和 `tox.ini` 上带 tracked 改动。
Agent 与验证容器启动时先校验 HEAD，再将 tracked worktree 归一化到该 commit；
运行产物记录归一化前后的状态和差异 SHA-256。无模型复核应用官方 gold patch 与
test patch 后得到 `1 passed`。

Agent 创建前失败时，`verification.json` 不再为空，而是写入
`status=not_run`、失败阶段和失败原因。检索输出中的 `truncated` 只表示最终选择集
受到渲染预算或去重影响，不再把“全量排名候选多于展示节点”误报为截断。Task 16
已有的 `truncated=true` 保留为旧实现原始记录，不回写。

这些修正完成后，才允许冻结下一阶段的三臂矩阵。Task 16 的 8 个任务继续作为回归
集，不用于新阶段的总体效果结论。

## 安全不变量

- Agent 容器使用 `--network none`；
- 不挂载 Docker socket、SSH key、项目 `.env`、模型密钥或图数据库凭据；
- MCP server 由宿主机运行器启动，图快照和检索实现不进入 Agent 容器；
- 图快照和查询预算不暴露给容器；
- 目标仓库代码只做 AST 解析，不 import 或执行；
- 路径越界、快照 hash 不匹配或源码漂移时拒绝输出；
- 最终 patch 仍由全新验证容器运行官方测试。
