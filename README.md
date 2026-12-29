# Personal Goal

GoalOS is a personal agent harness for long-running life goals. It plans work, runs it on a fixed stack, and delivers results to a web console and an inbox.

Authentication is on by default. Create an account from the console register page. Keys stay in `goalos/.env` and are not committed.

## Life goals

| Kind | What it produces |
| --- | --- |
| News brief | Scheduled news digests with checked links |
| Media picks | Film and show recommendations |
| Novel picks | Reading recommendations |
| Trip plan | Trip options; no booking or payment |
| Dining | Restaurant suggestions, including location-aware search |
| Tech learning | Study plans, daily review, and progress |

The console covers registration and login, goal chat, plan review, approvals, issued results, and settings.

## Stack

| Layer | Choice |
| --- | --- |
| Web | Next.js 15, React 19, TypeScript, Tailwind |
| API | Python 3.12, FastAPI, Pydantic |
| Agent loop | In-process ReAct loop |
| Data | PostgreSQL 16 with pgvector |
| Queue | Redis Streams |
| Long-running work | Temporal workflows for start and resume |
| Policy | Casbin (`allow` / `deny` / `ask`) |
| Tools | Tool gateway and MCP over stdio |
| Sandbox | Docker only |
| Tracing | Langfuse and OpenTelemetry |
| Model | DeepSeek |

With `GOALOS_REQUIRE_STACK=true` (the default), the API exits on startup if Postgres, Redis, Docker, Temporal, Langfuse keys, the DeepSeek key, Casbin policy, or an MCP server is missing. Tests set `GOALOS_REQUIRE_STACK=false`.

## Requirements

- Docker Desktop
- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- Node.js 20 or newer
- A DeepSeek API key and Langfuse public and secret keys

## Quick start (Windows)

From `goalos`:

```powershell
copy .env.example .env
uv sync --extra dev
powershell -File scripts\start-all.ps1
```

Fill `GOALOS_DEEPSEEK_API_KEY`, `GOALOS_LANGFUSE_PUBLIC_KEY`, and `GOALOS_LANGFUSE_SECRET_KEY` in `.env` before starting. `start-all.ps1` brings up Docker (Postgres, Redis, Temporal), the API, the workers, and the Next.js dev server. Ctrl+C stops the frontend and then the backend.

| Service | URL |
| --- | --- |
| Console | http://127.0.0.1:3000 |
| API | http://127.0.0.1:8000 |
| OpenAPI | http://127.0.0.1:8000/docs |
| Temporal UI | http://127.0.0.1:8088 |

Stop the backend only:

```powershell
powershell -File scripts\stop-backend.ps1
```

Backend only: `scripts\start-backend.ps1`. Step-by-step notes in Chinese are in [`启动.md`](启动.md).

### Compose, including API, worker, and web

```bash
cd goalos
docker compose up --build
```

Optional self-hosted Langfuse:

```bash
docker compose --profile observability up -d
```

## Configuration

Copy `goalos/.env.example` to `goalos/.env`.

- `GOALOS_DEEPSEEK_API_KEY`, `GOALOS_DEEPSEEK_BASE_URL`, `GOALOS_DEEPSEEK_MODEL`
- `GOALOS_LANGFUSE_PUBLIC_KEY`, `GOALOS_LANGFUSE_SECRET_KEY`
- `GOALOS_DATABASE_URL`, `GOALOS_REDIS_URL`, `GOALOS_TEMPORAL_HOST`
- `GOALOS_JWT_SECRET` (change this before any shared deployment)
- Optional SMTP (`GOALOS_SMTP_*`) for outbound mail; otherwise messages stay on the Redis queue
- Optional `GOALOS_AMAP_WEB_KEY` for reverse geocoding on dining goals

## Tests

```powershell
cd goalos
uv run pytest -q
```

## Layout

```text
goalos/
  goalos/
    boot/            startup checks for the required stack
    agent_kernel/    ReAct loop
    life_goals/      news, recommendations, trips, dining, learning
    governance/      Casbin, tool gateway, MCP
    memory/          working, episodic, semantic, and procedural memory
    sandbox/         Docker sandbox
    services/        API, workers, mail, and cadence
  apps/web/          Next.js console
  infra/             Casbin, Postgres, Temporal, nginx, Docker
  scripts/           start-all, start-backend, stop-backend
```

## Further reading

- [`Personal_Goal_Harness.md`](Personal_Goal_Harness.md) — harness design
- [`Personal_Agent_场景功能.md`](Personal_Agent_场景功能.md) — scenario catalog
- [`goalos/README.md`](goalos/README.md) — package notes
- [`goalos/docs/`](goalos/docs/) — execution notes
