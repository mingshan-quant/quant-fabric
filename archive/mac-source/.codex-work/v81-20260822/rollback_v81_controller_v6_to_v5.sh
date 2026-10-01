#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT/preimage_v6"
SCRIPT="$ROOT/10_scripts/v81_information_gain_controller.py"
STATE="$ROOT/14_ledgers/v81_information_gain_state.json"
REPORT="$ROOT/04_reports/v81_information_gain_latest.json"
EVENTS="$ROOT/14_ledgers/v81_information_gain_events.jsonl"
PYTHON="$ROOT/06_services/cloud-hub-api/venv/bin/python"

test -f "$BACKUP/v81_information_gain_controller.py"
test -f "$BACKUP/v81_information_gain_state.json"
test -f "$BACKUP/v81_information_gain_latest.json"

install -m 0755 "$BACKUP/v81_information_gain_controller.py" "$SCRIPT"
install -m 0644 "$BACKUP/v81_information_gain_state.json" "$STATE"
install -m 0644 "$BACKUP/v81_information_gain_latest.json" "$REPORT"

cmp "$BACKUP/v81_information_gain_controller.py" "$SCRIPT"
cmp "$BACKUP/v81_information_gain_state.json" "$STATE"
cmp "$BACKUP/v81_information_gain_latest.json" "$REPORT"
"$PYTHON" -m py_compile "$SCRIPT"

printf '{"event":"v81_controller_v6_to_v5_projection_rollback","created_at":"%s","append_only_evidence_preserved":true,"reason":"explicit_operator_rollback"}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$EVENTS"
echo "V81_CONTROLLER_V6_TO_V5_ROLLBACK_RESTORED"
