"""Freeze helper-only handoff; this is not a Worker release or acceptance."""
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
    prep.require(receipt_path.is_relative_to(HERE / "test-evidence"), "receipt_scope")
    receipt_raw = prep.read(receipt_path)
    tests = json.loads(receipt_raw)
    prep.require(tests["status"] == "OFFLINE_TESTS_PASS", "tests_not_passed")
    prep.require(tests["target_version_tested"] is None, "this_handoff_is_generic_only")
    for name, digest in tests["sources"].items():
        prep.require(prep.sha(prep.read(HERE / name)) == digest, "tested_source_changed")
    files = [HERE / name for name in (
        "prepare_publication.py", "test_prepare_publication.py", "run_local_tests.py",
        "freeze_helper_delivery.py", "API.md", "HOLD-121.json",
        "candidate-custody/prepare_publication121.received.py",
        "candidate-custody/manifest.received.json", "candidate-custody/RECEIPT.received.json",
    )]
    files.extend(p for p in receipt_path.parent.iterdir() if p.is_file())
    references = [{"path": str(p.relative_to(HERE)), "bytes": len(prep.read(p)),
                   "sha256": prep.sha(prep.read(p))} for p in sorted(files)]
    delivery = {
        "schema_version": "worker_publication_helper_delivery_v1",
        "batch": "QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1/CONTINUATION-01",
        "status": "GENERIC_ADAPTER_TESTED_WAITING_EXPLICIT_FROZEN_SUCCESSOR",
        "generated_at": tests["finished_at"],
        "write_scope": "continuation-01/worker-publication only",
        "base_version": "1.1.23.120", "base_pins": prep.BASE_PINS,
        "root_pointer_sha256": prep.ROOT_SHA,
        "held_target_versions": sorted(prep.HELD_TARGETS),
        "active_deployment_target": None,
        "new_target_receipt_required": True,
        "test_receipt": str(receipt_path.relative_to(HERE)),
        "test_receipt_sha256": prep.sha(receipt_raw),
        "tests": {"preparation_cases_passed": 15,
                  "retained_publisher_cases_passed_inside_synthetic_case": 33,
                  "held121_previous_tests_not_release_authorization": True,
                  "actual_successor_target_tests": "NOT_RUN_WITHOUT_FROZEN_TARGET"},
        "artifacts": references,
        "no_production_publish": True, "no_tasks_dispatched": True,
        "no_windows_direct_access": True, "no_model_calls": True,
        "original_candidate_and_package_unchanged": True,
        "formal_independent_acceptance": "NOT_PERFORMED_BY_BUILDER",
        "main_next_action": "Supply frozen successor receipt SHA; prepare explicit target, run target tests, then main alone revalidates live CAS/gate and owns publication.",
        "gaps": ["No frozen122 candidate was available at this handoff.",
                 "Current live API/dispatch gate/worker identity must be revalidated by main; cached API and native gate are historical test references.",
                 "Offline tests do not prove actual Windows activation or no-tools model profile enforcement."],
    }
    raw = prep.enc(delivery) + b"\n"
    path = HERE / "generic-helper-delivery.json"
    prep.freeze(path, raw)
    print(json.dumps({"path": str(path), "sha256": prep.sha(raw), "status": delivery["status"]}, indent=2))


if __name__ == "__main__":
    main()
