#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
PY=$ROOT/06_services/cloud-hub-api/venv/bin/python
COMPACTOR=$ROOT/10_scripts/ledger_compactor_guard.py
APPEND_GUARD=$ROOT/10_scripts/append_only_guard.py
INCREMENTAL_GUARD=$ROOT/10_scripts/jsonl_incremental_integrity_guard.py
APPROVAL=${1:-}

if [ -z "$APPROVAL" ] || [ ! -f "$APPROVAL" ]; then
  echo "usage: $0 /path/to/mingshan_approval.json" >&2
  exit 64
fi

"$PY" - "$APPROVAL" <<'PY'
import json
import sys
from datetime import datetime, timezone

path = sys.argv[1]
document = json.load(open(path, encoding="utf-8"))
if document.get("approval_type") != "results_compactor_apply":
    raise SystemExit("INVALID_APPROVAL_TYPE")
if document.get("approved") is not True:
    raise SystemExit("APPROVAL_NOT_GRANTED")
if document.get("approved_by") != "mingshan":
    raise SystemExit("APPROVAL_OWNER_MUST_BE_MINGSHAN")
expires = datetime.fromisoformat(
    str(document.get("expires_at") or "").replace("Z", "+00:00")
)
if expires <= datetime.now(timezone.utc):
    raise SystemExit("APPROVAL_EXPIRED")
if not document.get("expected_source_sha256"):
    raise SystemExit("SOURCE_SHA_PIN_REQUIRED")
PY

cleanup() {
  systemctl start cloud-hub-api.service >/dev/null 2>&1 || true
  systemctl start quant-fabric-self-operating-daemon.service >/dev/null 2>&1 || true
}
trap cleanup EXIT

"$PY" "$APPEND_GUARD" check
systemctl stop quant-fabric-self-operating-daemon.service

"$PY" - <<'PY'
import json
from pathlib import Path

path = Path("/opt/quant-fabric/14_ledgers/tasks.jsonl")
states = {}
with path.open("rb") as handle:
    for raw in handle:
        try:
            row = json.loads(raw)
        except Exception:
            continue
        task_id = row.get("task_id")
        if task_id:
            states[task_id] = row
active = [
    (task_id, row.get("status"), row.get("target"))
    for task_id, row in states.items()
    if str(row.get("status") or "").lower() in {"claimed", "running"}
]
if active:
    raise SystemExit("QUIET_WINDOW_ABORT_ACTIVE_TASKS=" + repr(active[:20]))
PY

systemctl stop cloud-hub-api.service
"$PY" "$COMPACTOR" --quiet-check --quiet-seconds 8
"$PY" "$COMPACTOR" --apply-results --approval-file "$APPROVAL"
"$PY" "$APPEND_GUARD" snapshot
"$PY" "$INCREMENTAL_GUARD"

systemctl start cloud-hub-api.service
systemctl start quant-fabric-self-operating-daemon.service
sleep 5
curl --fail --silent --show-error http://127.0.0.1:18080/health
systemctl is-active quant-fabric-self-operating-daemon.service
trap - EXIT
