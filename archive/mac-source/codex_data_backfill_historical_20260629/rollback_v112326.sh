#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/bnb_data_backfill_historical_20260629/pre_v112326"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"

"$PY" - <<'PY'
import json
from pathlib import Path

tasks = Path("/opt/quant-fabric/14_ledgers/tasks.jsonl")
latest = {}
if tasks.exists():
    with tasks.open("rb") as fh:
        size = fh.seek(0, 2)
        fh.seek(max(0, size - 16 * 1024 * 1024))
        raw = fh.read()
    if size > 16 * 1024 * 1024:
        raw = raw.split(b"\n", 1)[-1]
    for line in raw.splitlines():
        try:
            row = json.loads(line)
        except Exception:
            continue
        if row.get("source_metric") == "data_backfill_historical":
            latest[str(row.get("task_id") or "")] = str(
                row.get("status") or ""
            ).lower()
active = {
    task_id: status
    for task_id, status in latest.items()
    if task_id and status in {"pending", "claimed", "running"}
}
if active:
    raise SystemExit(
        "rollback_refused_active_data_backfill=" + json.dumps(active)
    )
PY

for file in \
  observer_candidate_bridge.py \
  hub_cognitive_observer.py \
  evidence_index_parameter_matrix_absorber.py \
  bnb_factory_state_v2.py \
  daily_control_plane.py \
  worker_capability_reconciler.py; do
  install -m 755 "$BACKUP/scripts/$file" "$ROOT/10_scripts/$file"
done
rm -f "$ROOT/10_scripts/data_backfill_absorber.py"
install -m 644 \
  "$BACKUP/packages/local-worker-client_windows_v1.zip" \
  "$ROOT/11_packages/local-worker-client_windows_v1.zip"
install -m 600 \
  "$BACKUP/packages/local-worker-client_windows_v1_manifest.json" \
  "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
for dir in \
  local-worker-client_v1 \
  local-worker-client_v1_1 \
  local-worker-client_windows_v1; do
  install -m 644 \
    "$BACKUP/packages/$dir/local_worker_client.py" \
    "$ROOT/11_packages/$dir/local_worker_client.py"
done
rm -f \
  "$ROOT/15_schemas/bnb_data_backfill_historical_task_v1.schema.json"
"$PY" -m py_compile "$ROOT"/10_scripts/*.py
echo "rollback_v112326_ready: restored V1.1.23.25 Hub package and scripts"
