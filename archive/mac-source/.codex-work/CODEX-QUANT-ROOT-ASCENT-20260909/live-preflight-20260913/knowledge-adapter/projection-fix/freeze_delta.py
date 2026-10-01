"""Freeze only this local observer delta and its actual read-only/synthetic evidence."""
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import publish_knowledge as p


def main():
    names = ["README.md", "candidate/observer_knowledge_projection.py",
             "preimage/observer_knowledge_projection.py", "test_selector_identity.py",
             "check_live_readonly.py", "freeze_delta.py",
             "test-result-ad8776c0ea371dc90e8ba00c62199fdcddcf01b2bcfea4b5983a335278ccc7a4.json",
             "live-readonly-60fc3880dff6aa8975bc7051e47b6f24a53725ea8aeddbf8d25c49af2c124eee.json"]
    raw_names = ["projection-diagnosis-capture-c7a72e38349ec6141933013d55cb9f2afbc16b66d7da39772b6dd2222f883d8b.json",
                 "projection-native-readonly-569d0c59fadc503aafa9a19231b88782ca08f173dadeaf3146aecb4f956b6bb5.json",
                 "projection-boundary-96a631c677ac45634edbbba2a8cc9ab0182b72ebcf50ee9e51dc92ad1ce73b97.json"]
    def item(path, role):
        raw = p.k.read(path)
        return {"path": str(path), "sha256": p.k.sha(raw), "bytes": len(raw), "role": role}
    live = p.k.parse(p.k.read(HERE / names[-1]))
    tests = p.k.parse(p.k.read(HERE / names[-2]))
    assert tests["tests"] == 19 and tests["success"] and not tests["errors"] and not tests["failures"]
    assert live["status"] == "INSPECTED_READ_ONLY" and live["finalizer_owned_reference_predicate_pass"]
    assert live["before"] == live["after"] and live["Hub_writes"] == live["apply_invocations"] == 0
    manifest = {
        "schema": "qf_knowledge_projection_identity_delta_v1",
        "mission": p.M.name, "status": "LOCAL_FIX_READY_FOR_MAIN_REVERSIBLE_DEPLOYMENT",
        "cutoff": live["finished_at"], "failure": "PROGRAM_OWNER_OR_BOUNDARY",
        "root_cause": "Observer incorrectly equates hash-bound program logical identity with storage directory name.",
        "original_request_sha256": "f04d24d304035d412dfa600775958e2221e23f98e1ec15f4c16e9ae6b182afaa",
        "committed_index_sha256": "735d561d41fe4bb9c56937956bf5725d812ba86a4b43b4cf4fed9b21e3cfa0b9",
        "preserved_frozen_receipt_sha256": "5cdbab1825993b7b38ee52919fd2cec040930ae6defd5aa59360b4e90cec8554",
        "observer_path": p.OBSERVER,
        "preimage_sha256": tests["preimage_sha256"], "candidate_sha256": tests["candidate_sha256"],
        "tests": {"count": 19, "success": True, "synthetic_only": True,
                  "behavior_rollback": "Exact preimage restores original mismatch rejection and healthy equal-ID behavior"},
        "readonly_runtime_proof": {"candidate_loaded_only_in_memory": True,
                                   "collection_and_render": True, "three_owned_references_match": True,
                                   "observed_paths_byte_unchanged": True},
        "resume_boundary": "Original request/index retained. Main binds new callback hash through this delta and reuses existing advance_index; disallow writer.atomic_json and retain separate correction receipt. Do not edit original request or blindly rerun its old observer pin.",
        "side_effects": {"Hub_writes": 0, "production_deployments": 0, "index_rewrites": 0,
                         "Google_calls": 0, "Mac_pull_invocations": 0, "economic_executions": 0,
                         "authority_changes": 0, "independent_acceptance_created": False},
        "files": [item(HERE / name, "DELTA_OR_BUILDER_PROOF") for name in names],
        "raw_evidence": [item(HERE.parent / name, "GUARDED_READONLY_RAW") for name in raw_names],
        "remaining": ["Main reversible observer deployment and same-request projection completion",
                      "Actual Google/Mac summary readbacks", "Qualified independent delta acceptance"]}
    raw = p.k.encode(manifest)
    path = HERE / "DELIVERY.json"
    p.k.immutable(path, raw)
    print(json.dumps({"path": str(path), "sha256": hashlib.sha256(raw).hexdigest(),
                      "candidate_sha256": tests["candidate_sha256"], "tests": 19, "Hub_writes": 0}))


if __name__ == "__main__":
    main()
