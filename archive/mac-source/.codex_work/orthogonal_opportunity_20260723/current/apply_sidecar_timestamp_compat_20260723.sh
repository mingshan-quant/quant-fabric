#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY="$ROOT/08_backups/codex_sidecar_timestamp_compat_20260723T053808Z"
STAGING="$DELIVERY/staging"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
ROLLBACK="$STAGING/rollback_sidecar_timestamp_compat_20260723.sh"
EXPECTED_ROOT=af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b

rollback_on_error() {
  local code=$?
  echo "TIMESTAMP_COMPAT_APPLY_FAILED exit=$code" >&2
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

install -m 0755 \
  "$STAGING/strategy_research_frontend.py" \
  "$ROOT/10_scripts/strategy_research_frontend.py"
"$PY" -m py_compile \
  "$ROOT/10_scripts/strategy_research_frontend.py" \
  "$STAGING/repair_sidecar_timestamp_artifact_v1.py"

PYTHONPATH="$ROOT/10_scripts" "$PY" \
  "$STAGING/repair_sidecar_timestamp_artifact_v1.py" \
  > "$DELIVERY/artifact_repair_dry_run.json"
PYTHONPATH="$ROOT/10_scripts" "$PY" \
  "$STAGING/repair_sidecar_timestamp_artifact_v1.py" --apply \
  > "$DELIVERY/artifact_repair_apply.json"

"$PY" "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  > "$DELIVERY/candidate_state_after_timestamp_repair.json"
"$PY" - <<'PY'
import hashlib
import json
from pathlib import Path

root = Path("/opt/quant-fabric")
candidate_id = "bnb_open_interest_impulse_deleveraging_continuation_v1"
contract_path = (
    root / "11_packages/strategy_family_candidates"
    / f"{candidate_id}.contract.json"
)
contract = json.loads(contract_path.read_text())
artifact = contract_path.parent / contract["artifact_file"]
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
state = json.loads(
    (root / "14_ledgers/strategy_family_candidate_state.json").read_text()
)
active = state.get("active_candidate") or {}
assert sha(artifact) == contract["artifact_sha256"]
assert contract["artifact_compatibility_revision_reason"] == (
    "pandas_timestamp_resolution_independent_epoch_ms"
)
assert contract["semantic_lineage_sha256"] == (
    "2dc395c4264b780d18b6bcbb2e2d3f425ad928468782afed26987b3b0166d5c2"
)
assert active.get("candidate_id") == candidate_id
assert active.get("stage") == "DISCOVERY_READY"
assert active.get("dispatch_ready") is True
PY

trap - ERR
echo "APPLY_SIDECAR_TIMESTAMP_COMPAT_PASS"
