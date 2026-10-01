#!/usr/bin/env bash
set -Eeuo pipefail

ROOT=/opt/quant-fabric/06_services/freqtrade
BACKUP=/opt/quant-fabric/08_backups/hub_local_freqtrade_2026_6_upgrade_20260704
ROLLBACK="$BACKUP/rollback_runtime"
EXPECTED_OLD_VERSION=2026.5.1

active=$(
  ps -eo pid=,args= | awk -v root="$ROOT" '
    index($0, root "/venv") && index(tolower($0), "freqtrade") { print }
  '
)
if [[ -n "$active" ]]; then
  printf 'refusing_rollback_active_freqtrade_processes:\n%s\n' "$active" >&2
  exit 20
fi

test -d "$ROLLBACK/venv.$EXPECTED_OLD_VERSION"
test -d "$ROLLBACK/source.$EXPECTED_OLD_VERSION"

stamp=$(date -u +%Y%m%dT%H%M%SZ)
failed="$ROLLBACK/replaced_2026.6_$stamp"
mkdir -p "$failed"
mv "$ROOT/venv" "$failed/venv"
mv "$ROOT/freqtrade" "$failed/source"
mv "$ROLLBACK/venv.$EXPECTED_OLD_VERSION" "$ROOT/venv"
mv "$ROLLBACK/source.$EXPECTED_OLD_VERSION" "$ROOT/freqtrade"

actual=$("$ROOT/venv/bin/python" -m freqtrade --version | awk '/Freqtrade Version:/ {print $4; exit}')
test "$actual" = "$EXPECTED_OLD_VERSION"
printf 'rollback_complete restored=%s replaced_runtime=%s\n' "$actual" "$failed"
