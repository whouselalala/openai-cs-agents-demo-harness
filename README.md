# OpenAI 客服多 Agent Harness 增强版

> 面向航空客服场景的可运行多 Agent 编排示例：将模型建议、人工审批与确定性业务执行分离。

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.128-009688?logo=fastapi&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)

## 为什么这个项目值得关注？

它展示了如何把多 Agent 系统从“能聊天”推进到更可控的工程工作流：

- **模型负责分析与规划**：可选的 OpenAI Agents SDK Supervisor 协调专家 Agent。
- **Harness 负责安全执行**：所有写操作经过任务依赖、工具权限、幂等与审批网关。
- **人工始终保有最终决定权**：改签、座位调整、取消与赔偿分别生成可审计审批记录。
- **可本地运行和验证**：内置管理界面、SQLite 持久化、测试、Docker Compose 与 MCP 服务端。

## 快速开始

```bash
git clone <your-repository-url>
cd openai-cs-agents-demo-harness

python -m venv .venv
# Windows PowerShell
.\\.venv\\Scripts\\Activate.ps1

pip install -r requirements-dev.txt
Copy-Item .env.example .env
python run.py
```

打开 [http://127.0.0.1:8000](http://127.0.0.1:8000) 使用管理界面，或访问
[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) 查看 API 文档。

---

这是一个可独立运行的航空客服多 Agent 工程化示例。它保留了原项目的
航空客服场景和 Handoff 思路，并新增 Supervisor、Task Graph、人工审批、
工具权限、幂等、重试、持久化、Reviewer、MCP 和运行面板。

> 默认模式不需要 API Key。配置 OpenAI API Key 后，Supervisor 会通过
> OpenAI Agents SDK 的 Agents-as-Tools 模式调用多个专家 Agent；无论是否
> 启用模型协作，所有业务写操作都必须通过确定性的 Harness 审批网关。

## 1. 已实现功能

- **混合式多 Agent 编排**
  - 简单只读问题：Triage 直接路由到专业 Agent。
  - 复杂问题：Supervisor 创建任务并协调多个专业 Agent。
  - OpenAI 模式：Supervisor 通过 `Agent.as_tool()` 调用 Flight、Policy、
    Customer Context 和 Reviewer Agent。
- **职责分离**
  - 查询 Agent 只读。
  - Planner 只生成方案。
  - Action Executor 是唯一可执行写操作的角色。
  - Reviewer 在执行前后独立核验。
- **Agent Harness**
  - Run、Task、依赖、状态机和持久化执行记录。
  - 请求复杂度和风险分类。
  - 工具白名单、审批校验、超时、错误分类和指数退避。
  - `operation_id` 唯一约束与赔偿业务幂等。
  - 写入前再次校验任务依赖，避免改签被拒绝后仍调整目标航班座位。
- **Human-in-the-loop**
  - 改签、取消、座位调整和赔偿均生成独立审批记录。
  - 全部审批决定后从持久化任务状态继续执行。
  - 支持批准、拒绝、部分批准和前置条件阻断。
- **MCP**
  - 独立 Streamable HTTP MCP Server。
  - 主应用可通过 `DOMAIN_BACKEND=mcp` 使用 MCP 工具。
  - 写工具需要服务间共享密钥；主应用仍先执行审批和幂等检查。
- **持久化和可观测性**
  - SQLite 默认持久化 Conversation、Message、Run、Task、Approval 和 Tool Invocation。
  - `/api/metrics` 提供运行、任务、审批、工具和重试计数。
  - OpenAI Tracing 可通过环境变量启用。
- **管理界面**
  - 对话区。
  - Task Graph 列表。
  - 审批中心。
  - 工具调用与 `operation_id` 查看。
- **自动测试**
  - 简单查询。
  - 复杂任务拆分和三项审批。
  - 审批恢复。
  - 幂等重放。
  - 拒绝不执行。
  - 任务依赖阻断。
  - 越界请求。

## 2. 架构

```mermaid
flowchart TB
    U[用户] --> API[FastAPI / 静态管理界面]
    API --> H[Harness Runtime]
    H --> C[请求分类器]
    C -->|简单只读| S[专业 Agent]
    C -->|复杂或写请求| M[Supervisor]
    M --> R1[Customer Context Agent]
    M --> R2[Flight Agent]
    M --> R3[Policy Agent]
    M --> P1[Rebooking Planner]
    M --> P2[Compensation Planner]
    M --> V[Reviewer]
    P1 --> A[Approval Store]
    P2 --> A
    A --> E[Action Executor]
    E --> G[Tool Gateway]
    G -->|local| D[Local Domain Service]
    G -->|mcp| MCP[Streamable HTTP MCP Server]
    H --> DB[(Harness Database)]
```

## 3. 目录结构

```text
app/
├── agents/              # 确定性 Agent、OpenAI Supervisor、Agent Registry
├── harness/             # 分类、运行时、持久化、审批和 Tool Gateway
├── services/            # 本地领域服务、MCP 客户端和工厂
├── api.py               # HTTP API
├── mcp_server.py        # 独立 MCP Server
├── models.py            # SQLAlchemy 持久化模型
└── main.py              # FastAPI 应用工厂
ui/                      # 零构建静态管理界面
tests/                   # 自动化测试
scripts/                 # 冒烟测试、重置数据库
docs/                    # 架构和集成说明
```

## 4. 本地启动

### 4.1 创建虚拟环境

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Linux/macOS：

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
cp .env.example .env
```

### 4.2 默认确定性模式

`.env` 保持：

```dotenv
AGENT_MODE=deterministic
DOMAIN_BACKEND=local
```

启动：

```bash
python run.py
```

访问：

```text
http://127.0.0.1:8000
```

API 文档：

```text
http://127.0.0.1:8000/docs
```

## 5. 启用 OpenAI 多 Agent 协作

编辑 `.env`：

```dotenv
AGENT_MODE=openai
OPENAI_API_KEY=你的_API_Key
OPENAI_MODEL=gpt-5-nano
OPENAI_SESSION_DB_PATH=./data/openai_sessions.db
ENABLE_TRACING=false
```

然后运行：

```bash
python run.py
```

OpenAI 协作层使用 Agents SDK `SQLiteSession` 保存同一会话的模型侧历史，只分析 Harness 已读取的可信事实并生成建议。它不持有写工具，
不能绕过审批、Task Graph 或幂等网关。API Key 缺失或模型调用失败时，系统会
安全回退到确定性工作流。

## 6. 启用 MCP 模式

终端一：

```bash
python -m app.mcp_server
```

终端二，将 `.env` 设置为：

```dotenv
DOMAIN_BACKEND=mcp
MCP_SERVER_URL=http://127.0.0.1:8001/mcp
MCP_SHARED_SECRET=replace-with-a-long-random-secret
```

然后启动主应用：

```bash
python run.py
```

MCP Server 默认暴露于 `http://127.0.0.1:8001/mcp`。读取工具可以由领域客户端
使用；写工具还要求 `MCP_SHARED_SECRET`。生产环境应使用独立凭据管理、TLS、
OAuth 或服务网格身份，不应使用示例默认密钥。

## 7. Docker Compose

Compose 默认启动 MCP 领域服务和主 Harness：

```bash
docker compose up --build
```

主界面：`http://127.0.0.1:8000`

MCP：`http://127.0.0.1:8001/mcp`

启用 OpenAI 模式：

```bash
AGENT_MODE=openai OPENAI_API_KEY=你的_API_Key docker compose up --build
```

Windows PowerShell：

```powershell
$env:AGENT_MODE="openai"
$env:OPENAI_API_KEY="你的_API_Key"
docker compose up --build
```

## 8. 测试

```bash
python -m pytest -q
python scripts/smoke_test.py
```

## 9. 演示数据

| 确认号 | 场景 |
|---|---|
| `LL0EZ6` | 普通航班查询、座位或取消 |
| `IRROPS1` | 5 小时延误、转机风险、改签和赔偿 |

复杂请求示例：

```text
确认号 IRROPS1 的航班延误导致错过转机，请改签到最早航班，
安排酒店和餐食，并把座位调整到前排。
```

系统会生成三项独立审批：改签、座位调整、赔偿支持。

## 10. 主要 API

| 方法 | 路径 | 作用 |
|---|---|---|
| POST | `/api/chat` | 创建一次 Harness Run |
| GET | `/api/runs` | 查看最近运行 |
| GET | `/api/runs/{run_id}` | 查看任务、审批和工具详情 |
| POST | `/api/approvals/{id}/decision` | 批准或拒绝操作 |
| GET | `/api/agents` | 查看 Agent Registry |
| GET | `/api/metrics` | 查看轻量运行指标 |
| GET | `/api/health` | 查看应用、数据库和领域后端状态 |

## 11. 生产化注意事项

当前代码是稳定、可运行的工程示例，不应把演示航空数据直接用于真实业务。
上线前至少需要：

1. 使用 PostgreSQL/MySQL 和正式迁移工具；
2. 使用企业身份认证和基于角色的审批权限；
3. 将 MCP 共享密钥替换为 OAuth 2.1、mTLS 或工作负载身份；
4. 对用户、订单和租户关系做强制授权校验；
5. 将指标接入 Prometheus/OpenTelemetry；
6. 配置隐私脱敏、审计留存和数据删除策略；
7. 使用真实航空服务的沙箱环境做合同测试；
8. 根据业务规则增加补偿事务或 Saga；
9. 使用 Redis/数据库锁解决多实例并发审批；
10. 为 Prompt、模型和 Agent Registry 建立版本发布流程。

更多设计见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。
