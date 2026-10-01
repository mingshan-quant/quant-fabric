#!/usr/bin/env bash
set -euo pipefail

BASE=/opt/quant-fabric/08_backups/v8_root_implementation_20260820T052733Z
STAGE="$BASE/staging"
HOTFIX="$BASE/hotfix_v8_root_consumers_20260820"
PY=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
SCRIPTS=/opt/quant-fabric/10_scripts
CHANGED=0

declare -A EXPECTED=(
  [self_operating_daemon.py]=d19d94541c9159be30080de062be5986a2c97452f69e8dd27e25ab618fda2e12
  [v7_market_opportunity_engine.py]=aca1c090174707f140c649f07e0ac54f79b34743b6c92f2081c1a117c27bcb65
  [daily_report_v6.py]=5f606049ca25b8d480bc2545dcf66332e4c1d7068469490b4f6203cffcdfdc8a
)

restore() {
  local code=$?
  if [[ "$CHANGED" == 1 ]]; then
    for name in "${!EXPECTED[@]}"; do
      install -m 0755 "$HOTFIX/preimage/$name" "$SCRIPTS/$name"
    done
  fi
  systemctl start crond.service || true
  systemctl start quant-fabric-self-operating-daemon.service || true
  printf 'V8_ROOT_CONSUMER_HOTFIX_FAILED=%s\n' "$code" >&2
  exit "$code"
}
trap restore ERR

for name in "${!EXPECTED[@]}"; do
  test "$(sha256sum "$SCRIPTS/$name" | awk '{print $1}')" = "${EXPECTED[$name]}"
done
active_tasks=$(PYTHONPATH="$SCRIPTS" "$PY" -c \
  'from pathlib import Path; from autonomy_sleep_wake import current_tasks; print(current_tasks(Path("/opt/quant-fabric"))["active_count"])')
test "$active_tasks" = 0

install -d -m 700 "$HOTFIX/preimage"
for name in "${!EXPECTED[@]}"; do
  install -m 0700 "$SCRIPTS/$name" "$HOTFIX/preimage/$name"
done
sha256sum "$HOTFIX"/preimage/* > "$HOTFIX/PREIMAGE_SHA256SUMS"

systemctl stop quant-fabric-self-operating-daemon.service
systemctl stop crond.service
CHANGED=1
for name in "${!EXPECTED[@]}"; do
  install -m 0755 "$STAGE/10_scripts/$name" "$SCRIPTS/$name"
done

"$PY" -m py_compile \
  "$SCRIPTS/self_operating_daemon.py" \
  "$SCRIPTS/v7_market_opportunity_engine.py" \
  "$SCRIPTS/daily_report_v6.py"
cd "$STAGE"
PYTHONPATH="$STAGE/10_scripts:$SCRIPTS" \
  "$PY" -m unittest -v tests/test_v8_root_consumers.py \
  > "$HOTFIX/tests.txt" 2>&1

systemctl start crond.service
systemctl start quant-fabric-self-operating-daemon.service
systemctl is-active crond.service quant-fabric-self-operating-daemon.service \
  > "$HOTFIX/services.txt"
sha256sum \
  "$SCRIPTS/self_operating_daemon.py" \
  "$SCRIPTS/v7_market_opportunity_engine.py" \
  "$SCRIPTS/daily_report_v6.py" > "$HOTFIX/POSTIMAGE_SHA256SUMS"
trap - ERR
printf 'V8_ROOT_CONSUMER_HOTFIX=PASS\n'
