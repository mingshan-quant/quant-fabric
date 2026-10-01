#!/usr/bin/env bash
set -euo pipefail

BASE=/opt/quant-fabric/08_backups/v8_registry_root_binding_fix_20260820T062300Z
TARGET=/opt/quant-fabric/10_scripts/canonical_delivery_registry.py
STAGED="$BASE/staging/canonical_delivery_registry.py"
PY=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
OLD_SHA=3732bc61e6c9fdcb27d7d65d4cd3487b20317dee6a5b70a48751a3e11c5f1766
NEW_SHA=2c58253715fd1b58713cb53f0490bb7788f92bc4fa6861fea471b73019272f52
CHANGED=0

restore_on_error() {
  local code=$?
  if [[ "$CHANGED" == 1 ]]; then
    install -m 0755 "$BASE/preimage/canonical_delivery_registry.py" "$TARGET.tmp.rollback"
    mv -f "$TARGET.tmp.rollback" "$TARGET"
    PYTHONPATH=/opt/quant-fabric/10_scripts "$PY" "$TARGET" --refresh \
      > "$BASE/rollback_refresh_after_failed_deploy.json" || true
  fi
  printf 'V8_REGISTRY_ROOT_BINDING_DEPLOY_FAILED=%s\n' "$code" >&2
  exit "$code"
}
trap restore_on_error ERR

test "$(sha256sum "$TARGET" | awk '{print $1}')" = "$OLD_SHA"
test "$(sha256sum "$STAGED" | awk '{print $1}')" = "$NEW_SHA"
test "$(sha256sum "$BASE/DRY_RUN.json" | awk '{print $1}')" = "$(cat "$BASE/DRY_RUN.sha256")"

mkdir -p "$BASE/preimage"
test ! -e "$BASE/preimage/canonical_delivery_registry.py"
install -m 0755 "$TARGET" "$BASE/preimage/canonical_delivery_registry.py"
install -m 0640 /opt/quant-fabric/14_ledgers/canonical_delivery_registry_state.json "$BASE/preimage/canonical_delivery_registry_state.json"
install -m 0640 /opt/quant-fabric/04_reports/canonical_delivery_registry_latest.json "$BASE/preimage/canonical_delivery_registry_latest.json"
sha256sum "$BASE/preimage/canonical_delivery_registry.py" \
  "$BASE/preimage/canonical_delivery_registry_state.json" \
  "$BASE/preimage/canonical_delivery_registry_latest.json" \
  > "$BASE/PREIMAGE_SHA256SUMS"
stat -c '%s' /opt/quant-fabric/14_ledgers/canonical_delivery_registry.jsonl \
  > "$BASE/ledger_bytes_before.txt"
sha256sum /opt/quant-fabric/14_ledgers/canonical_delivery_registry.jsonl \
  > "$BASE/ledger_sha256_before.txt"

"$PY" -m py_compile "$STAGED"
(
  cd "$BASE/staging"
  PYTHONPATH="$BASE/staging:/opt/quant-fabric/10_scripts" "$PY" -m unittest -v test_registry_root_binding
) > "$BASE/tests.txt" 2>&1

install -m 0755 "$STAGED" "$TARGET.tmp.v8"
mv -f "$TARGET.tmp.v8" "$TARGET"
CHANGED=1
"$PY" -m py_compile "$TARGET"

PYTHONPATH=/opt/quant-fabric/10_scripts "$PY" "$TARGET" --refresh \
  > "$BASE/first_refresh.json"
"$PY" - "$BASE/first_refresh.json" <<'PY'
import json,sys
state=json.load(open(sys.argv[1],encoding='utf-8'))
expected={
 'delivery_count':69,
 'canonical_accepted_count':5,
 'new_unreviewed_count':12,
 'legacy_assertion_count':3,
 'mutable_snapshot_count':2,
}
for key,value in expected.items():assert state.get(key)==value,(key,state.get(key),value)
accepted={row.get('delivery_identity') for row in state.get('canonical_accepted') or []}
assert 'ba8eb29ef5679c3622c6ab2a04a991501ec88af40bced945d069c6069cccffe0' in accepted
PY

PYTHONPATH=/opt/quant-fabric/10_scripts "$PY" "$TARGET" --refresh \
  > "$BASE/second_refresh.json"
"$PY" - "$BASE/second_refresh.json" <<'PY'
import json,sys
state=json.load(open(sys.argv[1],encoding='utf-8'))
assert state.get('changed_this_refresh')==0,state.get('changed_this_refresh')
PY

"$PY" - <<'PY'
import json
level=json.load(open('/opt/quant-fabric/14_ledgers/level_gate_v2.json',encoding='utf-8'))
assert level['current_level']=='L6'
assert level['verified_positive']==0
assert level['forward_candidate']==0
assert level['live_small_readiness']=='NOT_READY'
PY

sha256sum "$TARGET" /opt/quant-fabric/14_ledgers/canonical_delivery_registry.jsonl \
  /opt/quant-fabric/14_ledgers/canonical_delivery_registry_state.json \
  /opt/quant-fabric/04_reports/canonical_delivery_registry_latest.json \
  > "$BASE/POSTIMAGE_SHA256SUMS"
trap - ERR
printf 'V8_REGISTRY_ROOT_BINDING_FIX=PASS\n'
