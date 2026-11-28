# Supplier Onboarding Agent

An agent that turns a supplier's onboarding email (with its attachments) into a checked,
scored and routed onboarding request for an officer to sign off.

> **Status:** M1 Phase 1 (foundations) built: the running stack, configuration, database
> schema, LLM and embedding wrappers, and tests. The onboarding pipeline is built in the next
> phases. Plan: [docs/m1-plan.md](docs/m1-plan.md).

## How to run

**Needs:** Docker with Compose, and [uv](https://docs.astral.sh/uv/) for running tests locally.

1. Copy the example settings and add your keys:
   ```bash
   cp .env.example .env
   ```
   `ANTHROPIC_API_KEY` and `VOYAGE_API_KEY` are needed for the LLM steps.
   `LANGSMITH_TRACING=true` with `LANGSMITH_API_KEY` turns on tracing.
2. Start everything (app, Celery worker, RabbitMQ, Postgres with pgvector):
   ```bash
   docker compose up -d --build
   ```
   The app runs database migrations on start.

| What | Where |
|---|---|
| Status page | http://localhost:8010 |
| Health JSON | http://localhost:8010/health |
| RabbitMQ console | http://localhost:15672 (guest / guest) |
| Postgres | `localhost:5433`, database / user / password `onboarding` |

Port 8010 can be changed with `APP_PORT` (for example `APP_PORT=8020 docker compose up -d`).

## Tests

```bash
uv sync
```

Unit tests (no services, LLM and embeddings replaced by fakes):

```bash
uv run pytest
```

Integration tests (against the running Compose stack; they use a separate `onboarding_test`
database, and the live Claude / Voyage tests skip when a key is missing):

```bash
uv run pytest -m integration
```

## Project layout

```
src/onboarding/
  domain/          pure business rules and status values (no I/O)
  application/     use cases
  infrastructure/  config, database (SQLAlchemy models), LLM and embedding clients
  web/             FastAPI app (thin)
  worker/          Celery app and tasks (thin)
migrations/        Alembic migrations
tests/             unit tests; tests/integration/ needs the stack
docs/              requirements, decisions, architecture and plans
```

## Docs

- [Requirements](docs/requirements.md) · [Architecture](docs/architecture.md)
- [Technical decisions](docs/technical-decisions.md) ·
  [Business assumptions](docs/business-assumptions.md)
- [Master plan](docs/master-plan.md) · [M1 plan](docs/m1-plan.md)
