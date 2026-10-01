#!/usr/bin/env bash
set -euo pipefail

BASE=/opt/quant-fabric/08_backups/v8_root_implementation_20260820T052733Z
STAGE="$BASE/staging"
HOTFIX="$BASE/hotfix_terminal_release_20260820"
PY=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
MAIN=/opt/quant-fabric/06_services/cloud-hub-api/main.py
GATE=/opt/quant-fabric/10_scripts/worker_dispatch_gate.py
EXPECTED_MAIN=68902190f6dd7ab2c3e519dcd0c619d257e0797d0d767dda1c831a54bb222ad3
EXPECTED_GATE=0865542de88d1a7405afe4b4735cf97c3e926026f801b0426acfc2170cc4c0b4
CHANGED=0

restore() {
  local code=$?
  if [[ "$CHANGED" == 1 ]]; then
    install -m 0644 "$HOTFIX/preimage/main.py" "$MAIN"
    install -m 0755 "$HOTFIX/preimage/worker_dispatch_gate.py" "$GATE"
  fi
  systemctl start cloud-hub-api.service || true
  systemctl start cloud-hub-api-tls.service || true
  systemctl start quant-fabric-self-operating-daemon.service || true
  printf 'V8_SEMANTIC_HOTFIX_FAILED=%s\n' "$code" >&2
  exit "$code"
}
trap restore ERR

test "$(sha256sum "$MAIN" | awk '{print $1}')" = "$EXPECTED_MAIN"
test "$(sha256sum "$GATE" | awk '{print $1}')" = "$EXPECTED_GATE"
active_tasks=$(PYTHONPATH=/opt/quant-fabric/10_scripts "$PY" -c \
  'from pathlib import Path; from autonomy_sleep_wake import current_tasks; print(current_tasks(Path("/opt/quant-fabric"))["active_count"])')
test "$active_tasks" = 0

install -d -m 700 "$HOTFIX/preimage"
install -m 0600 "$MAIN" "$HOTFIX/preimage/main.py"
install -m 0700 "$GATE" "$HOTFIX/preimage/worker_dispatch_gate.py"
sha256sum "$HOTFIX/preimage/main.py" "$HOTFIX/preimage/worker_dispatch_gate.py" \
  > "$HOTFIX/PREIMAGE_SHA256SUMS"

systemctl stop quant-fabric-self-operating-daemon.service
systemctl stop cloud-hub-api-tls.service
systemctl stop cloud-hub-api.service
CHANGED=1
install -m 0644 "$STAGE/cloud-hub-api/main.py" "$MAIN"
install -m 0755 "$STAGE/10_scripts/worker_dispatch_gate.py" "$GATE"

"$PY" -m py_compile "$MAIN" "$GATE"
cd "$STAGE"
"$PY" -m unittest -v tests/test_v8_canonical_kernel.py \
  > "$HOTFIX/tests.txt" 2>&1

systemctl start cloud-hub-api.service
systemctl start cloud-hub-api-tls.service
systemctl start quant-fabric-self-operating-daemon.service
for attempt in $(seq 1 30); do
  if curl --fail --silent --show-error --connect-timeout 2 --max-time 5 \
    http://127.0.0.1:18081/health > "$HOTFIX/api_health.json.tmp"; then
    mv "$HOTFIX/api_health.json.tmp" "$HOTFIX/api_health.json"
    break
  fi
  sleep 1
done
test -s "$HOTFIX/api_health.json"
systemctl is-active cloud-hub-api.service cloud-hub-api-tls.service \
  quant-fabric-self-operating-daemon.service > "$HOTFIX/services.txt"
sha256sum "$MAIN" "$GATE" > "$HOTFIX/POSTIMAGE_SHA256SUMS"
trap - ERR
printf 'V8_SEMANTIC_HOTFIX=PASS\n'
