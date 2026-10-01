#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BASE="$ROOT/08_backups/v7_r2_research_supply_20260714"
INCOMING="$BASE/incoming_phase1d"
BACKUP="$BASE/phase1d_dependency_retry_semantics"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
CANDIDATE="$ROOT/10_scripts/strategy_family_candidate_engine.py"
OBSERVER="$ROOT/10_scripts/observer_candidate_bridge.py"
OLD_CANDIDATE=265269c5200f819e63defc1120a5a3ec8a3a45805cc1ef64e7debc595802000a
OLD_OBSERVER=9a1a9f35b6390d4a45c7680b2ae63a78f138eb0239d75953687aafa89653f6bb
NEW_CANDIDATE=7554659372bec4a3f767353727c50aa5bce6f35da53f0d06e5b9ba663c61500c
NEW_OBSERVER=83cc12625e67e1f3e1b699c43304506ef2eeb6941b3b5903e2bb77b303b962a6

sha() { sha256sum "$1" | awk '{print $1}'; }
atomic_install() {
  local source=$1 target=$2
  local temporary
  temporary=$(mktemp "$(dirname "$target")/.${target##*/}.XXXXXX")
  install -m 0755 "$source" "$temporary"
  sync "$temporary"
  mv -f "$temporary" "$target"
}

[[ $(sha "$CANDIDATE") == "$OLD_CANDIDATE" ]] || {
  echo "ABORT: candidate engine pre-image drift" >&2
  exit 20
}
[[ $(sha "$OBSERVER") == "$OLD_OBSERVER" ]] || {
  echo "ABORT: observer pre-image drift" >&2
  exit 21
}
[[ $(sha "$INCOMING/strategy_family_candidate_engine.py") == "$NEW_CANDIDATE" ]] || {
  echo "ABORT: candidate engine incoming hash mismatch" >&2
  exit 22
}
[[ $(sha "$INCOMING/observer_candidate_bridge.py") == "$NEW_OBSERVER" ]] || {
  echo "ABORT: observer incoming hash mismatch" >&2
  exit 23
}

"$PY" -m py_compile \
  "$INCOMING/strategy_family_candidate_engine.py" \
  "$INCOMING/observer_candidate_bridge.py"

mkdir -p "$BACKUP/preimage"
cp -a "$CANDIDATE" "$BACKUP/preimage/strategy_family_candidate_engine.py"
cp -a "$OBSERVER" "$BACKUP/preimage/observer_candidate_bridge.py"
sha256sum "$BACKUP"/preimage/* > "$BACKUP/SHA256SUMS.preimage"

atomic_install "$INCOMING/strategy_family_candidate_engine.py" "$CANDIDATE"
atomic_install "$INCOMING/observer_candidate_bridge.py" "$OBSERVER"

"$PY" -m py_compile "$CANDIDATE" "$OBSERVER"
"$PY" "$CANDIDATE" > "$BACKUP/candidate_engine_smoke.json"

ROOT="$ROOT" "$PY" - <<'PY'
import json
import os
from pathlib import Path

root = Path(os.environ["ROOT"])
state = json.loads(
    (root / "14_ledgers/strategy_family_candidate_state.json").read_text(encoding="utf-8")
)
candidate = state.get("active_candidate") or {}
checks = {
    "candidate": candidate.get("candidate_id") == "bnb_cross_asset_residual_momentum_v1",
    "stage": candidate.get("stage") == "DISCOVERY_RETRY_READY",
    "dispatch_ready": candidate.get("dispatch_ready") is True,
    "dependency_proof": bool(candidate.get("dependency_readiness_fingerprint")),
    "dependency_attempt_count": candidate.get("dependency_attempt_count") == 0,
}
if not all(checks.values()):
    raise SystemExit(f"ABORT: phase1d post-install state check failed: {checks}")
print(json.dumps({"status": "PASS", "checks": checks}, sort_keys=True))
PY

sha256sum "$CANDIDATE" "$OBSERVER" > "$BACKUP/SHA256SUMS.after"
"$PY" - <<'PY' > "$BACKUP/phase1d_applied.json"
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

paths = [
    Path("/opt/quant-fabric/10_scripts/strategy_family_candidate_engine.py"),
    Path("/opt/quant-fabric/10_scripts/observer_candidate_bridge.py"),
]
print(json.dumps({
    "event": "v7_r2_dependency_retry_semantics",
    "status": "APPLIED",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "files": [
        {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        for path in paths
    ],
    "rule": "data dependency failures do not consume economic retry budget; one retry per exact dependency proof",
    "trading_boundary": "unchanged",
}, indent=2, sort_keys=True))
PY

echo "PHASE1D_APPLIED"
