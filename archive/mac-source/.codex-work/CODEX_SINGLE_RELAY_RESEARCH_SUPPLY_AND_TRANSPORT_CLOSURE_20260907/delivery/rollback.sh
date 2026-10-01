#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY="$ROOT/04_reports/CODEX_SINGLE_RELAY_RESEARCH_SUPPLY_AND_TRANSPORT_CLOSURE_20260907"
PREIMAGE="$DELIVERY/preimage-v101"
REGISTRY_PREIMAGE="$DELIVERY/preimage-registry-projection-20260908"
PACKAGES="$ROOT/11_packages"
MODE="${1:-}"

if [[ "$MODE" == "registry" ]]; then
  if [[ "${ALLOW_QF_REGISTRY_ROLLBACK:-}" != "1" ]]; then
    printf '%s\n' 'Refusing registry rollback without ALLOW_QF_REGISTRY_ROLLBACK=1' >&2
    exit 64
  fi
  printf '%s  %s\n' \
    da44664b8afecfc25ae90a951aa47b972596bc01de7495859b8f94c9f3169c17 \
    "$REGISTRY_PREIMAGE/canonical_delivery_registry.py" | sha256sum -c -
  install -m 0755 "$REGISTRY_PREIMAGE/canonical_delivery_registry.py" \
    "$ROOT/10_scripts/canonical_delivery_registry.py"
  "$ROOT/06_services/cloud-hub-api/venv/bin/python" -m py_compile \
    "$ROOT/10_scripts/canonical_delivery_registry.py"
  printf '%s\n' 'Registry source restored. Append-only ledger and acceptance history were not changed.'
  exit 0
fi

if [[ "$MODE" != "worker" ]]; then
  printf '%s\n' 'Usage: rollback.sh registry|worker' >&2
  exit 64
fi

if [[ "${ALLOW_QF_WORKER_ROLLBACK:-}" != "1" ]]; then
  printf '%s\n' 'Refusing worker rollback without ALLOW_QF_WORKER_ROLLBACK=1' >&2
  exit 64
fi

printf '%s  %s\n' \
  e8e97b7aff94d55cb52613454b048ef83d2299dfd740fca76e81b3c954c1d739 \
  "$PREIMAGE/local-worker-client_windows_v1.zip" | sha256sum -c -
printf '%s  %s\n' \
  81cafafa2d508940eb60427f657035c610095f20fdc025133f762461f4bb766c \
  "$PREIMAGE/local-worker-client_windows_v1_manifest.json" | sha256sum -c -

install -m 0644 "$PREIMAGE/local-worker-client_windows_v1.zip" \
  "$PACKAGES/local-worker-client_windows_v1.zip"
install -m 0644 "$PREIMAGE/local-worker-client_windows_v1_manifest.json" \
  "$PACKAGES/local-worker-client_windows_v1_manifest.json"

printf '%s\n' 'V1.1.23.101 supply restored. Enqueue a version-pinned worker_self_update through safe_task_ingestion; direct local-01 mutation remains forbidden.'
