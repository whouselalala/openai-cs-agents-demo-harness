# 架构与运行流程

## 1. 设计原则

1. **LLM 不拥有最终写权限**：模型可以提出建议，不能直接修改订单。
2. **先读、再计划、再审批、再执行、最后核验**。
3. **Harness 是事实来源**：任务、审批和工具执行状态以数据库为准。
4. **每个写操作独立审批**：允许部分批准和部分拒绝。
5. **执行时重新校验前置条件**：审批期间业务状态可能已经变化。
6. **双层幂等**：Harness ToolInvocation 唯一键与领域补偿 operation_id。
7. **模型调用可降级**：OpenAI 层异常不会破坏确定性业务工作流。

## 2. 简单请求

```mermaid
sequenceDiagram
    participant U as 用户
    participant H as Harness
    participant T as Triage
    participant F as Flight Agent
    participant D as Domain Service

    U->>H: 查询航班状态
    H->>T: 分类
    T->>F: 路由到只读专家
    F->>D: 查询订单和航班
    D-->>F: 可信事实
    F-->>H: 结构化结果
    H-->>U: 返回回答
```

简单请求不会创建审批，也不会调用 Action Executor。

## 3. 复杂请求

```mermaid
flowchart TD
    A[用户复杂请求] --> B[分类与风险识别]
    B --> C[创建 Run]
    C --> D[并行读取订单 航班 政策]
    D --> E[Rebooking Planner]
    D --> F[Compensation Planner]
    E --> G[Reviewer 执行前审核]
    F --> G
    G -->|通过| H[为每项写操作创建 Approval]
    G -->|拒绝| X[Run Failed]
    H --> I[等待全部审批决定]
    I --> J[Action Executor]
    J --> K[写入前重新检查订单和任务依赖]
    K -->|满足| L[Tool Gateway]
    K -->|不满足| M[阻断该项操作]
    L --> N[幂等检查 超时 重试]
    N --> O[Local 或 MCP Domain]
    O --> P[Reviewer 执行后核验]
    M --> P
    P --> Q[Supervisor 最终答复]
```

## 4. 审批恢复

本实现将 Run、Task、Approval 和 ToolInvocation 全部保存到数据库。每次审批决定
都重新读取状态；只有全部审批不再为 `pending` 时，才进入恢复流程。

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> running
    running --> waiting_approval
    waiting_approval --> running: 全部审批已有决定
    running --> succeeded
    running --> failed
    waiting_approval --> cancelled: 全部拒绝或全部被阻断
```

与纯内存恢复相比，数据库状态可以跨 HTTP 请求和进程重启保留。当前轻量实现
在服务重启后由用户再次打开 Run 或提交审批触发恢复；生产系统可增加启动扫描器
或持久化工作流引擎自动恢复。

## 5. 工具网关

```mermaid
flowchart TD
    A[Action Executor 请求写工具] --> B{审批是否有效}
    B -->|否| X[拒绝]
    B -->|是| C[生成 operation_id]
    C --> D{已有 ToolInvocation}
    D -->|成功| E[返回历史结果]
    D -->|运行中| F[拒绝并发重复]
    D -->|无或失败可重试| G[标记 running]
    G --> H[执行工具并设置超时]
    H -->|成功| I[保存响应]
    H -->|临时错误| J{重试次数}
    J -->|未超限| K[指数退避]
    K --> H
    J -->|超限| L[标记 failed]
    H -->|业务错误| L
```

## 6. 部分审批依赖

改签和目标航班座位调整存在依赖。用户可能拒绝改签，却批准座位调整。系统不会
盲目执行座位工具，而是在执行前重新读取订单：目标航班不在当前 itinerary 时，
该 Task 被标记为 `cancelled/blocked`。其他独立操作，例如赔偿，仍可继续。

## 7. OpenAI 协作层

OpenAI 模式使用一个 Manager/Supervisor，并将四个专家作为工具：

```mermaid
flowchart LR
    S[Supervisor] --> F[Flight Expert as tool]
    S --> P[Policy Expert as tool]
    S --> C[Customer Expert as tool]
    S --> R[Reviewer Expert as tool]
```

输入只包含 Harness 已读取的可信事实，并使用 Agents SDK `SQLiteSession` 按会话保存模型侧历史。输出为 `SupervisorAdvice` 结构化模型。
它不持有业务写工具，调用失败时返回 `None`，确定性工作流继续运行。

## 8. MCP 边界

主应用通过 `MCPDomainService` 调用独立 Streamable HTTP Server。写调用的顺序为：

```text
Approval -> Task dependency validation -> ToolGateway idempotency
-> MCP shared-secret authentication -> Domain transaction
```

共享密钥只是演示级服务认证。生产环境应采用 OAuth 2.1、mTLS 或平台工作负载身份。

## 9. 数据模型

- `conversation`：会话容器。
- `message`：用户与系统消息。
- `agent_run`：一次完整请求。
- `agent_task`：可追踪任务步骤及依赖。
- `approval`：人工审批决定。
- `tool_invocation`：写工具调用、参数、结果、重试与唯一 operation_id。
- `flight`、`booking`、`compensation_case`：演示领域数据。

## 10. 测试范围

自动测试验证：

- 健康检查；
- 简单只读路由；
- 复杂任务进入等待审批；
- 全部批准后执行并核验；
- 重复审批不会重复写；
- 取消被拒绝时无工具调用；
- 越界请求被 Triage 拒绝；
- 改签拒绝后，依赖座位操作被阻断而独立赔偿继续。
