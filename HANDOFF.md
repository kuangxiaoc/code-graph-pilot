# Code Graph Pilot 交接

最后更新：2026-11-30

这份文件用于把当前工作交给新的 Codex/Coding Agent 会话。新会话应先以本文件、
`AGENTS.md`、`CONSTRAINTS.md` 和 Git 工作树为准，再读取其他设计文档。

## 一句话状态

MCP PPR 系统的接入链路、离线检索和少量真实 Agent 试用已经完成；更大规模的三臂
真实 Agent 实验因 WSL/Docker 生命周期不稳定而暂停。当前应把 MCP PPR v1 收束成
可安装、可预检、可演示的工程交付，不应继续重试 69-run 矩阵，也不能宣称 PPR
优于 bash 或 one-hop。

## 新会话阅读顺序

1. `AGENTS.md`：开发规则和当前范围。
2. `CONSTRAINTS.md`：当前质量与证据边界。
3. 本文件：真实进度、失败历史、下一步和停止条件。
4. `README.md`：项目入口和当前状态。
5. `SERVER_START.md`：服务器从零 clone、自检和可选实验准备命令。
6. `docs/decisions/0006-sandbox-coding-agent-harness.md`：主决策。
7. `docs/decisions/0007-graph-context-tool-boundary.md`：工具边界。
8. `docs/decisions/0008-mcp-graph-context-transport.md`：MCP 传输决策。
9. `docs/knowledge/mcp-ppr-v1.md`：MCP 与离线检索的交付证据。
10. `docs/knowledge/task16-agent-trial-results.md`：16-run 真实 Agent 试用。
11. `docs/knowledge/three-arm-attempt-2026-11-30.md`：69-run 扩展终止记录。

`tasks/plan.md` 有较长的历史任务和早期假设。不要把其中过时的 108-run 或“继续扩大
三臂实验”内容自动视为当前指令；文末 `Immediate Next Action` 已替换为当前顺序。

## 给新会话的首条消息

可以直接把下面这段发给新会话：

```text
先读取本仓库的 HANDOFF.md、AGENTS.md、CONSTRAINTS.md 和当前 git status。
当前只执行 HANDOFF.md 中的 M1：收束 MCP PPR v1 的安装、prepare-mcp、
validate-mcp、演示步骤和结果边界。

不要继续 69-run、三臂扩展或任何真实 Agent 长批次；不要读取或输出 .env；
不要回滚当前未提交文档；不要主动新增测试、配置或自动化脚本。

先给出基于现有文件和命令的简短执行清单，然后开始 M1。每一步都要有可检查产物，
不要重新讨论整个项目历史。
```

## 项目目标

项目服务于两个目的：

1. 个人研究和能力证明；
2. 求职展示。

当前交付定位是：

> 一个可通过 MCP 接入 Coding Agent 的 PPR 代码检索系统，配套固定输入的离线消融、
> 少量真实 Agent 证据和可复现实验边界。

当前不以论文式显著性证明、大规模 SWE-bench 排名或 PPR 算法收益声明为目标。

## 已完成与可用证据

| 能力 | 状态 | 可用证据 | 允许的结论 |
| --- | --- | --- | --- |
| Gate A Coding Agent 最小闭环 | 完成 | 固定任务生成 patch，fresh container 独立验证 `7 passed` | Agent、patch 和验证闭环可运行 |
| `one_hop` / `ppr` 离线检索 | 完成 | 6 条 issue + 5 条真实 trace query，共 11-query / 22-run | 固定集合上的内部回归结果 |
| MCP stdio 接入 | 完成 | `prepare-mcp`、`validate-mcp`、实际 `codegraph_context` 调用 | 外部 Agent 可通过 MCP 接入 |
| 12-run MCP 试用 | 完成 | `bash_only` 与 `mcp_ppr` 各 6 个固定 run | MCP 链路可用，效果不确定 |
| 16-run 真实 Agent 试用 | 完成 | `bash_only` / `mcp_ppr` 各 8 个固定任务 | 系统可用，PPR 未显示稳定优势 |
| 23 任务三臂扩展 | 暂停 | 约 40 个结果，29 个未形成可验证结果 | 只能作为工程执行记录 |

### 已有关键结果

Task 16 的 16-run 试用中：

- `bash_only`：通过 4/8；
- `mcp_ppr`：通过 3/8；
- MCP 独赢 1、bash 独赢 2、双方都过 2、双方都未过 3；
- 10 次实际图调用全部走 MCP stdio；
- seed 全部为 `matched`；
- 无图调用错误和 Secret 泄漏。

这个结果支持“MCP 集成链路已跑通”，不支持“PPR 比 bash 更有效”。

固定离线消融中：

- issue 层 PPR File F1 `0.689`，one-hop `0.544`；
- trace 层 one-hop File F1 `0.400`，PPR `0.293`；
- 两个层面的方向不一致；
- 任务集合存在上游 gold-file 预筛偏差。

