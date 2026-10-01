#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
SRC="$ROOT/04_reports/CODEX-SYSTEM-BASELINE-20260801T170712Z"
BACKUP="$ROOT/08_backups/CODEX-SYSTEM-BASELINE-20260801T170712Z"
ROLLBACK="$BACKUP/rollback_sleep_wake_owner_convergence.sh"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
TASKS="$ROOT/14_ledgers/tasks.jsonl"

check_sha() {
  test "$(sha256sum "$1" | awk '{print $1}')" = "$2"
}

check_sha "$SRC/autonomy_sleep_wake.py" 3811bc7fec25c4920d1deccb84ef3329ea3bbb5f79235abedb2e7f87a93b57e0
check_sha "$SRC/worker_sleep_sentinel.sh" 6b9a501282a01f4e8f55d45749246bf23a5612fc43f446261238cf96b9d37a72
check_sha "$SRC/hermes_worker_sleep_sentinel.sh" 2813d8a9d8754a665ab31be7430f46707399d5bc08874c1c259c82f4f59b02a6
check_sha "$SRC/hub_cognitive_observer.py" 9e147dd8fac8bddc5b36bad6fba2d1ffc1afc86528f76dbd228cd45be0d45a98
check_sha "$SRC/daily_report_v6.py" fd7a394c233d7e4cfdcb038153176af01b6b6b07496e223bac1780166a5f07a4
check_sha "$SRC/current_software_baseline.json" 623eaee0e20653e0ee166eb942d0d2a96840d8c97de04fb11cbd6ac83eafeb38
check_sha "$SRC/DRY_RUN_sleep_wake_owner_convergence.json" aba5e64a043bd4ef1af8bcc545099e0bc353715f97b7dedcee8758fda93eb725

check_sha "$ROOT/10_scripts/worker_sleep_sentinel.sh" 50fc6049b183c7db5ed4e3f31f0f035f45c0191b83da61f97ab614d84b3da3dc
check_sha "$ROOT/09_configs/hermes/scripts/worker_sleep_sentinel.sh" 809512512b840a7a31b659c5c4470d8d699c9a671a84fd7a55f42c52f6fe8365
check_sha "$ROOT/10_scripts/hub_cognitive_observer.py" 01e1259703c7d33505a705d6486fbb87585e0d1d917fa73415a56a8931f7c388
check_sha "$ROOT/10_scripts/daily_report_v6.py" 841fb6e8caa13e8cb4ef0790b2f9b8fc26cf3b03ac774a56621aa5c8ff1cf650
"$ROLLBACK" --check >/dev/null

"$PY" -m py_compile \
  "$SRC/autonomy_sleep_wake.py" \
  "$SRC/hub_cognitive_observer.py" \
  "$SRC/daily_report_v6.py"
bash -n "$SRC/worker_sleep_sentinel.sh" "$SRC/hermes_worker_sleep_sentinel.sh"
"$PY" "$SRC/autonomy_sleep_wake.py" --plan-only >/dev/null

task_before="$(stat -c '%i:%s' "$TASKS"):$(sha256sum "$TASKS" | awk '{print $1}')"

atomic_install() {
  local source="$1"
  local target="$2"
  local mode="$3"
  local temp="${target}.codex-new.$$"
  cp "$source" "$temp"
  chmod "$mode" "$temp"
  mv -f "$temp" "$target"
}

trap '"$ROLLBACK" >/dev/null 2>&1 || true' ERR
atomic_install "$SRC/autonomy_sleep_wake.py" "$ROOT/10_scripts/autonomy_sleep_wake.py" 755
atomic_install "$SRC/worker_sleep_sentinel.sh" "$ROOT/10_scripts/worker_sleep_sentinel.sh" 755
atomic_install "$SRC/hermes_worker_sleep_sentinel.sh" "$ROOT/09_configs/hermes/scripts/worker_sleep_sentinel.sh" 755
atomic_install "$SRC/hub_cognitive_observer.py" "$ROOT/10_scripts/hub_cognitive_observer.py" 755
atomic_install "$SRC/daily_report_v6.py" "$ROOT/10_scripts/daily_report_v6.py" 755
atomic_install "$SRC/current_software_baseline.json" "$ROOT/04_reports/current_software_baseline.json" 644

"$PY" -m py_compile \
  "$ROOT/10_scripts/autonomy_sleep_wake.py" \
  "$ROOT/10_scripts/hub_cognitive_observer.py" \
  "$ROOT/10_scripts/daily_report_v6.py"
first_output="$("$PY" "$ROOT/10_scripts/autonomy_sleep_wake.py")"
second_output="$("$PY" "$ROOT/10_scripts/autonomy_sleep_wake.py")"
test -n "$first_output"
test -z "$second_output"

smoke_report="$SRC/daily_report_sleep_wake_smoke.md"
smoke_drilldown="$SRC/daily_report_sleep_wake_smoke_drilldown.md"
"$PY" "$ROOT/10_scripts/daily_report_v6.py" \
  --output "$smoke_report" \
  --drilldown "$smoke_drilldown" >/dev/null
grep -q 'Hermes 0.19.1' "$smoke_report"
grep -q 'BLOCKED_EXTERNAL' "$smoke_report"
grep -q '阿里云中枢 cloud-hub-01 / Hermes.*2026.7' "$smoke_report"

task_after="$(stat -c '%i:%s' "$TASKS"):$(sha256sum "$TASKS" | awk '{print $1}')"
test "$task_before" = "$task_after"
systemctl is-active --quiet cloud-hub-api.service
systemctl is-active --quiet cloud-hub-api-tls.service
systemctl is-active --quiet quant-fabric-self-operating-daemon.service
systemctl is-active --quiet hermes-gateway-cloud-hub.service
systemctl is-active --quiet hermes-dashboard-cloud-hub.service
trap - ERR

echo "SLEEP_WAKE_OWNER_CONVERGENCE_PASS"
echo "$first_output"
echo "task_ledger=$task_after"
echo "daily_report_smoke=$smoke_report"
