# Code Graph Pilot 面试问答手册

日期：2026-12-01

这份手册用于介绍本项目时保持一致口径。核心原则是把“已经实现”“已经验证”和
“尚未证明”分开，不把一次描述性 Agent 实验包装成 PPR 优于其他方法的结论。

## 30 秒版本

> 我做了一个通过 MCP 接入 Coding Agent 的 PPR 代码图上下文检索系统。它从固定
> Git commit 构建 Python AST 异构图，利用 issue、traceback、测试名和异常名等
> 多源信息寻找 seed，再通过 one-hop 或 Personalized PageRank 把函数、测试和
> 异常上下文压缩到固定预算。系统运行在 mini-SWE-agent 和禁网 Docker 环境中，
> patch 由全新 SWE-bench 兼容容器独立验证。12 个新任务、三臂各一次的工程实验中，
> PPR 为 7/12，bash-only 和 one-hop 均为 6/12；24 个图臂全部实际调用 MCP 工具，
> 48 次调用无工具或格式错误。由于只有一个任务出现差异，且该任务没有命中最终
> patch 文件，我只把结果解释为工程可用性和初步信号。

## 3 分钟版本

项目经历过两次收束。早期是把已有 Code Knowledge Graph 原型继续扩成 Graph RAG；
后来依据 ADR 0006，改为固定模型、任务、权限和预算，研究“额外提供 PPR 图工具是否
改善 Python issue 修复”。最终目标进一步收束为一个可被外部 Coding Agent 接入的
MCP 服务，并配套固定离线消融、真实 Agent 试用和可复现实验边界。

实现的链条是：

```text
固定 Git checkout
-> AST 图快照
-> issue/query 实体与证据提取
-> seed 或 no_seed
-> one-hop / PPR
-> 文件聚合与源码预算
-> MCP stdio codegraph_context
-> mini-SWE-agent
-> patch
-> fresh Docker + SWE-bench 官方测试
```

系统只向模型暴露一个图工具 `codegraph_context(query)`。检索方法、图快照、源码根
目录和输出预算由 manifest 固定，模型不能切换方法。MCP server 在宿主机运行，
Agent 容器禁网，不挂载模型密钥、项目 `.env`、SSH key 或 Docker socket。

## 证据矩阵

| 能力或结论 | 状态 | 可引用证据 |
| --- | --- | --- |
| Gate A 单任务闭环 | 已验证 | 固定 patch 在全新容器中通过官方测试 |
| AST 图快照确定性 | 已验证 | 重复构建 hash 一致 |
| one-hop / PPR 离线查询 | 已验证 | 固定 11-query / 22-run 消融 |
| MCP stdio | 已验证 | initialize、`tools/list`、schema hash、真实工具调用 |
| 12 任务三臂真实 Agent 试用 | 已验证 | 36/36 run 完成，三臂各 12 个结果 |
| 图工具被 Agent 采用 | 已验证 | 图臂 24/24 调用，共 48 次，0 工具/格式错误 |
| PPR 优于 bash 或 one-hop | 未证明 | 只有一个任务出现差异，每臂仅一次 |
| 未预筛总体检索质量 | 未验证 | 当前离线集合有 gold-file 预筛 |
| 异常任务的普遍收益 | 未验证 | 4 个异常任务三臂均只通过 1/4 |
| 大规模/多模型泛化 | 未验证 | 固定 Qwen3.7 Flash，单模型描述性实验 |
| 增量索引与仓库持续更新 | 未实现 | 当前按固定 commit 生成只读快照 |
| 第三方 Agent MCP 接入 | 未验证，后续可选 | 仓库提供 `mcp-config.json` 模板；当前没有 Codex 或 Claude Code 实际调用证据 |

## 一、项目定位

### 1. 一句话介绍项目

> 一个面向 Python issue 修复的代码图检索系统，通过 MCP 把 PPR 上下文作为工具
> 提供给 Coding Agent，并用独立 Docker 验证评估真实任务完成情况。

### 2. 为什么做这个项目？

面试时不要只说“Graph RAG 很热”。更准确的理由是：

- Coding Agent 已经能用 `grep`、`sed` 和测试探索代码；
- 大仓库中真正难的是从 issue 快速找到相关函数、测试和异常链路；
- 图可以把 `CALLS`、`RAISES`、`HANDLES`、`TESTS` 等结构关系显式化；
- PPR 能在多 seed 情况下做带重启的邻域扩散；
- MCP 能把检索系统从自研 Agent 中解耦，作为外部工具复用。

### 3. 项目的主要使用者是谁？

