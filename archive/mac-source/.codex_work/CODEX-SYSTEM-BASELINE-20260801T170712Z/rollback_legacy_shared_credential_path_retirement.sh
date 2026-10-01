#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
PRE="$ROOT/08_backups/CODEX-SYSTEM-BASELINE-20260801T170712Z/legacy_shared_credential_preimage"

declare -A EXPECTED=(
  [credential_delivery.sh]=b66f2e3e2a499de319ea984088b31c96edab2b9b151ead8e12fe32a4a10f2bd3
  [l01_delivery_prep.sh]=a1595fc4f70ba2aca2523bdc23643b5283e2e6d054a12ed1e49db4609526e79e
  [local02_final_payload.sh]=3877827f2e9f74b7ddea25e1732e40b539a89cd7fd5d082f5138c45293170b4e
  [worker_supervisor_recovery_canary_v1.schema.json]=458fe4f4afdf3db3dc245d04c20b96297cf69657291c8946e03c4ed796a1c544
)

for name in "${!EXPECTED[@]}"; do
  test -f "$PRE/$name"
  test "$(sha256sum "$PRE/$name" | awk '{print $1}')" = "${EXPECTED[$name]}"
done

if [[ "${1:-}" == "--check" ]]; then
  echo "ROLLBACK_LEGACY_SHARED_CREDENTIAL_PATH_CHECK_PASS"
  exit 0
fi

test "${1:-}" = "--apply"
install -m 0700 "$PRE/credential_delivery.sh" "$ROOT/09_configs/hermes/scripts/credential_delivery.sh"
install -m 0700 "$PRE/l01_delivery_prep.sh" "$ROOT/09_configs/hermes/scripts/l01_delivery_prep.sh"
install -m 0700 "$PRE/local02_final_payload.sh" "$ROOT/09_configs/hermes/scripts/local02_final_payload.sh"
install -m 0644 "$PRE/worker_supervisor_recovery_canary_v1.schema.json" "$ROOT/10_scripts/schemas/worker_supervisor_recovery_canary_v1.schema.json"
chmod 0644 "$ROOT/11_packages/JOIN_LOCAL_01.txt" "$ROOT/11_packages/JOIN_LOCAL_02.txt" "$ROOT/11_packages/L01_RECOVERY_TEMPLATE.json"
echo "ROLLBACK_LEGACY_SHARED_CREDENTIAL_PATH_APPLY_PASS"
