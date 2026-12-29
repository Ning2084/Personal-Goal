# GoalOS

面向长期个人目标的 Agent Harness，对齐 `Personal_Goal_Harness.md` **§23 技术栈** 与 **§27 验收**。

**验收默认原则**：PostgreSQL / Redis / Docker Sandbox / Temporal / Langfuse / MCP / Casbin / LLM 为硬依赖；**禁止** subprocess、同步 Run、本地-only Trace、启发式 LLM 等静默降级。

## 技术栈（验收默认）

| 层级 | 实现 |
|------|------|
| 前端 | Next.js 15 + React 19 + TypeScript + Tailwind + shadcn 风格组件 |
| 后端 | Python 3.12、FastAPI、Pydantic |
| Agent Loop | 自建 ReAct |
| 数据库 | PostgreSQL 16 + **pgvector** |
| 队列 | Redis Streams |
| 长任务 | **Temporal**（`/start` `/resume` 仅走 Workflow） |
| 策略 | **Casbin**（allow / deny / ask） |
| 工具 | Tool Gateway + **MCP stdio** |
| Sandbox | **仅 Docker** |
| 观测 | **Langfuse** + **OpenTelemetry** |
| 认证 | JWT（默认 `AUTH_REQUIRED=true`） |

## Docker 与启动命令

### 1. 基础设施（必起）

```bash
cd goalos
copy .env.example .env
# 编辑 .env：填写 DeepSeek / Langfuse Key

docker compose up -d postgres redis temporal temporal-ui
```

可选 Langfuse 自建：

```bash
docker compose --profile observability up -d
```

### 2. 后端 API + Worker

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -e ".[dev,openai]"

# 验收栈强校验通过后才会监听端口
python -m goalos.services.api.main

# 另开终端
python -m goalos.services.worker.main
python -m goalos.services.temporal_worker.main
```

### 3. 前端

```bash
cd apps/web
npm install
npm run dev
```

### 4. 一键 Compose（含 api/worker/web）

```bash
docker compose up --build
```

| 服务 | 地址 |
|------|------|
| Next 控制台 | http://127.0.0.1:3000 |
| API / OpenAPI | http://127.0.0.1:8000/docs |
| Temporal UI | http://127.0.0.1:8088 |
| Langfuse（profile） | http://127.0.0.1:3100 |

演示账号：仅当 `GOALOS_AUTH_REQUIRED=false` 时自动创建 `demo@goalos.local`，密码为 `GOALOS_DEMO_PASSWORD`（默认 `goalos-demo`，至少 8 位）。该项为 `true` 时不创建该用户，请在 `/register` 注册。

## 启动强校验（`GOALOS_REQUIRE_STACK=true`）

启动失败即退出（不降级）若缺少：

- PostgreSQL 可达  
- Redis PING  
- Docker 可执行  
- Temporal 可达  
- Langfuse Public/Secret Key  
- DeepSeek `GOALOS_DEEPSEEK_API_KEY`（功能调用唯一 LLM；可兼容旧名 `GOALOS_OPENAI_API_KEY`）  

- Casbin 策略已加载  
- MCP 至少一个 stdio server  

测试豁免：`GOALOS_REQUIRE_STACK=false`（见 `tests/conftest.py`）。

## 测试

```bash
pytest -q
```

## 目录

```text
goalos/
  goalos/
    boot/                 # 验收栈强校验
    agent_kernel/         # ReAct
    governance/           # Casbin / Gateway / MCP
    memory/               # 四层记忆 + pgvector
    observability/        # Langfuse + OTel
    sandbox/              # Docker Sandbox
    services/api|worker|temporal_worker
    mcp_servers/          # 内置 MCP echo（stdio）
  apps/web                # Next.js 控制台
  infra/casbin|postgres|temporal|docker
```
