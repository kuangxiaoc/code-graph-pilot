# Gate B4 六任务探索性 Pilot 结果

日期：2026-11-29

权威机器可读结果：
[`benchmarks/results/gate_b_pilot.json`](../../benchmarks/results/gate_b_pilot.json)

冻结矩阵：
[`examples/gate-b/pilot/manifest.yaml`](../../examples/gate-b/pilot/manifest.yaml)

## 结论

24 个预注册 run 全部有可审计记录，分母保持为 24。独立验证通过 15 个，验证失败
5 个，验证前失败 4 个，证据缺失 0 个。

| arm | 通过 / 计划 | 验证失败 | 验证前失败 | 描述性通过率 |
| --- | ---: | ---: | ---: | ---: |
| `one_hop` | 7 / 12 | 2 | 3 | 58.3% |
| `ppr` | 8 / 12 | 3 | 1 | 66.7% |
| 合计 | 15 / 24 | 5 | 4 | 62.5% |

PPR 比 one-hop 多 1 次通过、少 1 次验证前失败，但任务层面是 PPR 较高 3 个、
one-hop 较高 2 个、持平 1 个。6 个任务经过“两臂预检都能返回 gold file”的便捷
筛选，每任务只有 2 次重复。这个结果不足以证明 PPR 更好，也不支持统计显著性或
推广到 SWE-bench Verified 总体。

## 协议与证据边界

- 固定模型：`qwen3.7-flash-2026-07-15`，reasoning effort 为 `high`。
- 6 个任务、6 个仓库；每个任务每个 arm 运行 2 次，共 24 次。
- arm 仅为 `one_hop` 与 `ppr`。本轮没有 `bash_only`，所以不能形成正式 H2
  “图工具相对纯 bash 的增量”结论。
- `run_order_seed=20261129`；顺序由主清单的 `run_order` 固定。
- 每 run 配置成本上限为 `$1`，矩阵配置上限为 `$24`。模型服务没有返回实际账单，
  因此 `$24` 不能写成已经证实的实际花费。
- pilot 目录在首次模型运行前尚未纳入 Git；当前 manifest/source hash 可以证明本次
  汇总读取的版本，但 Git 不能独立证明模型运行期间内容没有变化。
- 没有提交选择脚本，无法从 CSV 逐字节重建最终样本。`source.json` 记录了选择规则
  与排除项，但计划要求的“重跑选择脚本并比较 hash”没有满足。
- 主清单没有冻结量化 kill criteria。本次不把任何事后阈值补写成预注册停止规则。
- 6 个镜像 HEAD 在运行前已与数据集 `base_commit` 对照；本地 `source/` 没有 Git
  元数据，因此该结果依赖当时的镜像对照审计。
- 12 份 `task.md` 的原始字节因 CRLF 与冻结 `issue_sha256` 不同；统一换行为 LF 后
  24/24 匹配。两臂和两个 repeat 的处理一致，不破坏 arm 间比较，但不能声称原始
  字节级可复现。

冻结 hash：

```text
pilot/manifest.yaml  01c753ca4ecbff9a5bad9eb6b29cfe7af356dae9e19527b3ed20b162dcbfbc73
pilot/source.json    054205bbf7793350743ba3bf7ad54837e1e9b1fef4b5fde17a6f4b8a695c90b5
selection spec       38ebaeef39f400781a029538e8559e1e3badba577107c3de54b9947c7a12d641
dataset CSV          272d695f1b67beea4b7834019b22ff4a58d7a88df834da48a7a8c8d1b2ec96d7
```

执行期间 SSH 控制连接曾中断。恢复时依据完整 `run_order` 和已有 result 目录只执行
尚未完成的条目，没有重跑任何已完成 run。由于原 runner 会话中断，最终没有打印
`B4_MATRIX_COMPLETE`；矩阵完成性改由 24 份 artifacts 的独立审计证明。

## 全部 24 个 run

状态缩写：`P` 表示独立验证通过；`F` 表示进入验证但测试失败；`N` 表示验证前
失败；`U` 表示证据缺失。所有状态都保留在 `/24` 分母中。

