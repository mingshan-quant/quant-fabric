#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Retired V5 forward auto-preparer.

V9-R2 makes forward_dry_run explicitly HUMAN_RESERVED. This historical
entrypoint is kept as a fail-closed audit marker so an accidental manual or
legacy cron invocation cannot append readiness or walk-forward records.
"""

import json
from datetime import datetime, timezone


payload = {
    "event": "forward_gate_preparer_retired",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "status": "HUMAN_RESERVED_FORWARD_DRY_RUN",
    "automatic_task_creation": False,
    "automatic_walk_forward_trigger": False,
    "automatic_live_small_readiness": False,
    "next_action": "REJECT_AUTOMATIC_FORWARD_PREPARATION",
    "reason": "V9-R2 compatibility contract reserves forward_dry_run to separately governed human authority.",
}
print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
raise SystemExit(2)
