#!/usr/bin/env python3
"""COLD_ARCHIVED_NOOP: canonical BNB factory hard gates own readiness."""
import json
from datetime import datetime, timezone

print(json.dumps({
    "status": "cold_archived",
    "job": "sprint-forward-gate-preparer",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "reason": "superseded_by_canonical_bnb_factory_hard_gates",
    "live_or_deploy_triggered": False,
}))
