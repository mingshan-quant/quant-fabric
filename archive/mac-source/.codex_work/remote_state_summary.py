#!/usr/bin/env python3
import collections
import json
import os
import sys


def load(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return json.load(handle)
    except Exception as exc:
        return {"__error__": repr(exc)}


def latest_records(path):
    records = {}
    rows = 0
    bad = 0
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            rows += 1
            try:
                item = json.loads(line)
            except Exception:
                bad += 1
                continue
            key = item.get("task_id") or item.get("id") or item.get("claim_id") or item.get("lease_id")
            if key is not None:
                records[str(key)] = item
    return rows, bad, records


def main(base):
    for name in ("latest_node_state.json", "autonomy_sleep_wake_state.json", "durable_worker_autonomy_state.json", "worker_upgrade_intervention_state.json", "codex_root_global_leap_delivery_state.json", "level_gate_v2.json"):
        path = os.path.join(base, name)
        print("---", name)
        item = load(path)
        if "__error__" in item:
            print(item)
            continue
        if name == "latest_node_state.json":
            for node, value in item.get("workers", {}).items():
                if isinstance(value, dict):
                    print(node, {key: value.get(key) for key in ("worker_version", "package_hash", "source_hash", "runtime_source_hash", "package_identity_status", "runtime_instance_id", "process_started_at", "startup_owner", "timestamp", "canonical_authoritative")})
        elif name == "autonomy_sleep_wake_state.json":
            print({key: item.get(key) for key in ("generated_at", "mode", "reason", "task_generation_allowed", "active_control_plane_owner", "schema_version")})
            print("hard_gates", item.get("hard_gates"))
            print("research_state", item.get("research_state"))
            print("task_state", item.get("task_state"))
            print("worker_dispatch", {node: {key: value.get(key) for key in ("decision", "dispatch_eligible", "canonical_runtime_observed_at", "blockers")} for node, value in item.get("worker_dispatch", {}).items()})
        elif name == "worker_upgrade_intervention_state.json":
            print({key: item.get(key) for key in ("generated_at", "schema_version", "active", "status", "reason")})
            raw_nodes = item.get("nodes", [])
            if isinstance(raw_nodes, dict):
                raw_nodes = list(raw_nodes.values())
            print("nodes", [(node.get("node_id"), node.get("status"), node.get("classification")) for node in raw_nodes if isinstance(node, dict)])
        elif name == "codex_root_global_leap_delivery_state.json":
            print({key: item.get(key) for key in ("updated_at", "status", "phase", "next_action", "external_blocker", "canonical_acceptance")})
        elif name == "level_gate_v2.json":
            print({key: item.get(key) for key in ("updated_at", "current_level", "next_gate", "verified_positive", "forward_candidate", "live_small", "hard_gates")})
        else:
            print({key: item.get(key) for key in ("updated_at", "generated_at", "status", "reason", "state", "next_action", "candidate_count", "opportunity_count")})

    for name in ("tasks.jsonl", "claims.jsonl", "leases.jsonl", "results.jsonl", "evidence_index.jsonl", "failure_patterns.jsonl"):
        path = os.path.join(base, name)
        print("---", name)
        if not os.path.exists(path):
            print("MISSING")
            continue
        if name in ("results.jsonl", "evidence_index.jsonl", "failure_patterns.jsonl") and os.environ.get("SKIP_LARGE") == "1":
            print("SKIPPED_LARGE")
            continue
        rows, bad, records = latest_records(path)
        statuses = collections.Counter(str(item.get("status") or item.get("state") or item.get("event") or "UNKNOWN") for item in records.values())
        print({"rows": rows, "unique": len(records), "bad": bad, "latest_status": statuses.most_common(20)})
        if name == "tasks.jsonl":
            local02 = []
            for task_id, item in records.items():
                if "local-02" in json.dumps(item, ensure_ascii=False):
                    local02.append((task_id, item.get("status"), item.get("target_node"), item.get("claimed_by"), item.get("lease_id"), item.get("updated_at") or item.get("timestamp")))
            print("local02_latest", len(local02), local02[:40])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/opt/quant-fabric/14_ledgers")