当前是个人研究和求职展示。它不是已上线的 SaaS，也没有多租户、计费或网络 MCP
服务。交付目标是一个可复现工程样本。

### 4. 为什么没有继续做完整 SWE-bench 榜单？

当前目标是验证系统边界和工程可行性，不是发布算法排名。一次大规模榜单会放大模型
服务、Docker、镜像、成本和时间波动，且单个模型的一次运行仍不足以形成严格因果
结论。项目在完成 36-run 三臂试用和固定消融后停止扩展，转向交付和证据说明。

### 5. 你的核心贡献是什么？

复用了成熟 Agent 循环、MCP SDK、SWE-bench 任务和 Docker。自研部分主要是：

- Python AST 异构图快照；
- 多来源 seed 与 `no_seed` 语义；
- one-hop/PPR 排名、文件聚合和统一预算；
- MCP manifest、schema 校验和进程生命周期；
- 三臂 runner、轨迹归因、独立验证和结果审计。

## 二、为什么需要图与 PPR

### 6. 已有 `grep`，为什么还需要图检索？

`grep` 擅长词法匹配，不擅长回答“哪个函数调用了它”“异常在哪里被抛出或处理”
“哪个测试覆盖了这个行为”。图检索的价值假设是利用结构边减少跨文件探索，而不是
替代所有 shell 工具。当前证据只说明工具能接入并被使用，尚未证明图检索在大多数
任务上优于 grep。

### 7. 为什么不只做向量检索？

向量检索可以在任意文本上计算相似度，但 PPR 必须先把查询映射到图节点。若实体没有
节点或 seed 错误，PPR 无法启动或会沿错误邻域扩散。当前系统把 seed 质量视为核心
风险，显式返回 `no_seed`，不做无阈值 fallback。

### 8. 为什么使用 PPR，而不是普通 PageRank？

PPR 的 personalization 分布来自当前 issue 的 seed，排序更偏向与当前问题相关的
邻域。普通 PageRank 主要反映全图中心性，容易偏向 hub 文件。

### 9. PPR 的公式是什么？

固定图上的 personalized PageRank 可写为：

```text
r = alpha * P^T * r + (1 - alpha) * p
```

其中 `p` 是由 seed 分数归一化得到的 personalization 向量，`alpha` 是继续沿边传播
的概率。实现参数是 `alpha=0.85`、`max_iter=100`、`tol=1e-8`。

### 10. one-hop 基线是什么？

从 seed 出发，沿 `CALLS`、`TESTS`、`RAISES`、`HANDLES`、`IMPORTS`、
`INHERITS`、`BELONGS_TO`、`DEFINED_IN` 双向扩展一跳。seed 本身优先，同分按
`score desc, uid asc`，以保证确定性。

### 11. 当前有没有 BM25 或 LSP 基线？

没有。ADR 0006 把 BM25 列为可接受的 H1 基线，但当前冻结消融主要比较 one-hop 与
PPR。面试时要主动承认这个缺口：要证明 PPR 的必要性，下一步应加入未预筛任务上的
`rg`/BM25 和符号级 LSP 基线。

### 12. 边权如何设置？

当前是固定边权，例如 `CALLS=1.0`、`TESTS=0.9`、`RAISES=0.9`、
`INHERITS=0.8`、`HANDLES=0.6`、`BELONGS_TO=0.6`、`IMPORTS=0.3`、
`DEFINED_IN=0.1`。没有做查询相关动态边权或神经传播。

## 三、图、seed 与上下文

### 13. 图里有哪些节点？

当前 schema 包含 module、class、function、method、test、exception，以及无法解析
到仓库内的 external module/symbol。测试节点来自测试文件中的 `test_*` 函数；异常
节点既可以是本地异常类，也可以是外部命名异常。

### 14. 图里有哪些边？

主要边包括 `CALLS`、`IMPORTS`、`INHERITS`、`BELONGS_TO`、`DEFINED_IN`、
`TESTS`、`RAISES` 和 `HANDLES`。输入只做 AST 解析，不 import 或执行目标仓库。

### 15. 为什么不直接让 LLM 生成图？

LLM 建图会引入模型版本、幻觉和不可复现实验变量。当前目标需要确定性快照、稳定
hash 和可重放检索，因此先用 AST。语义摘要可以作为后续节点补充，但不能替代可验证
的结构边。

### 16. seed 从哪里来？

多来源证据包括反引号代码、snake_case、CamelCase、点分名称、文件路径、
traceback 文件行号、`path.py::test_name`、异常名，以及 snapshot 中源码 span 的
词面匹配。源码在参与 seed 前会校验文件 SHA-256。

