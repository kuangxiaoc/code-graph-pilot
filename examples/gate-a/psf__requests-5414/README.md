# Gate A: psf requests 5414

这是 Gate A 的固定纵向切片，来源为 SWE-bench Verified 的
`psf__requests-5414`。它只验证一个受控 Coding Agent 闭环，不比较检索方法，
也不能用于支持 PPR 的统计结论。

## 固定输入

- repo: `https://github.com/psf/requests.git`
- base commit: `39d0fdd9096f7dceccbc8f82e1eda7dd64717a8e`
- image:
  `ghcr.io/epoch-research/swe-bench.eval.x86_64.psf__requests-5414@sha256:e201b8fb3f02c2744a7866a87fdb49c1b63367a35c57afe7db318e030414dd2e`
- model: `qwen3.7-flash-2026-07-15`
- Agent: `mini-SWE-agent==2.4.6`
- test:
  `tests/test_requests.py::TestRequests::test_invalid_url`

最终验收清单是 `manifest-v4.yaml`。`manifest.yaml` 到 `manifest-v3.yaml`
保留为运行历史，不覆盖旧结果。

## 运行记录

| run | 预算 | 结果 | 说明 |
| --- | --- | --- | --- |
| `gate-a-requests-5414-qwen37flash-001` | 30 steps | fail / patch | `LimitsExceeded`，Agent 在修改前耗尽步数，生成空 patch |
| `gate-a-requests-5414-qwen37flash-002` | 60 steps | pass | 23 steps，独立验证通过；归档 manifest 曾误取同目录旧文件，属于中间结果 |
| `gate-a-requests-5414-qwen37flash-003` | 60 steps | pass | 48 steps，确认 manifest 归档路径修复；随后发现受保护路径检查仍有二进制/权限变更盲点 |
| `gate-a-requests-5414-qwen37flash-004` | 60 steps | pass | 29 steps，包含最终受保护路径校验和 manifest 归档修复，作为最终验收运行 |

run 004 的关键结果：

```text
status: pass
steps: 29
wall_time_seconds: 105.039
patch_sha256: 2d643be52491fe0ab22e9436b9a42c0f3be5135021981c3ecbdd90163afba164
verification: 7 passed
secret_leak_detected: false
```

验证容器应用 patch 时没有 whitespace warning，patch 应用和测试返回码都是 0。

## 复现命令

```bash
uv run codegraph-agent validate \
  examples/gate-a/psf__requests-5414/manifest-v4.yaml

uv run codegraph-agent run \
  examples/gate-a/psf__requests-5414/manifest-v4.yaml \
  --runs-dir runs \
  --env-file .env
```

每次运行必须使用新的 `run_id`，不能删除或覆盖已有 `runs/<run_id>/`。真实运行需要
百炼 Function Calling 服务和 `QWEN_BASE_URL`、`QWEN_API_KEY`、
`QWEN_MODEL` 环境变量。

## Gate A 证据映射

| 编号 | 证据 |
| --- | --- |
| A1 | manifest 固定仓库、40 位 commit、镜像 digest、精确模型名和 `mini-SWE-agent==2.4.6`；prompt 与官方 test patch 记录 SHA-256 |
| A2 | run 004 在禁网 Agent 容器内完成 29 次工具调用，修改源码并导出非空 patch |
| A3 | Docker 参数包含 `--network none`、`--cap-drop ALL`、`no-new-privileges`、PID/CPU/内存限制；未挂载宿主目录、Docker socket、`.env` 或图数据库凭据 |
| A4 | Agent 容器销毁后创建第二个全新容器；应用 patch 与 test patch 后执行官方测试，结果为 `7 passed` |
| A5 | `trace.json` 记录 58 条消息、29 次模型调用、`exit_status=Submitted`、配置和最终提交 patch |
| A6 | `result.json`、`verification.json`、`resources.json`、`patch.diff` 和 `patch.sha256` 完整 |
| A7 | 001 到 004 依次生成独立 run；预算调整、中间缺陷和最终结果均保留，未覆盖历史 |

## 边界

- 这是一个 Verified 实例的 Gate A 冒烟结果，不是 SWE-bench 分数。
- 当前没有加入 PPR 或其他检索工具，因此不能比较检索收益。
- `runs/` 和 `traces/` 含任务与模型原始轨迹，已由 Git 忽略，不能提交。
- Gate B 前仍需单独确定任务集、重复次数、预算、统计方法和 kill criteria。
