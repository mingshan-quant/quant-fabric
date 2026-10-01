"""Freeze local compatibility proof and an inert append-only proposal successor."""
import ast
import copy
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
HUB = HERE.parent
N = HUB.parent
BASE_SHA = "7b0c935bc3e84ddf292c0fa3047555bc6bdd5f9ec0839d88e9fcebeef8853a54"
NEW_SHA = "172a64d50a4af06f15fb1bc6bedf554537da843826c66f0e4f7252aa90b352a3"
LEGACY = N.parent / "tests/test_research_program.py"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ref(path, role):
    return {"path": str(path), "sha256": sha(path), "bytes": path.stat().st_size, "role": role}


def save(path, value):
    raw = value if isinstance(value, bytes) else (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    with path.open("xb") as stream:
        stream.write(raw)
    return ref(path, path.name)


LEGACY_RUNNER = '''import sys, unittest
from pathlib import Path
h = Path(sys.argv[1]); sys.path.insert(0, str(h))
import test_program_compat as checks
sys.path.insert(0, str(checks.N.parent / 'tests'))
suite = checks.module('legacy_unchanged', checks.N.parent / 'tests/test_research_program.py')
suite.c = checks.c if sys.argv[2] == 'staged' else checks.old
r = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(suite))
assert r.testsRun == 29
raise SystemExit(not r.wasSuccessful())
'''


def main():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run = HERE / "verification" / stamp
    run.mkdir(parents=True, exist_ok=False)
    prepared = N / "paired/prepared"
    pins_path = prepared / "task-bound-pins.json"
    pins = json.loads(pins_path.read_bytes())
    bundle_path = prepared / ("qf_research_artifact_" + pins["bundle_sha256"] + ".json")
    previous = [HUB / "STAGED-DELIVERY.json", HUB / "STAGED-DELIVERY-R2.json",
                *(HUB / name for name in ("research_program_controller.py", "paired_research_contract.py",
                  "paired_program_runtime.py", "safe_task_ingestion.py", "worker_dispatch_gate.py")),
                *sorted((HUB / "proposal").glob("*"))]
    dependencies = [pins_path, bundle_path, N / "paired/qf_paired_calibration.py", LEGACY,
                    N / "worker/qf_paired_worker.py", N / "publication114/worker-v114/CAS_RECEIPT.json",
                    N / "publication114/worker-v114/local-worker-client_windows_v1_v114_manifest.json",
                    N / "publication114/worker-v114/qf_paired_calibration.py"]
    targets = [p for p in previous + dependencies if p.is_file()]
    before = {str(p): sha(p) for p in targets}
    base = HERE / "preimage/research_program_controller.py"
    staged = HERE / "research_program_controller.py"
    assert sha(base) == sha(HUB / "research_program_controller.py") == BASE_SHA
    assert sha(staged) == NEW_SHA
    assert sha(bundle_path) == pins["bundle_sha256"]
    for path in (base, staged, HERE / "test_program_compat.py", Path(__file__)):
        ast.parse(path.read_bytes())
    commands = [
        ("actual73_quality_and_cost_attacks", [sys.executable, "-B", str(HERE / "test_program_compat.py")]),
        ("legacy_staged_29", [sys.executable, "-B", "-c", LEGACY_RUNNER, str(HERE), "staged"]),
        ("legacy_preimage_restore_29", [sys.executable, "-B", "-c", LEGACY_RUNNER, str(HERE), "preimage"]),
    ]
    results = []
    for name, command in commands:
        process = subprocess.run(command, capture_output=True, timeout=90)
        log = save(run / (name + ".log"), process.stdout + process.stderr)
        results.append({"name": name, "exit_code": process.returncode, "raw_log": log})
    after = {str(p): sha(p) for p in targets}
    if before != after or any(r["exit_code"] for r in results):
        failure = save(run / "verification-failure.json", {"tests": results, "unchanged": before == after})
        print(json.dumps(failure))
        raise SystemExit(1)
    patch = "".join(difflib.unified_diff(base.read_text().splitlines(True), staged.read_text().splitlines(True),
                                        fromfile="preimage/research_program_controller.py",
                                        tofile="staged/research_program_controller.py"))
    diff = save(run / "changes.patch", patch.encode())
    parent_path = HUB / "proposal/manifest.json"
    successor = copy.deepcopy(json.loads((HUB / "proposal/proposal.json").read_bytes()))
    successor.update(proposal_revision="program-compat-r1", generated_at=datetime.now(timezone.utc).isoformat(),
                     parent_proposal=ref(parent_path, "unchanged_original_proposal"),
                     correction_scope="Only paired semantic grammar incompatibility; no authority or registration",
                     runtime_compatibility="STAGED_ONLY_MAIN_DEPLOYMENT_AND_READBACK_REQUIRED")
    for condition in successor["required_conditions"]:
        if condition["id"] == "FROZEN_IDENTITY_GRAMMAR":
            condition.update(satisfied=False, builder_staged_verified=True,
                staged_controller=ref(staged, "paired_only_shape_fix"),
                needs="Main CAS deployment/readback of this exact successor; actual73 original identity passes staged normal validate_program, while allocation/REOPEN remain absent")
    assert successor["enabled"] is False and successor["status"] == "NOT_REGISTERED"
    assert successor["allocation"] is successor["reopen"] is successor["owner_allocation"] is None
    template = successor["task_template_not_admissible"]
    assert template["task_id"] is None and template["params"]["paired_input"]["url"] is None
    assert all(template["params"]["paired_execution_contract"][key] is None
               for key in ("allocation_id", "allocation_sha256", "reopen_sha256"))
    proposal_ref = save(run / "proposal-successor.json", successor)
    manifest = {"schema": "qf_paired_program_compat_delivery_v1",
        "mission": "CODEX-QUANT-ROOT-ASCENT-20260909", "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "STAGED_READY_FOR_MAIN_INTEGRATION_NOT_INDEPENDENTLY_ACCEPTED",
        "change": {"target": "10_scripts/research_program_controller.py", "required_live_base_sha256": BASE_SHA,
                   "preimage": ref(base, "restore_exact_original_controller"), "successor": ref(staged, "only_deployable_change"),
                   "functions_changed": ["validate_program"], "patch": diff},
        "tests": results, "test_totals": {"actual73_quality_and_attacks": 17, "legacy_staged": 29, "restored_legacy": 29},
        "no_real_pnl_calculated": True, "actual73_economic_entrypoints_forbidden": ["calculate", "_leg", "verify_report"],
        "semantic_sha256_unchanged": pins["semantic_sha256"], "pins_unchanged": pins,
        "old_frozen_artifacts_and_dependencies_unchanged": before == after,
        "previous_and_dependency_identities": [ref(p, "read_only_preserved_input") for p in targets],
        "proposal_successor": proposal_ref,
        "verification_sources": [ref(p, "verification_source") for p in
            (HERE / "test_program_compat.py", Path(__file__), HERE / "ADOPTION-R1.md")],
        "rollback": {"method": "Restore exact required base controller only, no migration or registry change",
                     "behavior_test": "29 unchanged original tests pass on restored preimage",
                     "restores_old_paired_shape_rejection": True, "production_rollback_executed": False},
        "production_writes": False, "task_dispatches": 0, "registered_programs": 0,
        "new_allocations": 0, "new_reopen_receipts": 0, "economic_attempts": 0,
        "private_input_published": False, "independent_acceptance": "NOT_PERFORMED",
        "remaining": ["Main staged deployment/readback", "Actual scoped Owner allocation",
                      "Legal REOPEN including explicit execution semantics", "Appropriate artifact distribution", "Original remaining proposal conditions"],
        "next_receiver": "Main Builder: integrate exact controller successor into existing reviewed package"}
    result = save(run / "manifest.json", manifest)
    print(json.dumps({"manifest": result, "new_source_sha256": sha(staged),
                      "tests": [{"name": r["name"], "exit_code": r["exit_code"]} for r in results]}))


if __name__ == "__main__":
    main()
