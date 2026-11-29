# SPEC: Coding Agent Gate A 纵向切片

- 状态: 单实例纵向切片已通过（2026-11-29）
- 日期: 2026-11-29
- 上位决策: `docs/decisions/0006-sandbox-coding-agent-harness.md`
- 目标: 用一个固定任务证明 Coding Agent 可以在受控环境中完成读取、修改、生成
  patch 和独立验证，并留下可重放轨迹。

## 非目标

- 不比较 PPR、一跳检索或 BM25 的统计效果；
- 不比较多个模型；
- 不建设通用 Coding Agent 平台；
- 不接入 SWEGemma/ADK；
- 不恢复或扩展 LangGraph 四节点原型；
- 不运行完整 SWE-bench 榜单。

## 固定输入

一次 Gate A 运行必须由一个版本化任务清单固定：

```yaml
task_id: <task-id>
repo_url: <repo-url>
base_commit: <40-char-sha>
image: <image-name>@sha256:<digest>
issue: <issue-file>
test_command: <verification-command>
model_id: <provider/model-revision>
model_parameters: <recorded-json>
agent_commit: <mini-SWE-agent-commit>
tool_manifest: <manifest-file>
max_steps: <integer>
timeout_seconds: <integer>
```

Gate A 只允许一个任务、一个模型和一个执行镜像。任何输入发生变化都生成新的
`run_id`，不得覆盖旧结果。

## 运行架构

```text
任务控制器 / 宿主机
├── 模型代理（持有模型凭据）
├── 工具网关（持有 Neo4j 凭据，接收白名单请求）
├── 运行清单与轨迹接收端
├── Agent 容器（mini-SWE-agent + 代码副本）
└── 验证容器（全新环境，应用 patch 并运行测试）
```

Agent 容器与验证容器必须分离。Agent 容器中的测试只用于 Agent 自检；Gate A 的
正式验证结果只能来自验证容器。

## 信任边界

### 允许

- Agent 在任务目录内读取、写入和执行命令；
- Agent 通过窄网关调用模型和 PPR/图查询；
- 运行结束后通过显式接口导出 patch、日志和结果；
- 使用预装在镜像中的依赖。

### 禁止

- 挂载宿主机 home、Docker socket、SSH key、云凭据或项目 `.env`；
- 在 Agent 容器内保存模型 API key 或 Neo4j 密码；
- 默认开放任意出站网络；
- 使用 privileged container；
- 通过供应商环境变量隐式继承宿主机敏感配置；
- 用 Agent 自己运行的测试替代独立验证。

## 产物

建议目录：

```text
runs/<run_id>/
├── manifest.yaml
├── task.md
├── trace.jsonl
├── patch.diff
├── patch.sha256
├── agent-stdout.log
├── agent-stderr.log
├── verification.json
├── resources.json
└── result.json
```

`result.json` 至少包含：

```yaml
status: pass | fail
failure_stage: input | environment | agent | patch | verification | trace | security
steps: <integer>
wall_time_seconds: <number>
model_id: <string>
agent_commit: <string>
image_digest: <string>
patch_sha256: <string>
tests_passed: <boolean>
secret_leak_detected: <boolean>
```

## 工具与轨迹

- 工具清单必须在运行前生成 hash，并写入 `manifest.yaml`。
- 工具调用记录参数、返回值摘要、开始/结束时间、退出码和错误类别。
- 完整环境变量、模型密钥、Neo4j 凭据和敏感 headers 不进入轨迹。
- 轨迹必须能够还原：读取了哪些文件、执行了哪些命令、何时生成 patch、何时结束。
- 模型请求不足以保证逐 token 回放时，应记录足以分析决策路径的 prompt hash、
  模型参数、响应摘要和工具状态。

## 验收标准

| 编号 | 检查 | PASS 条件 |
| --- | --- | --- |
| A1 | 输入冻结 | 任务、repo、commit、镜像、模型、Agent commit 和工具清单均可追溯 |
| A2 | Agent 闭环 | Agent 在沙箱内完成读取、修改、命令执行和 patch 生成 |
| A3 | 环境隔离 | 宿主机凭据、Docker socket 和图数据库凭据在 Agent 容器中不可见 |
| A4 | 独立验证 | patch 在全新容器应用，正式测试由验证容器执行 |
| A5 | 轨迹完整 | 可从 trace 还原工具序列、patch 和结束原因 |
| A6 | 结果记录 | patch hash、测试结果、耗时、步数和失败阶段完整 |
| A7 | 可重跑 | 同一 manifest 能从空目录再次启动；差异有明确记录 |

Gate A 的“可重跑”指运行流程和产物结构可重复，不要求模型输出逐 token 相同。

## 当前验收证据

最终固定清单：
`examples/gate-a/psf__requests-5414/manifest-v4.yaml`

| 编号 | run 004 证据 |
| --- | --- |
| A1 | 仓库、base commit、镜像 digest、模型快照和 `mini-SWE-agent==2.4.6` 均已固定；prompt 与官方 test patch 记录 hash |
| A2 | Agent 在禁网容器中完成 29 次工具调用并导出非空源码 patch |
| A3 | 无宿主挂载、Docker socket 或图数据库凭据；Docker 使用 `--network none`、`--cap-drop ALL` 和 `no-new-privileges` |
| A4 | Agent 容器销毁后启动第二个全新容器；应用 patch 和官方 test patch，测试结果为 `7 passed` |
| A5 | `trace.json` 保存 58 条消息、模型与工具配置、29 次模型调用和 `Submitted` 结束状态 |
| A6 | `patch_sha256`、测试结果、耗时、步数、资源限制和失败阶段字段完整 |
| A7 | 001 到 004 使用独立 run，记录了预算失败、中间实现缺陷修复和最终通过，没有覆盖旧结果 |

完整运行记录与边界见
`examples/gate-a/psf__requests-5414/README.md`。

## 停止条件

出现以下任一情况，Gate A 失败：

- Agent 读取到宿主机凭据或绕过工具网关；
- 容器具有宿主级权限，或可访问未批准的宿主资源；
- Agent 自检通过，但全新验证环境失败且差异无法解释；
- 没有最终 patch、测试结果或可分析轨迹；
- 关键版本只记录浮动标签，无法定位实际实现；
- 为了得到 PASS 删除测试、修改断言或放宽 `CONSTRAINTS.md`。

## Gate B 接口

Gate A 通过后，Gate B 才可以在同一任务上加入检索条件：

1. 同槽位：`codegraph_context(method=one_hop)` 对 `codegraph_context(method=ppr)`；
2. 工具可用性：无 `codegraph_context` 对提供 `codegraph_context(method=ppr)`；
3. 两组的模型、提示模板、工具描述、上下文 token 上限、步数和时限保持一致。

Gate B 仍只验证配对运行是否成立。任务扩展、重复次数、统计阈值和 kill criteria
必须另写实验协议。

工具边界、图快照格式和三臂协议已由
`docs/decisions/0007-graph-context-tool-boundary.md` 与
`docs/specs/SPEC-gate-b-retrieval.md` 固定。

## Open Questions

1. B4 的任务集、重复次数、预算与统计方法。
