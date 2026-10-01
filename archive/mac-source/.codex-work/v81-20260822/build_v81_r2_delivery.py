#!/usr/bin/env python3
"""Build the immutable V8.1 R2 manifest from the reviewed R1 manifest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
BASE = HERE / "v81_outcome_blind_information_gain_20260823.manifest.json"
OUTPUT = HERE / "v81_outcome_blind_information_gain_r2_20260823.manifest.json"

DELIVERY_ID = "v81_outcome_blind_information_gain_r2_20260823"
R1_IDENTITY = "b3f2029e84456ce434f9c9320eba928593fc2c99971cd1a61d3ea6fbaa90f87a"
R1_ROOT_SHA = "7c675acc46c35e8bd4ff51034ec759fc466735069059360661d7b33cb22b04ef"
R2_ROOT_SHA = "5a039dba68c5d71498289aac20068f20b64acc8c2dff515ccb684fd9dcd273f1"
KERNEL_PREIMAGE_SHA = "3f0b358dd0dad7eabcd7f836de7eaeaae073067f957af512a581fccf149e13b7"
KERNEL_RUNTIME_SHA = "6aec8e4d8321b8cdfe12491ccdb984ae2c2369e1793a8163a243b76835e7a75d"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    manifest = json.loads(BASE.read_text(encoding="utf-8"))
    candidate = HERE / "distributed_quant_self_operating_root_v8_1_candidate_r2_20260823.txt"
    kernel = HERE / "v8_canonical_kernel.py"
    activation = HERE / "activate_v81_candidate_r2.py"
    root_rollback = HERE / "rollback_v81_root_r2_to_v8.py"
    kernel_rollback = HERE / "rollback_v81_kernel_to_preimage.sh"
    dry_run = HERE / "DRY_RUN_v81_r2.md"
    assert sha256(candidate) == R2_ROOT_SHA
    assert sha256(kernel) == KERNEL_RUNTIME_SHA

    manifest.update(
        {
            "manifest_id": DELIVERY_ID,
            "delivery_id": DELIVERY_ID,
            "generated_at": "2026-08-22T16:56:00+00:00",
            "supersedes_delivery_identity": R1_IDENTITY,
            "candidate_root_sha256": R2_ROOT_SHA,
        }
    )
    manifest["candidate_root"] = {
        "version": "V8.1",
        "revision": "V8.1-CANDIDATE-R2-20260823",
        "path": "/opt/quant-fabric/00_root_seed/candidates/distributed_quant_self_operating_root_v8_1_candidate_r2_20260823.txt",
        "sha256": R2_ROOT_SHA,
        "lineage": "V8.0-20260821 -> V8.1-CANDIDATE-R2-20260823",
        "history_policy": "V8.0 and rejected V8.1 R1 remain immutable audit history",
    }
    manifest["r1_rejection_and_supersede"] = {
        "delivery_id": "v81_outcome_blind_information_gain_20260823",
        "delivery_identity": R1_IDENTITY,
        "candidate_root_sha256": R1_ROOT_SHA,
        "manifest_sha256": "f20d862a3e08bea065b513276ae48b27d247e600d73fdc7323f30a909ca928af",
        "review_path": "/opt/quant-fabric/04_reports/v81_hermes_canonical_review_20260823.json",
        "review_sha256": "33a6fa263d7f4de6c020bc07ff80a32b622a9a37b8df90e3350b56d29d7ed49c",
        "decision": "REJECTED",
        "root_cause": "root_package_events.jsonl was outside the V8 kernel exact projection allowlist",
        "runtime_effect": "V8 pointer restored; no command committed; pending outbox remained zero",
        "prior_acceptance_reusable": False,
    }
    manifest["architecture_delta"]["new_contracts"].extend(
        [
            "exact root_package_events.jsonl canonical projection allowlist",
            "root transition preflight before pointer mutation",
            "compensating pointer and non-active root restore on pre-commit activation failure",
        ]
    )
    manifest["architecture_delta"]["canonical_kernel_delta"] = {
        "path": "/opt/quant-fabric/10_scripts/v8_canonical_kernel.py",
        "preimage_sha256": KERNEL_PREIMAGE_SHA,
        "runtime_sha256": KERNEL_RUNTIME_SHA,
        "only_semantic_change": "add root_package_events.jsonl to the exact CORE_LEDGER_NAMES set",
        "wildcard_added": False,
        "new_writer": False,
        "new_database": False,
    }
    manifest["production_code"].append(
        {
            "path": "/opt/quant-fabric/10_scripts/v8_canonical_kernel.py",
            "sha256": KERNEL_RUNTIME_SHA,
            "preimage_sha256": KERNEL_PREIMAGE_SHA,
            "identity": "v8_canonical_kernel_v8.0.1_with_exact_root_event_projection",
        }
    )
    manifest["canonical_kernel"] = {
        "database": "/opt/quant-fabric/14_ledgers/v8_canonical_core.sqlite3",
        "schema_version": "v8.0.1",
        "integrity": "ok",
        "commands_at_manifest_cutoff": 968,
        "commits_at_manifest_cutoff": 968,
        "pending_outbox_at_manifest_cutoff": 0,
        "runtime_sha256": KERNEL_RUNTIME_SHA,
        "root_transition_contract_canary": {
            "status": "PASS",
            "report_path": "/opt/quant-fabric/04_reports/v81_r2_root_transition_contract_canary_20260823.json",
            "report_sha256": "a1e5e0c1509487928d2d3faf4796400acb0a7effc72076b004e3a391efdbaedf",
            "command_id": "root-transition-live-canary:1b6b63d0b1ca88e8c7e243b6f69d20835ca334e604c7cfb986906eb10a5053c3",
            "commit_seq": 968,
            "commit_sha256": "cb9749d517d6db11af7803bbabb6c23fd478189bdfedeed82307c79d8ec2e7a2",
            "first_projection_rows": 1,
            "replay_idempotent": True,
            "matching_projection_rows": 1,
            "active_root_after_canary": "V8.0",
            "trading_gates_changed": False,
        },
    }
    manifest["rollback"].update(
        {
            "dry_run_r2_path": "/opt/quant-fabric/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT/DRY_RUN_v81_r2.md",
            "dry_run_r2_sha256": sha256(dry_run),
            "kernel_preimage_path": "/opt/quant-fabric/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT/preimage_v81_root/v8_canonical_kernel.py",
            "kernel_preimage_sha256": KERNEL_PREIMAGE_SHA,
            "kernel_runtime_sha256": KERNEL_RUNTIME_SHA,
            "kernel_rollback_script_path": "/opt/quant-fabric/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT/rollback_v81_kernel_to_preimage.sh",
            "kernel_rollback_script_sha256": sha256(kernel_rollback),
            "candidate_activation_script_path": "/opt/quant-fabric/10_scripts/activate_v81_candidate_r2.py",
            "candidate_activation_script_sha256": sha256(activation),
            "root_rollback_script_path": "/opt/quant-fabric/08_backups/CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT/rollback_v81_root_r2_to_v8.py",
            "root_rollback_script_sha256": sha256(root_rollback),
        }
    )
    manifest["resource_cutoff"] = {
        "captured_at": "2026-08-22T16:53:43+00:00",
        "hub_disk_total_bytes": 41881894912,
        "hub_disk_used_bytes": 24131551232,
        "hub_disk_available_bytes": 15814701056,
        "hub_disk_percent": 57.62,
        "hub_memory_total_bytes": 3736580096,
        "hub_memory_available_bytes": 2707849216,
        "hub_swap_used_bytes": 377540608,
        "hub_load_1m": 1.05,
        "hub_load_5m": 1.39,
        "hub_load_15m": 1.70,
        "hub_processes": 111,
        "v81_new_resident_services": 0,
        "v81_new_persistent_database_bytes": 0,
    }
    manifest["tests"].update(
        {
            "isolated_root_event_projection": "PASS",
            "isolated_root_event_idempotence": "PASS",
            "live_root_event_projection": "PASS",
            "live_root_event_idempotence": "PASS",
            "r1_failed_activation_pointer_compensation": "PASS",
            "r2_activation_script_compile": "PASS",
            "r2_rollback_script_compile": "PASS",
            "r2_kernel_rollback_check": "PENDING_DEPLOYED_SCRIPT_CHECK",
            "isolated_candidate_activation": "SUPERSEDED_BY_R1_REJECTION",
            "r2_candidate_activation": "PENDING_FRESH_HERMES_SIGNED_ACCEPTANCE",
        }
    )
    manifest["activation_contract"].update(
        {
            "fresh_delivery_identity_required": True,
            "r1_acceptance_reuse_forbidden": True,
            "preflight_required_before_pointer_mutation": True,
            "preflight": [
                "exact root event ledger allowlist",
                "production kernel hash",
                "ledger parent writable",
                "SQLite integrity ok",
                "pending outbox zero",
            ],
        }
    )
    OUTPUT.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"path": str(OUTPUT), "sha256": sha256(OUTPUT)}, indent=2))


if __name__ == "__main__":
    main()
