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

Windows 一键（Docker + API + 两个 Worker + 前端）见仓库根目录 [`启动.md`](../启动.md)：

```powershell
uv sync --extra dev
powershell -File scripts\start-all.ps1
```

只启后端：`powershell -File scripts\start-backend.ps1`。分窗口时一律 `uv run`，不要直接 `python`：

```powershell
uv run python -m goalos.services.api.main
uv run python -m goalos.services.temporal_worker.main
uv run python -m goalos.services.worker.main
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

## 默认任务

新闻报道、影视推荐、小说推荐、旅游规划、饭馆推荐、建立一个长期目标。产品行为见仓库根目录 [README](../README.md)。

长期目标只填手写目标和周数。创建请求不等待清单；清单由后台任务生成。任务名形如 `4周学Agent开发`，不加括号。清单未生成时，任务页的「任务清单」按钮不可点击。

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

```powershell
uv run pytest -q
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
