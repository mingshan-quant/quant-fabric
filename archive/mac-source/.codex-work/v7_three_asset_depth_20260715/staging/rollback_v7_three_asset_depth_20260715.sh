#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/v7_three_asset_depth_20260715/preimage"
WITH_WORKERS=false
[[ "${1:-}" == "--emit-worker-rollback" ]] && WITH_WORKERS=true

sha256sum -c "$BACKUP/hub/SHA256SUMS.before"
sha256sum -c "$BACKUP/11_packages/SHA256SUMS.before"

for name in observer_candidate_bridge.py strategy_family_candidate_engine.py safe_task_ingestion.py hub_cognitive_observer.py daily_report_v6.py; do
  install -m 0755 "$BACKUP/hub/10_scripts/$name" "$ROOT/10_scripts/$name.rollback"
  mv -f "$ROOT/10_scripts/$name.rollback" "$ROOT/10_scripts/$name"
done
rm -f "$ROOT/10_scripts/futures_data_continuity_absorber.py"

for name in bnb_factory_state_refresh.sh cfb025_4h_absorption.sh; do
  install -m 0755 "$BACKUP/hub/09_configs/hermes/scripts/$name" "$ROOT/09_configs/hermes/scripts/$name.rollback"
  mv -f "$ROOT/09_configs/hermes/scripts/$name.rollback" "$ROOT/09_configs/hermes/scripts/$name"
done

rm -rf "$ROOT/11_packages/local-worker-client_windows_v1.rollback"
cp -a "$BACKUP/11_packages/local-worker-client_windows_v1" "$ROOT/11_packages/local-worker-client_windows_v1.rollback"
mv -Tf "$ROOT/11_packages/local-worker-client_windows_v1.rollback" "$ROOT/11_packages/local-worker-client_windows_v1"
install -m 0644 "$BACKUP/11_packages/local-worker-client_windows_v1.zip" "$ROOT/11_packages/local-worker-client_windows_v1.zip.rollback"
mv -f "$ROOT/11_packages/local-worker-client_windows_v1.zip.rollback" "$ROOT/11_packages/local-worker-client_windows_v1.zip"
install -m 0644 "$BACKUP/11_packages/local-worker-client_windows_v1_manifest.json" "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json.rollback"
mv -f "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json.rollback" "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"

if $WITH_WORKERS; then
  payload="$ROOT/01_tasks/staging/codex_v7_depth_worker_rollback_v112334.json"
  mkdir -p "$(dirname "$payload")"
  python3 - "$payload" <<'PY'
import json, sys
from datetime import datetime, timedelta, timezone

target = sys.argv[1]
now = datetime.now(timezone.utc)
stamp = now.strftime("%Y%m%dT%H%M%SZ")
lease = (now + timedelta(hours=1)).isoformat()
package_hash = "1d8a3b08f40d836cb91edc4e037531647450a1f8396a23a4d9cda91014e744c6"
tasks = []
for node in ("local-01", "local-02"):
    tasks.append({
        "event": "task_created",
        "task_id": f"codex-v7-depth-rollback-{node}-v112334-{stamp}",
        "task_type": "worker_self_update",
        "target_node": node,
        "status": "pending",
        "priority": 100,
        "protected": True,
        "protected_task": True,
        "protected_self_update": True,
        "protected_until": lease,
        "lease_expires_at": lease,
        "task_layer": "repair_task",
        "source_dimension": "stability",
        "source_metric": "v7_three_asset_depth_worker_rollback",
        "mode": "light",
        "expected_evidence": ["worker_version_V1.1.23.34", "package_hash_match"],
        "live_forbidden": True,
        "deploy_forbidden": True,
        "params": {
            "target_version": "V1.1.23.34",
            "package_url": "http://47.239.19.85:18080/api/package/local-worker-client_windows_v1.zip",
            "package_sha256": package_hash,
            "priority": 100,
            "research_only": True,
            "live_forbidden": True,
            "deploy_forbidden": True,
            "dry_run_forbidden": True,
            "generated_by": "OpenAI Codex v7 three-asset depth rollback",
        },
    })
with open(target, "w", encoding="utf-8") as handle:
    json.dump({"tasks": tasks}, handle, ensure_ascii=False, indent=2)
    handle.write("\n")
PY
  "$ROOT/06_services/cloud-hub-api/venv/bin/python" "$ROOT/10_scripts/safe_task_ingestion.py" \
    --payload "$payload" --source codex_v7_depth_rollback --protect-hot
fi

"$ROOT/06_services/cloud-hub-api/venv/bin/python" -m py_compile \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/safe_task_ingestion.py" \
  "$ROOT/10_scripts/hub_cognitive_observer.py" \
  "$ROOT/10_scripts/daily_report_v6.py"
bash -n "$ROOT/09_configs/hermes/scripts/bnb_factory_state_refresh.sh" \
  "$ROOT/09_configs/hermes/scripts/cfb025_4h_absorption.sh"
echo "ROLLBACK_APPLIED worker_tasks_emitted=$WITH_WORKERS"
