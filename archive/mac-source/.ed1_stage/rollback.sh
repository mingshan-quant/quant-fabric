#!/usr/bin/env bash
set -euo pipefail

ROOT="${QF_ROOT:-/opt/quant-fabric}"
BACKUP="${QF_ED1_BACKUP:-$ROOT/08_backups/CODEX-V10-ED1-ATTESTATION-NOISE-20260826/preimage}"
restore() {
  local source="$1" target="$2" mode="$3"
  install -m "$mode" "$BACKUP/$source" "$target"
}

restore "06_services__cloud-hub-api__main.py" "$ROOT/06_services/cloud-hub-api/main.py" 0644
restore "10_scripts__worker_sleep_sentinel.sh" "$ROOT/10_scripts/worker_sleep_sentinel.sh" 0755
restore "09_configs__hermes__scripts__evolution_sentinel.sh" "$ROOT/09_configs/hermes/scripts/evolution_sentinel.sh" 0755
restore "09_configs__hermes__scripts__ranking_scheduler_map_check.py" "$ROOT/09_configs/hermes/scripts/ranking_scheduler_map_check.py" 0755
restore "09_configs__hermes__notification_policy.json" "$ROOT/09_configs/hermes/notification_policy.json" 0644
rm -f "$ROOT/10_scripts/producer_attestation.py" "$ROOT/10_scripts/owner_attention_gate.py" "$ROOT/10_scripts/v10_ed1_attestation_reconciliation.py"
if [[ "${ROLLBACK_VALIDATE:-0}" != "1" ]]; then
  systemctl restart cloud-hub-api.service
  systemctl is-active --quiet cloud-hub-api.service
fi
echo "V10_ED1_ROLLBACK=PASS"
