#!/usr/bin/env bash
set -euo pipefail

ROOT="${QF_ROOT:-/opt/quant-fabric}"
BACKUP="${QF_ED1_CORRECTIVE_BACKUP:-$ROOT/08_backups/V10-ED1-ATTENTION-CORRECTIVE-R1-20260826/preimage}"

restore() {
  local source="$1" target="$2" mode="$3"
  install -m "$mode" "$BACKUP/$source" "$target"
}

restore "06_services__cloud-hub-api__main.py" "$ROOT/06_services/cloud-hub-api/main.py" 0644
restore "10_scripts__producer_attestation.py" "$ROOT/10_scripts/producer_attestation.py" 0755
restore "10_scripts__owner_attention_gate.py" "$ROOT/10_scripts/owner_attention_gate.py" 0755
restore "09_configs__hermes__scripts__dual_machine_flow.py" "$ROOT/09_configs/hermes/scripts/dual_machine_flow.py" 0644
restore "09_configs__hermes__scripts__cfb025_4h_absorption.sh" "$ROOT/09_configs/hermes/scripts/cfb025_4h_absorption.sh" 0755
restore "09_configs__hermes__scripts__v10_ed1_owner_path_enum_20260826.py" "$ROOT/09_configs/hermes/scripts/v10_ed1_owner_path_enum_20260826.py" 0644
restore "09_configs__hermes__notification_policy.json" "$ROOT/09_configs/hermes/notification_policy.json" 0600

if [[ "${ROLLBACK_VALIDATE:-0}" != "1" ]]; then
  systemctl restart cloud-hub-api.service
  systemctl is-active --quiet cloud-hub-api.service
fi
echo "V10_ED1_ATTENTION_CORRECTIVE_ROLLBACK=PASS"
