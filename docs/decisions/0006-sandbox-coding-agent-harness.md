# ADR 0006: 以 mini-SWE-agent 和 SWE-bench 构建受控 Coding Agent 基线

- 状态: 接受（Gate A 单实例纵向切片已通过，尚未进入正式统计实验）
- 初次决策: 2026-11-28
- 最近修订: 2026-11-29
- 影响模块: `project-scope`, `coding-agent-runtime`, `sandbox`, `retrieval`, `eval-harness`
- 取代: ADR 0005 中“停止功能扩展”的项目阶段决定；原 Python-only CKG 原型及其归档资料保留为历史基线

## Context

本项目的使用目标是个人研究能力和求职展示。项目需要形成一个可运行、可复现、
可解释的 Coding Agent 系统，并回答一个范围明确的问题：

> 在固定模型、工具、任务快照、权限和运行预算时，为 Coding Agent 增加 PPR
> 检索能力，是否能提高真实 Python issue 的完成率，或降低完成任务所需的耗时和成本？

当前仓库已有 Python AST 建图、Neo4j/Cypher 查询、MCP 入口、离线 fixture、
轨迹指标和 LangGraph 四节点分析原型。它们可以继续提供图查询能力和历史评测，
但现有 LangGraph 原型不是通用的 Coding Agent 工具循环，新阶段不再以它承载
shell、文件编辑、patch、测试和验证。

首个研究阶段只建立探索性纵向切片。正式统计实验需要单独的协议和门槛。

## Decision

### 1. 采用分层主基线

主基线由以下组件组成：

- Agent 循环：`mini-SWE-agent`，固定到明确的 commit 或发行版本。
- 任务与验证：SWE-bench 官方 harness，用于 SWE-bench 兼容任务的补丁应用和测试验证。
- 隔离执行：一次性容器或虚拟机环境；Gate A 使用 Docker-compatible 环境。
- 图检索：复用现有 CKG 查询能力，通过受控工具网关暴露给 Agent；Gate B 的
  内存快照和宿主机执行边界由 ADR 0007 固定。
- 控制与记录：项目自己的任务清单、工具网关、运行清单和轨迹汇总。

项目自建的是控制面、工具边界、PPR 适配和结果记录。通用的 Agent 循环、
SWE-bench 补丁验证和容器生命周期优先复用成熟实现。

### 2. Gate A 先证明最小闭环

Gate A 只使用一个固定仓库快照、一个任务、一个模型和一个固定执行镜像，完成：

1. 从干净工作副本读取 issue 和相关代码；
2. 在隔离环境中修改文件、运行命令和测试；
3. 生成最终 patch；
4. 在全新验证环境中应用 patch 并执行规定测试；
5. 产出可重放的运行清单、工具调用、patch、测试结果和资源记录。

Gate A 通过前，不扩展任务集、不比较多个模型、不声称 PPR 的统计效果。

### 3. 两个实验问题分别验收

- H1，检索方法问题：固定候选集合、上下文粒度、输出预算和图快照时，PPR 是否
  比一跳检索或 BM25 获得更好的 gold context coverage / precision。
- H2，系统工具问题：基础工具和预算相同时，额外提供 PPR 工具是否改善真实
  Python issue 的完成率、耗时或成本。

H1 可以通过 ContextBench 或现有离线 fixture 验证。H2 使用可执行 issue 任务验证。
两类结果分别报告，不能用 Agent 端到端结果替代检索算法消融，也不能用离线检索
结果替代任务完成结论。

若要做同槽位算法对照，两组应暴露相同的 `codegraph_context` 工具，仅把内部方法
切换为 `one_hop`、`ppr` 等方法。若要做工具可用性对照，基线组不提供该工具，
实验组提供该工具；结论只能称为“增加 PPR 工具”的系统增量。

### 4. 沙箱采用明确的信任边界

仓库代码、issue、模型生成的命令和工具输出均视为不可信。最小安全不变量为：

- Agent、shell 和测试进程在隔离环境内运行；
- 默认不使用宿主机网络、不挂载宿主机凭据、不授予特权能力；
- 模型密钥、Neo4j 凭据和结果接收端位于隔离环境之外；
- 文件读取、shell、测试和 PPR 查询通过受控工具网关；
- 任务容器只获得完成当前任务所需的代码副本和窄接口；
- 资源使用受 CPU、内存、磁盘、进程数和时长限制；
- 每个任务从干净副本开始，运行结束后销毁执行环境；
- patch、轨迹和测试结果通过字段白名单输出，不保存密钥或敏感环境变量；
- 最终 patch 在全新验证环境中重新应用，Agent 自己报告的测试结果不能代替验证。

### 5. 不把竞赛环境作为当前实现依赖

`SWEGemma`、`adk-submission` 和 `adk-eval-core` 是 Gemma 竞赛的完整环境组合，
适合复现竞赛提交和你已有的竞赛经历，但会给当前项目引入竞赛任务格式、ADK、
模型服务、版本漂移和内置图工具等额外变量。

