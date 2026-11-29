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
- [ ] 用户批准 Gate B4 样本、重复次数和总预算

## Phase 4: Pre-registered Pilot

- [ ] Task 10: 冻结 Gate B4 任务样本
- [ ] Task 11: 运行预注册配对试跑
- [ ] Task 12: 分析结果并做下一步决策

## Checkpoint B4

- [ ] 所有预注册 run 都在主表中
- [ ] 报告不事后筛选分母
- [ ] 用户审阅后再决定扩大实验或停止 PPR 路线
