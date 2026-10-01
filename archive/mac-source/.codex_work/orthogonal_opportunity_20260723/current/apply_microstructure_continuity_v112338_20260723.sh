#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY="$ROOT/08_backups/codex_microstructure_continuity_v112338_20260723T052038Z"
STAGING="$DELIVERY/staging"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
ROLLBACK="$STAGING/10_scripts/rollback_microstructure_continuity_v112338_20260723.sh"
EXPECTED_ROOT=af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b

rollback_on_error() {
  local code=$?
  echo "APPLY_FAILED exit=$code; restoring V1.1.23.37 pre-image" >&2
  bash "$ROLLBACK" >&2 || true
  exit "$code"
}
trap rollback_on_error ERR

while read -r expected path; do
  actual="$(sha256sum "$path" | awk '{print $1}')"
  [[ "$actual" == "$expected" ]] || {
    echo "PREIMAGE_DRIFT $path expected=$expected actual=$actual" >&2
    exit 41
  }
done < "$DELIVERY/SHA256SUMS.before"

actual_root="$(sha256sum "$ROOT/00_root_seed/distributed_quant_self_operating_root_v7.txt" | awk '{print $1}')"
[[ "$actual_root" == "$EXPECTED_ROOT" ]] || {
  echo "ACTIVE_ROOT_DRIFT expected=$EXPECTED_ROOT actual=$actual_root" >&2
  exit 42
}

"$PY" - <<'PY'
import json
from pathlib import Path

state = json.loads(
    Path("/opt/quant-fabric/14_ledgers/latest_node_state.json").read_text()
)
workers = state.get("workers") or {}
for node_id in ("local-01", "local-02"):
    worker = workers.get(node_id) or {}
    if worker.get("current_task"):
        raise SystemExit(f"WORKER_NOT_IDLE:{node_id}:{worker['current_task']}")
    if str(worker.get("worker_version") or "") != "1.1.23.37":
        raise SystemExit(
            f"WORKER_VERSION_DRIFT:{node_id}:{worker.get('worker_version')}"
        )
PY

for service in \
  cloud-hub-api.service \
  quant-fabric-self-operating-daemon.service \
  hermes-gateway-cloud-hub.service \
  crond.service; do
  [[ "$(systemctl is-active "$service")" == "active" ]] || {
    echo "SERVICE_NOT_ACTIVE $service" >&2
    exit 43
  }
done

for script in \
  strategy_research_frontend.py \
  strategy_family_candidate_engine.py \
  observer_candidate_bridge.py \
  safe_task_ingestion.py; do
  install -m 0755 "$STAGING/10_scripts/$script" "$ROOT/10_scripts/$script"
done

install -m 0755 \
  "$STAGING/10_scripts/rollback_microstructure_continuity_v112338_20260723.sh" \
  "$ROOT/10_scripts/rollback_microstructure_continuity_v112338_20260723.sh"
install -m 0644 \
  "$STAGING/09_configs/schemas/research_mechanism_registry_v1.json" \
  "$ROOT/09_configs/schemas/research_mechanism_registry_v1.json"
install -m 0644 \
  "$STAGING/11_packages/local-worker-client_windows_v1/local_worker_client.py" \
  "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"
install -m 0644 \
  "$STAGING/11_packages/local-worker-client_windows_v1.zip" \
  "$ROOT/11_packages/local-worker-client_windows_v1.zip"
install -m 0644 \
  "$STAGING/11_packages/local-worker-client_windows_v1_manifest.json" \
  "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"

"$PY" -m py_compile \
  "$ROOT/10_scripts/strategy_research_frontend.py" \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/safe_task_ingestion.py" \
  "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"

"$PY" - <<'PY'
import hashlib
import json
import zipfile
from pathlib import Path

root = Path("/opt/quant-fabric/11_packages")
manifest = json.loads(
    (root / "local-worker-client_windows_v1_manifest.json").read_text()
)
archive_path = root / "local-worker-client_windows_v1.zip"
source_path = root / "local-worker-client_windows_v1/local_worker_client.py"
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
with zipfile.ZipFile(archive_path) as archive:
    assert archive.testzip() is None
    assert len(archive.namelist()) == 13
    source_in_zip = hashlib.sha256(
        archive.read("local_worker_client.py")
    ).hexdigest()
assert manifest["worker_version"] == "V1.1.23.38"
assert sha(source_path) == source_in_zip == manifest["source_hash"]
assert sha(archive_path) == manifest["package_hash"]
assert len(manifest["files"]) == 13
required = {
    "futures_microstructure_sidecar_v1123_38",
    "microstructure_source_quality_proof_v1123_38",
    "microstructure_dataset_manifest_sha256_v1123_37",
}
assert required.issubset(set(manifest["capabilities"]))
PY

trap - ERR
echo "APPLY_MICROSTRUCTURE_CONTINUITY_V112338_PASS"
