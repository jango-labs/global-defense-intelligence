#!/bin/bash
# Dedicated PostgreSQL 17 cluster for GDI. Unix-socket only (listen_addresses=''), socket dir mode 0700,
# so only this macOS user can connect; no TCP listener and no password to manage.
# Usage: scripts/pg.sh init|start|stop|status|psql
set -euo pipefail
export LC_ALL=en_US.UTF-8   # macOS: postmaster aborts as "multithreaded during startup" without a valid locale
PGBIN=/opt/homebrew/opt/postgresql@17/bin
STATE="${GDI_STATE_DIR:-$HOME/GDIState}"
DATA="$STATE/pgdata"; RUN="$STATE/run"; LOG="$STATE/logs/postgres.log"; PORT=5450
case "${1:-status}" in
  init)
    [ -e "$DATA/PG_VERSION" ] && { echo "cluster already initialised at $DATA"; exit 0; }
    mkdir -p "$RUN" "$STATE/logs"; chmod 700 "$RUN"
    "$PGBIN/initdb" -D "$DATA" -U gdi --auth-local=trust --auth-host=reject -E UTF8 --locale=en_US.UTF-8 >/dev/null
    cat >> "$DATA/postgresql.conf" <<CONF
# --- GDI: small footprint on a shared 16 GB Mac mini ---
listen_addresses = ''
port = $PORT
unix_socket_directories = '$RUN'
unix_socket_permissions = 0700
max_connections = 20
shared_buffers = 64MB
work_mem = 8MB
maintenance_work_mem = 64MB
effective_cache_size = 512MB
wal_buffers = 4MB
max_wal_size = 512MB
log_min_duration_statement = 1000
timezone = 'UTC'
CONF
    "$0" start
    "$PGBIN/createdb" -h "$RUN" -p $PORT -U gdi gdi
    "$PGBIN/createdb" -h "$RUN" -p $PORT -U gdi gdi_test
    echo "initialised; databases gdi and gdi_test created" ;;
  start) "$PGBIN/pg_ctl" -D "$DATA" -l "$LOG" -w start >/dev/null && echo started ;;
  run) exec "$PGBIN/postgres" -D "$DATA" ;;   # foreground, for launchd
  stop) "$PGBIN/pg_ctl" -D "$DATA" -m fast -w stop ;;
  status) "$PGBIN/pg_isready" -h "$RUN" -p $PORT ;;
  psql) shift; exec "$PGBIN/psql" -h "$RUN" -p $PORT -U gdi gdi "$@" ;;
  *) echo "usage: $0 init|start|run|stop|status|psql"; exit 2 ;;
esac