| Seq | 任务 | Arm | R | 状态 | 失败阶段 | Patch |
| ---: | --- | --- | ---: | --- | --- | --- |
| 1 | `psf__requests-2931` | `ppr` | 1 | P | - | `80e184e7173a` |
| 2 | `pytest-dev__pytest-7324` | `ppr` | 2 | P | - | `97c85df73008` |
| 3 | `pydata__xarray-6461` | `one_hop` | 1 | P | - | `ebed4b4970c6` |
| 4 | `pytest-dev__pytest-7324` | `one_hop` | 1 | F | verification | `9eafb016a71e` |
| 5 | `astropy__astropy-7166` | `ppr` | 2 | P | - | `e487e6c9810b` |
| 6 | `psf__requests-2931` | `one_hop` | 1 | P | - | `fcfe776b4e9c` |
| 7 | `scikit-learn__scikit-learn-14141` | `ppr` | 1 | P | - | `11476aa67b90` |
| 8 | `astropy__astropy-7166` | `ppr` | 1 | F | verification | `0e768cf3ece6` |
| 9 | `pydata__xarray-6461` | `one_hop` | 2 | P | - | `ebed4b4970c6` |
| 10 | `mwaskom__seaborn-3069` | `ppr` | 1 | P | - | `d67d45e18748` |
| 11 | `psf__requests-2931` | `ppr` | 2 | P | - | `d4c4b1198c1e` |
| 12 | `pydata__xarray-6461` | `ppr` | 1 | P | - | `72a890aaf28c` |
| 13 | `scikit-learn__scikit-learn-14141` | `ppr` | 2 | P | - | `87492f68fca7` |
| 14 | `pytest-dev__pytest-7324` | `ppr` | 1 | N | patch | 空 patch |
| 15 | `mwaskom__seaborn-3069` | `ppr` | 2 | F | verification | `6a86d07307fb` |
| 16 | `pydata__xarray-6461` | `ppr` | 2 | F | verification | `c6c9b1997ccc` |
| 17 | `scikit-learn__scikit-learn-14141` | `one_hop` | 1 | P | - | `11476aa67b90` |
| 18 | `astropy__astropy-7166` | `one_hop` | 1 | P | - | `e487e6c9810b` |
| 19 | `mwaskom__seaborn-3069` | `one_hop` | 2 | N | patch | 空 patch |
| 20 | `psf__requests-2931` | `one_hop` | 2 | N | patch | 空 patch |
| 21 | `pytest-dev__pytest-7324` | `one_hop` | 2 | F | verification | `1e79c812696e` |
| 22 | `scikit-learn__scikit-learn-14141` | `one_hop` | 2 | P | - | `a23e036751c6` |
| 23 | `astropy__astropy-7166` | `one_hop` | 2 | P | - | `c1c9793a963d` |
| 24 | `mwaskom__seaborn-3069` | `one_hop` | 1 | N | patch | 空 patch |

Seq 7/17、5/18、3/9 的 patch 完全相同。这里只展示前缀，完整 SHA-256、原始 run
id、token usage 和验证返回码在 JSON 中逐 run 保存。

## 工具与资源

| Seq | Bash | Graph calls | 种子状态 | Graph 截断 | Graph bytes | Steps | Wall s | API | Tokens |
| ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 34 | 1 | matched | 1 | 10,493 | 36 | 79.505 | 36 | 357,407 |
| 2 | 59 | 1 | no_seed | 0 | 189 | 60 | 243.456 | 60 | 1,315,694 |
| 3 | 55 | 1 | no_seed | 0 | 193 | 57 | 251.175 | 57 | 1,150,983 |
| 4 | 59 | 1 | matched | 0 | 7,077 | 60 | 241.336 | 60 | 1,161,635 |
| 5 | 22 | 0 | - | 0 | 0 | 23 | 76.152 | 23 | 238,946 |
| 6 | 57 | 1 | matched | 1 | 10,717 | 59 | 174.684 | 59 | 963,155 |
| 7 | 16 | 1 | matched | 1 | 10,393 | 18 | 48.059 | 18 | 157,541 |
| 8 | 37 | 0 | - | 0 | 0 | 39 | 125.898 | 39 | 399,159 |
| 9 | 53 | 0 | - | 0 | 0 | 54 | 197.110 | 54 | 636,394 |
| 10 | 59 | 1 | no_seed | 0 | 189 | 60 | 218.641 | 60 | 1,254,215 |
| 11 | 45 | 2 | matched ×2 | 2 | 20,381 | 48 | 183.105 | 48 | 980,458 |
| 12 | 41 | 1 | no_seed | 0 | 189 | 44 | 140.460 | 44 | 578,849 |
| 13 | 11 | 1 | matched | 1 | 10,393 | 13 | 44.731 | 13 | 94,731 |
| 14 | 59 | 1 | matched | 1 | 12,222 | 60 | 205.307 | 60 | 1,115,881 |
| 15 | 60 | 0 | - | 0 | 0 | 60 | 181.618 | 60 | 1,291,434 |
| 16 | 58 | 1 | no_seed | 0 | 189 | 60 | 214.209 | 60 | 1,168,124 |
| 17 | 11 | 3 | matched, no_seed ×2 | 0 | 4,172 | 16 | 52.394 | 16 | 91,730 |
| 18 | 24 | 1 | matched | 1 | 12,207 | 26 | 71.635 | 26 | 236,596 |
| 19 | 60 | 0 | - | 0 | 0 | 60 | 182.719 | 60 | 1,497,994 |
| 20 | 59 | 1 | matched | 1 | 10,717 | 60 | 183.828 | 60 | 970,613 |
| 21 | 59 | 1 | matched | 0 | 7,077 | 60 | 231.936 | 60 | 1,115,751 |
| 22 | 9 | 1 | matched | 0 | 3,786 | 11 | 34.423 | 11 | 56,082 |
| 23 | 53 | 0 | - | 0 | 0 | 55 | 279.843 | 55 | 1,314,108 |
| 24 | 59 | 1 | no_seed | 0 | 193 | 60 | 171.320 | 60 | 1,249,008 |

