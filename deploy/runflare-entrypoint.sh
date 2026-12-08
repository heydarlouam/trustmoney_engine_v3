#!/bin/sh
set -eu

DATA_DIR=/data
DB_PATH="${TM_DATABASE_PATH:-/data/trustmoney-engine.sqlite3}"

reject_path() {
  echo "TM_DATABASE_PATH must resolve to a regular file inside /data on the Runflare persistent disk." >&2
  exit 64
}

case "$DB_PATH" in
  "$DATA_DIR"/*) ;;
  *) reject_path ;;
esac

# Reject non-canonical components before creating anything. In particular,
# never let mkdir -p create directories outside the persistent disk.
case "/${DB_PATH#/}/" in
  */../*|*/./*) reject_path ;;
esac
case "$DB_PATH" in
  *//* ) reject_path ;;
esac

[ "$DB_PATH" != "$DATA_DIR/" ] || reject_path

# Refuse symlink components so a path that looks like /data/... cannot escape
# the persistent disk through an existing symlink.
remaining=${DB_PATH#"$DATA_DIR"/}
current=$DATA_DIR
[ ! -L "$current" ] || reject_path

while [ -n "$remaining" ]; do
  component=${remaining%%/*}
  if [ "$remaining" = "$component" ]; then
    remaining=
  else
    remaining=${remaining#*/}
  fi
  current="$current/$component"
  [ ! -L "$current" ] || reject_path
done

DB_DIR=$(dirname "$DB_PATH")
mkdir -p "$DB_DIR"

# Resolve the directory after creation as a final containment check.
DB_DIR_REAL=$(CDPATH= cd -P "$DB_DIR" && pwd -P)
case "$DB_DIR_REAL" in
  "$DATA_DIR"|"$DATA_DIR"/*) ;;
  *) reject_path ;;
esac

chown engine:engine "$DATA_DIR"
chown engine:engine "$DB_DIR_REAL"

exec gosu engine "$@"
