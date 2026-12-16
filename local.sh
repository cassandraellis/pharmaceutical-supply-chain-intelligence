#!/bin/bash
set -eu
cd "$(dirname "$0")"
bin=$(dirname "$(find .venv -name pg_ctl -type f | head -1)")
export PATH="$PWD/.venv/bin:$bin:$PATH"
export PGHOST="$PWD/.local" PGPORT=55437 PGDATABASE=pharma_db
mkdir -p "$PGHOST"
chmod 700 "$PGHOST"
data="$PGHOST/data"
if [ "$1" = stop ]; then exec pg_ctl -D "$data" stop; fi
if [ ! -f "$data/PG_VERSION" ]; then
  initdb -D "$data" -A trust -E UTF8 --locale=C >/dev/null
fi
if ! pg_ctl -D "$data" status >/dev/null; then
  pg_ctl -D "$data" -l "$PGHOST/server.log" -o "-k '$PGHOST' -h '' -p $PGPORT" start
fi
export PHARMA_DSN="host='$PGHOST' port=$PGPORT dbname=pharma_db"
python - <<'PY'
import psycopg,os
with psycopg.connect(os.environ['PHARMA_DSN'],dbname='postgres',autocommit=True) as c:
 if not c.execute("select 1 from pg_database where datname='pharma_db'").fetchone():
  c.execute("create database pharma_db")
PY
exec python "$@"
