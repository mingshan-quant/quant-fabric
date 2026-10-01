#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY="$ROOT/04_reports/CODEX-SYSTEM-BASELINE-20260801T170712Z"
STAGED="$DELIVERY/cloud_hub_api_main.py.failure_pattern_transition"
TARGET="$ROOT/06_services/cloud-hub-api/main.py"
TASKS="$ROOT/14_ledgers/tasks.jsonl"
EXPECTED_OLD=f8c3a4898b728cd6b5cfe025d066a568ff4ddd7d1c65145290f4918bfa126aad
EXPECTED_NEW=293ef6137718df9832730ae9d992c2faf6128a45970c6af7e838610400587271

current="$(sha256sum "$TARGET" | awk '{print $1}')"
test "$current" = "$EXPECTED_OLD" -o "$current" = "$EXPECTED_NEW"
test "$(sha256sum "$STAGED" | awk '{print $1}')" = "$EXPECTED_NEW"
/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -m py_compile "$STAGED"
task_before="$(stat -c '%i:%s' "$TASKS"):$(sha256sum "$TASKS" | awk '{print $1}')"
if [[ "$current" = "$EXPECTED_OLD" ]]; then
  install -m 0644 "$STAGED" "$TARGET"
  systemctl restart cloud-hub-api.service cloud-hub-api-tls.service
fi
systemctl is-active --quiet cloud-hub-api.service
systemctl is-active --quiet cloud-hub-api-tls.service
for _ in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:18080/health >/dev/null \
    && curl -kfsS https://127.0.0.1:18443/health >/dev/null; then
    break
  fi
  sleep 1
done
curl -fsS http://127.0.0.1:18080/health >/dev/null
curl -kfsS https://127.0.0.1:18443/health >/dev/null
task_after="$(stat -c '%i:%s' "$TASKS"):$(sha256sum "$TASKS" | awk '{print $1}')"
test "$task_before" = "$task_after"
echo "FAILURE_PATTERN_TRANSITION_DEDUP_APPLY_PASS"
echo "task_ledger=$task_after"
