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
| 建立一个长期目标 | 完成条件确认后生成每周清单与可下载文档 |

控制台包含注册与登录、任务对话、任务清单、审批、收件箱和设置。

### 从目标到推送

在首页输入目标，或选择新闻、影视、小说、旅游、饭馆五个入口。目标解析与缺失条件识别共用一次模型调用。系统会保留已知条件，每次只确认一个问题，第一项是建议，也可以自填。长期计划沿用 2 至 24 周的清单范围，自填月份按每月 4 周换算，天数向上取整到周。

确认后，正文和任务文档一起生成。左侧依次显示用户画像、适用的推送开关和产出。可以查看、下载 Markdown，并核对当前周。重新规划会保留已经验收的周。侧栏显示最新版本号，历史回答仍在对话里。明确提出“把计划改成 6 周”“重新规划”等请求会更新文档。

确认问题和答案通过独立卡片处理，不写入正文和文档。生成后先询问是否主动发送。选择“启动”后再选当前项目收件箱、用户邮箱或两者。只有选定渠道才启用，可在任务左侧选择“不启动”。邮箱需配置 SMTP 并开启接收。邮件专投的记录用于去重，不出现在收件箱、未读数或每日摘要。后台 Worker 需保持运行。

- 新闻、影视、小说按确认的周期更新，支持自填“每3天”“每2周”等间隔。
- 长期计划推送当前周每日重点。行程按出行时间提醒，餐饮在工作日午餐或晚餐时段提醒。
- 新闻筛选与验链不能保证每个时间窗都有可用来源，可访问但未能交叉核验的报道仅在来源索引中列出。

### 观测与评测

在“观测”页按任务名或 Trace ID 查找请求。最近的本地事件按账号隔离。配置 Langfuse 后，聊天链路和异步评分使用同一 Trace ID。模型评估最多并发 4 个，超时、缺少检索上下文或没有有效标签的指标隐藏。请求分布、响应耗时和质量图按实际样本绘制。每个符合条件的样本会额外发起一次评估调用。

检索按前 5 条评估，候选池最多 16 条。命中率看是否至少有 1 条相关，精确率使用实际返回数量，召回率以候选池相关数为分母，MRR 使用第一条相关结果的排名倒数。忠实度、答案相关性与上下文准确度来自模型判断。工具准确率按子任务声明的工具集合计算。任务成功率使用成功与失败的子任务，暂无终态子任务时使用对话生成结果。TTFT 为服务端进入聊天处理至首段可见正文的耗时，结构化生成会包括等待完整文档的时间。CPU 利用率为请求期间整个 API 进程占所有逻辑核的比例。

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
uv run pytest -q -p no:cacheprovider
uv run pytest -q tests/integration/test_guided_tasks.py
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