| arm | Graph 使用 run | Graph calls | matched | no_seed | 图错误 | 截断 | Steps 中位数 | Wall 中位数 | API | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `one_hop` | 9 / 12 | 11 | 7 | 4 | 0 | 3 | 58 | 183.274s | 578 | 10,444,049 |
| `ppr` | 9 / 12 | 10 | 6 | 4 | 0 | 6 | 46 | 161.039s | 521 | 8,952,439 |

两臂都有 3 个 run 没调用图工具。合计为 1,059 次 bash、21 次图调用、13 次
`matched`、8 次 `no_seed`、0 个带 `error_type` 的图错误、9 次图输出截断和
120,777 bytes 的图工具 observation。21 次图调用的返回码均正常。

所有 1,099 次模型 API 响应都带完整 usage：prompt 19,170,297、completion
226,191、total 19,396,488 tokens。24 个实例成本字段都是 0，不能当作供应商账单。
10/24 个 run 到达 60 步上限，其中 8 个属于 9 个非通过样本；另有 4 个 run 出现
格式错误，但 usage 和轨迹仍完整。

审计时远端没有遗留的 Agent/验证容器或模型代理进程，24/24 个
`secret_leak_detected=false`，trace 中 API key 为 `[REDACTED]`。临时 WSL/Windows
模型凭据和恢复日志已删除；用户本地主 `.env` 未处理。

## 配对结果

| 任务 | O r1 | P r1 | O r2 | P r2 | O 通过 | P 通过 | 方向 |
| --- | --- | --- | --- | --- | ---: | ---: | --- |
| `astropy__astropy-7166` | P | F | P | P | 2 | 1 | one-hop 较高 |
| `mwaskom__seaborn-3069` | N | P | N | F | 0 | 1 | PPR 较高 |
| `psf__requests-2931` | P | P | N | P | 1 | 2 | PPR 较高 |
| `pydata__xarray-6461` | P | P | P | F | 2 | 1 | one-hop 较高 |
| `pytest-dev__pytest-7324` | F | N | F | P | 0 | 1 | PPR 较高 |
| `scikit-learn__scikit-learn-14141` | P | P | P | P | 2 | 2 | 持平 |

12 个同槽位配对中，4 组是两边都通过，3 组仅 PPR 通过，2 组仅 one-hop 通过，
2 组两边都未通过。任务内重复结果仍有反转：astropy、xarray 和 seaborn 的两次
重复没有保持一致，这比单看 8/12 对 7/12 更能说明当前差异的不稳定性。

## 失败与限制

- 4 个空 patch 都发生在验证前：Seq 14、19、20、24。它们不能表述为“官方测试
  失败”，只能表述为 agent 没有产出可验证 patch。
- 5 个验证失败是 Seq 4、8、15、16、21；patch 和 test patch 均可应用，官方测试
  命令返回 1。
- 多个失败 run 到达 60 步上限。该结果可能混合模型行为、步数预算、任务难度与服务
  波动，不作单一原因归因。
- 每臂 12 个 run 不是 12 个独立任务。主分析单位最多是 6 个任务；两次重复不能
  被当作独立样本计算置信区间或 p 值。
- 本轮没有预注册显著性检验、效应量阈值、多重比较方案或量化 kill criteria。
- 样本是先排除无种子或预检不能覆盖 gold file 的任务后得到的便利样本，不能估计
  SWE-bench Verified 总体分布。

## Checkpoint B4 决策

现有证据显示 PPR 有 1 个 run 的描述性优势，也有正反方向的任务内反转；检索覆盖、
步数和 token 的差异与失败模式混在一起。当前最稳妥的结论是“没有足够证据选择
停止 PPR，也没有足够证据扩大为效果声明”。

需要用户在这个检查点决定：

1. 扩大到至少 8 个任务并补 `bash_only` 对照，先冻结新样本、重复次数、预算和
   kill criteria；
2. 保持 6 任务规模，但增加重复次数并修正空 patch/步数上限问题；
3. 停止 PPR 路线，保留 one-hop 或纯 bash 的工程主线。