### 17. seed 分数是概率吗？

不是。它们是相对融合分数，用于同一查询内排序和 PPR personalization，不宣称经过
校准。当前也没有 embedding/LLM 实体链接。

### 18. 什么是 `no_seed`？

查询没有建立任何可信 seed 时返回：

```json
{
  "seed_status": "no_seed",
  "nodes": []
}
```

它表示检索无法可靠启动，不是 MCP 故障。系统不会静默切到向量检索或放宽阈值，避免
把 fallback 效果误算成 PPR 效果。

### 19. 图检索最大的瓶颈是什么？

不是 PPR 矩阵计算，而是图与查询的覆盖和实体链接：

- issue 里的实体在图里没有节点；
- 一个词绑定到错误或过多节点；
- 测试和异常关系提取不完整；
- 返回了相关文件，但 Agent 没有采用。

### 20. 如何控制上下文预算？

默认 `max_nodes=12`、`max_lines=240`、`max_bytes=24000`。排序器先返回全量正分
节点，然后删除不可渲染节点、合并 span、按 `file_score = top1 + 0.25 * next_two`
聚合文件、在文件之间轮转选择代码块，最后应用行数和字节预算。

### 21. 为什么先做文件聚合再截断？

函数节点很多，直接截断容易被同一文件或大型类占满。先聚合并按文件轮转，能在相同
预算下提高跨文件覆盖率。该方法仍需在未预筛集合上验证是否稳定有效。

## 四、MCP 与权限边界

### 22. 为什么用 MCP？

它把检索服务的进程生命周期、工具描述、输入 schema 和调用边界标准化。项目不再把
图检索隐藏在自研 Agent 内部，外部支持 stdio MCP 的 Coding Agent 可以直接接入。

### 23. 为什么选 stdio，而不是 HTTP？

stdio 简单、无网络监听、天然随宿主进程启停，适合单机工具。代价是当前只支持单
manifest、单 server 进程，不提供网络 MCP、多租户和认证。

### 24. MCP 生命周期是什么？

```text
runner 启动 server
-> MCP initialize
-> tools/list
-> 校验只暴露 codegraph_context
-> 执行 tools/call
-> shutdown
```

初始化、schema 或关闭失败会使当前 run 失败，不会静默回退到进程内网关。

### 25. 模型能看到哪些参数？

只有一个：

```json
{
  "query": "string"
}
```

检索方法、snapshot、源码根目录、预算和 commit 都由 manifest 固定。模型不能通过
参数切换 one-hop 与 PPR，这保证实验臂可控。

### 26. MCP server 放在哪里？

在宿主机运行。Agent 容器保持 `--network none`，不挂载图快照、模型 API key、
项目 `.env`、SSH key 或 Docker socket。只有经过白名单化的工具 observation 返回
给模型。

### 27. MCP 返回错误会怎样？

`invalid_action`、`invalid_query`、`source_drift`、`path_escape`、
`retrieval_error`、预算超限和内部错误都有结构化类型。每次调用的 transport 和
schema hash 会进入轨迹，不能悄悄换方法。

### 28. 外部 Agent 为什么不需要图数据库？

当前快照是只读 JSON，检索器直接在内存中构建邻接表。不需要 Neo4j、网络端口或
数据库凭据。Neo4j 只属于历史原型和可选展示后端。

## 五、Agent Harness 与验证

### 29. 为什么使用 mini-SWE-agent？

它是成熟的轻量 Coding Agent 循环，能减少重写 shell、文件编辑和 patch 流程的风险。
项目把工作放在图工具、控制面、轨迹和验证上，而不是重造通用 Agent。

### 30. 为什么不用 LangGraph、SWEGemma 或 ADK？

LangGraph 旧原型不是通用 Coding Agent 循环；SWEGemma/ADK 更适合复现已有竞赛，
会给当前实验加入额外任务格式和工具变量。它们不是当前 MCP PPR 最小闭环的依赖。

### 31. Docker 隔离解决什么问题？

目标仓库代码、issue 和模型命令都视为不可信。Agent 在一次性容器中运行，默认无网络、
无宿主凭据、有限 CPU/内存/进程/时长，并且每个任务从固定 commit 开始。

### 32. 为什么 Agent 自己运行测试还不够？

模型可能修改测试、误读输出或留下不可重复状态。最终 patch 必须在全新验证容器中，
基于固定 base commit 应用 patch 和 test patch，再执行 SWE-bench 测试命令。Agent
自报通过不作为独立验证。

### 33. 如何处理镜像自带的脏工作树？

