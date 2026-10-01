#!/usr/bin/env python3
"""COLD_ARCHIVED_NOOP: superseded by the BNB-only daemon scheduler."""
import json
from datetime import datetime, timezone

print(json.dumps({
    "status": "cold_archived",
    "job": "sprint-scheduler-auto-driver",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "reason": "superseded_by_bnb_only_daemon",
    "hot_lane_mutated": False,
}))
