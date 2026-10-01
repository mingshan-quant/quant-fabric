#!/usr/bin/env python3
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEARCH_PATHS = [HERE]
if len(HERE.parents) > 1:
    SEARCH_PATHS.append(
        HERE.parents[1] / "orthogonal_opportunity_20260723" / "current"
    )
SEARCH_PATHS.append(Path("/opt/quant-fabric/10_scripts"))
sys.path[:0] = [str(path) for path in SEARCH_PATHS if path.is_dir()]

import observer_candidate_bridge as observer

assert observer.parse_calendar_date("2026-07-12") == observer.parse_calendar_date(
    "20260712"
)


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    ledger = root / "ledgers"
    manifest = root / "manifest.json"
    package_hash = "a" * 64
    now = datetime.now(timezone.utc)
    workers = {
        "local-02": {
            "worker_version": "1.1.23.38",
            "package_hash": "b" * 64,
            "capabilities": ["sidecar"],
            "last_seen": (now - timedelta(minutes=20)).isoformat(),
            "current_task": "",
            "cpu_percent": 5,
            "memory_gb": 16,
            "memory_used_gb": 7,
            "disk_free_gb": 50,
        },
        "local-01": {
            "worker_version": "1.1.23.39",
            "package_hash": package_hash,
            "capabilities": ["sidecar", "module_launcher"],
            "last_seen": now.isoformat(),
            "current_task": "",
            "cpu_percent": 5,
            "memory_gb": 16,
            "memory_used_gb": 7,
            "disk_free_gb": 50,
        },
    }
    write_json(ledger / "latest_node_state.json", {"workers": workers})
    write_json(manifest, {"package_hash": package_hash})
    observer.LEDGER = str(ledger)
    observer.WORKER_MANIFEST = str(manifest)

    ok, detail = observer.research_worker_resource_gate(
        required_capabilities=["sidecar", "module_launcher"],
        required_version="V1.1.23.39",
    )
    assert ok and detail["node_id"] == "local-01"
    assert detail["fallback_used"] is True

    workers["local-02"].update({
        "worker_version": "V1.1.23.39",
        "package_hash": package_hash,
        "capabilities": ["sidecar", "module_launcher"],
        "last_seen": now.isoformat(),
    })
    write_json(ledger / "latest_node_state.json", {"workers": workers})
    ok, detail = observer.research_worker_resource_gate(
        required_capabilities=["sidecar", "module_launcher"],
        required_version="1.1.23.39",
    )
    assert ok and detail["node_id"] == "local-02"
    assert detail["fallback_used"] is False

    workers["local-02"]["worker_version"] = "V1.1.23.40"
    write_json(ledger / "latest_node_state.json", {"workers": workers})
    ok, detail = observer.research_worker_resource_gate(
        required_capabilities=["sidecar", "module_launcher"],
        required_version="V1.1.23.39",
    )
    assert ok and detail["node_id"] == "local-02"

print("observer dynamic worker route: PASS")