这个结果适合内部回归和失败定位，不支持总体效果或统计显著性声明。

### 69-run 扩展的真实状态

原计划：

```text
23 tasks × 3 arms × 1 run = 69 runs
```

首次修复后的 38 个有效结果已完成 patch、base commit、独立验证和 Secret 审计：

| arm | PASS | FAIL |
| --- | ---: | ---: |
| `bash_only` | 13 | 2 |
| `mcp_one_hop` | 9 | 1 |
| `mcp_ppr` | 10 | 3 |

第一次续跑又完成 2 个 PASS。最后的 29-run 批次启动后没有生成 `result.json`，随后
WSL 再次返回 `HCS_E_CONNECTION_TIMEOUT`。因此：

- 没有完整 69-run 矩阵；
- 缺失 run 由调度和基础设施停滞决定，不是随机抽样；
- 不能把已有 40 个结果用于臂间效果比较；
- 未完成 run 必须保留在证据说明中，不能静默删除分母。

详细记录见 `docs/knowledge/three-arm-attempt-2026-11-30.md`。

## 当前仓库状态

- 分支：`main`
- HEAD：以交付后的 `git rev-parse HEAD` 为准；不要在文档里依赖静态提交号。
- 交付提交：包含 MCP PPR v1、三臂终止记录、轻量 bootstrap 和服务器命令卡。
- 本地 Python：`.venv/bin/python`，版本 `3.12.15`
- 运行时：`mini-SWE-agent==2.4.6`
- MCP：`mcp==2.3.0`
- 模型：`qwen3.7-flash-2026-07-15`
- 模型服务：阿里云百炼 OpenAI-compatible endpoint
- `.env`：本机密钥文件，已填写，禁止读取、打印、复制、提交或覆盖

本地磁盘占用：

- `.venv/`：约 502 MB，当前 Python 环境；
- `source/`：本地已删除；服务器可用 `scripts/prepare_server.py` 按固定 commit
  和 tree hash 重建；
- `examples/`：本地用 sparse checkout 只保留 manifest 和源清单，约 1 MB；
- `runs/`：约 11 MB，本地历史运行证据；
- `archive/`：约 1.6 MB，历史归档。

不要把 `.venv`、`runs`、`archive` 当作普通垃圾批量删除。`source/` 已按用户
要求从 Mac 删除，服务器上再按需重建。

轻量开发与服务器准备命令见 `docs/RUNBOOK.md`：

- Mac 只运行 `./scripts/bootstrap.sh`，不下载 `source/` 或 Docker 镜像；
- Linux 服务器先运行 `./scripts/bootstrap.sh --server`；只有恢复完整 Agent 实验时
  才加 `--prepare-experiment --pull-images`。

本轮交付已经提交并合并以下用户文档和工程文件：

```text
README.md
HANDOFF.md
SERVER_START.md
docs/RUNBOOK.md
docs/knowledge/three-arm-attempt-2026-11-30.md
scripts/
uv.lock
tasks/plan.md
tasks/todo.md
```

这些提交记录试验终止、交付命令和轻量环境准备，不应回滚。服务器 clone 后按
`SERVER_START.md` 执行。

## 运行环境

首选使用项目 `mise` 固定的 Python 3.12：

```bash
mise exec -- uv run python --version
mise exec -- uv run codegraph-agent --help
```

在本 Codex 沙箱中，`uv` 初始化 `~/.cache/uv` 可能被拒绝。这只是沙箱写权限问题，
不是仓库故障。需要读取现有环境时可直接运行：

```bash
.venv/bin/python --version
.venv/bin/python -m codegraph_agent.cli --help
```

不要在未获用户要求时主动新增测试、配置或自动化脚本。现有测试足够用于回归；只有
改动真实行为或用户明确要求时才运行聚焦测试。

## 架构路由

- `src/codegraph_agent/cli.py`：命令行入口；
- `src/codegraph_agent/runner.py`：Agent、Docker、验证和运行产物；
- `src/codegraph_agent/agent.py`：模型工具循环和 bash/MCP 路由；
- `src/codegraph_agent/model_proxy.py`：模型服务适配；
- `src/codegraph_agent/graph_index.py`：AST 图快照；
- `src/codegraph_agent/retrieval.py`：seed、one-hop、聚合与渲染；
- `src/codegraph_agent/ppr.py`：PPR；
- `src/codegraph_agent/mcp_service.py`：外部 MCP 服务包；
- `src/codegraph_agent/mcp_server.py`：stdio MCP server；
- `src/codegraph_agent/mcp_client.py`：Coding Agent MCP client；
- `src/codegraph_agent/swebench_verify.py`：独立验证；
- `benchmarks/run_three_arm_trial.py`：三臂批处理入口；
- `benchmarks/real_offline_ablation.py`：固定离线消融；
- `benchmarks/results/`：已提交的机器可读结果。

当前只暴露一个模型侧图工具：

```text
codegraph_context(query: string)
```

