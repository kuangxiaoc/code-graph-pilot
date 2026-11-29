# ADR 0007: 图上下文工具采用宿主机内存网关

- 状态: 部分被 ADR 0008 取代（MCP 传输边界改为 stdio）
- 日期: 2026-11-29
- 上位决策: `docs/decisions/0006-sandbox-coding-agent-harness.md`
- 细化 Gate B: `docs/specs/SPEC-gate-b-retrieval.md`
- 取代: ADR 0006 中“图检索经 MCP 适配层暴露”的初步表述
- 后续: `docs/decisions/0008-mcp-graph-context-transport.md`

## Context

Gate A 已证明 `mini-SWE-agent` 可以在禁网容器内完成修改，并由全新容器独立验证。
Gate B 需要增加 `codegraph_context`，同时保持以下条件：

- Agent 容器仍使用 `--network none`；
- 模型密钥和图快照不进入 Agent 容器；
- `one_hop` 与 `ppr` 对模型暴露完全相同的工具；
- 图查询不执行目标仓库代码，也不依赖 Neo4j；
- 查询失败、无种子和输出截断都能进入可比较的轨迹。

`mini-SWE-agent==2.4.6` 默认只向模型暴露 `bash`，并把所有 action 交给容器。直接将
图服务放进容器会扩大网络、凭据和挂载边界；外部 MCP 服务又会增加传输层变量。

## Decision

### 1. 使用宿主机进程内工具网关

Gate B 首轮在运行器进程内增加一个薄适配层：

- 模型可见工具为原有的 `bash`，图实验组另加 `codegraph_context`；
- `bash` 仍由 `DockerEnvironment` 在禁网容器中执行；
- `codegraph_context` 由宿主机 `GraphContextGateway` 执行；
- 两类调用都以标准 `tool_call_id` observation 返回模型；
- 不开放容器网络，也不向容器挂载图快照或数据库凭据。

这里的“宿主机”指受控运行器，不指任意宿主文件系统。网关只能读取运行清单绑定的
仓库根目录和不可变文件哈希。

### 2. 模型工具 schema 保持同槽位

模型只看到：

```json
{
  "name": "codegraph_context",
  "arguments": {
    "query": "string"
  }
}
```

`method`、图快照、提交、预算和输出策略由运行清单固定，模型不能切换。`one_hop`
与 `ppr` 必须使用相同的工具名称、description、JSON Schema 和 observation schema。

工具查询上限为 16,000 UTF-8 字节且不得为空。默认输出预算固定为
`max_nodes=12`、`max_lines=240`、`max_bytes=24000`。单次模型响应最多执行 8 个
工具调用，每个 run 最多执行 64 次图查询。

图 observation 使用独立模板完整传递受预算限制的图结果。bash observation 继续
使用 mini-SWE-agent 原有的 10,000 字符保护，不把两种输出的长度策略混在一起。

### 3. 使用确定性 JSON 图快照

- 快照由 Python AST 离线构建，记录 repo URL、base commit、文件哈希、节点和边；
- 快照在宿主机加载并校验 `snapshot_sha256`；
- 查询只在内存中读取快照，不连接 Neo4j；
- 渲染前再次校验节点文件在快照文件表中，且当前文件 SHA-256 与快照一致；
- 节点路径必须解析到绑定仓库根目录以内。

出现快照哈希不匹配、文件漂移或越界路径时，查询返回结构化错误，不读取目标文件。

### 4. 三个实验臂共享全部非变量条件

| arm | 模型可见工具 | 内部方法 |
| --- | --- | --- |
| `bash_only` | `bash` | 无 |
| `one_hop` | `bash` + `codegraph_context` | `one_hop` |
| `ppr` | `bash` + `codegraph_context` | `ppr` |

`one_hop` 与 `ppr` 使用同一快照、种子提取、排序预算、源码 span 和文本模板。
模型、issue、镜像、步数、成本与超时等条件由同一 manifest 约束。

### 5. 种子和无结果行为固定

种子只按 issue 中的反引号代码、snake_case、CamelCase、点分名称和文件路径做
确定性词法提取。工具不调用额外 LLM。

无匹配时返回 `seed_status=no_seed` 和空节点列表。不得隐式切换语义检索、BM25 或
其他图方法。未知方法、非法查询和快照错误属于工具错误，必须保留在轨迹中。

### 6. 观察与日志

成功 observation 至少包含方法、种子状态、query SHA-256、节点、截断标记、输出
字节和估计 token。运行轨迹记录工具名、参数摘要、耗时、输出 hash 和字节数。

不记录模型/Neo4j 密钥、Authorization header 或完整敏感环境变量。查询原文只写入
已忽略的运行轨迹目录；可提交汇总只保存 hash 和脱敏摘要。

## Consequences

- Gate B 的额外变量被限制为“模型是否获得图工具”或“图工具内部方法”；
- Agent 容器安全边界延续 Gate A；
- 首轮不需要部署 MCP、Neo4j 或容器内图服务；
- 图网关与 Agent 工具循环同进程，故障会影响当前 run，但不会破坏容器隔离；
- 若后续确需跨语言或多用户服务化，再单独评估 MCP、本地 socket 或 mTLS HTTP。

## Rejected Alternatives

### 容器直接查询图或 Neo4j

需要新增网络与数据库凭据，直接破坏 Gate A 的隔离条件。

### 首轮即部署外部 MCP

可以实现，但传输、服务生命周期和认证会成为 Gate B 的额外变量。在单机离线基线
尚未冻结时，不引入这些成本。

### 让模型自行选择 `one_hop` 或 `ppr`

工具行为会成为策略变量，无法把 H1 的检索方法差异与模型选择差异分开。

## 相关

- `docs/decisions/0006-sandbox-coding-agent-harness.md`
- `docs/specs/SPEC-gate-b-retrieval.md`
- `src/codegraph_agent/graph_index.py`
- `src/codegraph_agent/retrieval.py`
- `src/codegraph_agent/ppr.py`
