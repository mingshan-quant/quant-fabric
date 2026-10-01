#!/usr/bin/env bash
set -euo pipefail

BASE=/opt/quant-fabric/08_backups/v8_registry_root_binding_fix_20260820T062300Z
TARGET=/opt/quant-fabric/10_scripts/canonical_delivery_registry.py
PY=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
NEW_SHA=2ba3d1576cce33d6215a5695d3339e322ed39220cf9934fa8a05aab0b3e6e27c

test "$(sha256sum "$TARGET" | awk '{print $1}')" = "$NEW_SHA"
install -m 0755 "$BASE/preimage/canonical_delivery_registry.py" "$TARGET.tmp.rollback"
mv -f "$TARGET.tmp.rollback" "$TARGET"
"$PY" -m py_compile "$TARGET"
PYTHONPATH=/opt/quant-fabric/10_scripts "$PY" "$TARGET" --refresh \
  > "$BASE/rollback_refresh_retry1.json"
sha256sum "$TARGET" > "$BASE/ROLLBACK_CODE_SHA256_RETRY1"
printf 'V8_REGISTRY_ROOT_BINDING_ROLLBACK_RETRY1=PASS_APPEND_ONLY_LEDGER_PRESERVED\n'
