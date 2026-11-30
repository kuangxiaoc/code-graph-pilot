# Task 16 八任务真实 Agent 配对试用结果

日期：2026-11-30

权威机器可读结果：
[`task16_agent_trial.json`](../../benchmarks/results/task16_agent_trial.json)

预注册协议：
[`manifest-task16.yaml`](../../examples/gate-b/pilot/manifest-task16.yaml)

选样与预检记录：
[`source-task16.json`](../../examples/gate-b/pilot/source-task16.json)

## 结论

16 个预定 run 全部执行并保留在 `/16` 分母中，没有替换或事后删题。独立验证通过
7 个、失败 9 个。`bash_only` 通过 4/8，`mcp_ppr` 通过 3/8。

8 个任务配对中：

- MCP PPR 独赢 1 个；
- bash 独赢 2 个；
- 双方都通过 2 个；
- 双方都未通过 3 个。

这个结果不支持“PPR 比纯 bash 更有效”的声明。它支持的是：MCP 接入链路和独立
验证链路在固定任务上可以运行，图工具会被模型采用，但本次配对结果整体没有显示
MCP PPR 优势。

## 冻结与证据

- 冻结提交：
  `b07f796107d4d2da1f1ac84f3b1772d1ac30df53`。
- 协议 SHA-256：
  `e86828dd8ff779d4751e8b38eecd1b36fb6d7499125eaff1df7b71f235de964d`。
- Source manifest SHA-256：
  `27cd0cf220380f35fe4f515f494f66d4674c0a21fe642ad0a7fa51bdf0b339d6`。
- 汇总结果 JSON SHA-256：
  `5e3b20be2b10db5a8e29c8645034a29ccd85793f764d7fc1ddf2265a47b33548`。
- SWE-bench Verified CSV SHA-256：
  `272d695f1b67beea4b7834019b22ff4a58d7a88df834da48a7a8c8d1b2ec96d7`。
- 模型：`qwen3.7-flash-2026-07-15`，reasoning effort 为 `high`。
- 每 run 上限：60 steps、`$1`、Agent 30 分钟、单命令 120 秒、2 CPU、4 GiB。
- 每任务每臂运行 1 次。任务块与臂顺序由 `selection_seed=20261130` 对应的固定
  `run_order` 决定。
- `$16` 是 16 × `$1` 的配置上限。模型服务不向 runner 返回实际账单。

8 个 `mcp_ppr` manifest 在模型运行前都完成 MCP initialize、`tools/list` 和实际
查询预检：

```text
transport                    mcp-stdio
mcp version                  2.3.0
model tool schema SHA-256    398a8ac9b72ff45e00bb9945a573e535cce4ebfd859e02ea193fccb56e04db58
tools/list schema SHA-256    d8748562fbc51bd2a31d1b78f5a4bb7e9eaba5d816b64d4c64dd15eebc93e084
```

## 全部 16 个 run

状态缩写：`P` 为独立验证通过，`F` 为失败。

| Seq | 任务 | Arm | 状态 | 失败阶段 | Steps | Wall s | Tokens | Bash | Graph | Seed |
| ---: | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | `matplotlib__matplotlib-24627` | bash | F | verification | 60 | 147.541 | 961,549 | 60 | 0 | - |
| 2 | `matplotlib__matplotlib-24627` | PPR | P | - | 60 | 191.897 | 1,161,176 | 58 | 2 | matched x2 |
| 3 | `sphinx-doc__sphinx-9367` | PPR | F | environment | 0 | 2.876 | 0 | 0 | 0 | - |
| 4 | `sphinx-doc__sphinx-9367` | bash | F | environment | 0 | 1.003 | 0 | 0 | 0 | - |
| 5 | `mwaskom__seaborn-3069` | bash | P | - | 60 | 177.236 | 1,432,307 | 60 | 0 | - |
| 6 | `mwaskom__seaborn-3069` | PPR | F | verification | 60 | 161.775 | 1,377,996 | 59 | 1 | matched |
| 7 | `pydata__xarray-6461` | PPR | F | verification | 60 | 223.898 | 1,235,878 | 59 | 1 | matched |
| 8 | `pydata__xarray-6461` | bash | F | verification | 59 | 221.301 | 813,645 | 58 | 0 | - |
| 9 | `astropy__astropy-7166` | bash | P | - | 33 | 77.723 | 271,356 | 32 | 0 | - |
| 10 | `astropy__astropy-7166` | PPR | P | - | 34 | 122.390 | 530,224 | 31 | 1 | matched |
| 11 | `psf__requests-2931` | PPR | F | verification | 39 | 130.511 | 780,948 | 35 | 3 | matched x3 |
| 12 | `psf__requests-2931` | bash | P | - | 60 | 127.216 | 805,004 | 59 | 0 | - |
| 13 | `scikit-learn__scikit-learn-14141` | PPR | P | - | 14 | 41.795 | 62,347 | 13 | 0 | - |
| 14 | `scikit-learn__scikit-learn-14141` | bash | P | - | 18 | 41.401 | 88,286 | 16 | 0 | - |
| 15 | `pytest-dev__pytest-7324` | bash | F | verification | 60 | 210.973 | 1,258,238 | 60 | 0 | - |
| 16 | `pytest-dev__pytest-7324` | PPR | F | verification | 55 | 176.279 | 1,015,169 | 52 | 2 | matched x2 |

## 配对结果

