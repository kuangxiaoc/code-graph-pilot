# Gate B Todo

## Review Gate

- [x] 审查 `tasks/plan.md` 的架构决策、三实验臂、Checkpoint B3 和 Gate B4 边界。

## Phase 1: Contract and Offline Retrieval

- [x] Task 1: 冻结 Gate B 实验协议
- [x] Task 2: 迁移最小 AST 图快照
- [x] Task 3: 实现种子提取与统一上下文渲染
- [x] Task 4: 实现 one-hop 与 PPR

## Checkpoint B1

- [x] 全部离线测试通过
- [x] 图快照可重复构建
- [x] 两种方法共享 schema 和预算
- [x] 人工审查 fixture 与不利结果

## Phase 2: Host-side Tool Integration

- [x] Task 5: 扩展模型工具协议
- [x] Task 6: 实现宿主机图工具网关与路由 Agent
- [x] Task 7: 把实验臂写入 manifest 和 CLI

## Checkpoint B2

- [x] Gate A 回归测试通过
- [x] 三臂 dry-run 可比较
- [x] 容器无网络、凭据和宿主挂载
- [x] 人工审查工具 description 与 observation

## Phase 3: Single-task Smoke

- [x] Task 8: 为固定任务构建并冻结图快照
- [x] Task 9: 执行三臂单任务 smoke

## Checkpoint B3

- [x] 三臂差异仅限规定字段
- [x] 图工具调用有轨迹；失败路径有协议检查
- [x] 容器安全与 Secret 扫描通过
- [x] 用户批准 Gate B4 样本、重复次数和 `$24` 配置上限
- [ ] 未单独冻结量化 kill criteria，不能视为已完成完整 B4 前置门

## Phase 4: Pre-registered Pilot

- [ ] Task 10: 冻结 Gate B4 任务样本（最终样本已执行，但缺选择脚本 hash/重跑证据）
- [x] Task 11: 运行预注册配对试跑（24 个 run 和 artifacts 已收口）
- [ ] Task 12: 分析结果并做下一步决策

## Checkpoint B4

- [x] 所有预注册 run 都在主表中
- [x] 报告不事后筛选分母
- [ ] 用户审阅后再决定扩大实验或停止 PPR 路线

## Phase 5: MCP PPR v1

- [x] Task 13: 外部 MCP service manifest 与一条准备命令
- [x] Task 14: 多源 seed、全量排名后文件聚合
- [x] Task 15: 六条 issue 与五条真实 Agent 轨迹查询的固定离线消融
- [x] Task 16: 冻结并运行八个任务的 `bash_only`/`mcp_ppr` 配对试用
- [x] Task 17: 加固镜像归一化、未执行验证记录和图输出截断口径
- [x] 外部 Agent 快速接入文档
- [x] 将五条 raw trace 查询补入固定离线协议

## Phase 6: 暂停扩展与重整交付

- [x] 停止 23 任务三臂扩展；不再通过重试补成 69-run 矩阵
- [x] 保留已完成结果，并把未完成 run 作为证据边界记录
- [x] 清理可安全再生的本地 Python 缓存和 macOS 元数据
- [x] 在 `HANDOFF.md` 收口新会话交接、失败路径和下一阶段起点
- [ ] 收束 MCP PPR v1 的安装、验证、演示和结果说明
- [ ] 在目标 Linux 服务器按 `SERVER_START.md` 完成一次外部 clone 自检，
      记录测试数量和 `MCP_DEMO_OK`
- [ ] 为 seed 覆盖与文件级检索选择一个范围明确的下一研究切片
- [ ] 只有迁移到稳定 Linux runner 后，才重新评估真实 Agent 扩展实验

## Phase 7: 求职交付停止线

- [x] 完成 12 个新任务、3 个实验臂、共 36 个真实 Agent run
- [x] 生成 36-run 机器可读结果
- [x] 生成 36-run 结果说明、README 和 HANDOFF 状态更新
- [x] 完成项目总览 HTML
- [x] 完成面试问答
- [x] 合并、推送仓库
- [x] 范围决定：本轮取消第三方 Coding Agent MCP smoke；该项未验证，不作为停止线

停止线：仓库链接、结果表/机器 JSON、项目总览 HTML 和面试问答齐备后停止增加实验，
开始投递。
