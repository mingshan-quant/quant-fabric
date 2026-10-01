#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY="$ROOT/08_backups/codex_orthogonal_opportunity_truth_20260723T041437Z"
STAGING="$DELIVERY/staging"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
ROLLBACK="$STAGING/10_scripts/rollback_codex_orthogonal_opportunity_truth_20260723.sh"
EXPECTED_ROOT=af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b

rollback_on_error() {
  local code=$?
  echo "APPLY_FAILED exit=$code; restoring predeployment state" >&2
  bash "$ROLLBACK" >&2 || true
  exit "$code"
}
trap rollback_on_error ERR

while read -r expected path; do
  [[ "$path" == "$ROOT/09_configs/hermes/cron/jobs.json" ]] && continue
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

[[ ! -e "$ROOT/09_configs/schemas/canonical_delivery_acceptance_v2.schema.json" ]]
[[ ! -e "$ROOT/09_configs/schemas/freqtrade_microstructure_sidecar_task_v1.schema.json" ]]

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
    if str(worker.get("worker_version") or "") != "1.1.23.36":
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
  research_opportunity_compiler.py \
  strategy_family_proposer.py \
  strategy_research_frontend.py \
  strategy_family_candidate_engine.py \
  observer_candidate_bridge.py \
  safe_task_ingestion.py \
  evidence_index_bnb_min_backtest_absorber.py \
  canonical_research_evidence.py \
  canonical_delivery_registry.py \
  daily_report_v6.py \
  update_delivery_observer_job.py; do
  install -m 0755 "$STAGING/10_scripts/$script" "$ROOT/10_scripts/$script"
done

install -m 0755 \
  "$STAGING/10_scripts/rollback_codex_orthogonal_opportunity_truth_20260723.sh" \
  "$ROOT/10_scripts/rollback_codex_orthogonal_opportunity_truth_20260723.sh"
install -m 0644 \
  "$STAGING/09_configs/schemas/research_mechanism_registry_v1.json" \
  "$ROOT/09_configs/schemas/research_mechanism_registry_v1.json"
install -m 0644 \
  "$STAGING/09_configs/schemas/canonical_delivery_acceptance_v2.schema.json" \
  "$ROOT/09_configs/schemas/canonical_delivery_acceptance_v2.schema.json"
install -m 0644 \
  "$STAGING/09_configs/schemas/freqtrade_microstructure_sidecar_task_v1.schema.json" \
  "$ROOT/09_configs/schemas/freqtrade_microstructure_sidecar_task_v1.schema.json"
install -m 0644 \
  "$STAGING/09_configs/hermes/skills/devops/quant-fabric-self-operating/SKILL.md" \
  "$ROOT/09_configs/hermes/skills/devops/quant-fabric-self-operating/SKILL.md"

install -m 0644 \
  "$STAGING/11_packages/local-worker-client_windows_v1/local_worker_client.py" \
  "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"
install -m 0644 \
  "$STAGING/11_packages/local-worker-client_windows_v1.zip" \
  "$ROOT/11_packages/local-worker-client_windows_v1.zip"
install -m 0644 \
  "$STAGING/11_packages/local-worker-client_windows_v1_manifest.json" \
  "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"

"$PY" "$ROOT/10_scripts/update_delivery_observer_job.py" \
  --jobs "$ROOT/09_configs/hermes/cron/jobs.json" --apply

"$PY" -m py_compile \
  "$ROOT/10_scripts/research_opportunity_compiler.py" \
  "$ROOT/10_scripts/strategy_family_proposer.py" \
  "$ROOT/10_scripts/strategy_research_frontend.py" \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/safe_task_ingestion.py" \
  "$ROOT/10_scripts/evidence_index_bnb_min_backtest_absorber.py" \
  "$ROOT/10_scripts/canonical_research_evidence.py" \
  "$ROOT/10_scripts/canonical_delivery_registry.py" \
  "$ROOT/10_scripts/daily_report_v6.py"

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
source_path = (
    root / "local-worker-client_windows_v1" / "local_worker_client.py"
)
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
with zipfile.ZipFile(archive_path) as archive:
    assert archive.testzip() is None
    source_in_zip = hashlib.sha256(
        archive.read("local_worker_client.py")
    ).hexdigest()
assert manifest["worker_version"] == "V1.1.23.37"
assert sha(source_path) == source_in_zip == manifest["source_hash"]
assert sha(archive_path) == manifest["package_hash"]
PY

trap - ERR
echo "APPLY_CODE_AND_PACKAGE_PASS"
