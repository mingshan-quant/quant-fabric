"""Focused missing-case probes; all mutable fixtures live under independent/."""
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


def record(name, function):
    with patch.object(tempfile, "tempdir", str(HERE)):
        case = Case("test_02_replay_is_byte_identical")
        case.setUp()
        try:
            results.append(dict(name=name, **function(case)))
        finally:
            case.doCleanups()


def cached_context_failure(case):
    original = case.build()
    calls = []

    def reject(*args):
        calls.append(True)
        raise ValueError("independent_initial_context_identity_rejected")

    module = sys.modules["research_development_material_reopen"]
    module.verify_initial_context = reject
    actual = case.build()
    assert actual == original and not calls
    return dict(status="GAP_REPRODUCED", observed="cached template returned without invoking failing initial-context verifier")


def missing_custody(case):
    original = case.build()
    (case.out / "template-custody.json").unlink()
    actual = case.build()
    assert actual == original
    return dict(status="GAP_REPRODUCED", observed="cached template accepted with no custody file")


def changed_custody(case):
    original = case.build()
    path = case.out / "template-custody.json"
    custody = json.loads(path.read_bytes())
    custody["request_sha256"] = "f" * 64
    custody["template_task"]["sha256"] = "e" * 64
    path.write_bytes(fixture["encoded"](custody))
    actual = case.build()
    assert actual == original
    return dict(status="GAP_REPRODUCED", observed="cached template accepted despite contradictory request/source custody")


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
    fixture["frozen"](case.out / "template-custody.json", fixture["encoded"](old))
    try:
        case.build()
    except ValueError as exc:
        assert str(exc) == "frozen_conflict"
        assert json.loads((case.out / "template-custody.json").read_bytes()) == old
        return dict(status="REGRESSION_REPRODUCED", observed=str(exc), traceback=traceback.format_exc())
    raise AssertionError("expected legacy immutable custody conflict")


for name, probe in [("cached_descriptor_recheck_bypassed", cached_context_failure),
                    ("cached_custody_absence_ignored", missing_custody),
                    ("cached_custody_identity_conflict_ignored", changed_custody),
                    ("legacy_interruption_before_cache_commit", legacy_interrupted_custody)]:
    record(name, probe)
paths = [R7 / "candidate/research_development_publication.py",
         R7 / "candidate/research_development_materializer.py", R7 / "test_r7.py", Path(__file__)]
print(json.dumps(dict(scope="synthetic candidate missing-case reproductions; builder fixture verifier stub; no production/canonical/market execution",
                     results=results, source_sha256={str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                                                   for p in paths}), indent=2))
