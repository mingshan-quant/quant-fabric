"""F1/F2 closure: four prior cases plus successful parentless replay only."""
import copy
import hashlib
import json
import runpy
import sys
import tempfile
import traceback
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
R7 = HERE.parent
fixture = runpy.run_path(str(R7 / "test_r7.py"), run_name="independent_fixture_import")
Case = fixture["PublicationOriginTests"]
results = []
expected = {
    R7 / "candidate/research_development_publication.py": "720969e002292a186a21b8c06399e0cfe740558a297839fa048ea7723ef6c9c0",
    R7 / "candidate/research_development_materializer.py": "1d50805ecce7f9fb5b41927cea9ee859ee0a9b178b034bcec7d88d7782053ab0",
    R7 / "test_r7.py": "9ee1162a728b0e17087ea9c29b01156a08d1b3797bdca1a1465c3bc1af47ed03",
}
for path, sha in expected.items():
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha, str(path)


def snapshot(case):
    return {str(p.relative_to(case.root)): p.read_bytes()
            for p in case.root.rglob("*") if p.is_file()}


def rejected_without_writes(case, message):
    before = snapshot(case)
    try:
        case.build()
    except ValueError as exc:
        assert str(exc) == message, str(exc)
        assert snapshot(case) == before, "rejection mutated fixture files"
        return dict(status="PASS", observed=str(exc), files_unchanged=True,
                    traceback=traceback.format_exc())
    raise AssertionError("expected rejection: " + message)


def cached_context_failure(case):
    case.build()
    calls = []

    def reject(*args):
        calls.append(True)
        raise ValueError("independent_initial_context_identity_rejected")

    sys.modules["research_development_material_reopen"].verify_initial_context = reject
    result = rejected_without_writes(case, "independent_initial_context_identity_rejected")
    assert calls == [True]
    return dict(result, source_verifier_calls=len(calls))


def missing_custody(case):
    case.build()
    (case.out / "template-custody.json").unlink()
    return rejected_without_writes(case, "supply_parentless_cached_custody_mismatch")


def changed_custody(case):
    case.build()
    path = case.out / "template-custody.json"
    custody = json.loads(path.read_bytes())
    custody["request_sha256"] = "f" * 64
    custody["template_task"]["sha256"] = "e" * 64
    path.write_bytes(fixture["encoded"](custody))
    return rejected_without_writes(case, "supply_parentless_cached_custody_mismatch")


def legacy_interrupted_custody(case):
    task_ref = case.proof["descriptor"]["source_inputs"]["task"]
    case.request["context"]["parent_trial"] = "trial"
    case.request["predecessor_program"] = case.ref("legacy-program.json", {"trials": [{
        "trial_id": "trial", "task_payload_path": task_ref["path"],
        "task_payload_sha256": task_ref["sha256"],
        "strategy_contract_path": case.contract["path"],
        "strategy_contract_sha256": case.contract["sha256"]}]})
    old = dict(parent_task=task_ref, compatible_worker_identity=case.policy["worker_identity"],
               economic_specifications_unchanged=True, original_execution_identity_preserved=True)
    raw = fixture["encoded"](old)
    fixture["frozen"](case.out / "template-custody.json", raw)
    first = case.build()
    assert (case.out / "template-custody.json").read_bytes() == raw
    before = snapshot(case)
    assert case.build() == first
    assert snapshot(case) == before
    return dict(status="PASS", observed="legacy interrupted creation resumed; replay identical",
                old_custody_bytes_preserved=True, replay_files_unchanged=True)


def successful_parentless_replay(case):
    calls = []

    def verify(*args):
        calls.append(True)
        return copy.deepcopy(case.proof)

    sys.modules["research_development_material_reopen"].verify_initial_context = verify
    first = case.build()
    before = snapshot(case)
    second = case.build()
    assert second == first and snapshot(case) == before
    assert calls == [True, True]
    parent = case.pub["parent_context"](case.root, case.request, case.proposal, second)
    assert parent["parent_lineage"] is None and parent["parent_candidate_ids"] == []
    assert parent["research_origin"]["template_is_economic_parent"] is False
    case.mat["_validate_parent_origin"](parent, case.proposal, second,
                                      {"research_root": str(case.root)}, case.params)
    assert snapshot(case) == before
    return dict(status="PASS", observed="new parentless creation and verified replay identical",
                source_verifier_calls=len(calls), replay_files_unchanged=True,
                null_ancestry_and_origin_binding_preserved=True)


for name, probe in [("cached_descriptor_failure_rejected", cached_context_failure),
                    ("cached_custody_absence_rejected", missing_custody),
                    ("cached_custody_identity_conflict_rejected", changed_custody),
                    ("legacy_interruption_before_cache_commit_recovers", legacy_interrupted_custody),
                    ("successful_parentless_replay", successful_parentless_replay)]:
    with patch.object(tempfile, "tempdir", str(HERE)):
        case = Case("test_02_replay_is_byte_identical")
        case.setUp()
        try:
            results.append(dict(name=name, **probe(case)))
        finally:
            case.doCleanups()
for path, sha in expected.items():
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha, "source changed during run"
print(json.dumps(dict(scope="five focused synthetic F1/F2 closure cases; initial-context verifier stub; no production/native acceptance",
                     results=results, passed=len(results),
                     source_sha256={str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                                    for p in [*expected, Path(__file__)]}), indent=2))
