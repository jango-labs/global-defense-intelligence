# Configuration

Settings are read from environment variables prefixed `GDI_` and from `$GDI_STATE_DIR/gdi.env` (default `~/GDIState/gdi.env`, mode 0600). An annotated example is in [.env.example](.env.example). Source: `backend/gdi/config.py`.

| Variable | Default | Purpose |
|---|---|---|
| `GDI_STATE_DIR` | `~/GDIState` | Database cluster, logs, backups and `gdi.env` |
| `GDI_DATABASE_URL` | Unix socket in `$GDI_STATE_DIR/run`, port 5450, database `gdi` | SQLAlchemy URL |
| `GDI_HOST` / `GDI_PORT` | `127.0.0.1` / `8880` | API bind address |
| `GDI_ADMIN_TOKEN` | empty (admin endpoints disabled) | Bearer token for `/api/admin/*` |
| `GDI_WORKSPACE_TOKEN` | empty (writes disabled) | Token for watchlist and alert writes |
| `GDI_TRUSTED_TAILSCALE_LOGINS` | empty | Tailscale logins trusted for the Watch session on a private tailnet ([docs/WATCH_AUTH.md](docs/WATCH_AUTH.md)) |
| `GDI_TRUST_LOOPBACK` | `false` | Trust a browser on this machine for the Watch session |
| `GDI_INGEST_INTERVAL_MIN` | `180` | Minutes between ingestion runs |
| `GDI_MAX_WORKERS` / `GDI_PER_HOST_MIN_INTERVAL_S` | `2` / `2.0` | Fetch concurrency and per-host spacing |
| `GDI_ROBOTS_DENY_ON_4XX` | `false` | Treat a 4xx robots.txt as "deny" (stricter than RFC 9309) |
| `GDI_OLLAMA_URL` / `GDI_OLLAMA_MODEL` | `http://127.0.0.1:11434` / `qwen3.5:9b` | Local model |
| `GDI_AI_SUMMARIES` | `true` | Generate AI summaries |
| `GDI_ANTHROPIC_API_KEY` | empty | Optional Claude use (**paid API; off when empty**) |
| `GDI_CLAUDE_MODEL` | `claude-sonnet-5-5` | Claude model when a key is set |
| `GDI_ASK_CLAUDE_DAILY_CAP` | `50` | Maximum Claude-backed Ask requests per day |
| `GDI_BRIEFING_HOUR_ET` / `GDI_FULL_REFRESH_HOUR_ET` | `6` / `5` | Daily schedule (U.S. Eastern) |
| `GDI_TEST_DATABASE_URL` | private test database | Database used by the backend tests |
