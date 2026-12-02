#!/bin/bash
# Snapshot the live gdi database into gdi_eval for the Ask GDI test suite (real stored records, isolated from production).
# Reads the live database (pg_dump); never writes to it. Usage: scripts/make_eval_db.sh
set -euo pipefail
PGBIN=/opt/homebrew/opt/postgresql@17/bin
RUN="${GDI_STATE_DIR:-$HOME/GDIState}/run"
"$PGBIN/dropdb" -h "$RUN" -p 5450 -U gdi --if-exists gdi_eval
"$PGBIN/createdb" -h "$RUN" -p 5450 -U gdi gdi_eval
"$PGBIN/pg_dump" -h "$RUN" -p 5450 -U gdi --no-owner gdi | "$PGBIN/psql" -q -h "$RUN" -p 5450 -U gdi -d gdi_eval -v ON_ERROR_STOP=1 >/dev/null
"$PGBIN/psql" -h "$RUN" -p 5450 -U gdi -d gdi_eval -tAc "create table if not exists eval_snapshot as select now() as taken_at, (select count(*) from articles) as articles,
  (select count(*) from contracts) as contracts, (select count(*) from relationships) as relationships"
"$PGBIN/psql" -h "$RUN" -p 5450 -U gdi -d gdi_eval -tAc "select 'gdi_eval snapshot: ' || taken_at || ', ' || articles || ' articles, ' || contracts || ' contracts, ' || relationships || ' relationships' from eval_snapshot"