容器启动后校验 HEAD，再将 tracked worktree 归一化到 manifest commit，记录归一化
前后摘要和差异 hash。Sphinx 的官方 gold/test patch 曾在新容器中验证为 `1 passed`。

### 34. 三臂如何保证公平？

| arm | 模型可见工具 | 内部方法 |
| --- | --- | --- |
| `bash_only` | `bash` | 无图 |
| `mcp_one_hop` | `bash + codegraph_context` | one-hop |
| `mcp_ppr` | `bash + codegraph_context` | PPR |

one-hop 与 PPR 使用相同工具名、description、参数 schema、快照、预算、renderer
和验证契约。模型、任务、镜像、提示和步数也固定。工具是否实际被调用仍由模型决定。

### 35. 如何统计工具采用？

每个图臂记录调用次数、错误、首次调用轮次、首次 patch 写入轮次、返回文件、返回
节点类型、patch 文件和 hit files。当前 24 个图臂全部调用，共 48 次，工具错误 0，
格式错误 0；可判定调用都在首次 patch 写入之前。

## 六、实验与结果

### 36. 当前真实 Agent 实验是什么？

12 个此前未参与当前 8-run 的任务：

- 8 个 random；
- 4 个 issue 含 traceback 或异常处理语义的 exception 任务；
- `bash_only`、`mcp_one_hop`、`mcp_ppr` 各一次；
- 共 36 个 run；
- 每臂每任务只运行一次。

### 37. 当前结果是多少？

| 臂 | PASS | 通过率 | 失败结构 |
| --- | ---: | ---: | --- |
| `bash_only` | 6/12 | 50.0% | 5 验证失败，1 空 patch |
| `mcp_one_hop` | 6/12 | 50.0% | 5 验证失败，1 空 patch |
| `mcp_ppr` | 7/12 | 58.3% | 4 验证失败，1 空 patch |

完整证据见
[`three-arm-new12-results.md`](three-arm-new12-results.md) 和
[`three_arm_new12_typed_v2_20261201.json`](../../benchmarks/results/three_arm_new12_typed_v2_20261201.json)。

### 38. 为什么不能直接说 PPR 更好？

12 个任务中有 11 个三臂结果完全一致：6 个全通过，5 个全失败。唯一差异是
`django__django-15161`，只有 PPR 通过。每臂只有一次，没有方差估计，也没有统计
显著性。一个任务差异最多是初步信号。

### 39. 唯一差异能否归因给 PPR？

不能。该任务在 PPR 下虽然通过，但 `context_hit=false`，返回文件没有包含最终修改的
`django/db/models/expressions.py`。PPR 返回了测试上下文，但 trace 还没有证明
Agent 依据哪条上下文完成修改。也可能来自模型随机性或后续 bash 探索。

### 40. exception 任务表现如何？

4 个 exception 任务上三臂都只通过 1/4，结果一致。当前数据没有显示 typed exception
节点带来端到端收益。异常节点已实现，但异常任务覆盖和机制证据仍不足。

### 41. 离线消融结果是什么？

固定集合为 6 条 issue + 5 条真实 Agent 轨迹查询：

- issue 层：one-hop File F1 `0.544`，PPR `0.689`；
- trace 层：one-hop File F1 `0.400`，PPR `0.293`；
- issue 层 PPR 更好、持平、更差为 3/3/0；
- trace 层为 1/2/2。

两个层面方向不一致，而且任务集合按 gold-file 可达性预筛过。它只能作为内部回归，
不能估计 SWE-bench 总体表现。

### 42. 为什么 PPR 的 context hit 反而比 one-hop 少？

当前 12 次 PPR 中 5 次命中最终 patch 文件，one-hop 为 8 次。这说明 PPR 扩展到更多
邻域时可能引入噪声，也说明图覆盖与查询绑定仍是瓶颈。不能只看通过数上涨就忽略
检索质量。

### 43. 工具采用高是否说明工具有用？

采用率证明 Agent 能发现、调用并解析 MCP 工具，也证明进程和 schema 正常工作。
它不证明返回内容提高了成功率。还需要检查返回内容是否进入后续读取、推理和 patch。

### 44. 失败主要是什么？

36 个 run 中有 17 个失败：

- 14 个 patch 可应用但官方验证返回 1；
- 3 个 Agent 没有产生 patch。

这不是简单的工具调用失败。图臂工具错误和格式错误都是 0，核心问题仍是任务解决能力、
长链路决策和检索内容是否被有效使用。

### 45. 为什么每臂只跑一次？

