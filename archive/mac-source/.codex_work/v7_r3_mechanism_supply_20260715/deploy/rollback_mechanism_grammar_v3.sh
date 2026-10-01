#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP=$ROOT/08_backups/codex_mechanism_supply_v3_20260715T010410Z
SCRIPTS=$ROOT/10_scripts
CANDIDATES=$ROOT/11_packages/strategy_family_candidates
LEDGERS=$ROOT/14_ledgers
PY=$ROOT/06_services/cloud-hub-api/venv/bin/python
CANDIDATE_ID=bnb_cross_asset_residual_reversal_v1
ARTIFACT=$CANDIDATES/BNBCrossAssetResidualReversalV1.py
CONTRACT=$CANDIDATES/$CANDIDATE_ID.contract.json
ARTIFACT_SHA=3f1e2325168c0ec7e7160ea2ab88e244888802a307c4917501aa42a15993ff82
CONTRACT_SHA=37edb39d4d2651afc875fbfa1664fcd28d99470f2f2d19294d97dc0523bdde60

if [[ ! -d "$BACKUP/preimage" || ! -d "$BACKUP/remote_snapshot" ]]; then
  echo "rollback preimage incomplete" >&2
  exit 2
fi

# Once dispatch has happened, evidence must be superseded rather than erased.
$PY - <<'PY'
import json
from pathlib import Path

candidate_id = "bnb_cross_asset_residual_reversal_v1"
for ledger_name in ("tasks.jsonl", "results.jsonl"):
    path = Path("/opt/quant-fabric/14_ledgers") / ledger_name
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line_number, line in enumerate(handle, 1):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            params = row.get("params") if isinstance(row, dict) else {}
            if not isinstance(params, dict):
                params = {}
            if candidate_id in {
                str(row.get("candidate_id") or ""),
                str(params.get("candidate_id") or ""),
            }:
                raise SystemExit(
                    f"rollback refused: {candidate_id} already appears in "
                    f"{ledger_name}:{line_number}; use a Hub superseding migration"
                )
PY

for name in \
  bnb_factory_state_v2.py \
  daily_report_v6.py \
  evidence_index_bnb_min_backtest_absorber.py \
  hypothesis_execution_gate.py \
  observer_candidate_bridge.py \
  research_identity_v7.py \
  safe_task_ingestion.py \
  strategy_family_candidate_engine.py \
  strategy_family_proposer.py \
  strategy_research_frontend.py \
  v7_market_opportunity_engine.py; do
  [[ -f "$BACKUP/preimage/$name" ]] || {
    echo "missing preimage: $name" >&2
    exit 3
  }
done

for name in \
  strategy_family_recipe_catalog.json \
  strategy_family_candidate_state.json \
  strategy_research_frontend_state.json \
  strategy_hypothesis_supply_state.json \
  strategy_failure_memory.json \
  research_trial_ledger_state.json; do
  [[ -f "$BACKUP/remote_snapshot/$name" ]] || {
    echo "missing state preimage: $name" >&2
    exit 4
  }
done

for spec in "$ARTIFACT:$ARTIFACT_SHA" "$CONTRACT:$CONTRACT_SHA"; do
  path=${spec%%:*}
  expected=${spec##*:}
  if [[ -f "$path" ]]; then
    actual=$(sha256sum "$path" | awk '{print $1}')
    [[ "$actual" == "$expected" ]] || {
      echo "rollback refused: hash drift at $path" >&2
      exit 5
    }
  fi
done

stamp=$(date -u +%Y%m%dT%H%M%SZ)
postimage=$BACKUP/rollback_postimage_$stamp
mkdir -p "$postimage/scripts" "$postimage/state"
for name in \
  bnb_factory_state_v2.py \
  daily_report_v6.py \
  evidence_index_bnb_min_backtest_absorber.py \
  hypothesis_execution_gate.py \
  observer_candidate_bridge.py \
  research_identity_v7.py \
  safe_task_ingestion.py \
  strategy_family_candidate_engine.py \
  strategy_family_proposer.py \
  strategy_research_frontend.py \
  v7_market_opportunity_engine.py; do
  cp -a "$SCRIPTS/$name" "$postimage/scripts/$name"
  install -m 0755 "$BACKUP/preimage/$name" "$SCRIPTS/$name"
done

for name in \
  strategy_family_recipe_catalog.json \
  strategy_family_candidate_state.json \
  strategy_research_frontend_state.json \
  strategy_hypothesis_supply_state.json \
  strategy_failure_memory.json \
  research_trial_ledger_state.json; do
  src=$BACKUP/remote_snapshot/$name
  dst=$([[ "$name" == strategy_family_recipe_catalog.json ]] \
    && printf '%s/%s' "$CANDIDATES" "$name" \
    || printf '%s/%s' "$LEDGERS" "$name")
  [[ -f "$dst" ]] && cp -a "$dst" "$postimage/state/$name"
  tmp="$dst.rollback.$stamp.tmp"
  install -m 0644 "$src" "$tmp"
  mv -f "$tmp" "$dst"
done

for spec in "$ARTIFACT:$ARTIFACT_SHA" "$CONTRACT:$CONTRACT_SHA"; do
  path=${spec%%:*}
  expected=${spec##*:}
  if [[ -f "$path" ]]; then
    cp -a "$path" "$postimage/"
    rm -f "$path"
  fi
done

$PY -m py_compile \
  "$SCRIPTS"/bnb_factory_state_v2.py \
  "$SCRIPTS"/daily_report_v6.py \
  "$SCRIPTS"/evidence_index_bnb_min_backtest_absorber.py \
  "$SCRIPTS"/hypothesis_execution_gate.py \
  "$SCRIPTS"/observer_candidate_bridge.py \
  "$SCRIPTS"/research_identity_v7.py \
  "$SCRIPTS"/safe_task_ingestion.py \
  "$SCRIPTS"/strategy_family_candidate_engine.py \
  "$SCRIPTS"/strategy_family_proposer.py \
  "$SCRIPTS"/strategy_research_frontend.py \
  "$SCRIPTS"/v7_market_opportunity_engine.py

sha256sum "$postimage"/scripts/* > "$postimage/SHA256SUMS.postimage"
echo "rollback complete; append-only ledgers untouched; postimage=$postimage"
