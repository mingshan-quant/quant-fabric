"""Bind the exact122 adapter, stage and raw offline tests for main integration."""
import argparse
import json
from pathlib import Path

import prepare_publication as prep

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-receipt", type=Path, required=True)
    args = parser.parse_args()
    receipt_path = args.test_receipt.resolve()
    prep.require(receipt_path.is_relative_to(HERE / "test-evidence"), "test_receipt_scope")
    test_raw = prep.read(receipt_path)
    tests = json.loads(test_raw)
    prep.require(tests["status"] == "OFFLINE_TESTS_PASS" and tests["target_version_tested"] == 122,
                 "exact122_tests_required")
    for name, digest in tests["sources"].items():
        prep.require(prep.sha(prep.read(HERE / name)) == digest, "tested_source_changed")
    target = HERE / "targets/v122"
    prepared = json.loads(prep.read(target / "preparation-receipt.json"))
    pub = prep.module(target / "publish_worker_v122.py")
    validation = pub.operate(HERE / "UNUSED_ROOT", target / "stage-v122", HERE / "UNUSED_STATE",
                            prep.ROOT_SHA, "validate-stage")
    prep.require(validation["members"] == 28, "exact122_member_count")
    source_files = [HERE / name for name in (
        "prepare_publication.py", "test_prepare_publication.py", "publication_addition_tests.txt",
        "run_local_tests.py", "freeze_target_delivery.py", "API.md", "HOLD-121.json",
    )]
    files = source_files + [p for p in target.rglob("*") if p.is_file()]
    files.extend(p for p in receipt_path.parent.iterdir() if p.is_file())
    references = []
    for path in sorted(files):
        raw = prep.read(path)
        references.append({"path": str(path.relative_to(HERE)), "bytes": len(raw), "sha256": prep.sha(raw)})
    # Preserve the exact current helper source independently of future edits.
    for path in source_files:
        raw = prep.read(path)
        prep.freeze(HERE / "delivery-source-custody" / prep.sha(raw) / path.name, raw)
    delivery = {
        "schema_version": "worker_publication_helper_delivery_v2",
        "batch": "QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1/CONTINUATION-01",
        "status": "EXACT120_TO122_LOCAL_ADAPTER_READY_FOR_MAIN_INTEGRATION_NOT_PUBLISHED",
        "generated_at": tests["finished_at"], "root_pointer_sha256": prep.ROOT_SHA,
        "base_pins": prep.BASE_PINS, "prepared": prepared, "stage_validation": validation,
        "upstream122_receipt_sha256": prep.RECEIPT_122_SHA,
        "candidate_scope": "worker-proposal-parity/revision122/release122",
        "target_scope": "worker-publication/targets/v122",
        "inventory": {"base_members": 26, "unchanged_members": 24, "target_members": 28,
                      "changed_members": sorted(prep.CHANGED_MEMBERS),
                      "added_members": sorted(prep.VETTED_ADDITIONS[122])},
        "test_receipt": str(receipt_path.relative_to(HERE)), "test_receipt_sha256": prep.sha(test_raw),
        "tests": {"preparation_cases_passed": 19, "synthetic_publication_cases_passed": 36,
                  "frozen122_publication_cases_passed": 36,
                  "includes": ["actual120 updater body with stub transport",
                               "process death after first addition; explicit rollback",
                               "exception and process death after ZIP switch",
                               "exact base bytes/modes and added-file removal after rollback",
                               "foreign added-file mutation is not overwritten or removed",
                               "unknown/missing addition or third old-member change rejected",
                               "idempotent exact-byte replay; receipt/Root/base CAS",
                               "manifest-last switch; mixed download fail-closed"]},
        "supersedes_local_readiness": "generic-helper-delivery.json; original remains audit-only",
        "preserves_held121_audit": True, "held121_authorized_for_publication": False,
        "artifacts": references,
        "production_calls": 0, "tasks_created": 0, "windows_calls": 0, "model_calls": 0,
        "formal_acceptance": "NOT_PERFORMED_BY_BUILDER",
        "main_publication_entry": "targets/v122/publish_worker_v122.py",
        "main_task_preview": "targets/v122/self-update-preview.json",
        "task_owner": "existing cloud-hub-api.ensure_worker_upgrade_task; main revalidates current implementation",
        "worker_pointer_owner": "existing SYSTEM WorkerHost after successful result ACK",
        "rollback_scope": "Hub desired package preactivation only; native gate refuses activated-worker rollback",
        "remaining_proof": ["fresh live Hub Root/CAS/idle gate/update-task dedup",
                            "actual Windows restrictive profile and runtime pins",
                            "actual native result ACK, activation, successor heartbeat/governance",
                            "independent acceptance by qualified acceptor"],
    }
    raw = prep.enc(delivery) + b"\n"
    path = HERE / "delivery-v122.json"
    prep.freeze(path, raw)
    print(json.dumps({"path": str(path), "sha256": prep.sha(raw), "status": delivery["status"]}, indent=2))


if __name__ == "__main__":
    main()
