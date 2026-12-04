# Installing Global Defense Intelligence

**Verified platform:** macOS 26 on Apple silicon. **Unverified:** Linux (backend tests run on Ubuntu in CI). **Unsupported:** Windows.

## Requirements

| Component | Version | Notes |
|---|---|---|
| Python | 3.12 | managed with [`uv`](https://docs.astral.sh/uv/) |
| PostgreSQL | 17 | `brew install postgresql@17`; the helper script creates a private cluster |
| Node.js | 24 (20.19+ should work, unverified) | for the web app |
| Ollama | current | `ollama pull qwen3.5:9b` for summaries, briefing and Ask GDI (optional: the app runs without AI features) |

## 1. Backend and database

```bash
cd backend && uv sync && cd ..
scripts/pg.sh init      # private PostgreSQL 17 cluster in $GDI_STATE_DIR (default ~/GDIState), Unix socket only
scripts/pg.sh start
cd backend && .venv/bin/alembic upgrade head && .venv/bin/python -m gdi.seed && cd ..
```

The cluster listens only on a Unix socket in `$GDI_STATE_DIR/run` (mode 0700), so only your macOS user can connect. The database timezone must be **UTC**.

## 2. Web app

```bash
cd web && npm ci && npm run build && cd ..
```

The API serves the built app from `web/dist`. For development, `npm run dev` runs Vite on port 5180 and proxies `/api` to 8880.

## 3. Run

Foreground (any platform with the requirements):

```bash
cd backend
.venv/bin/python -m uvicorn gdi.api.main:app --host 127.0.0.1 --port 8880   # API + web
.venv/bin/python -m gdi.worker                                               # ingestion scheduler (second terminal)
```

As macOS background services (launchd user agents):

```bash
scripts/install.sh install     # creates $GDI_STATE_DIR/gdi.env (mode 0600) with a generated admin token
scripts/install.sh status
scripts/install.sh uninstall   # removes the services; data is kept
```

Open http://127.0.0.1:8880. The first ingestion run fills the globe; the briefing is produced on its schedule (see [CONFIGURATION.md](CONFIGURATION.md)).

## 4. Tests

```bash
# Backend: needs a PostgreSQL 17 database you can create/drop tables in (timezone UTC)
cd backend
GDI_TEST_DATABASE_URL="postgresql+psycopg://gdi@/gdi_test?host=$HOME/GDIState/run&port=5450" .venv/bin/python -m pytest -q tests
# Web
cd ../web && npm test && npx tsc --noEmit
```

`backend/tests_ask` (the Ask GDI evaluation suite) runs against a snapshot of collected data (`scripts/make_eval_db.sh`) and is not runnable on a fresh install.

## Security notes

- Keep the API on loopback. It has no user accounts; do not expose it to the internet.
- Never commit `gdi.env`. Setting `GDI_ANTHROPIC_API_KEY` incurs Anthropic API charges (Ask GDI is capped per day).

## Validated installation

- **Platforms:** macOS 26 on Apple silicon (operational platform). Linux: the full backend suite runs in CI against PostgreSQL 17; the service installer uses launchd (macOS). Windows: not supported.
- **Last validated:** 2026-12-04: fresh clone on macOS: backend dependencies install, web tests and build. Linux CI on every pull request: database migrations and 262/262 backend tests on a fresh PostgreSQL 17.
