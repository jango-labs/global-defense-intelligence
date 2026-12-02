# Operations & troubleshooting

## Services

| launchd label | What | Log |
|---|---|---|
| `com.jango.gdi.postgres` | PostgreSQL 17, `~/GDIState/pgdata`, socket `~/GDIState/run/.s.PGSQL.5450` | `~/GDIState/logs/postgres.launchd.log` |
| `com.jango.gdi.api` | uvicorn `gdi.api.main:app` on 127.0.0.1:8880 (API + web app) | `~/GDIState/logs/api.launchd.log` |
| `com.jango.gdi.worker` | scheduler (`python -m gdi.worker`), nice 10 | `~/GDIState/logs/worker.launchd.log` |

```bash
scripts/install.sh status | install | uninstall | restart [api|worker|postgres]
scripts/pg.sh psql                       # SQL shell on the gdi database
curl -s 127.0.0.1:8880/api/health
```

All three start at login (RunAtLoad) and restart on crash (KeepAlive, 15 s throttle). Shutdown is clean: the worker stops on SIGTERM between
jobs; jobs interrupted by a restart are marked `interrupted` on the next start.

## Schedule (America/New_York)

| When | Job |
|---|---|
| every 180 min (`GDI_INGEST_INTERVAL_MIN`) | ingest → classify → AI pass (≤40 items) |
| 05:30 daily | full refresh (ignores ETag/Last-Modified) |
| 06:00 daily | briefing; if it fails or the Mac was off, retried hourly; the previous briefing stays visible and is flagged stale |
| 03:30 daily | `pg_dump` to `~/GDIState/backups/gdi-YYYYMMDD-HHMM.dump`, 14 kept |

Check recent jobs: `scripts/pg.sh psql -c "select job,status,started_at,detail->>'seconds' from job_runs order by id desc limit 10"`
or `GET /api/admin/status` with the admin token.

## Workspace token (watchlist editing)

`GDI_WORKSPACE_TOKEN` in `~/GDIState/gdi.env` (mode 0600) protects watchlist/alert writes. Read it from that file (`grep GDI_WORKSPACE_TOKEN ~/GDIState/gdi.env`) and paste it into
Watch → Watchlists → Unlock; the browser keeps it in local storage. To rotate: edit the value and `scripts/install.sh restart api`. Remove the line to disable all watchlist
writes (reads and alerts keep working). Each ingest cycle also syncs procurement events, refreshes ECB rates on the daily full refresh and evaluates alert rules
(`job_runs.detail.market`).

## Admin token and secrets

`~/GDIState/gdi.env` (mode 0600, created by `install.sh`) holds `GDI_ADMIN_TOKEN` and the optional `GDI_ANTHROPIC_API_KEY`.
Restart the API and worker after editing it. Example of a manual run:

```bash
TOKEN=$(grep ^GDI_ADMIN_TOKEN ~/GDIState/gdi.env | cut -d= -f2)
curl -X POST -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8880/api/admin/ingest
curl -X POST -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8880/api/admin/briefings/regenerate
```

## Backups and restore

```bash
ls ~/GDIState/backups
/opt/homebrew/opt/postgresql@17/bin/pg_restore -h ~/GDIState/run -p 5450 -U gdi -d gdi --clean --if-exists ~/GDIState/backups/<file>.dump
```

Everything in `gdi` can also be rebuilt from scratch: migrations, `python -m gdi.seed`, then an ingest (feeds only carry recent items,
so the history before the oldest feed item would be lost).

## Troubleshooting

| Symptom | Check |
|---|---|
| Globe loads but panels say *unavailable* | `scripts/install.sh status`; `api.launchd.log` |
| Globe colors look stale | `GET /api/stats` → `last_ingest_at`; worker log; `GET /api/sources` for failing feeds |
| A source shows *failing* | its `last_error`. A 403/429 is a block: leave it (we do not bypass). `robots:` means the site disallows us. A 5xx or timeout usually recovers by itself. |
| No AI summaries | `curl 127.0.0.1:11434/api/tags` (Ollama up?); `select outcome,count(*) from ai_runs group by 1`. Most items show the publisher excerpt by design (thin feed text). |
| Briefing *stale* | `select * from job_runs where job='briefing' order by id desc limit 3`; regenerate with the admin token |
| Postgres will not start | `postgres.launchd.log`; `LC_ALL` must be set (the plist sets it); remove a stale `~/GDIState/pgdata/postmaster.pid` only if no postgres process is running |
| Port 8880 in use | `lsof -nP -iTCP:8880 -sTCP:LISTEN`; GDI fails fast and never falls back to another port |

## Resource budget (shared 16 GB Mac mini)

Postgres ~10–120 MB (64 MB shared_buffers, 20 connections); API ~95 MB; worker ~70 MB; one model call at a time through Ollama
(`qwen3.5:9b`, unloaded 2 min after use per the existing Ollama service settings); at most 3 concurrent feed fetches; 15 MB database.
The 3D view stops rendering in hidden tabs.

## Remote access (proposal — not applied)

Following the existing pattern (tailnet-only, no Funnel), a route could be added **with your approval**:

```bash
/Applications/Tailscale.app/Contents/MacOS/Tailscale serve --bg --https=8880 http://127.0.0.1:8880
```

That gives `https://your-mac.your-tailnet.ts.net:8880/` to devices on your tailnet. Before doing so, consider putting it behind
the AI Universe gateway sign-in (future unified authentication). The read API has no user authentication today.
Undo: `… serve --https=8880 off`.


## Watchlist trusted device (see docs/WATCH_AUTH.md)

`~/GDIState/gdi.env`: `GDI_WORKSPACE_TOKEN` (writes; unchanged), `GDI_TRUSTED_TAILSCALE_LOGINS` (your Tailscale login), optional `GDI_TRUST_LOOPBACK=true` (default off).
The API launch agent runs uvicorn with `--no-proxy-headers` (scripts/install.sh) so the real peer port can be checked against Tailscale's proxy.
Revoke from the Watch panel (*Lock*, *Sign out all devices*) or by changing the workspace token and restarting the API.
