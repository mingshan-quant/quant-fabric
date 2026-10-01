#!/bin/bash
# qf_snapshot_db — consistent read-only snapshot of a live SQLite DB for inspection.
# Never copies raw; uses VACUUM INTO from a mode=ro connection. Snapshots land ONLY in the
# project's dedicated /tmp/qf_inspect/ dir, named qf_ro_<name>.db, so tmp_db_copy_sweep can
# reclaim them after 24h (normal-exit reclaim = caller deletes after use; abnormal = sweep).
# Usage: qf_snapshot_db.sh <source.db> <short-name>
set -eu
SRC=${1:?source db required}; NAME=${2:?short name required}
DIR=/tmp/qf_inspect; mkdir -p "$DIR"; chmod 700 "$DIR"
OUT="$DIR/qf_ro_${NAME}.db"
[ -f "$OUT" ] && { echo "refusing: $OUT already exists"; exit 3; }
sqlite3 "file:${SRC}?mode=ro" ".backup '${OUT}'"
echo "$OUT"
