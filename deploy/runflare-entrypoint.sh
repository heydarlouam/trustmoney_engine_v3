#!/bin/sh
set -eu

DATA_DIR=/data
DB_PATH="${TM_DATABASE_PATH:-/data/trustmoney-engine.sqlite3}"

case "$DB_PATH" in
  "$DATA_DIR"/*) ;;
  *)
    echo "TM_DATABASE_PATH must be inside /data for the Runflare persistent disk." >&2
    exit 64
    ;;
esac

mkdir -p "$DATA_DIR" "$(dirname "$DB_PATH")"
chown -R engine:engine "$DATA_DIR"

exec gosu engine "$@"
