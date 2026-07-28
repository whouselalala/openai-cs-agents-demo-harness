# 与原 openai-cs-agents-demo 的集成方式

本增强版是可独立运行的后端与管理界面，不是对上游仓库的逐行补丁。这样设计的
目的是先提供可测试、可持久化且不依赖 ChatKit 内部 API 的稳定基线。

## 推荐合并策略

1. 在原仓库中新建 `harness-backend/`，复制本项目全部内容；
2. 保留原 `python-backend/` 作为官方演示对照；
3. 先通过本项目静态 UI 验证 Harness；
4. 原 Next.js/ChatKit 前端需要展示审批和 Task Graph 时，调用：
   - `POST /api/chat`
   - `GET /api/runs/{run_id}`
   - `POST /api/approvals/{approval_id}/decision`
5. 等前端适配完成后，再决定是否删除旧内存后端。

## 功能映射

| 原能力 | 增强版位置 |
|---|---|
| Triage / Handoff | `app/harness/classifier.py`、确定性专业 Agent |
| 多 Agent | `app/agents/openai_runtime.py` |
| Function Tools | `app/services/domain.py`、`app/harness/tool_gateway.py` |
| Guardrails | 分类器、Agent 权限、Tool Policy、Reviewer |
| 内存 Thread | SQLAlchemy Conversation/Message |
| Agent 事件展示 | Run/Task/Approval/ToolInvocation API 和静态 UI |

## 为什么不直接复制原前端

原前端围绕 ChatKit 的 Thread/Item 协议构建，而 Harness 需要额外展示任务依赖、
审批状态、幂等键和恢复结果。直接在原协议中硬塞这些字段会增加耦合。本项目先用
清晰的 REST 资源建立稳定契约，再由原前端按需适配。
