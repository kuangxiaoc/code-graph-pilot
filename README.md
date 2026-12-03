# CodeGraph Pilot

面向真实代码任务的沙箱 Coding Agent Harness。

基于 `mini-SWE-agent` 控制工具编排、Docker 隔离、执行轨迹和任务评测。PPR 是
其中一个可插拔的 MCP 检索工具，不是项目主体。

## 项目导览

- [项目总览](docs/demo/index.html)：架构、核心实现、实验结果和演示。
- [实验结果](docs/knowledge/three-arm-new12-results.md)：12 个新任务的完整三臂矩阵，附
  [机器可读结果](benchmarks/results/three_arm_new12_typed_v2_20261201.json)。
- 核心实现：[Agent 执行与独立验证](src/codegraph_agent/runner.py)、
  [Docker 隔离与资源配置](src/codegraph_agent/runtime_config.py)。

## 核心能力

### 1. 工具编排与 Agent Harness

- 统一 bash 与 MCP 工具调用、输入 schema 校验、执行预算和进程生命周期。
- 固定模型、base commit、镜像、提示与工具协议，支持可复现的对照实验。
- 对外暴露 `codegraph_context(query)`；one-hop 与 PPR 共用工具名、参数和
  输出预算，检索方法由服务配置固定。

### 2. Docker 容器运行时与沙箱隔离

- Agent 在一次性 Docker 容器中执行，默认 `--network none`。
- 移除全部 Linux capabilities，启用 `no-new-privileges`，限制 CPU、内存、
  进程数和运行时长。
- 模型密钥只保留在沙箱外代理；不挂载 `.env`、SSH key 或 Docker socket。
- 运行结束清理 Agent 容器、独立验证容器和 MCP 进程。

### 3. 执行轨迹与失败分析

- 采集消息、工具调用与 observation、steps、耗时、patch hash 和验证结果。
- 关联图工具调用轮次、返回文件与最终 patch，区分工具采用和检索证据命中。
- 保留空 patch 和测试失败，不用 Agent 自报测试代替独立验证。

### 4. SWE-bench 兼容任务评测

```text
真实 issue
  -> 沙箱 Coding Agent
  -> bash / MCP 工具调用与轨迹
  -> patch
  -> 全新验证容器
  -> 固定 base commit + patch + test patch
  -> 官方 SWE-bench 测试
```

## 真实实验结果

在 **12 个新任务**上完成 bash-only、MCP one-hop、MCP PPR 三臂各一次，共
**36/36 个 run 完成**。

| 实验臂 | 独立验证通过 |
| --- | ---: |
| bash-only | 6/12 |
| MCP one-hop | 6/12 |
| MCP PPR | 7/12 |

- 两个图臂的 **24/24 个 run** 实际调用 MCP 图工具，共 **48 次调用**。
- 工具错误和格式错误均为 **0**。
- 17 个失败全部保留在分母中：14 个独立测试失败，3 个空 patch。
- 这是小样本工程验证，不能证明 PPR 稳定优于 bash 或 one-hop。

PPR 与 one-hop 另完成了 **6 条 issue + 5 条真实轨迹查询，共
11-query/22-run** 的小型离线消融。issue 层 File F1 为 `0.689` 对 `0.544`，
轨迹层为 `0.293` 对 `0.400`；两组方向不一致，且集合存在 gold-file 预筛偏差。
[消融证据与边界](docs/knowledge/mcp-ppr-v1.md)

## 技术栈

`Python 3.12` · `mini-SWE-agent 2.4.6` · `MCP 2.3.0` · `Docker` ·
`SWE-bench` · `Python AST` · `Personalized PageRank`

## 快速演示

本地 MCP 演示不需要模型 key、Docker 或目标仓库源码：

```bash
./scripts/bootstrap.sh
```

为一个干净、已提交的 Python 仓库生成独立 MCP 服务：

```bash
uv run --frozen codegraph-agent prepare-mcp \
  --repo-root /absolute/path/to/clean-checkout \
  --repo-url https://github.com/example/project.git \
  --commit <40-character-commit> \
  --method ppr \
  --output-dir /absolute/path/to/codegraph-service

uv run --frozen codegraph-agent validate-mcp \
  --manifest /absolute/path/to/codegraph-service/service.yaml
```

生成的 `mcp-config.json` 可交给支持 stdio MCP 的客户端。当前已验证项目内
MCP client 与 mini-SWE-agent 的实际调用，尚未完成第三方 Agent 接入实测。

## 代码入口

```text
src/codegraph_agent/
  agent.py            bash / MCP 工具路由
  runner.py           Agent 执行、轨迹、独立验证与清理
  runtime_config.py   Docker 隔离参数与资源限制
  mcp_server.py       MCP stdio 检索服务
  mcp_service.py      MCP 服务包生成与预检
  graph_index.py      Python AST 异构图快照
  retrieval.py        seed、one-hop、聚合与上下文渲染
  ppr.py              Personalized PageRank
benchmarks/
  run_three_arm_trial.py
  results/
```

## 文档导航

- [项目总览与演示](docs/demo/index.html)
- [设计说明与常见问题](docs/knowledge/interview-guide.md)
- [三臂实验报告](docs/knowledge/three-arm-new12-results.md)
- [架构决策 ADR 0006](docs/decisions/0006-sandbox-coding-agent-harness.md)
- [MCP 传输决策 ADR 0008](docs/decisions/0008-mcp-graph-context-transport.md)
- [开发与实验运行手册](docs/RUNBOOK.md)