当前项目不使用 SWEGemma 作为运行时或第二实验组。它只作为个人历史工程经历，
以及以后需要单独研究“竞赛 harness 与通用 harness 差异”时的参考资料。

### 6. 新运行时不再使用 LangGraph

Gate A 和新 Coding Agent 运行链路不依赖 LangGraph。旧 LangGraph 四节点分析原型
继续作为 ADR 0005 所述的历史样机保留，不承担新的 Agent 循环。

### 7. Gate A 首个模型固定为 Qwen3.7 Flash

Gate A 使用阿里云百炼北京地域的
`qwen3.7-flash-2026-07-15`。该精确快照在 2026-11-29 核对时支持 Function Calling
和结构化输出，上下文长度为 1M，适合 `mini-SWE-agent` 的工具循环。

选择它作为首个固定模型的原因是成本足以支持成对重复实验，同时保留 Flash 级别
模型可能出现的失败空间。Gate A 不比较模型；模型只是受控输入。若预检或首个
真实任务表明工具调用无法稳定运行，则生成新的运行清单并记录替代模型，不能覆盖
原运行结果。

### 8. Gate A 首个纵向切片

Gate A 首个固定任务采用 SWE-bench Verified 的 `psf__requests-5414`，最终运行清单为
`examples/gate-a/psf__requests-5414/manifest-v4.yaml`。run
`gate-a-requests-5414-qwen37flash-004` 在 60 步预算内完成源码修改，Agent 容器销毁
后由独立验证容器应用 patch 和官方 test patch，结果为 `7 passed`。

这次运行只证明最小闭环可用，不构成 SWE-bench 分数或 PPR 收益证据。运行历史、
hash、A1-A7 证据映射和已知边界记录在该目下的 `README.md`。

## 运行记录

至少记录：

- 任务标识、仓库 URL、base commit 和镜像 digest；
- Agent 实现 commit、模型标识、模型参数和任务提示 hash；
- 工具清单及版本、每次工具参数和脱敏后的结果；
- 最终 patch、patch hash、测试命令和测试输出；
- 步数、耗时、token、费用及失败原因；
- 环境创建、验证和销毁时间。

## Gate A 验收门

Gate A 通过必须同时满足：

1. 同一运行清单可以从空目录启动；
2. Agent 在隔离环境中完成读取、修改和测试；
3. 最终 patch 能在全新验证环境应用；
4. 测试结果由验证环境生成；
5. 轨迹足以还原每一步工具调用和最终状态；
6. 任务容器无法读取宿主机凭据或直接连接 Neo4j；
7. 所有第三方实现和镜像均固定到 commit、版本或 digest。

任一安全不变量失败、验证环境不能独立复现、轨迹缺少关键状态，或任务依赖宿主机
私有状态时，Gate A 失败并停止扩展。

## Alternatives Considered

### 自建通用 Agent 循环

可以把工具循环、文件编辑和上下文管理全部重写，但这会把首轮工作集中到通用框架，
推迟真正有项目特色的沙箱、工具网关、PPR 和轨迹评测。Gate A 复用 mini-SWE-agent。

### 继续使用现有 LangGraph 原型

现有原型验证了图查询消费和四节点编排，但它缺少 coding-agent 所需的通用 shell、
编辑、patch 和验证循环。新阶段不复用它作为内层运行时。

### 使用 SWEGemma/ADK 竞赛栈

它最适合竞赛复现。当前项目的主问题是 PPR 的系统增量，不是重新验证竞赛提交；
因此不把该栈加入主基线。

### 使用 OpenHands SDK

OpenHands 提供更完整的 workspace、工具和事件设施，适合后续平台化。其运行面较大，
会提高 Gate A 的解释和归因成本，因此暂缓，只有平台型需求明确后再作为独立 ADR
评估。

## Consequences

- 项目成果由可运行的单任务 Coding Agent、受控工具网关、PPR 适配、轨迹和评测结果组成。
- Agent 循环和反馈验证复用成熟实现，项目所有权集中在 PPR 增量与系统边界。
- Gate A 通过前只能报告可行性，不得对外宣称 PPR 有因果收益。
- 若 PPR 没有增量，可按后续 kill criteria 停止扩展或调整应用定位。
- 旧 CKG 原型、既有测试、fixture、trace 文档和 ADR 均保留。

## 后续待定

- Gate B 和正式实验的任务清单、样本数、重复次数、预算、统计方法和 kill criteria。
  B1 的接口与离线检索协议见 `docs/specs/SPEC-gate-b-retrieval.md`。

## 相关

- `docs/specs/SPEC-coding-agent-gate-a.md`
- `docs/decisions/0007-graph-context-tool-boundary.md`
- `docs/specs/SPEC-gate-b-retrieval.md`
- `CONSTRAINTS.md`
- 历史原型与旧 ADR：Git commit `b3ba14a`
- 本机历史快照：`archive/2026-11-04-code-graph-pilot/`（`.gitignore` 排除）
