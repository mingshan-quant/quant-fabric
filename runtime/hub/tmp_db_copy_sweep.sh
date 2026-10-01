#!/bin/bash
# tmp_db_copy_sweep v2 — reclaim stale SQLite inspection copies ONLY under the project's own
# dedicated directory; every deletion additionally requires: real SQLite file, not in use,
# older than 24h. Legacy /tmp leftovers are REPORTED, never deleted (owner clears deliberately).
# v1 was held out of the daily chain pending legal clearance + run verification (2026-09-25).
set -u
DIR=/tmp/qf_inspect
LOG_TAG="tmp_db_copy_sweep"
NOW=$(date '+%Y-%m-%dT%H:%M:%S%z')
removed=0; bytes=0; skipped=0; legacy=0
is_sqlite() { head -c 16 -- "$1" 2>/dev/null | grep -q "SQLite format 3"; }
in_use() {
  # Fail closed: if we cannot positively prove the file is unused, treat as in-use and skip.
  if command -v fuser >/dev/null 2>&1; then
    fuser -s "$1" 2>/dev/null; return $?
  fi
  return 0
}

if [ -d "$DIR" ]; then
  while IFS= read -r -d '' f; do
    age=$(( $(date +%s) - $(stat -c %Y -- "$f") ))
    if [ "$age" -le 86400 ]; then skipped=$((skipped+1)); continue; fi
    if ! is_sqlite "$f"; then skipped=$((skipped+1)); echo "$NOW SKIP not-sqlite $f" >> "$DIR/sweep.log"; continue; fi
    if in_use "$f"; then skipped=$((skipped+1)); echo "$NOW SKIP in-use $f" >> "$DIR/sweep.log"; continue; fi
    sz=$(stat -c %s -- "$f" 2>/dev/null || echo 0)
    if rm -f -- "$f"; then
      rm -f -- "$f-shm" "$f-wal" 2>/dev/null
      removed=$((removed+1)); bytes=$((bytes+sz))
      echo "$NOW REMOVED $f bytes=$sz age_s=$age" >> "$DIR/sweep.log"
    fi
  done < <(find "$DIR" -maxdepth 1 -type f -name 'qf_ro_*.db' -print0 2>/dev/null)
fi

# Legacy leftovers elsewhere in /tmp top level: report only (no deletion).
for pat in 'state_snapshot.db' '*state_copy*.db' 'r69c_*.db'; do
  while IFS= read -r -d '' f; do
    legacy=$((legacy+1)); echo "$NOW LEGACY-REPORT $f" >> "$DIR/sweep.log" 2>/dev/null || true
  done < <(find /tmp -maxdepth 1 -type f -name "$pat" -mmin +1440 -print0 2>/dev/null)
done
echo "$NOW $LOG_TAG removed=$removed bytes=$bytes kept_fresh_or_guarded=$skipped legacy_reported=$legacy"
