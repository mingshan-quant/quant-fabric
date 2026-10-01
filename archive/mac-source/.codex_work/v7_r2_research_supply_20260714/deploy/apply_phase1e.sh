#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BASE="$ROOT/08_backups/v7_r2_research_supply_20260714"
INCOMING="$BASE/incoming_phase1e"
BACKUP="$BASE/phase1e_absorber_gate_semantics"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
ABSORBER="$ROOT/10_scripts/evidence_index_bnb_min_backtest_absorber.py"
OBSERVER="$ROOT/10_scripts/hub_cognitive_observer.py"
OLD_ABSORBER=6c5136a49755f9b88d25f0e35a3be9db20558efc0fa0b69b1ade90ec4c985530
OLD_OBSERVER=c571b375c4cba63da5fd9f94db18b8e46b5b877b9bb1d4144809d8ed2a33d656
NEW_ABSORBER=9d4b78a71ac038e62d3825887bdb44c1a04adf68c61751e73fa250b62147934e
NEW_OBSERVER=efe52e9db7d08cb09cf36d2b9d8024de381e91a391484a5b7eb66de8f3b67f78

sha() { sha256sum "$1" | awk '{print $1}'; }
atomic_install() {
  local source=$1 target=$2
  local temporary
  temporary=$(mktemp "$(dirname "$target")/.${target##*/}.XXXXXX")
  install -m 0755 "$source" "$temporary"
  sync "$temporary"
  mv -f "$temporary" "$target"
}

[[ $(sha "$ABSORBER") == "$OLD_ABSORBER" ]] || {
  echo "ABORT: absorber pre-image drift" >&2
  exit 20
}
[[ $(sha "$OBSERVER") == "$OLD_OBSERVER" ]] || {
  echo "ABORT: cognitive observer pre-image drift" >&2
  exit 21
}
[[ $(sha "$INCOMING/evidence_index_bnb_min_backtest_absorber.py") == "$NEW_ABSORBER" ]] || {
  echo "ABORT: absorber incoming hash mismatch" >&2
  exit 22
}
[[ $(sha "$INCOMING/hub_cognitive_observer.py") == "$NEW_OBSERVER" ]] || {
  echo "ABORT: cognitive observer incoming hash mismatch" >&2
  exit 23
}

"$PY" -m py_compile \
  "$INCOMING/evidence_index_bnb_min_backtest_absorber.py" \
  "$INCOMING/hub_cognitive_observer.py"

mkdir -p "$BACKUP/preimage"
cp -a "$ABSORBER" "$BACKUP/preimage/evidence_index_bnb_min_backtest_absorber.py"
cp -a "$OBSERVER" "$BACKUP/preimage/hub_cognitive_observer.py"
sha256sum "$BACKUP"/preimage/* > "$BACKUP/SHA256SUMS.preimage"

atomic_install "$INCOMING/evidence_index_bnb_min_backtest_absorber.py" "$ABSORBER"
atomic_install "$INCOMING/hub_cognitive_observer.py" "$OBSERVER"
"$PY" -m py_compile "$ABSORBER" "$OBSERVER"

"$PY" "$ABSORBER" > "$BACKUP/absorber_smoke.json"
ROOT="$ROOT" BACKUP="$BACKUP" "$PY" - <<'PY'
import json
import os
from pathlib import Path

root = Path(os.environ["ROOT"])
backup = Path(os.environ["BACKUP"])
payload = json.loads((backup / "absorber_smoke.json").read_text(encoding="utf-8"))
task_id = "observer-organ-bnb_strategy_family_-bnb_usdt_usd-20260714-051913"
absorbed = [row for row in payload.get("absorbed") or [] if row.get("task_id") == task_id]
if payload.get("errors"):
    raise SystemExit(f"ABORT: absorber returned errors: {payload['errors']}")
if len(absorbed) != 1:
    raise SystemExit(f"ABORT: expected one canonical absorption for {task_id}: {absorbed}")

def latest(path):
    result = None
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if task_id not in line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("source_task_id") == task_id:
                result = row
    return result or {}

structured = latest(root / "14_ledgers/structured_backtest_results.jsonl")
quality = latest(root / "14_ledgers/execution_quality_ledger.jsonl")
checks = {
    "structured_absorbed": bool(structured),
    "execution_quality_absorbed": bool(quality),
    "candidate_gate_failed": quality.get("candidate_gate_passed") is False,
    "verdict_not_false_positive": quality.get("verdict") == "NEGATIVE",
    "hard_gates_unchanged": (
        quality.get("verified_positive") == 0
        and quality.get("forward_candidate") == 0
        and quality.get("live_small_readiness") == "NOT_READY"
    ),
}
if not all(checks.values()):
    raise SystemExit(f"ABORT: absorption semantic checks failed: {checks}")
print(json.dumps({"status": "PASS", "checks": checks}, sort_keys=True))
PY

sha256sum "$ABSORBER" "$OBSERVER" > "$BACKUP/SHA256SUMS.after"
"$PY" - <<'PY' > "$BACKUP/phase1e_applied.json"
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

paths = [
    Path("/opt/quant-fabric/10_scripts/evidence_index_bnb_min_backtest_absorber.py"),
    Path("/opt/quant-fabric/10_scripts/hub_cognitive_observer.py"),
]
print(json.dumps({
    "event": "v7_r2_absorber_candidate_gate_semantics",
    "status": "APPLIED_AND_SMOKED",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "files": [
        {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        for path in paths
    ],
    "trading_boundary": "unchanged",
}, indent=2, sort_keys=True))
PY

echo "PHASE1E_APPLIED"
