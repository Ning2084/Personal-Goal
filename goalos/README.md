# GoalOS

**Personal Research and Project Execution Agent** — a durable Goal-driven Agent Harness aligned with `Personal Goal Harness.md` §23 tech stack.

Users describe a long-horizon goal; GoalOS plans tasks, runs a ReAct loop, governs tools via **Casbin + Tool Gateway** (allow/deny/ask), executes in a **Docker Sandbox**, stores four-layer memory with **vector retrieval**, pauses for HITL approvals (including **edit-and-approve**), persists state in **PostgreSQL**, queues work on **Redis Streams**, recovers via **Temporal**, and observes runs with **Langfuse**. Goal completion requires the Verification Agent.

## Tech stack (§23)

| Layer | Implementation |
|------|----------------|
| Frontend | Next.js 15 + React 19 + TypeScript + Tailwind (`apps/web`) |
| Backend | Python 3.12, FastAPI, Pydantic |
| Agent Loop | Custom ReAct (`goalos/agent_kernel`) |
| Database | PostgreSQL 16 + pgvector extension |
| Queue / realtime | Redis 7 Streams + Pub/Sub |
| Durable execution | Temporal |
| Policy | Casbin (`infra/casbin`) |
| Tools | Tool Gateway + MCP registration (`mcp.*`) |
| Sandbox | Docker (subprocess only if Docker binary missing) |
| Observability | Langfuse SDK (+ local session buffer for UI) |
| Auth | JWT (`/api/auth/*`) |

## Quick start (stack)

```bash
cd goalos
cp .env.example .env

# Infra: Postgres (pgvector) + Redis + Temporal
docker compose up -d postgres redis temporal temporal-ui

python -m venv .venv
.\.venv\Scripts\activate   # Windows
pip install -e ".[dev]"

python -m goalos.services.api.main
# optional workers
python -m goalos.services.worker.main
python -m goalos.services.temporal_worker.main

# Frontend
cd apps/web && npm install && npm run dev
```

- API / docs: http://127.0.0.1:8000/docs  
- Next.js console: http://127.0.0.1:3000  
- Temporal UI: http://127.0.0.1:8088  
- Langfuse (optional profile): `docker compose --profile observability up -d`

Demo login (seeded): `demo@goalos.local` / `demo`

Without an API key, GoalOS uses a deterministic heuristic planner (still exercises the full harness).

## Tests

Tests force SQLite + subprocess sandbox (no external infra required):

```bash
pytest -q
```

## Full compose

```bash
docker compose up --build
```

Langfuse self-host:

```bash
docker compose --profile observability up -d
```

## Layout

```text
goalos/
  goalos/
    agent_kernel/     # ReAct loop, checkpoints
    agents/           # Planner, Research, Verifier, Multi-Agent
    auth/             # JWT
    governance/       # Registry, Casbin, Policy, Gateway, MCP
    memory/           # 4-layer + embeddings
    observability/    # Langfuse + local session
    queue/            # Redis Streams
    sandbox/          # Docker-first sandbox
    services/api      # FastAPI
    services/worker   # lease reclaim + Redis heartbeat
    services/temporal_worker
  apps/web            # Next.js console
  apps/web-legacy     # static fallback
  infra/casbin|postgres|temporal|docker
  tests/
```

## Acceptance notes

- Default runtime targets **PostgreSQL / Redis / Docker / Temporal / Langfuse / Casbin / MCP / Next.js** per harness §23.
- `pytest` intentionally overrides to SQLite/subprocess so CI stays hermetic.
- Set `GOALOS_LANGFUSE_PUBLIC_KEY` / `SECRET_KEY` to ship traces to Langfuse.
