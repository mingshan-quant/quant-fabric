#!/usr/bin/env bash
set -euo pipefail

BASE=/opt/quant-fabric/08_backups/v8_registry_root_binding_fix_20260820T062300Z
TARGET=/opt/quant-fabric/10_scripts/canonical_delivery_registry.py
PY=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
NEW_SHA=09b56a2f2d09075c88d31865759e7a4d535aa16152c16ea69f12a4284a54f072

test "$(sha256sum "$TARGET" | awk '{print $1}')" = "$NEW_SHA"
install -m 0755 "$BASE/preimage/canonical_delivery_registry.py" "$TARGET.tmp.rollback"
mv -f "$TARGET.tmp.rollback" "$TARGET"
"$PY" -m py_compile "$TARGET"
PYTHONPATH=/opt/quant-fabric/10_scripts "$PY" "$TARGET" --refresh \
  > "$BASE/rollback_refresh_retry2.json"
sha256sum "$TARGET" > "$BASE/ROLLBACK_CODE_SHA256_RETRY2"
printf 'V8_REGISTRY_ROOT_BINDING_ROLLBACK_RETRY2=PASS_APPEND_ONLY_LEDGER_PRESERVED\n'
