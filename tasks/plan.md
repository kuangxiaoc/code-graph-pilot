# Implementation Plan: Gate B 检索工具纵向切片

## Overview

Gate A 已经证明固定的 Coding Agent 可以在禁网 Docker 容器内生成 patch，并由全新
容器完成独立验证。Gate B 只增加一个受控变量：Agent 是否拥有
`codegraph_context`，以及该工具内部返回一跳上下文还是 PPR 上下文。

本计划先完成离线图检索、宿主机工具适配和三组单任务 smoke，再进入需要预算批准
的预注册小样本配对试跑。Gate B 的目的在于验证接口、公平性和可观测性，不用小样本
证明 PPR 的统计收益。

## Architecture Decisions

### 1. `codegraph_context` 作为宿主机模型工具接入

`mini-SWE-agent==2.4.6` 的 `LitellmModel` 把模型工具硬编码为只有一个 `bash`，
默认 `DefaultAgent.execute_actions()` 也把所有 action 都交给容器。实现将新增一个
很薄的适配层：

- 模型同时获得 `bash` 和可选的 `codegraph_context` schema；
- `bash` 继续交给 `DockerEnvironment`；
- `codegraph_context` 由宿主机 `GraphContextGateway` 执行；
- 工具结果仍以标准 `tool_call_id` observation 回到模型；
- Agent 容器继续保持 `--network none`，不挂载 Docker socket、`.env`、Neo4j
  凭据或宿主机目录。

选择该方案的原因：它不要求开放容器的任意网络，也不需要把图数据库凭据放进容器
或 sidecar；同时能保留模型原生 Function Calling。

### 2. 三个实验臂共享同一工具槽位

首个 smoke 使用三个臂：

| arm | 模型可见工具 | 内部方法 | 目的 |
| --- | --- | --- | --- |
| `bash_only` | `bash` | 无 | H2 的无图工具基线 |
| `one_hop` | `bash` + `codegraph_context` | `one_hop` | 同一工具槽位的一跳基线 |
| `ppr` | `bash` + `codegraph_context` | `ppr` | H1 的实验组 |

`one_hop` 与 `ppr` 使用完全相同的工具名称、description、参数 schema、候选图、
排序预算、源码 span 上限和 observation template。方法只由运行清单固定，不由模型
根据问题自由选择。

### 3. 使用确定性内存图快照

旧原型有 AST 图模型和 Neo4j 查询，但没有 PPR 实现。Gate B 从旧原型只迁移必要的
`CodeAnalyzer`、`resolve_graph` 和 uid 图语义，导出只读 JSON 图快照，由宿主机工具
查询。这样做可以：

- 删除 Agent 对 Neo4j 网络和凭据的依赖；
- 在 CI 中离线、确定性地测试 one-hop 和 PPR；
- 把图快照绑定到 repo URL、base commit 和 SHA-256；
- 将 Neo4j 保留为后续展示或大规模后端，不让它成为首轮实验变量。

PPR 使用固定参数：`alpha=0.85`、`max_iter=100`、`tol=1e-8`。排序按
`score desc, uid asc` 决定平局顺序。

### 4. issue 到种子只使用确定性词法提取

种子候选来自 issue 中的反引号代码、snake_case、CamelCase、点分限定名和完整
文件路径。提取器按规则匹配图节点，不额外调用 LLM。无匹配时返回明确的
`no_seed` 状态；不能静默改走语义检索。

### 5. 两种方法输出同一个 schema

每次查询统一返回：

