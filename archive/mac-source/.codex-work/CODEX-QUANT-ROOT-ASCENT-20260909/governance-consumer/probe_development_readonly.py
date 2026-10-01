#!/usr/bin/env python3
"""Exercise the staged input reader in remote memory without installing it.

Only Main's explicitly registered development program/evidence may be read.
No tick, claim, credential resolution, model call or remote file write occurs.
"""
import json
import subprocess
from pathlib import Path

from research_governance_consumer import atomic, digest, read_json


def main():
    here = Path(__file__).resolve().parent
    source = (here / "research_governance_consumer.py").read_text()
    policy = read_json(here / "consumer_policy_candidate.json")
    bootstrap = """import sys, types, json
sys.dont_write_bytecode = True
sys.path.insert(0, '/opt/quant-fabric/10_scripts')
module = types.ModuleType('governance_readonly_probe')
module.__file__ = '/opt/quant-fabric/10_scripts/research_governance_consumer.py'
"""
    query = bootstrap + f"exec(compile({source!r}, module.__file__, 'exec'), module.__dict__)\n"
    query += f"""try:
    snapshot = module.development_snapshot(module.ROOT, json.loads({json.dumps(policy)!r}))
    print(json.dumps(snapshot))
except Exception as exc:
    import traceback
    print(json.dumps({{"_probe_error": {{"error_type": type(exc).__name__,
        "frames": [{{"file": module.Path(f.filename).name, "line": f.lineno}}
                   for f in traceback.extract_tb(exc.__traceback__)]}}}}))
"""
    result = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-i",
                             str(Path.home() / ".ssh/aliyun_cloud_hub_01"), "root@47.239.19.85",
                             "/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python", "-"],
                            input=query, capture_output=True, text=True, timeout=60)
    if result.returncode:
        # The query does not resolve auth, but still avoid emitting remote tracebacks.
        atomic(here / "development-probe.json", {"status": "READONLY_INPUT_PROBE_FAILED", "remote_writes": 0,
                                                 "model_calls": 0, "returncode": result.returncode})
        raise SystemExit("Read-only development input probe failed; raw output withheld")
    snapshot = json.loads(result.stdout)
    if "_probe_error" in snapshot:
        report = {"status": "READONLY_INPUT_PROBE_FAILED", "remote_writes": 0, "model_calls": 0,
                  **snapshot["_probe_error"]}
        atomic(here / "development-probe.json", report)
        print(json.dumps(report))
        raise SystemExit(1)
    atomic(here / "development-snapshot.json", snapshot)
    report = {"status": "READONLY_INPUT_PROBE_PASS", "remote_writes": 0, "model_calls": 0,
              "snapshot_digest": digest(snapshot), "program_id": snapshot.get("program_id"),
              "program_status": snapshot.get("status"), "received_task_count": len(snapshot.get("tasks", [])),
              "authenticated_development_outcome_count": len(snapshot.get("outcomes", {})),
              "authenticated_engineering_event_count": len(snapshot.get("engineering_events", [])),
              "program_sha256": snapshot["program_sha256"], "controller_sha256": snapshot["controller_sha256"],
              "budget_boundary": snapshot["budget_boundary"]}
    from research_governance_consumer import reviewable_snapshot
    report["reviewable_now"] = reviewable_snapshot(snapshot)
    report["first_call_policy"] = "GENUINE_OUTCOME_OR_UNRESOLVED_REPAIR_NOT_RESOLVED_PREDECESSOR"
    atomic(here / "development-probe.json", report)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