这一轮是工程验证和描述性试用，目标是检查三臂协议、MCP 采用、结果收集和失败模式。
每臂一次足以暴露系统是否跑通，但不能估计模型方差。重复运行应集中在有信息量的
差异任务或异常任务子集，而不是无差别扩成更大矩阵。

### 46. 样本是怎么选的？

排除 Gate A、Task 16 和旧三臂已用任务后，rank 规则固定；random 任务限制在冻结
SWE-bench test-command contract 内，再增加 4 个 issue 含 traceback 或 gold patch
增加 `raise`/`except` 的异常任务。最终 12 个任务和 selection 记录在协议中。

## 七、安全、失败与边界

### 47. 最大的工程难点是什么？

不是 PPR 实现，而是保证实验变量可控：

- 固定模型、镜像、commit、提示和预算；
- 宿主 MCP 与禁网容器之间的工具路由；
- patch 的独立验证；
- 轨迹字段能区分 no_seed、工具错误、空 patch 和测试失败；
- 基础设施中断后不污染分母或伪造完成结果。

### 48. 遇到过哪些真实失败？

包括 WSL/Docker 生命周期中断、SSH 断线、磁盘空间耗尽、镜像自带 tracked 改动、
验证凭据传递错误、长任务 pending，以及一次运行文件被基础设施中断破坏。处理方式是
保留失败证据、修复启动和验证边界，并把不稳定环境排除出新的可审计实验。

### 49. 如何防止 Secret 泄漏？

模型密钥只在沙箱外代理；Agent 容器不挂载 `.env`、SSH key、Docker socket；MCP
client 只继承白名单环境变量；observation 有字节预算和路径校验；结果审计检查
Secret 泄漏和遗留容器。

### 50. 项目最容易受到什么质疑？

最合理的质疑不是“MCP 能不能跑”，而是：

- 图检索相对 BM25、LSP、grep 的必要性；
- seed 覆盖与错误关联；
- 检索命中是否被 Agent 真正使用；
- 小样本每臂一次无法证明效果；
- 项目是否在通用 Agent 基础设施上重复造轮子。

回答时应给出当前证据边界，并说明下一步如何验证，而不是用“Graph RAG”概念替代
实验结论。

### 51. 为什么没有直接采用大而全的 Agent 平台？

当前实验只需要固定 bash、图工具、patch 和验证闭环。OpenHands 等平台能力更完整，
但会扩大运行面，使 MCP 工具增量难以归因。只有在多工作区、服务化或 UI 成为主问题
时，才值得单独立项评估。

### 52. 如果重做，会优先改什么？

1. 先做未预筛的检索评测，加入 BM25/LSP 基线；
2. 量化 seed coverage、歧义 seed、`no_seed` 和 node-type 覆盖；
3. 把“返回内容 -> 后续 bash -> patch”的轨迹证据做完整；
4. 只对差异任务和异常任务做少量重复；
5. 最后再考虑函数摘要、语义实体链接和增量索引。

## 八、复现与交付

### 53. 如何快速验证 MCP？

```bash
./scripts/mcp_demo.sh
```

成功必须看到：

```text
status: validated-mcp
transport: mcp-stdio
mcp_version: 2.3.0
MCP_DEMO_OK
```

### 54. 如何为一个真实仓库生成服务？

```bash
uv run --frozen codegraph-agent prepare-mcp \
  --repo-root /absolute/path/to/clean-checkout \
  --repo-url https://github.com/example/project.git \
  --commit <40-character-commit> \
  --method ppr \
  --output-dir /absolute/path/to/codegraph-service
```

然后：

```bash
uv run --frozen codegraph-agent validate-mcp \
  --manifest /absolute/path/to/codegraph-service/service.yaml
```

把生成的 `mcp-config.json` 合并到支持 stdio MCP 的 Agent 配置。

### 55. 第三方 Agent 已经接入验证了吗？

没有。当前已验证的是项目内 MCP client、stdio initialize、`tools/list`、schema
一致性，以及 mini-SWE-agent 在真实任务中的图工具调用。仓库能生成可供外部 stdio
MCP 客户端使用的配置，但 Codex、Claude Code 或其他第三方 Agent 的实际握手和调用
仍未验证。这是一个明确的后续可选项，不能在简历或面试中表述成已完成。

### 56. 交付的停止线是什么？

能给出：

1. 一个可访问的 repo 链接；
2. 一页结果表和明确证据边界；
3. 一个可运行的 MCP 演示；

就停止继续扩功能或跑批次，转入简历和投递。后续改进必须由面试反馈或明确研究问题
驱动。

项目仓库：
[`https://github.com/kuangxiaoc/code-graph-pilot`](https://github.com/kuangxiaoc/code-graph-pilot)。
