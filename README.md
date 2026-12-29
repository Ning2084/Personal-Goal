# Personal Goal

GoalOS 是面向长期个人目标的 Agent Harness。它负责规划、在固定技术栈上执行，并把结果送到 Web 控制台和收件箱。

默认 `GOALOS_AUTH_REQUIRED=true`，不会创建演示用户，请在控制台注册页建账号。仅当该项为 `false` 时，启动会创建 `demo@goalos.local`，密码为 `GOALOS_DEMO_PASSWORD`（默认 `goalos-demo`，至少 8 位）。密钥只放在 `goalos/.env`，不要提交到仓库。

## 生活目标

| 类型 | 产出 |
| --- | --- |
| 新闻报道 | 定时新闻摘要，并核对链接 |
| 影视推荐 | 电影与剧集推荐 |
| 小说推荐 | 阅读推荐 |
| 旅游规划 | 行程方案，不代订、不支付 |
| 饭馆推荐 | 餐厅建议，支持按位置检索 |
| 建立一个长期目标 | 按周列出一件要完成的事，创建后在后台生成清单 |

控制台包含注册与登录、任务对话、任务清单、审批、收件箱和设置。

### 长期目标

创建时手写「目标」和「周数」，不选类型、不填每周小时。模型判断是学技术、减肥还是生活目标，任务名写成 `4周学Agent开发`、`12周减肥10kg`，不加括号。

清单在创建返回后于后台生成。任务页上「任务清单」在清单出来之前是浅底灰字，不能点击。打开后两列是「每周要求」和「完成核对」，每周只列一件事。只有本周可以核对，也可以提前核对。提前核对后，后面各周从提交当天重新排开。过了本周还没核对，结束日记到当天，状态为未完成；之后再核对则记为超时完成。

周数下面可选「每天发送任务重点」：按本周任务每天发一条、不重复，发到已设置的邮箱。本周超时未核对就停发；提前核对后，下一次改为发下一周。

## 技术栈

| 层级 | 实现 |
| --- | --- |
| 前端 | Next.js 15、React 19、TypeScript、Tailwind |
| 后端 | Python 3.12、FastAPI、Pydantic |
| Agent Loop | 进程内 ReAct |
| 数据库 | PostgreSQL 16 + pgvector |
| 队列 | Redis Streams |
| 长任务 | Temporal；启动与恢复走 Workflow |
| 策略 | Casbin（`allow` / `deny` / `ask`） |
| 工具 | Tool Gateway + MCP stdio |
| Sandbox | 仅 Docker |
| 观测 | Langfuse + OpenTelemetry |
| 模型 | DeepSeek |

`GOALOS_REQUIRE_STACK=true` 为默认值。缺少 PostgreSQL、Redis、Docker、Temporal、Langfuse 密钥、DeepSeek 密钥、Casbin 策略或 MCP server 时，API 启动即退出。测试里设为 `GOALOS_REQUIRE_STACK=false`。

## 环境

- Docker Desktop
- Python 3.12 与 [uv](https://docs.astral.sh/uv/)
- Node.js 20 或更新版本
- DeepSeek API Key，以及 Langfuse 的 Public Key 与 Secret Key

## 快速启动（Windows）

在 `goalos` 目录：

```powershell
copy .env.example .env
uv sync --extra dev
powershell -File scripts\start-all.ps1
```

启动前在 `.env` 填写 `GOALOS_DEEPSEEK_API_KEY`、`GOALOS_LANGFUSE_PUBLIC_KEY`、`GOALOS_LANGFUSE_SECRET_KEY`。`start-all.ps1` 会拉起 Docker（Postgres、Redis、Temporal）、API、Worker 和 Next.js 开发服务器。Ctrl+C 会先停前端，再停后端。

| 服务 | 地址 |
| --- | --- |
| 控制台 | http://127.0.0.1:3000 |
| API | http://127.0.0.1:8000 |
| OpenAPI | http://127.0.0.1:8000/docs |
| Temporal UI | http://127.0.0.1:8088 |

只停后端：

```powershell
powershell -File scripts\stop-backend.ps1
```

只启后端用 `scripts\start-backend.ps1`。分步说明见 [`启动.md`](启动.md)。

### Compose（含 API、Worker、Web）

```bash
cd goalos
docker compose up --build
```

可选的自建 Langfuse：

```bash
docker compose --profile observability up -d
```

## 配置

把 `goalos/.env.example` 复制为 `goalos/.env`。

- `GOALOS_DEEPSEEK_API_KEY`、`GOALOS_DEEPSEEK_BASE_URL`、`GOALOS_DEEPSEEK_MODEL`
- `GOALOS_LANGFUSE_PUBLIC_KEY`、`GOALOS_LANGFUSE_SECRET_KEY`
- `GOALOS_DATABASE_URL`、`GOALOS_REDIS_URL`、`GOALOS_TEMPORAL_HOST`
- `GOALOS_JWT_SECRET`（对外部署前必须更换）
- 可选 SMTP（`GOALOS_SMTP_*`）用于发信；未配置时消息留在 Redis 队列
- 可选 `GOALOS_AMAP_WEB_KEY`，用餐目标做逆地理编码

## 测试

```powershell
cd goalos
uv run pytest -q
```

## 目录

```text
goalos/
  goalos/
    boot/            启动时校验必需组件
    agent_kernel/    ReAct 循环
    life_goals/      新闻、推荐、出行、用餐、长期目标
    governance/      Casbin、工具网关、MCP
    memory/          工作、情景、语义、程序记忆
    sandbox/         Docker Sandbox
    services/        API、Worker、邮件、节奏调度
  apps/web/          Next.js 控制台
  infra/             Casbin、Postgres、Temporal、nginx、Docker
  scripts/           start-all、start-backend、stop-backend
```

## 延伸阅读

- [`Personal_Goal_Harness.md`](Personal_Goal_Harness.md) — Harness 设计
- [`Personal_Agent_场景功能.md`](Personal_Agent_场景功能.md) — 场景目录
- [`goalos/README.md`](goalos/README.md) — 包说明
- [`goalos/docs/`](goalos/docs/) — 执行说明
