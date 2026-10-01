#!/bin/bash
set -euo pipefail

# The systemd timer is the only autonomy projection writer.  Hermes retains
# this no_agent job solely as a read-only QQ alert consumer.
PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
STATE=/opt/quant-fabric/14_ledgers/autonomy_sleep_wake_state.json
GATE=/opt/quant-fabric/10_scripts/owner_attention_gate.py

message=$("$PY" - "$STATE" <<'PY'
import json
import sys
from pathlib import Path

state_path = Path(sys.argv[1])
try:
    state = json.loads(state_path.read_text(encoding="utf-8"))
except Exception as exc:
    raise SystemExit(f"AUTONOMY_ALERT_READ_FAILED:{type(exc).__name__}")

wake = state.get("wake_contract") or {}
supply = state.get("research_supply") or {}
dispatch = (state.get("worker_dispatch") or {}).get("local-01") or {}
print(
    "AUTONOMY_READ_ONLY_ALERT "
    f"generated_at={state.get('generated_at') or 'UNKNOWN'} "
    f"mode={state.get('mode') or 'UNKNOWN'} "
    f"reason={state.get('reason') or 'UNKNOWN'} "
    f"runtime_condition={state.get('runtime_condition') or 'UNKNOWN'} "
    f"research_supply_state={supply.get('state') or 'UNKNOWN'} "
    f"research_supply_attention={str(bool(supply.get('owner_attention_required'))).lower()} "
    f"research_supply_action={supply.get('next_action_kind') or 'UNKNOWN'} "
    f"research_supply_fingerprint={str(supply.get('material_fingerprint') or '')[:16]} "
    f"worker_dispatch_allowed={str(bool(dispatch.get('dispatch_eligible'))).lower()} "
    f"worker_dispatch_decision={dispatch.get('decision') or 'UNKNOWN'} "
    f"worker_dispatch_blocker_count={len(dispatch.get('blockers') or [])} "
    f"next_check={wake.get('next_check_not_after') or 'UNKNOWN'} "
    "writer=systemd:quant-fabric-autonomy-sleep-wake.timer"
)
PY
)

# Keep the timer, state read and internal output alive.  Only the existing QQ
# projection is gated, and its decisions are recorded append-only by ED_1.
if "$PY" "$GATE" --job-id worker-sleep-sentinel --category autonomy --text "$message" --emit; then
    exit 0
else
    status=$?
    # Only the documented suppression code is a successful silent run.
    if [ "$status" -ne 10 ]; then
        printf 'OWNER_ATTENTION_GATE_FAILED exit=%s\n' "$status" >&2
        exit "$status"
    fi
fi
