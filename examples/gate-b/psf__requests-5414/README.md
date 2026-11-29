# Gate B: psf__requests-5414

单任务接口 smoke 使用与 Gate A manifest v4 相同的任务来源：

- repo: `https://github.com/psf/requests.git`
- base commit: `39d0fdd9096f7dceccbc8f82e1eda7dd64717a8e`
- image: `ghcr.io/epoch-research/swe-bench.eval.x86_64.psf__requests-5414@sha256:e201b8fb3f02c2744a7866a87fdb49c1b63367a35c57afe7db318e030414dd2e`
- issue SHA-256: `08faa0ea47836476b5f4b3709c06a00569996ccc654011299f9c8587cd7007ba`
- test patch SHA-256: `46e0fcf881a426fb44dcd64c29be1f1d81113fcbfffe658404fc6298bc028a53`

图快照的规范内容 hash 为
`2e524c95c00c8b7b335a055dd2ec7ceffd0f546b133bf0ae5daaaccf9d6ea682`，
文件本身 SHA-256 为
`621d1e624f6c1e9ec119afa9fa36f3d444c940ee8549a78403f66e31c83adc8c`。
快照包含 35 个 Python 文件、977 个节点、2510 条边和 0 个解析残差；
issue 提取到种子 `requests.exceptions:InvalidURL`。

宿主机任务源码放在忽略目录 `source/psf__requests-5414`。三份 manifest 通过
`../../../source/psf__requests-5414` 绑定它，容器不接收该目录、snapshot 或图预算。
源码可直接从上述固定 image 的 `/testbed` 提取，不应使用浮动分支。

one-hop 和 PPR 的离线查询都返回 `requests/models.py`。三条运行只用于验证工具接口、
轨迹和独立验证结构，不能用于判断 PPR 优劣。

2026-11-29 的三臂 smoke 各完成一次真实运行，独立验证均为 `7 passed`。
`bash_only` 发生 43 次 bash、0 次图调用；`one_hop` 发生 54 次 bash、2 次图调用；
`ppr` 发生 47 次 bash、1 次图调用。三次运行均未检出 Secret 泄漏，也没有遗留容器。
完整指标和 patch hash 见
[`benchmarks/results/gate_b_smoke.json`](../../../benchmarks/results/gate_b_smoke.json)。