方法、快照、源码根目录和预算由 manifest/service manifest 固定。模型不能通过参数
切换 one-hop/PPR。MCP 初始化或 schema 不匹配会使 run 失败，不能回退到进程内网关。

## 必须避免重复的失败路径

1. **不要继续补跑 69-run。** 用户已明确暂停，基础设施没有修复前重试只会重复消耗。
2. **不要为凑完整矩阵而删除失败 run。** 失败、pending 和 `no_seed` 都属于证据。
3. **不要把局部结果写成 PPR 效果。** 现有数据不支持臂间优劣结论。
4. **不要把 WSL + tmux 当作稳定 runner。** 当前环境依赖前台 `wsl.exe` 存活；
   `tmux` 单独不能保证 WSL 长期运行。
5. **不要按效果挑任务或改动预注册分母。**
6. **不要读取或输出 `.env`、API key、代理凭据或 Secret。** 只传递环境变量名。
7. **不要引入 LangGraph、SWEGemma 或 ADK 竞赛栈。** 当前主运行时是 mini-SWE-agent。
8. **不要把 `archive/` 迁回主代码路径。** 它只是本机历史参考。
9. **不要重建 23 个任务。** 固定快照已经在 `examples/gate-b/three-arm/`。
10. **不要因为历史文档写了 108 runs 就自动执行。** 当前计划已经暂停长批次。
11. **不要假设 Mac 本地还有 `source/` 或大型 `examples/` 快照。** 本地已做
    sparse checkout；完整实验资产只在服务器按需准备。

## 已定位的基础设施问题

- 首批 41 个 run 在 `verification` 阶段因代理变量未定义统一失败；该批次无效。
- 后续已由 commit `31c982c` 修复验证器凭据传递。
- 一次 WSL 强制重启使一个已完成 run 的核心文件变为 0 字节。
- 长调用期间多次出现 worker 超过 30 分钟仍无结果。
- 最后一次 WSL 故障为 `Wsl/Service/HCS_E_CONNECTION_TIMEOUT`。
- 远端工作目录：`/home/nianlong/code-graph-pilot-v1`。
- 远端 69-run 归档目录名包含：
  - `runs/three-arm-stalled-38-valid-of-69-20261130T192811`
  - `runs/three-arm-resume-stalled-2-valid-of-31-20261130T214022`
  - `runs/three-arm-resume2`

这些目录只读查看。除非用户以后明确批准，不要恢复执行。

## 下一会话的唯一工作起点

下一阶段先做 **MCP PPR v1 交付收束**，不要启动 Agent 长批次。

里程碑 M1：把现有系统整理成别人可以独立运行和理解的展示版本。

验收条件：

1. 文档给出安装、`prepare-mcp`、`validate-mcp` 和 MCP client 配置的完整路径；
2. 使用 `examples/mcp-service/README.md` 的小仓库示例完成一次预检；
3. 成功输出必须包含 `status: validated-mcp`、`transport: mcp-stdio`、
   `mcp_version: 2.3.0` 和工具 schema hash；
4. 提供一个十分钟演示脚本或演示步骤；
5. 结果页同时列出 16-run、离线消融、局部 69-run 的允许结论与限制；
6. 明确写出当前瓶颈是 seed / graph coverage，而非 MCP 传输；
7. 不新增不必要的框架、抽象或测试体系。

建议直接读取：

- `examples/mcp-service/README.md`
- `docs/knowledge/mcp-ppr-v1.md`
- `docs/knowledge/task16-agent-trial-results.md`
- `src/codegraph_agent/cli.py`
- `src/codegraph_agent/mcp_service.py`

M1 完成后才开始选择下一研究切片。

## M1 之后的研究顺序

优先做短链路 H1：

1. 量化新任务集合上的 seed 覆盖率与 `no_seed`；
2. 增加函数摘要、测试、异常和文件节点覆盖；
3. 使用多源、带置信度的 seed；
4. 在文件级比较 one-hop 与 PPR；
5. 任务集合不能按 gold-file 结果预筛；
6. 先报 File Recall、Precision、F1、MRR、bytes 和 estimated tokens。

H2 端到端 Agent 实验后置。恢复条件：

1. 稳定 Linux runner，不依赖 WSL 前台生命周期；
2. 磁盘状态恢复；
3. 每个 run 有明确状态和超时清理；
4. 预检覆盖模型调用、Docker 验证、代理和清理；
5. 先做较小的两臂配对矩阵，确认稳定后才考虑三臂。

## 已决定的交付边界

1. Mac 保持轻量：删除可重建的 `source/`，对大型 `examples/` 使用 sparse
   checkout；
2. 交接记录、运行命令和当前改动提交到 Git，并合并到 `main`；
3. 服务器按 `SERVER_START.md` 从 clone 开始准备；
4. M1 不恢复 69-run，端到端扩展只在一个稳定 Linux runner 准备好后重新评估；
5. Neo4j 不重新成为 Gate B 依赖。