| 任务 | bash | MCP PPR | 方向 |
| --- | --- | --- | --- |
| `astropy__astropy-7166` | 通过 | 通过 | 持平通过 |
| `matplotlib__matplotlib-24627` | 验证失败 | 通过 | 仅 MCP PPR |
| `mwaskom__seaborn-3069` | 通过 | 验证失败 | 仅 bash |
| `psf__requests-2931` | 通过 | 验证失败 | 仅 bash |
| `pydata__xarray-6461` | 验证失败 | 验证失败 | 都未通过 |
| `pytest-dev__pytest-7324` | 验证失败 | 验证失败 | 都未通过 |
| `scikit-learn__scikit-learn-14141` | 通过 | 通过 | 持平通过 |
| `sphinx-doc__sphinx-9367` | 环境失败 | 环境失败 | 都未通过 |

## Arm 汇总

| Arm | 通过 | 失败 | Steps 总计 / 均值 / 中位数 | Wall 总计 / 均值 / 中位数 | API calls | Tokens | Graph calls |
| --- | ---: | ---: | --- | --- | ---: | ---: | ---: |
| `bash_only` | 4 / 8 | 4 | 350 / 43.75 / 59.5 | 1,004.394s / 125.549s / 137.379s | 350 | 5,630,385 | 0 |
| `mcp_ppr` | 3 / 8 | 5 | 322 / 40.25 / 47 | 1,051.421s / 131.428s / 146.143s | 322 | 6,163,738 | 10 |

Token 合计为 prompt 11,670,873、completion 123,250、total 11,794,123、cached
10,625,536、reasoning 52,665。数值来自模型 API usage，不是供应商账单。步骤和
token 差异混合了任务难度、模型行为、失败阶段和步数截断，不能作效率结论。

## MCP 与工具采用

| 检查 | 结果 |
| --- | ---: |
| 预定并记录的 run | 16 / 16 |
| PPR run 启动 MCP stdio | 8 / 8 |
| PPR run 实际调用图工具 | 6 / 8 |
| 实际图调用走 `mcp-stdio` | 10 / 10 |
| 图调用 `seed_status=matched` | 10 / 10 |
| 图调用错误 | 0 |
| 图输出截断 | 10 / 10 |
| Secret 泄漏 | 0 |

`scikit-learn__scikit-learn-14141` 的 PPR run 没有调用图工具，但独立验证通过，
因此不能把通过归因给 PPR。Sphinx 的 PPR run 也没有图调用，但原因是环境检查在
Agent 创建前失败。10 次实际图调用共返回 110,070 bytes，没有 `no_seed`。

## 失败分类

- Sphinx 两臂都在镜像启动后的 Git clean-worktree 检查处失败，返回
  `container worktree is not clean`，steps 均为 0。只读检查确认该镜像在固定
  commit 上仍带有 tracked 修改 `setup.py` 和 `tox.ini`；具体文件名来自运行后的
  外部只读镜像检查，不是 run trace 中的字段。两臂的 `verification.json` 均为空
  对象，因此不计入“完整独立验证”的 14 个 run。
- Sphinx 的后续无模型复核在一次性禁网容器中先执行 `git reset --hard HEAD`，
  再应用官方 gold patch 和 test patch；官方测试返回 0，结果为 `1 passed`。这说明
  Task 16 的 Sphinx 失败来自运行器对镜像 tracked 改动的处理，不是 gold patch
  或测试环境不可用。运行器已改为记录并归一化这类镜像差异。
- 其余 14 个 run 都生成了非空 patch；14/14 的主 patch 和 test patch 均成功应用。
- 这 14 个 run 中 7 个官方测试返回 0，7 个返回 1。
- 这 7 次测试失败均满足主 patch apply 返回 0、test patch apply 返回 0，且失败输出
  包含对应官方测试断言；它们继续作为 Agent 失败结果保留，不作基础设施重跑。
- 没有 agent、MCP、patch apply、security 或 cleanup 阶段失败。
- Trace 退出状态为 `Submitted=8`、`LimitsExceeded=6`、`AgentNotCreated=2`。
- Task 16 中图调用的 `truncated=true` 来自旧实现把全部排名候选数与最终渲染节点数
  比较，不等价于输出预算耗尽。该历史字段保持原值；后续实现已改为只按最终选择集
  判断输出截断。

## 解释限制

- 8 个固定任务不是 SWE-bench Verified 的随机样本；其中 6 个来自既有 pilot，2 个
  来自运行前冻结的确定性扩展规则。
- Sphinx 原计划用于覆盖 `no_seed`，但 Task 14 的多源 seed 在预检时已使其变为
  `matched`；随后镜像 clean-worktree 检查又使两臂在 Agent 启动前失败。
- 每任务每臂只有一个 run，不能计算置信区间、p 值或总体通过率。
- MCP 采用率只描述本次 8 个固定任务，不证明图工具在一般 Coding Agent 任务中会
  被采用。
- 失败包含模型能力、任务难度、镜像状态和 60-step 截断等未分离因素，不能把通过率
  差异单独归因给 PPR。

原始 run artifacts 保存在实验室主机：

```text
/home/nianlong/code-graph-pilot-v1/runs/task16/
```

每个目录保留 `manifest.yaml`、`task.md`、`test.patch`、`trace.json`、
`verification.json`、`resources.json`、`result.json`，以及存在 patch 时的
`patch.diff` 和 `patch.sha256`。