```json
{
  "method": "one_hop | ppr",
  "seed_status": "matched | no_seed",
  "query_sha256": "...",
  "nodes": [
    {
      "uid": "...",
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

两种方法使用同一输出预算，默认 `max_nodes=12`、`max_lines=240`、
`max_bytes=24000`。超出预算时按排序截断，并设置 `truncated=true`。

### 6. Gate B 与正式实验分开

- Gate B1：离线 fixture 验证图快照、one-hop、PPR 和输出预算。
- Gate B2：mock 验证双工具协议、路由、日志和隔离。
- Gate B3：在固定的 `psf__requests-5414` 上各跑一次三个臂，只验证工具槽位。
- Gate B4：冻结 6 个任务后执行正式小样本配对试跑；具体预算必须经用户批准。

Gate B3 的样本量不用于推断 PPR 效果。

## Task List

### Phase 1: Contract and Offline Retrieval

## Task 1: 冻结 Gate B 实验协议

**Description:** 新建 Gate B spec 和工具边界 ADR，明确 H1/H2、三个实验臂、
PPR 参数、种子规则、输出预算、任务纳入规则、主要终点和失败处理。

**Acceptance criteria:**

- [x] H1（one-hop 对 PPR）和 H2（无图工具对 PPR 工具）分别表述。
- [x] `bash_only`、`one_hop`、`ppr` 的可用工具和共同预算被固定。
- [x] 预注册主终点：独立验证通过与否；次终点：步数、耗时、模型调用、工具调用、
      输出字节、估计 token、patch hash。
- [x] `no_seed`、工具错误、格式错误和验证失败均保留在分母中。
- [x] 少于 8 个任务的试跑明确标记为探索性，不做显著性声明。

**Verification:**

- [x] `git diff --check`
- [x] ADR 0006、Gate B spec 和 `tasks/todo.md` 的臂定义一致。
- [x] 人工审查后才能进入 Task 2。

**Dependencies:** None

**Files likely touched:**

- `docs/decisions/0007-graph-context-tool-boundary.md`
- `docs/specs/SPEC-gate-b-retrieval.md`
- `README.md`

**Estimated scope:** S

## Task 2: 迁移最小 AST 图快照

**Description:** 从归档原型迁移 Gate B 所需的 Python AST 图模型，输出带
repo/commit/hash 的确定性 JSON 快照；不迁移 LangGraph、Neo4j loader、UI 或
增量缓存。

**Acceptance criteria:**

- [x] 节点键使用 `module:qualname`，同一输入两次构建的快照 SHA-256 相同。
- [x] `CALLS`、`IMPORTS`、`INHERITS`、`BELONGS_TO` 和 `DEFINED_IN` 均有 fixture。
- [x] 语法错误文件进入残差列表，不静默消失。
- [x] 解析器不 import 或执行目标仓库代码。

**Verification:**

- [x] `uv run pytest tests/test_graph_index.py -q`
- [x] 对同一 fixture 连续构建两次并比较 hash。

**Dependencies:** Task 1

**Files likely touched:**

- `src/codegraph_agent/graph_index.py`
- `tests/test_graph_index.py`
- `tests/fixtures/gate_b_graph/`

**Estimated scope:** M

## Task 3: 实现种子提取与统一上下文渲染

**Description:** 从 issue 文本提取代码标识符并映射图节点，再将任意排序结果按统一
schema、行数和字节预算渲染为源码 span。

**Acceptance criteria:**

- [x] 覆盖反引号、snake_case、CamelCase、限定名和文件路径。
- [x] 无匹配返回 `no_seed`，不进行隐式 fallback。
- [x] 同一排序结果始终产生相同 UTF-8 字节和估计 token。
- [x] 路径只允许基准 commit 内的相对路径。

**Verification:**

- [x] `uv run pytest tests/test_retrieval.py -q`
- [x] fixture 中包含有种子、多种子、同名歧义和无种子场景。

**Dependencies:** Task 2

**Files likely touched:**

- `src/codegraph_agent/retrieval.py`
- `tests/test_retrieval.py`
- `tests/fixtures/gate_b_retrieval/`

**Estimated scope:** M

## Task 4: 实现 one-hop 与 PPR

**Description:** 在相同候选图和输出预算下实现一跳扩展与
Personalized PageRank，并提供离线检索质量报告。

**Acceptance criteria:**

- [x] 两种方法接受相同种子、候选集和预算，并且输出 schema 相同。
- [x] PPR 参数和平局规则固定，重复查询结果逐字节相同。
- [x] fixture 同时包含 PPR 更好、相同和更差的场景，报告 file/symbol coverage、
      precision、输出字节和查询耗时。
- [x] 测试不依赖网络、Neo4j 或 LLM。

**Verification:**

- [x] `uv run pytest tests/test_retrieval_methods.py tests/test_retrieval.py -q`
- [x] `uv run python -m benchmarks.gate_b_retrieval`
- [x] 保存报告并人工检查不利结果没有被过滤。

**Dependencies:** Task 3

**Files likely touched:**

- `src/codegraph_agent/retrieval.py`
- `src/codegraph_agent/ppr.py`
- `benchmarks/gate_b_retrieval.py`
- `tests/test_retrieval_methods.py`
- `tests/fixtures/gate_b_retrieval/`

**Estimated scope:** M

### Checkpoint B1: Offline Retrieval

- [x] 全部离线测试通过。
- [x] one-hop 与 PPR 输出 schema、预算和排序规则一致。
- [x] 图快照重复构建 hash 一致。
- [x] 人工审查 fixture 和不利结果。

### Phase 2: Host-side Tool Integration

## Task 5: 扩展模型工具协议

**Description:** 为 LiteLLM 模型增加可选 `codegraph_context` 工具，同时保持
`bash`、`tool_call_id`、格式错误重试和成本记录的原有语义。

**Acceptance criteria:**

- [x] `bash_only` 只发送原有 bash tool。
- [x] `one_hop` 和 `ppr` 发送完全相同的两个工具 schema，仅内部方法不同。
- [x] 单条响应可包含两个工具调用，未知工具和坏 JSON 进入可控格式错误。
- [x] API key 和 graph snapshot 不进入 observation。

**Verification:**

- [x] 人工 mock 覆盖 bash、codegraph、并行双调用和非法参数。

**Dependencies:** Task 1

**Files likely touched:**

- `src/codegraph_agent/model_tools.py`
- `src/codegraph_agent/runtime_config.py`
- `tests/test_model_tools.py`
- `tests/test_runtime_config.py`

**Estimated scope:** M

## Task 6: 实现宿主机图工具网关与路由 Agent

**Description:** 增加只处理白名单 `codegraph_context` 参数的 gateway，并扩展 Agent
执行器，把 bash 路由到 Docker，把图查询路由到 host gateway。

**Acceptance criteria:**

- [x] Agent 容器继续 `--network none`，无新增挂载或凭据。
- [x] gateway 校验 action、method、query、预算和 snapshot hash。
- [x] 图工具异常被转换为结构化 observation，不中断 bash 工具循环。
- [x] trace 记录每次工具名、参数摘要、耗时、输出 hash 和字节数。

**Verification:**

- [x] 人工 mock 产生混合工具调用，确认只调用获准执行器。

**Dependencies:** Task 4, Task 5

**Files likely touched:**

- `src/codegraph_agent/graph_gateway.py`
- `src/codegraph_agent/agent.py`
- `src/codegraph_agent/runner.py`
- `tests/test_graph_gateway.py`
- `tests/test_agent.py`

**Estimated scope:** M

## Task 7: 把实验臂写入 manifest 和 CLI

**Description:** 在 manifest 中加入实验臂、检索方法、图快照和共同输出预算，
让预检拒绝缺失或不匹配的输入。

**Acceptance criteria:**

- [x] `bash_only` 禁止声明图快照或 codegraph 工具。
- [x] `one_hop`/`ppr` 必须绑定同一格式的 snapshot manifest。
- [x] 两个图臂除 method 外，所有模型、任务、工具 schema、步数和输出预算相同。
- [x] Gate A manifest 仍可校验和运行，不需要迁移旧样例。

**Verification:**

- [x] 三份临时 manifest 通过 `validate-gate-b` 的等价人工检查与 dry-run。

**Dependencies:** Task 6

**Files likely touched:**

- `src/codegraph_agent/manifest.py`
- `src/codegraph_agent/cli.py`
- `examples/gate-b/`
- `tests/test_manifest.py`
- `tests/test_cli.py`

**Estimated scope:** M

### Checkpoint B2: Tool Contract

- [x] Gate A 回归测试仍通过。
- [x] 三个实验臂的 dry-run 生成可比较的配置。
- [x] 配置检查证明容器无网络、无凭据、无宿主挂载。
- [x] 人工审查工具 description 和 observation schema。

### Phase 3: Single-task Smoke

## Task 8: 为固定任务构建并冻结图快照

**Description:** 使用 `psf__requests-5414` 的 base commit 构建图快照，并把 repo、
commit、输入文件 hash、节点/边数量和 snapshot hash 写入版本化记录。

**Acceptance criteria:**

- [x] 快照来源与 Gate A manifest v4 完全一致。
- [x] 记录解析文件数、节点数、边数和残差文件数。
- [x] PPR 与 one-hop 都能从 issue 文本得到至少一个种子。
- [x] snapshot 不进入 Agent 容器。

**Verification:**

- [x] 连续两次构建得到相同 snapshot hash。
- [x] `codegraph_context` 查询返回固定任务的目标文件 `requests/models.py`。
- [x] 检查输出未包含 `.env` 或模型凭据。

**Dependencies:** Task 7

**Files:**

- `src/codegraph_agent/graph_index.py`
- `examples/gate-b/psf__requests-5414/snapshot.json`
- `examples/gate-b/psf__requests-5414/README.md`
- `tests/test_graph_index.py`

**Estimated scope:** M

## Task 9: 执行三臂单任务 smoke

**Description:** 在相同任务、模型、步数、超时和资源限制下运行 `bash_only`、
`one_hop`、`ppr`，仅验证工具可调用、轨迹可配对和独立验证结构完整。

**Acceptance criteria:**

- [x] 三条 manifest 只有 `arm`、`run_id` 和必要的 method 字段不同。
- [x] `bash_only` 轨迹中无 codegraph 调用；`one_hop`/`ppr` 至少可被模型发现。
- [x] 图工具错误在协议检查中保留明确阶段；本次 live smoke 未触发图错误。
- [x] report 同时列出成功、失败、步数、工具调用、输出字节和 patch hash。
- [x] 不以三条结果宣称 PPR 更好或更差。

**Verification:**

- [x] `uv run codegraph-agent validate-gate-b ...` 对三份 manifest 均返回 0。
- [x] 在 `ssh lab` 上执行三条真实运行并拉回 `runs/`。
- [x] 三个独立验证均为 `7 passed`，均销毁容器且 `secret_leak_detected=false`。

**Dependencies:** Task 8

**Files:**

- `examples/gate-b/psf__requests-5414/`
- `benchmarks/results/gate_b_smoke.json`
- `docs/specs/SPEC-gate-b-retrieval.md`
- `README.md`

**Estimated scope:** M

### Checkpoint B3: Smoke Review

- [x] 三个实验臂的差异只有计划规定的字段。
- [x] one-hop/PPR 返回同 schema、同预算。
- [x] 无容器网络、凭据或宿主挂载回归。
- [x] 人工确认工具确实被模型选择，或记录“未被选择”作为结果。
- [x] 用户批准 6 个任务、每任务每臂 2 次和 `$24` 配置上限后进入 Gate B4。
- [ ] 量化 kill criteria 未单独冻结；不得在结果出来之后补写成预注册规则。

### Phase 4: Pre-registered Pilot

## Task 10: 冻结 Gate B4 任务样本

**Description:** 从固定版本的 SWE-bench Verified 中选择 6 个任务，使样本至少覆盖
3 个仓库，并在任何模型运行前生成不可手改的任务清单。

**Acceptance criteria:**

- [ ] 已记录 dataset revision、选择规范 hash 和最终 6 个 instance id；过滤脚本
  hash 因为脚本未提交而缺失。
- [ ] 纳入了种子和两臂 gold-file preflight，超出“只看任务元数据”的原过滤边界。
- [x] 所有最终纳入任务都保留，没有运行后按无种子或失败删除。
- [x] 每任务每臂预注册 2 次重复，运行顺序按 seed `20261129` 固定。

**Verification:**

- [ ] 无法重跑选择脚本得到逐字节相同 manifest；`source.json` 仅保留选择规范。
- [x] 人工审查确认 6 个任务对应 6 个仓库，排除记录完整。

**Dependencies:** Checkpoint B3

**Files likely touched:**

- `benchmarks/select_gate_b_tasks.py`
- `examples/gate-b/pilot/manifest.yaml`
- `tests/test_gate_b_selection.py`

**Estimated scope:** M

## Task 11: 运行预注册配对试跑

**Description:** 执行 6 个任务、2 个主实验臂（one-hop/PPR）、每臂 2 次重复的
24-run 配对试跑；H2 是否加入 `bash_only` 由 Checkpoint B3 单独确认。

**Acceptance criteria:**

- [x] 24 个 run 各自使用新的 Agent 容器和验证容器。
- [x] 失败、空 patch 和验证错误全部保留在 `/24` 分母中。
- [ ] SSH 控制连接中断和 LiteLLM 成本表拉取超时已记录；供应商账单异常仍不可见。
- [ ] `$24` 配置上限已执行，但服务未返回实际计费，无法证明实际账单上限。

**Verification:**

- [x] 24 个 run directory 和 manifest hash 均与预注册 `run_order` 一致。
- [x] 所有 run 有 result、trace、verification 和资源记录；4 个空 patch run 的
  patch 缺失与 `failure_stage=patch` 一致。
- [ ] 未提交可从原始结果逐字节重建报告的生成脚本；结果 JSON 已由一次性聚合生成。

**Dependencies:** Task 10

**Files likely touched:**

- `src/codegraph_agent/experiment.py`
- `benchmarks/gate_b_report.py`
- `tests/test_gate_b_experiment.py`

**Estimated scope:** M

## Task 12: 分析结果并做下一步决策

**Description:** 生成配对差异、检索质量、资源消耗和失败分类报告，再根据预先
冻结的 kill criteria 决定继续、调整或停止 PPR 路线。

**Acceptance criteria:**

- [x] 报告主终点与预注册协议一致，附全部 24 个 run 和失败分类。
- [x] 6 个任务的结果明确标记为探索性，不声称统计显著。
- [x] 同时报告 PPR 有利、持平、不利和工具未使用的情况。
- [ ] ADR 记录继续或停止的具体证据，不把探索性结果写成泛化结论。

**Verification:**

- [ ] `tests/test_gate_b_report.py` 不存在；按用户要求不主动新增测试。
- [ ] 没有可重跑的正式报告脚本，因此未做输出 hash 比较。
- [ ] 人工决定扩大、调整或停止 PPR 路线。

**Dependencies:** Task 11

**Files likely touched:**

- `benchmarks/gate_b_report.py`
- `docs/knowledge/gate-b-results.md`
- `docs/decisions/0006-sandbox-coding-agent-harness.md`
- `tests/test_gate_b_report.py`

**Estimated scope:** M

### Checkpoint B4: Decision

- [x] 所有 24 个预注册 run 都有结果或明确的验证前失败。
- [x] 报告分母固定为 24，没有因结果不利替换或删除 run。
- [ ] 用户审阅结果后才决定扩展任务集或进入论文实验。

### Phase 5: MCP PPR v1 交付

B4 之后，项目目标收束为一个可通过 MCP 被其他 Coding Agent 接入的 PPR 代码检索
系统，并配套固定输入的离线消融和一次真实 Agent 试用。B4 继续作为历史实验保留，
不再作为当前实现的阻塞门。

## Task 13: 提供外部 MCP 服务包

**Description:** 增加独立 MCP service manifest 和一条准备命令，从一个经过校验的
Git checkout 生成 snapshot、service manifest、MCP client 配置与准备结果。

**Acceptance criteria:**

- [x] service manifest 不要求镜像、issue、test patch 或模型凭据；
- [x] 构建前校验 Git 根目录、完整 HEAD、干净工作树和输出目录边界；
- [x] snapshot 同时绑定 repo URL、base commit、canonical hash 和文件 SHA-256；
- [x] Git HEAD、snapshot、repo URL、method 或预算不匹配时拒绝启动；
- [x] server 仍兼容原有 Gate A/B 完整 manifest。

**Verification:**

- [x] 在临时 clean Git checkout 上执行 `prepare-mcp`。
- [x] `validate-mcp` 完成 stdio initialize、`tools/list` 和 schema 校验。

## Task 14: 改善 seed 与预算前文件聚合

**Description:** 在不改变图节点和边种类的前提下，从节点元数据、源码 span、
文件/行号、测试名、异常名和查询词面证据形成多源 seed；PPR 全量排名后再做
span 去重、文件聚合并执行输出预算。

**Acceptance criteria:**

- [x] 精确标识符、文件路径、traceback 行号、测试名和异常名均可参与 seed；
- [x] 词面证据使用快照内源码并校验文件 SHA-256；
- [x] seed 分数是相对融合分数，不声明为校准概率；
- [x] ranker 不再在文件聚合前截断到 `max_nodes`；
- [x] 同一 span 去重，容器节点让其子节点，最多选择 4 个文件；
- [x] one-hop 与 PPR 使用同一 seed、预算、聚合和 renderer。

**Verification:**

- [x] 现有检索、方法、CLI 和 manifest 聚焦测试通过。
- [x] xarray 的 `no_seed` trace 查询在当前 seed 实现下返回 `matched`。

## Task 15: 固定真实离线消融

**Description:** 固定六个 Gate B pilot issue，并加入五条真实 Agent 图调用查询，
使用相同 snapshot、budget 和 renderer 比较 one-hop 与 PPR 的文件级检索质量；
不调用 LLM 或 MCP。

**Acceptance criteria:**

- [x] 六条 issue 查询全部保留，不按结果筛选；
- [x] 输出包含协议、manifest、选择记录、代码文件和 snapshot hash；
- [x] 指标包含 File Recall、Precision、F1、MRR、bytes 和 estimated tokens；
- [x] 明确标注上游 gold-file 预筛偏差，不作总体效果或显著性声明；
- [x] 五条 trace 查询恢复后逐条通过 UTF-8 字节和 SHA-256 校验；
- [x] trace 层的不利结果与 issue 层结果同时保留，不合并成效果声明。

**Verification:**

- [x] 单条 Python 命令完成 11-query / 22-run 离线消融。
- [x] 连续运行输出逐字节一致。

## Task 16: 真实 Agent MCP 试用

**Description:** 在离线检索证据完成后，再运行 `bash_only` 与 `mcp_ppr` 的固定任务
配对试用，记录工具采用、seed 状态、独立验证、步骤、token 和失败阶段。

**Acceptance criteria:**

- [x] 在任何模型运行前冻结 8 个任务、每臂每任务 1 次、总预算和停止规则；
- [x] `bash_only` 不启动 MCP，`mcp_ppr` 的每次图调用均记录 `mcp-stdio`；
- [x] 所有预注册 run 保留在分母，不因结果不利替换；
- [x] 报告同时展示有利、持平、不利、未调用和失败案例。

**Dependencies:** Task 13-15

**Estimated scope:** L

## Task 17: 三臂扩展前的 Harness 加固

**Description:** 修复 Task 16 暴露的镜像 tracked 改动、验证未执行记录和图输出截断
口径问题，为后续三臂重复实验提供稳定的运行与证据链路。

**Acceptance criteria:**

- [x] Agent 与验证容器校验 HEAD 后，将镜像 tracked 改动归一化到 manifest commit；
- [x] 运行产物记录归一化状态和原始差异 SHA-256；
- [x] Agent 创建前失败写出结构化 `verification.status=not_run`；
- [x] `truncated` 只描述最终选择集的渲染预算或去重，不再比较全量排名候选；
- [x] 现有 runner/retrieval 聚焦测试通过；
- [x] Sphinx 官方 gold/test patch 在禁网 fresh container 中通过 `1 passed`。

**Dependencies:** Task 16

**Estimated scope:** S

## Risks and Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| 图解析漏边导致 PPR 被错误判负 | High | uid 图、残差清单、固定 fixture 和 graph coverage 单独报告 |
| one-hop 与 PPR 输出预算不同 | High | 共用候选集、schema、排序预算和渲染器 |
| 模型从不调用图工具 | High | Gate B3 明确统计调用率；不事后改 prompt |
| 工具 schema 改变模型调用行为 | Medium | 三臂分别冻结 schema hash；one-hop/PPR 使用相同 description |
| 小样本被解释为统计结论 | High | 8 个固定任务只做探索性报告，不做显著性声明 |
| 服务波动被归因给 PPR | High | 固定模型；run 顺序随机化；服务错误单列；按任务配对 |
| PPR 引入 Neo4j 凭据 | High | Gate B 使用宿主机内存快照，容器保持禁网 |
| 图快照与任务 commit 漂移 | High | snapshot 绑定 repo、commit、输入文件 hash 和自身 hash |
| 运行成本失控 | Medium | 单 run 步数/时长上限，B3 后人工批准 24-run 总预算 |
| 事后挑选任务 | High | Task 10 在任何模型运行前冻结实例和过滤脚本 |

## Open Questions

1. 下一阶段所说的“3 个任务类型”是指 `bash_only`、`mcp_one_hop`、`mcp_ppr`
   三个实验臂，还是三类任务样本；冻结矩阵前需要明确。
2. 模型 API 的 token usage 已完整返回，但供应商账单成本仍不可得；扩大实验前是否
   需要独立账务证据？
3. Neo4j 是否在 Gate C 之前恢复为交互式展示后端；Gate B 不依赖它。

## Immediate Next Action

23 任务三臂扩展已经暂停，不再继续补跑 69-run 矩阵。当前按以下顺序重整：

1. 把 MCP PPR v1 收束成可安装、可预检、可演示的交付物；
2. 用现有固定输入整理真实 Agent 结果和失败边界，且不新增效果声明；
3. 为 seed 覆盖和文件级检索选择一个范围明确、无需长时 Agent 批次的研究切片；
4. 只有迁移到稳定 Linux runner、并把恢复状态写入磁盘后，才重新评估真实 Agent
   端到端扩展。

当前 8 个任务和已完成的局部三臂结果只作回归与工程证据，不作为 PPR 效果结论。
