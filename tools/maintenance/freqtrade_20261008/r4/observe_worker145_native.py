"""Bounded native readback; neither heartbeat nor manifest is execution proof."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path("/opt/quant-fabric")
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "10_scripts"))
from jsonl_safe_reader import read_jsonl_tail


def document(path):
    assert path.is_file() and not path.is_symlink() and path.stat().st_size <= 2097152
    raw = path.read_bytes()
    return json.loads(raw), {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def subset(value, keys):
    return {key: value[key] for key in keys if key in value}


nodes, node_meta = document(ROOT / "14_ledgers/latest_node_state.json")
autonomy, auto_meta = document(ROOT / "14_ledgers/durable_worker_autonomy_state.json")
manifest, manifest_meta = document(ROOT / "11_packages/local-worker-client_windows_v1_manifest.json")
worker = subset(nodes["workers"]["local-01"], (
    "timestamp", "worker_version", "current_task", "current_claim_id", "runtime_instance_id",
    "runtime_pid", "runtime_source_hash", "package_hash", "manifest_identity_hash",
    "startup_owner", "canonical_authoritative"))
report = {"observed_utc": datetime.now(timezone.utc).isoformat(), "operation": "READ_ONLY",
          "source_metadata": {"node": node_meta, "autonomy": auto_meta, "manifest": manifest_meta},
          "worker": worker, "desired": subset(manifest, ("worker_version", "package_hash", "source_hash")),
          "autonomy": subset(autonomy, ("generated_at", "status", "desired_worker_identity", "canonical_closure_eligible")),
          "proofs": {}, "lineage": {}, "new_economic_results_inferred": False}
for key in ("lease_continuity_proofs", "update_proofs", "supervisor_recovery_proofs"):
    report["proofs"][key] = subset(autonomy.get(key, {}).get("local-01", {}), (
        "task_id", "status", "task_status", "claim_id", "result_fence_status", "duration_seconds",
        "evidence_checkpoint_count", "runtime_generations", "runtime_pids", "runtime_source_hashes", "pass",
        "activation_target_version", "runtime_proved_desired_after_update", "completed_only_after_runtime_proof",
        "runtime_instance_id_before", "runtime_instance_id_after", "runtime_pid_before", "runtime_pid_after",
        "startup_owner_after", "governance_proof_pass"))
ids = {p.get("task_id") for p in report["proofs"].values()} - {None}
ids.add("qf-ft-upgrade-capacity-20261007-core-maintenance-001")
fields = ("task_id", "event", "timestamp", "status", "result_status", "claim_id", "worker_generation",
          "result_id", "result_fence_status", "producer_attestation_status", "_v8_commit_seq", "_v8_commit_sha256")
for name in ("tasks.jsonl", "results.jsonl", "evidence_index.jsonl"):
    tail = read_jsonl_tail(ROOT / "14_ledgers" / name, limit=300, max_bytes=2097152)
    report["lineage"][name] = [subset(r, fields) for r in tail["records"] if r.get("task_id") in ids]
path = OUT / ("worker145-native-readback-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
raw = (json.dumps(report, indent=2)+"\n").encode()
with path.open("xb") as stream: stream.write(raw)
print(json.dumps({"path": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
                  "worker": worker, "autonomy": report["autonomy"], "proofs": report["proofs"]}))
