#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT/preimage_v7"
SCRIPT="$ROOT/10_scripts/v81_information_gain_controller.py"
EVENTS="$ROOT/14_ledgers/v81_information_gain_events.jsonl"
PYTHON="$ROOT/06_services/cloud-hub-api/venv/bin/python"

test -f "$BACKUP/v81_information_gain_controller.py"
install -m 0755 "$BACKUP/v81_information_gain_controller.py" "$SCRIPT"
cmp "$BACKUP/v81_information_gain_controller.py" "$SCRIPT"
"$PYTHON" -m py_compile "$SCRIPT"

printf '{"event":"v81_controller_v7_to_v6_code_rollback","created_at":"%s","append_only_evidence_preserved":true,"reason":"explicit_operator_rollback"}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$EVENTS"
echo "V81_CONTROLLER_V7_TO_V6_ROLLBACK_RESTORED"
