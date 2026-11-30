# ADR 0008: 图上下文工具通过 MCP stdio 接入 Coding Agent

- 状态: 接受
- 日期: 2026-11-29
- 上位决策: `docs/decisions/0006-sandbox-coding-agent-harness.md`
- 取代: ADR 0007 中“Gate B 首轮不部署 MCP”的传输边界
- 协议实现: `src/codegraph_agent/mcp_server.py`、`src/codegraph_agent/mcp_client.py`

## Context

项目交付目标已经收束为一个通过 MCP 接入 Coding Agent 的 PPR 代码检索系统，
并配套少量可复现离线消融和真实 Agent 试用。进程内函数调用虽然能完成算法比较，
但不能证明系统具备标准 MCP 接入边界。

## Decision

### 1. 使用独立 MCP stdio server

每个图实验 run 启动一个独立 MCP server：

```bash
python -m codegraph_agent.mcp_server --manifest <manifest.yaml>
```

server 通过 manifest 固定：

- `one_hop` 或 `ppr` 方法；
- 图快照、源码根目录和快照 hash；
- `max_nodes`、`max_lines`、`max_bytes` 输出预算。

`bash_only` 不启动 MCP server。模型不能通过工具参数切换方法、快照或预算。

### 2. 只暴露一个工具

MCP server 只暴露：

```json
{
  "name": "codegraph_context",
  "arguments": {
    "query": "string"
  }
}
```

工具返回现有检索 observation 的确定性 JSON envelope。`no_seed`、截断和检索错误
属于正常工具结果，不作为自动回退或跨方法切换的触发器。

### 3. Coding Agent 使用真实 MCP client

`mini-SWE-agent` 的 `bash` 仍由禁网 Docker 容器执行。图工具由宿主机 MCP client
通过 stdio 调用独立 server，图快照和凭据不进入 Agent 容器。

runner 在每个 run 内完成：

```text
start MCP client
-> initialize
-> tools/list and schema validation
-> Agent tool calls
-> tools/call
-> shutdown MCP server
```

MCP 初始化、schema 不匹配或关闭失败会使当前 run 失败，不能静默退回进程内网关。

### 4. 工具契约只允许一个模型可见版本

模型侧声明必须与 `tools/list` 的名称、参数集合、必填字段、类型、长度限制和描述
一致。runner 记录：

- `transport=mcp-stdio`；
- server 模块名；
- 模型可见工具 schema hash；
- `tools/list` 返回 schema hash；
- 启动耗时；
- 每次调用的 transport 和 schema hash。

如果两份声明发生漂移，启动失败，不运行 Agent。

MCP runtime 固定为 `mcp==2.3.0`。该版本的 `MCPServer` 不会自动把
`additionalProperties: false` 写入 `tools/list`；server 在注册工具后显式补上该
字段，client 也要求它必须为 `false`。

### 5. 离线消融与 MCP 传输分开

离线检索基准直接调用检索核心，用来比较固定图、固定 seed 和固定预算下的
`one_hop` 与 `ppr`。MCP 传输只验证系统集成正确性，不作为算法性能实验臂。

真实 Agent 试用比较必要的系统条件，并把 MCP 调用次数、成功率和工具采用情况
写入轨迹。这样不会把传输成本或工具可用性混入检索算法结论。

### 6. 外部接入使用独立服务 manifest

`codegraph-agent prepare-mcp` 从干净 Git checkout 生成独立服务包。服务配置只
包含 repo URL、base commit、检索方法、源码根目录、snapshot 和输出预算，不要求
Agent 镜像、issue、测试命令或模型凭据。生成后的 `mcp-config.json` 使用绝对路径
启动 `codegraph-mcp`。

`codegraph-agent validate-mcp` 对单个服务执行 stdio initialize、`tools/list` 和
schema 校验。它不执行目标仓库代码，也不读取模型或图数据库凭据。

## Consequences

- 项目具备可被其他 MCP Coding Agent 独立接入的检索服务；
- MCP server 生命周期和 schema 成为可审计的 run 证据；
- 每个 run 增加一次 stdio 握手和 schema 校验开销；
- 当前只支持单用户、单 manifest、单 server 进程，不提供网络 MCP 或多租户服务。

## Rejected Alternatives

### 继续使用进程内网关

无法证明 Coding Agent 通过 MCP 使用图检索，不满足当前项目交付目标。

### 在 Agent 容器内启动 MCP server

会扩大图快照、凭据和容器网络边界。MCP server 固定在宿主机运行。

### 让模型选择 MCP 内部方法

会把方法变量和模型决策混在一起。方法继续由 manifest 固定。
