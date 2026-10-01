#!/usr/bin/env bash
set -Eeuo pipefail

ROOT=/opt/quant-fabric/06_services/freqtrade
STAGING="$ROOT/.upgrade_2026.6"
BACKUP=/opt/quant-fabric/08_backups/hub_local_freqtrade_2026_6_upgrade_20260704
ROLLBACK="$BACKUP/rollback_runtime"
ARTIFACTS="$BACKUP/artifacts"
WHEEL=freqtrade-2026.6-py3-none-any.whl
EXPECTED_WHEEL_SHA=1b9ea16e4a7aab07d0421746fd7464b7642c509e0992cebd0f3e98e66b59d67e
EXPECTED_COMMIT=b604e2fd70539f7f73d3c62c16ce0b155bbab319
OLD_VERSION=2026.5.1
NEW_VERSION=2026.6

active_freqtrade_processes() {
  ps -eo pid=,args= | awk -v root="$ROOT" '
    index($0, root "/venv") && index(tolower($0), "freqtrade") { print }
  '
}

restore_old_runtime() {
  local stamp
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  mkdir -p "$ROLLBACK/failed_apply_$stamp"
  if [[ -e "$ROOT/venv" && -e "$ROLLBACK/venv.$OLD_VERSION" ]]; then
    mv "$ROOT/venv" "$ROLLBACK/failed_apply_$stamp/venv.$NEW_VERSION"
  fi
  if [[ -e "$ROOT/freqtrade" && -e "$ROLLBACK/source.$OLD_VERSION" ]]; then
    mv "$ROOT/freqtrade" "$ROLLBACK/failed_apply_$stamp/source.$NEW_VERSION"
  fi
  if [[ -e "$ROLLBACK/venv.$OLD_VERSION" ]]; then
    mv "$ROLLBACK/venv.$OLD_VERSION" "$ROOT/venv"
  fi
  if [[ -e "$ROLLBACK/source.$OLD_VERSION" ]]; then
    mv "$ROLLBACK/source.$OLD_VERSION" "$ROOT/freqtrade"
  fi
}

on_error() {
  local rc=$?
  if [[ ${SWAP_STARTED:-0} -eq 1 ]]; then
    restore_old_runtime
  fi
  printf 'upgrade_failed rc=%s\n' "$rc" >&2
  exit "$rc"
}
trap on_error ERR

mapfile -t active < <(active_freqtrade_processes)
if (( ${#active[@]} > 0 )); then
  printf 'refusing_upgrade_active_freqtrade_processes:\n%s\n' "${active[*]}" >&2
  exit 20
fi

test -x "$ROOT/venv/bin/python"
test -x "$STAGING/venv/bin/python"
test -d "$STAGING/source/.git"
test -f "$STAGING/artifacts/$WHEEL"
test "$("$ROOT/venv/bin/python" -m freqtrade --version | awk '/Freqtrade Version:/ {print $4; exit}')" = "$OLD_VERSION"
test "$("$STAGING/venv/bin/python" -m freqtrade --version | awk '/Freqtrade Version:/ {print $4; exit}')" = "$NEW_VERSION"
test "$(git -C "$STAGING/source" rev-parse HEAD)" = "$EXPECTED_COMMIT"
test "$(sha256sum "$STAGING/artifacts/$WHEEL" | awk '{print $1}')" = "$EXPECTED_WHEEL_SHA"

mkdir -p "$ROLLBACK" "$ARTIFACTS"
test ! -e "$ROLLBACK/venv.$OLD_VERSION"
test ! -e "$ROLLBACK/source.$OLD_VERSION"
install -m 0644 "$STAGING/artifacts/$WHEEL" "$ARTIFACTS/$WHEEL"

SWAP_STARTED=1
mv "$ROOT/venv" "$ROLLBACK/venv.$OLD_VERSION"
mv "$ROOT/freqtrade" "$ROLLBACK/source.$OLD_VERSION"
mv "$STAGING/venv" "$ROOT/venv"
mv "$STAGING/source" "$ROOT/freqtrade"

# A moved venv keeps absolute script shebangs. Rebind text entrypoints, then
# reinstall the verified official wheel so the Freqtrade console entrypoint and
# package metadata point at the final runtime path rather than staging.
old_prefix="$STAGING/venv"
new_prefix="$ROOT/venv"
while IFS= read -r -d '' file; do
  if grep -IqF "$old_prefix" "$file"; then
    sed -i "s#${old_prefix//\#/\#}#${new_prefix//\#/\#}#g" "$file"
  fi
done < <(find "$ROOT/venv/bin" -maxdepth 1 -type f -print0)

"$ROOT/venv/bin/python" -m pip install \
  --disable-pip-version-check \
  --no-deps \
  --force-reinstall \
  "$ARTIFACTS/$WHEEL"

"$ROOT/venv/bin/python" -m pip check
test "$("$ROOT/venv/bin/python" -m freqtrade --version | awk '/Freqtrade Version:/ {print $4; exit}')" = "$NEW_VERSION"
test "$(git -C "$ROOT/freqtrade" rev-parse HEAD)" = "$EXPECTED_COMMIT"
test -z "$(git -C "$ROOT/freqtrade" status --porcelain)"
test "$(head -n 1 "$ROOT/venv/bin/freqtrade")" = "#!$ROOT/venv/bin/python"

SWAP_STARTED=0
trap - ERR
printf 'upgrade_complete old=%s new=%s commit=%s\n' "$OLD_VERSION" "$NEW_VERSION" "$EXPECTED_COMMIT"
