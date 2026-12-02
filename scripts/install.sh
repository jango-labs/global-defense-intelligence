#!/bin/bash
# Install / manage GDI as three launchd user agents (com.jango.gdi.{postgres,api,worker}).
# Usage: scripts/install.sh install|uninstall|status|restart [api|worker|postgres]
# Binds only to 127.0.0.1:8880 (API + web) and a Unix socket (PostgreSQL). Does not touch Tailscale or other apps.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE="${GDI_STATE_DIR:-$HOME/GDIState}"; LA="$HOME/Library/LaunchAgents"; UID_=$(id -u)
PY="$ROOT/backend/.venv/bin/python"
mkdir -p "$STATE/logs" "$STATE/run" "$STATE/backups"; chmod 700 "$STATE/run"

ensure_env() {
  if [ ! -f "$STATE/gdi.env" ]; then
    umask 077
    cat > "$STATE/gdi.env" <<ENV
# GDI runtime secrets/settings (mode 0600; never commit). See $ROOT/.env.example for all options.
GDI_ADMIN_TOKEN=$(openssl rand -hex 24)
# Optional: enables Claude for the briefing synthesis sections. Leave empty to use local Ollama only.
GDI_ANTHROPIC_API_KEY=
ENV
    echo "created $STATE/gdi.env (admin token generated)"
  fi
  chmod 600 "$STATE/gdi.env"
}

plist() { # label program-args-xml extra-xml
  cat > "$LA/$1.plist" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$1</string>
  <key>ProgramArguments</key><array>$2</array>
  <key>WorkingDirectory</key><string>$ROOT/backend</string>
  <key>EnvironmentVariables</key><dict>
    <key>LC_ALL</key><string>en_US.UTF-8</string>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/bin:/bin</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>15</integer>
  <key>ExitTimeOut</key><integer>30</integer>
  <key>ProcessType</key><string>Background</string>
  $3
  <key>StandardOutPath</key><string>$STATE/logs/$4.launchd.log</string>
  <key>StandardErrorPath</key><string>$STATE/logs/$4.launchd.log</string>
</dict></plist>
P
}

install() {
  ensure_env
  [ -e "$STATE/pgdata/PG_VERSION" ] || "$ROOT/scripts/pg.sh" init
  "$ROOT/scripts/pg.sh" status >/dev/null 2>&1 && "$ROOT/scripts/pg.sh" stop >/dev/null || true  # hand the cluster to launchd
  plist com.jango.gdi.postgres "<string>/opt/homebrew/opt/postgresql@17/bin/postgres</string><string>-D</string><string>$STATE/pgdata</string>" \
        "<key>LowPriorityIO</key><false/>" postgres
  plist com.jango.gdi.api "<string>$PY</string><string>-m</string><string>uvicorn</string><string>gdi.api.main:app</string><string>--host</string><string>127.0.0.1</string><string>--port</string><string>8880</string><string>--workers</string><string>1</string><string>--no-access-log</string><string>--no-proxy-headers</string>" \
        "" api
  plist com.jango.gdi.worker "<string>$PY</string><string>-m</string><string>gdi.worker</string>" "<key>Nice</key><integer>10</integer>" worker
  for s in postgres api worker; do
    launchctl bootout "gui/$UID_/com.jango.gdi.$s" 2>/dev/null || true
    launchctl bootstrap "gui/$UID_" "$LA/com.jango.gdi.$s.plist"
    [ $s = postgres ] && for i in $(seq 1 20); do "$ROOT/scripts/pg.sh" status >/dev/null 2>&1 && break; sleep 0.5; done
    [ $s = postgres ] && (cd "$ROOT/backend" && .venv/bin/alembic upgrade head >/dev/null && .venv/bin/python -m gdi.seed >/dev/null)
  done
  status
}

uninstall() {
  for s in worker api postgres; do launchctl bootout "gui/$UID_/com.jango.gdi.$s" 2>/dev/null || true; rm -f "$LA/com.jango.gdi.$s.plist"; done
  echo "GDI services removed (data in $STATE kept)"
}

status() {
  for s in postgres api worker; do
    st=$(launchctl print "gui/$UID_/com.jango.gdi.$s" 2>/dev/null | awk -F'= ' '/^\tstate/{print $2; exit}')
    pid=$(launchctl print "gui/$UID_/com.jango.gdi.$s" 2>/dev/null | awk -F'= ' '/^\tpid/{print $2; exit}')
    printf "%-10s %-10s pid=%s\n" "$s" "${st:-not loaded}" "${pid:--}"
  done
  curl -s -m 5 http://127.0.0.1:8880/api/health && echo || echo "api: not answering yet"
}

case "${1:-status}" in
  install) install ;;
  uninstall) uninstall ;;
  status) status ;;
  restart) launchctl kickstart -k "gui/$UID_/com.jango.gdi.${2:-api}" && sleep 2 && status ;;
  *) echo "usage: $0 install|uninstall|status|restart [api|worker|postgres]"; exit 2 ;;
esac
