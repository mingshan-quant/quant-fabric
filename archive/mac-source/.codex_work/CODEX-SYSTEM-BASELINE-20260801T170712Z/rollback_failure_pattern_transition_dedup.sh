#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-SYSTEM-BASELINE-20260801T170712Z/failure_pattern_transition_preimage/cloud_hub_api_main.py"
TARGET="$ROOT/06_services/cloud-hub-api/main.py"
EXPECTED_PREIMAGE=f8c3a4898b728cd6b5cfe025d066a568ff4ddd7d1c65145290f4918bfa126aad

test -f "$BACKUP"
test "$(sha256sum "$BACKUP" | awk '{print $1}')" = "$EXPECTED_PREIMAGE"

if [[ "${1:-}" == "--check" ]]; then
  echo "ROLLBACK_FAILURE_PATTERN_TRANSITION_DEDUP_CHECK_PASS"
  exit 0
fi

test "${1:-}" = "--apply"
install -m 0644 "$BACKUP" "$TARGET"
/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -m py_compile "$TARGET"
systemctl restart cloud-hub-api.service cloud-hub-api-tls.service
systemctl is-active --quiet cloud-hub-api.service
systemctl is-active --quiet cloud-hub-api-tls.service
echo "ROLLBACK_FAILURE_PATTERN_TRANSITION_DEDUP_APPLY_PASS"
