#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
PRE="$ROOT/08_backups/CODEX-SYSTEM-BASELINE-20260801T170712Z/sleep_wake_owner_preimage"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"

declare -A EXPECTED=(
  [worker_sleep_sentinel.sh]="50fc6049b183c7db5ed4e3f31f0f035f45c0191b83da61f97ab614d84b3da3dc"
  [hermes_worker_sleep_sentinel.sh]="809512512b840a7a31b659c5c4470d8d699c9a671a84fd7a55f42c52f6fe8365"
  [hub_cognitive_observer.py]="01e1259703c7d33505a705d6486fbb87585e0d1d917fa73415a56a8931f7c388"
  [daily_report_v6.py]="841fb6e8caa13e8cb4ef0790b2f9b8fc26cf3b03ac774a56621aa5c8ff1cf650"
  [worker_sleep_sentinel_state.json]="d913e0e244dae59a1ddb80c5db5e779b9676852e5c4d9b608628fd4f33963cfb"
)

check_preimage() {
  local name="$1"
  local path="$PRE/$name"
  test -f "$path"
  test "$(sha256sum "$path" | awk '{print $1}')" = "${EXPECTED[$name]}"
}

for name in "${!EXPECTED[@]}"; do
  check_preimage "$name"
done

if [ "${1:-}" = "--check" ]; then
  echo "ROLLBACK_SLEEP_WAKE_OWNER_CHECK_PASS files=${#EXPECTED[@]}"
  exit 0
fi

exec 9>/run/lock/quant-fabric-autonomy-sleep-wake.lock
flock -n 9 || {
  echo "ROLLBACK_ABORT: autonomy sleep/wake projector is active" >&2
  exit 1
}

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
runtime_archive="$PRE/rollback_runtime_artifacts_$stamp"
mkdir -p "$runtime_archive"
for path in \
  "$ROOT/14_ledgers/autonomy_sleep_wake_state.json" \
  "$ROOT/14_ledgers/autonomy_sleep_wake_events.jsonl" \
  "$ROOT/14_ledgers/worker_sleep_sentinel_state.json" \
  "$ROOT/04_reports/current_software_baseline.json"; do
  if [ -e "$path" ]; then
    cp -a "$path" "$runtime_archive/"
  fi
done

install -m 755 "$PRE/worker_sleep_sentinel.sh" "$ROOT/10_scripts/worker_sleep_sentinel.sh"
install -m 755 "$PRE/hermes_worker_sleep_sentinel.sh" "$ROOT/09_configs/hermes/scripts/worker_sleep_sentinel.sh"
install -m 755 "$PRE/hub_cognitive_observer.py" "$ROOT/10_scripts/hub_cognitive_observer.py"
install -m 755 "$PRE/daily_report_v6.py" "$ROOT/10_scripts/daily_report_v6.py"
install -m 644 "$PRE/worker_sleep_sentinel_state.json" "$ROOT/14_ledgers/worker_sleep_sentinel_state.json"
rm -f "$ROOT/10_scripts/autonomy_sleep_wake.py"
rm -f "$ROOT/14_ledgers/autonomy_sleep_wake_state.json"
rm -f "$ROOT/14_ledgers/autonomy_sleep_wake_events.jsonl"
rm -f "$ROOT/04_reports/current_software_baseline.json"

"$PY" -m py_compile \
  "$ROOT/10_scripts/hub_cognitive_observer.py" \
  "$ROOT/10_scripts/daily_report_v6.py"
bash -n \
  "$ROOT/10_scripts/worker_sleep_sentinel.sh" \
  "$ROOT/09_configs/hermes/scripts/worker_sleep_sentinel.sh"

echo "ROLLBACK_SLEEP_WAKE_OWNER_PASS archive=$runtime_archive"
