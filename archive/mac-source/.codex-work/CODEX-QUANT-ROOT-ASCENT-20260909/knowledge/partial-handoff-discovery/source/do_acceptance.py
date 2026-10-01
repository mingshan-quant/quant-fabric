#!/usr/bin/env python3
"""Canonical acceptance: supersede early candidate + sign acceptance + append ledger."""
import json, hashlib, os
from datetime import datetime, timezone

now = datetime.now(timezone.utc)
ts = now.isoformat()
logs = []

ACC_DIR = "/opt/quant-fabric/04_reports/canonical_acceptance"
os.makedirs(ACC_DIR, exist_ok=True)

FINAL_DI = "0c998e9305196e68281879aefd2799a021d4aeb4a5f2df4fafd0af050fcc1089"
EARLY_DI = "226b766d7be59fdcdb5386619df7ced26918fb98bc2154d04ab16ed06461f3a2"
MANIFEST_SHA = "7072ac241e08c8f37c09a175c2575a32f908f1a4ab2e4a149be367cde2963827"
EARLY_MANIFEST_SHA = "b8dd0b4a5549da00ce4d7d8f85a77a7d63507b71b68f62bf23174d569b8a9a87"
ROOT_SHA = "af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b"

# 1. Build acceptance document
acceptance = {
    "schema_version": "hub_canonical_acceptance_v1",
    "event": "hub_canonical_acceptance",
    "accepted_at": ts,
    "canonical_owner": "cloud-hub-01 / Hermes",
    "hub_identity": {
        "hermes_version": "v0.20.1",
        "hermes_tag": "v2026.8.13",
        "active_root_revision": "V7.0-R2-20260714",
        "active_root_sha256": ROOT_SHA,
    },
    "reviewed_delivery": {
        "delivery_id": "codex_uacless_system_workerhost_closure_v112350_20260817",
        "delivery_identity": FINAL_DI,
        "manifest_sha256": MANIFEST_SHA,
        "manifest_path": "/opt/quant-fabric/04_reports/codex_uacless_system_workerhost_closure_v112350_20260817_manifest.json",
    },
    "verification": {
        "manifest_sha_recomputed": MANIFEST_SHA,
        "manifest_sha_matches_final_candidate": True,
        "sha256sums_verified": 19,
        "sha256sums_mismatches": 0,
        "manifest_files_mismatch": 0,
    },
    "runtime_fact": {
        "node_id": "local-01",
        "desired_version": "V1.1.23.50",
        "observed_version": "1.1.23.50",
        "runtime_source_hash": "fbc61977d1af4dc5f5ea481b9c9583d61e1d4317f5101a2e964a7c1e81fc01c4",
        "package_hash": "91ba8803f583e36043b3b1605f7adbcde38571571d3fdd1431488d4651449ac1",
        "manifest_identity_hash": "29ca6c61119b8906bbb9ce812c5293c9e4ecdea1f9902e9dc7d559416bb69ca0",
        "canonical_authoritative": True,
        "credential_scope": "node_bound",
        "startup_owner": "task_scheduler_worker_host",
        "dispatch_gate": "ALLOW",
        "heartbeat_age_seconds": 17,
    },
    "identity_disambiguation": {
        "early_candidate_delivery_identity": EARLY_DI,
        "early_candidate_manifest_sha256": EARLY_MANIFEST_SHA,
        "final_candidate_delivery_identity": FINAL_DI,
        "final_candidate_manifest_sha256": MANIFEST_SHA,
        "resolution": "SAME_DELIVERY_ID_GENERATION_CHAIN",
        "early_candidate_disposition": "SUPERSEDED_BY_FINAL",
        "explanation": "Same delivery_id regenerated its manifest once before finalize; only the final candidate (manifest 7072ac24) is canonical.",
    },
    "decision": "ACCEPTED",
    "two_node_acceptance": "ACCEPTED",
    "trading_boundary": {
        "level": "L5", "verified_positive": 0, "forward_candidate": 0, "live_small": "NOT_READY"
    },
    "natural_scheduling_state": "LOW_COST_WAIT / NO_UNOBSERVED_EXECUTABLE_TYPED_OPPORTUNITY",
    "human_action": "NONE",
}

# 2. Write acceptance doc, compute sha
acc_bytes = json.dumps(acceptance, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
acc_sha = hashlib.sha256(acc_bytes).hexdigest()
acc_path = os.path.join(ACC_DIR, f"hub_canonical_acceptance_{FINAL_DI[:16]}.json")
with open(acc_path, "w") as f:
    f.write(json.dumps(acceptance, ensure_ascii=False, indent=2, sort_keys=True))
logs.append(f"ACCEPTANCE_PATH={acc_path}")
logs.append(f"ACCEPTANCE_SHA256={acc_sha}")

# 3. Append supersede event (early candidate)
supersede = {
    "event": "engineering_manifest",
    "manifest_id": "codex_uacless_system_workerhost_closure_v112350_20260817",
    "manifest_sha256": EARLY_MANIFEST_SHA,
    "delivery_identity": EARLY_DI,
    "superseded_by_manifest_sha256": MANIFEST_SHA,
    "superseded_by_delivery_identity": FINAL_DI,
    "supersede_reason": "SAME_DELIVERY_ID_GENERATION_CHAIN_EARLY_CANDIDATE",
    "canonical_acceptance_granted": False,
    "direct_worker_access": False,
    "status": "SUPERSEDED_EARLY_CANDIDATE",
    "timestamp": ts,
}
with open("/opt/quant-fabric/14_ledgers/engineering_manifest.jsonl", "a") as f:
    f.write(json.dumps(supersede, ensure_ascii=False) + "\n")
logs.append("SUPERSEDE_APPENDED")

# 4. Append acceptance event
acceptance_event = {
    "event": "engineering_manifest",
    "manifest_id": "codex_uacless_system_workerhost_closure_v112350_20260817",
    "manifest_sha256": MANIFEST_SHA,
    "delivery_identity": FINAL_DI,
    "canonical_acceptance_granted": True,
    "direct_worker_access": False,
    "engineering_value_status": "ACCEPTED_RUNTIME_PROVEN",
    "status": "HUB_CANONICAL_ACCEPTED",
    "acceptance_sha256": acc_sha,
    "acceptance_path": acc_path,
    "timestamp": ts,
    "hard_gates": {
        "current_level": "L5", "verified_positive": 0,
        "forward_candidate": 0, "live_small_readiness": "NOT_READY",
        "changed_by_engineering_monitor": False,
    },
}
with open("/opt/quant-fabric/14_ledgers/engineering_manifest.jsonl", "a") as f:
    f.write(json.dumps(acceptance_event, ensure_ascii=False) + "\n")
logs.append("ACCEPTANCE_APPENDED")

logs.append("DONE")
with open("/tmp/acceptance.log", "w") as f:
    f.write("\n".join(logs))
print("DONE")
