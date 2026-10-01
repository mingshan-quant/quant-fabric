#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY="$ROOT/04_reports/CODEX-SYSTEM-BASELINE-20260801T170712Z"
TASKS="$ROOT/14_ledgers/tasks.jsonl"
PACKAGE="$ROOT/11_packages/local-worker-client_windows_v1.zip"
MANIFEST="$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"

declare -A OLD=(
  [credential_delivery.sh]=b66f2e3e2a499de319ea984088b31c96edab2b9b151ead8e12fe32a4a10f2bd3
  [l01_delivery_prep.sh]=a1595fc4f70ba2aca2523bdc23643b5283e2e6d054a12ed1e49db4609526e79e
  [local02_final_payload.sh]=3877827f2e9f74b7ddea25e1732e40b539a89cd7fd5d082f5138c45293170b4e
  [worker_supervisor_recovery_canary_v1.schema.json]=458fe4f4afdf3db3dc245d04c20b96297cf69657291c8946e03c4ed796a1c544
)

PRE="$ROOT/08_backups/CODEX-SYSTEM-BASELINE-20260801T170712Z/legacy_shared_credential_preimage"
mkdir -p "$PRE"

declare -A CURRENT_PATH=(
  [credential_delivery.sh]="$ROOT/09_configs/hermes/scripts/credential_delivery.sh"
  [l01_delivery_prep.sh]="$ROOT/09_configs/hermes/scripts/l01_delivery_prep.sh"
  [local02_final_payload.sh]="$ROOT/09_configs/hermes/scripts/local02_final_payload.sh"
  [worker_supervisor_recovery_canary_v1.schema.json]="$ROOT/10_scripts/schemas/worker_supervisor_recovery_canary_v1.schema.json"
)

for name in "${!OLD[@]}"; do
  current="${CURRENT_PATH[$name]}"
  test "$(sha256sum "$current" | awk '{print $1}')" = "${OLD[$name]}"
  cp -p "$current" "$PRE/$name"
done

task_before="$(stat -c '%i:%s' "$TASKS"):$(sha256sum "$TASKS" | awk '{print $1}')"
package_before="$(sha256sum "$PACKAGE" | awk '{print $1}')"
manifest_before="$(sha256sum "$MANIFEST" | awk '{print $1}')"

install -m 0700 "$DELIVERY/credential_delivery.sh" "$ROOT/09_configs/hermes/scripts/credential_delivery.sh"
install -m 0700 "$DELIVERY/l01_delivery_prep.sh" "$ROOT/09_configs/hermes/scripts/l01_delivery_prep.sh"
install -m 0700 "$DELIVERY/local02_final_payload.sh" "$ROOT/09_configs/hermes/scripts/local02_final_payload.sh"
install -m 0644 "$DELIVERY/worker_supervisor_recovery_canary_v1.schema.json" "$ROOT/10_scripts/schemas/worker_supervisor_recovery_canary_v1.schema.json"
chmod 0600 "$ROOT/11_packages/JOIN_LOCAL_01.txt" "$ROOT/11_packages/JOIN_LOCAL_02.txt" "$ROOT/11_packages/L01_RECOVERY_TEMPLATE.json"

bash -n "$ROOT/09_configs/hermes/scripts/credential_delivery.sh" "$ROOT/09_configs/hermes/scripts/l01_delivery_prep.sh" "$ROOT/09_configs/hermes/scripts/local02_final_payload.sh"
/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -m json.tool "$ROOT/10_scripts/schemas/worker_supervisor_recovery_canary_v1.schema.json" >/dev/null
grep -q 'require_worker_version_must_match_manifest' "$ROOT/10_scripts/safe_task_ingestion.py"

test "$(sha256sum "$PACKAGE" | awk '{print $1}')" = "$package_before"
test "$(sha256sum "$MANIFEST" | awk '{print $1}')" = "$manifest_before"
task_after="$(stat -c '%i:%s' "$TASKS"):$(sha256sum "$TASKS" | awk '{print $1}')"
test "$task_before" = "$task_after"

echo "LEGACY_SHARED_CREDENTIAL_PATH_RETIREMENT_PASS"
echo "task_ledger=$task_after"
echo "worker_package=$package_before"
echo "worker_manifest=$manifest_before"
