#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY=CODEX-SYSTEM-BASELINE-20260801T170712Z
BACKUP="$ROOT/08_backups/$DELIVERY"
REPORT="$ROOT/04_reports/$DELIVERY"
HERMES_LINK="$ROOT/06_services/hermes/hermes-agent"
NEW_HERMES="$ROOT/06_services/hermes/hermes-agent-v0.19.1-20260801T170712Z"
FT_ROOT="$ROOT/06_services/freqtrade"
NEW_FT_REPO="$FT_ROOT/freqtrade-2026.7-20260801T170712Z"
NEW_FT_VENV="$FT_ROOT/venv-2026.7-20260801T170712Z"
ROLLBACK="$BACKUP/rollback_system_baseline_20260801.sh"
GUARD="$ROOT/10_scripts/hermes_qq_patch_guard.py"
STAGED_GUARD="$BACKUP/hermes_qq_patch_guard.py.staged"
GATEWAY_STATE="$ROOT/09_configs/hermes/gateway_state.json"
APPLY_EPOCH=$(date +%s)
ROLLED_BACK=0

rollback_on_error() {
  rc=$?
  if [[ $rc -ne 0 && $ROLLED_BACK -eq 0 ]]; then
    ROLLED_BACK=1
    echo "APPLY_FAILED rc=$rc; starting runtime-only rollback" >&2
    "$ROLLBACK" --apply-runtime || true
  fi
  exit "$rc"
}
trap rollback_on_error EXIT

required=(
  "$NEW_HERMES/venv/bin/hermes"
  "$NEW_FT_REPO/.git"
  "$NEW_FT_VENV/bin/freqtrade"
  "$STAGED_GUARD"
  "$ROLLBACK"
)
for path in "${required[@]}"; do
  [[ -e "$path" ]] || { echo "APPLY_PREREQUISITE_MISSING $path" >&2; exit 2; }
done

"$NEW_HERMES/venv/bin/python" - <<'PY'
import sqlite3
assert tuple(map(int, sqlite3.sqlite_version.split('.'))) >= (3, 51, 3), sqlite3.sqlite_version
import aiohttp
import gateway.run
import gateway.platforms.qqbot.adapter
import hermes_state
print('HERMES_PRE_SWITCH_PASS', sqlite3.sqlite_version, aiohttp.__version__)
PY
"$NEW_HERMES/venv/bin/python" -m pip check
"$NEW_FT_VENV/bin/python" -m pip check

systemctl stop hermes-dashboard-cloud-hub.service hermes-gateway-cloud-hub.service

ln -s "$NEW_HERMES" "$HERMES_LINK.apply-new"
mv -Tf "$HERMES_LINK.apply-new" "$HERMES_LINK"
ln -s "$NEW_FT_REPO" "$FT_ROOT/freqtrade.apply-new"
mv -Tf "$FT_ROOT/freqtrade.apply-new" "$FT_ROOT/freqtrade"
ln -s "$NEW_FT_VENV" "$FT_ROOT/venv.apply-new"
mv -Tf "$FT_ROOT/venv.apply-new" "$FT_ROOT/venv"
install -m 0755 "$STAGED_GUARD" "$GUARD"

systemctl start hermes-gateway-cloud-hub.service hermes-dashboard-cloud-hub.service

deadline=$((SECONDS + 120))
while (( SECONDS < deadline )); do
  if systemctl is-active --quiet hermes-gateway-cloud-hub.service \
    && systemctl is-active --quiet hermes-dashboard-cloud-hub.service \
    && "$HERMES_LINK/venv/bin/python" - "$GATEWAY_STATE" "$APPLY_EPOCH" <<'PY'
import json, os, sys
state = json.load(open(sys.argv[1], encoding='utf-8'))
main_pid = int(os.popen('systemctl show hermes-gateway-cloud-hub.service -p MainPID --value').read().strip())
ready = (
    state.get('gateway_state') == 'running'
    and int(state.get('pid', 0)) == main_pid
    and state.get('platforms', {}).get('qqbot', {}).get('state') == 'connected'
    and os.path.getmtime(sys.argv[1]) >= int(sys.argv[2])
)
raise SystemExit(0 if ready else 1)
PY
  then
    break
  fi
  sleep 3
done

systemctl is-active --quiet hermes-gateway-cloud-hub.service
systemctl is-active --quiet hermes-dashboard-cloud-hub.service
"$HERMES_LINK/venv/bin/python" - "$GATEWAY_STATE" "$APPLY_EPOCH" <<'PY'
import json, os, sys
state = json.load(open(sys.argv[1], encoding='utf-8'))
main_pid = int(os.popen('systemctl show hermes-gateway-cloud-hub.service -p MainPID --value').read().strip())
assert state['gateway_state'] == 'running'
assert int(state['pid']) == main_pid
assert state['platforms']['qqbot']['state'] == 'connected'
assert os.path.getmtime(sys.argv[1]) >= int(sys.argv[2])
print('GATEWAY_STATE_PASS', main_pid, state['platforms']['qqbot']['state'])
PY

"$HERMES_LINK/venv/bin/hermes" version | grep -F 'Hermes Agent v0.19.1'
"$HERMES_LINK/venv/bin/python" - <<'PY'
import sqlite3
assert tuple(map(int, sqlite3.sqlite_version.split('.'))) >= (3, 51, 3), sqlite3.sqlite_version
print('SQLITE_RUNTIME_PASS', sqlite3.sqlite_version)
PY
"$HERMES_LINK/venv/bin/python" -m pip check
"$GUARD"

"$FT_ROOT/venv/bin/freqtrade" --version | grep -F '2026.7'
"$FT_ROOT/venv/bin/python" -m pip check
"$FT_ROOT/venv/bin/freqtrade" show-config --config "$ROOT/09_configs/freqtrade/config.json" >/dev/null
"$FT_ROOT/venv/bin/freqtrade" list-strategies --config "$ROOT/09_configs/freqtrade/config.json" >/dev/null

if journalctl -u hermes-gateway-cloud-hub.service --since "@$APPLY_EPOCH" --no-pager \
  | grep -E 'No module named .aiohttp.|linked SQLite 3\.50\.4 is vulnerable|No adapter available for qqbot|No adapter could be created' >/dev/null; then
  echo 'HERMES_POST_SWITCH_LOG_BLOCKER' >&2
  exit 1
fi

date -u +%Y-%m-%dT%H:%M:%SZ > "$REPORT/apply_completed_at.txt"
trap - EXIT
echo "SYSTEM_BASELINE_APPLY_PASS delivery=$DELIVERY"
