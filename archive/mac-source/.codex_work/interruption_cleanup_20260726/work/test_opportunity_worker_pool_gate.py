#!/usr/bin/env python3
"""Pool-level capability routing must not depend on a fixed worker name."""

from datetime import datetime, timedelta, timezone

import research_opportunity_compiler as compiler


now = datetime.now(timezone.utc)
states = {
    "local-01": {
        "node_id": "local-01",
        "worker_version": "1.1.23.40",
        "package_hash": "new-package",
        "last_seen": now.isoformat(),
        "current_task": "",
        "capabilities": ["module-launcher", "sidecar"],
    },
    "local-02": {
        "node_id": "local-02",
        "worker_version": "1.1.23.38",
        "package_hash": "old-package",
        "last_seen": (now - timedelta(hours=1)).isoformat(),
        "current_task": "",
        "capabilities": ["sidecar"],
    },
}
compiler.latest_worker_state = lambda node_id: states[node_id]

gate = compiler.worker_capability_gate(
    {
        "required_worker_version": "V1.1.23.39",
        "required_worker_capabilities": ["module-launcher", "sidecar"],
    }
)
assert gate["passed"] is True, gate
assert gate["selected_node_id"] == "local-01", gate
assert gate["eligible_node_ids"] == ["local-01"], gate
assert gate["missing_capabilities"] == [], gate
assert gate["routing_policy"] == "fresh_capable_worker_pool_semver_gte_v1", gate

print("PASS: opportunity compiler selects any fresh semver-compatible worker")
