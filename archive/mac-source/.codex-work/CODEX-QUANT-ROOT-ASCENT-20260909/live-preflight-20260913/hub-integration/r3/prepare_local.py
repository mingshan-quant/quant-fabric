"""Local R2 integration freeze. No remote context import, staging or restart."""
import ast
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
N = HERE.parent.parent
M = N.parent
P = M / "paired-readiness-20260913"
R = M / "research-operating-20260913"
sys.dont_write_bytecode = True
COPIES = []


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity(path):
    return {"path": str(path), "sha256": sha(path), "bytes": path.stat().st_size}


def copy(source, destination):
    assert destination.is_relative_to(HERE)
    destination.parent.mkdir(parents=True, exist_ok=True)
    raw = source.read_bytes()
    if destination.exists():
        assert destination.read_bytes() == raw, "existing staged content conflict"
    else:
        with destination.open("xb") as handle:
            handle.write(raw)
    COPIES.append({"source": identity(source), "copy": identity(destination)})


def save(name, value):
    path = HERE / name
    if path.exists():
        assert json.loads(path.read_bytes()) == value, "existing receipt conflict"
        return path
    with path.open("x") as handle:
        json.dump(value, handle, indent=2)
    return path


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def local_audit(event, args):
    if event in {"socket.connect", "subprocess.Popen", "os.system"}:
        raise RuntimeError("external execution forbidden in local integration")
    if event == "open":
        path, mode, flags = args
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if writing and isinstance(path, (str, bytes, os.PathLike)):
            assert Path(os.fsdecode(path)).resolve().is_relative_to(HERE), "write outside integration"


def main():
    assert not (HERE / "manifest.json").exists(), "frozen integration: reconcile, do not rerun"
    at = datetime.now(timezone.utc).isoformat()
    names = ("paired_research_contract.py", "research_program_controller.py")
    for name in names:
        copy(HERE / "10_scripts" / name, HERE / "candidate/10_scripts" / name)
        copy(N / "hub/candidate/10_scripts" / name, HERE / "preimage/10_scripts" / name)
    copy(N / "hub/candidate/06_services/cloud-hub-api/main.py", HERE / "api/main.py")
    copy(N / "originals/current_root_package.json", HERE / "root_pointer.json")
    copy(R / "deployment-recovery/deploy_hub_delta.py", HERE / "deploy_hub_delta.py")
    copy(N / "hub/test_live_boundary.py", HERE / "original-tests/test_live_boundary.py")
    copy(N / "hub/run_regressions.py", HERE / "original-tests/run_regressions.py")
    copy(N / "hub/review-r2/test_history_bounds.py", HERE / "original-tests/test_history_bounds.py")
    copy(N / "hub/review-r2/receipt-20260913T143723904001Z.json", HERE / "r2-boundary-receipt.json")

    # Reproduce the original relative fixture layout without editing retained tests.
    layout = HERE / "retained-layout"
    hub = layout / "paired-readiness-20260913/hub"
    research = layout / "research-operating-20260913"
    available = {p.name: p for p in (P / "hub/live/10_scripts").glob("*.py")}
    available.update({p.name: p for p in (N / "preimage/10_scripts").glob("*.py")})
    for name, source in sorted(available.items()):
        copy(source, hub / "live/10_scripts" / name)
    for name in names:
        copy(HERE / "candidate/10_scripts" / name, hub / "candidate/10_scripts" / name)
    copy(P / "hub/test_closure.py", hub / "test_closure.py")
    copy(R / "paired/test_paired_calibration.py", research / "paired/test_paired_calibration.py")
    copy(R / "hub-paired/test_hub_paired.py", research / "hub-paired/test_hub_paired.py")
    copy(available["qf_paired_calibration.py"], research / "paired/qf_paired_calibration.py")
    copy(N / "hub-deployment/live-transition-transport.json", HERE / "r1-deployment-reference.json")
    current = json.loads((HERE / "r1-deployment-reference.json").read_bytes())
    assert sha(HERE / "root_pointer.json") == current["apply"]["root_pointer_sha256"]
    old_rows = {row["target"]: row for row in current["apply"]["files"]}
    assert sha(HERE / "api/main.py") == old_rows["06_services/cloud-hub-api/main.py"]["after_sha256"]
    for name in names:
        assert sha(HERE / "preimage/10_scripts" / name) == old_rows["10_scripts/" + name]["after_sha256"]
    plan = {"batch": "paired-live-preflight-hub-r3-error-compat",
            "root_pointer_sha256": sha(HERE / "root_pointer.json"),
            "existing_locks": json.loads((N / "hub-deployment/plan.json").read_bytes())["existing_locks"],
            "files": [{"target": "10_scripts/" + name, "source": "candidate/10_scripts/" + name,
                       "before_sha256": sha(HERE / "preimage/10_scripts" / name),
                       "after_sha256": sha(HERE / "candidate/10_scripts" / name)} for name in names]}
    save("plan.json", plan)
    api = HERE / "api/main.py"
    raw = api.read_text(); lines = raw.splitlines(keepends=True)
    functions = {n.name: "".join(lines[n.lineno - 1:n.end_lineno]) for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef)}
    edges = json.loads((P / "hub/api-edges.json").read_bytes())
    for item in edges["functions"]:
        if item["name"] in functions:
            item["source"] = functions[item["name"]]
    edges.update(path=str(api), sha256=sha(api))
    save(str((hub / "api-edges.json").relative_to(HERE)), edges)
    claim = hub / "candidate/api/claim_task_atomically.py"
    claim.parent.mkdir(parents=True, exist_ok=True)
    if claim.exists():
        assert claim.read_text() == functions["claim_task_atomically"]
    else:
        with claim.open("x") as handle:
            handle.write(functions["claim_task_atomically"])

    sys.addaudithook(local_audit)
    os.environ["QF_ROOT"] = str(hub / "synthetic-roots/unbound-forbidden")
    os.environ["QF_TEST_VARIANT"] = "candidate"
    sys.path[:0] = [str(hub / "candidate/10_scripts"), str(hub / "live/10_scripts")]
    import paired_research_contract, research_program_controller, paired_program_runtime
    retained = module("retained_r2_integration", hub / "test_closure.py")
    assert Path(retained.gate.__file__).resolve() == hub / "candidate/10_scripts/paired_research_contract.py"
    assert Path(retained.controller.__file__).resolve() == hub / "candidate/10_scripts/research_program_controller.py"
    suite = unittest.defaultTestLoader.loadTestsFromModule(retained)
    assert suite.countTestCases() == 59
    loaded = [identity(Path(v.__file__)) for v in (retained.gate, retained.controller, retained.recovery,
              retained.intake, retained.core, retained.worker_dispatch_gate, retained.kernel, retained.producer_attestation)]
    if (HERE / "retained59.json").exists():
        regression = json.loads((HERE / "retained59.json").read_bytes())
        assert regression["modules"] == loaded and regression["api"] == identity(api)
        assert regression["retained_test"] == identity(hub / "test_closure.py")
    else:
        stream = io.StringIO()
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
        regression = {"at": at, "tests": result.testsRun, "pass": result.wasSuccessful(),
             "failures": len(result.failures), "errors": len(result.errors), "skipped": len(result.skipped),
             "raw_output": stream.getvalue(), "modules": loaded, "api": identity(api),
             "retained_test": identity(hub / "test_closure.py"), "production_effects": False}
        save("retained59.json", regression)

    assert regression["pass"], regression["raw_output"]
    # Execute the unchanged boundary cases against the successor, not the frozen R2 module.
    bounds = module("retained_r3_bounds", N / "hub/review-r2/test_history_bounds.py")
    bounds.HERE = HERE / "boundary-suite/subject"
    for name in names:
        copy(HERE / "candidate/10_scripts" / name, bounds.HERE / "10_scripts" / name)
        copy(HERE / "preimage/10_scripts" / name, bounds.HERE.parent / "candidate/10_scripts" / name)
    assert bounds.gate is paired_research_contract
    boundary_suite = unittest.TestSuite([
        unittest.defaultTestLoader.loadTestsFromTestCase(bounds.HistoryBounds),
        unittest.defaultTestLoader.loadTestsFromTestCase(bounds.base.PreflightTests),
        unittest.defaultTestLoader.loadTestsFromTestCase(bounds.base.WireTests)])
    assert boundary_suite.countTestCases() == 25
    boundary_stream = io.StringIO()
    boundary_result = unittest.TextTestRunner(stream=boundary_stream, verbosity=2).run(boundary_suite)
    save("retained25.json", {"at": at, "tests": boundary_result.testsRun,
         "pass": boundary_result.wasSuccessful(), "failures": len(boundary_result.failures),
         "errors": len(boundary_result.errors), "raw_output": boundary_stream.getvalue(),
         "proof": bounds.PROOF, "gate": identity(Path(bounds.gate.__file__)),
         "test_source": identity(N / "hub/review-r2/test_history_bounds.py"),
         "test_unchanged": True, "production_effects": False})
    assert boundary_result.wasSuccessful(), boundary_stream.getvalue()

    # Reuse the already-tested canonical fixture, but call code installed by apply/restore.
    boundary = module("r1_fixture_readonly", N / "hub/test_live_boundary.py")
    fixture = boundary.PreflightTests("test_valid_probe_does_not_authorize_economic_execution")
    fixture.setUp()
    helper = module("existing_receipt_safe_deployer", HERE / "deploy_hub_delta.py")
    saved_gate = sys.modules["paired_research_contract"]
    try:
        root = fixture.root
        stage = root / "integration-stage"; stage.mkdir()
        (root / "00_root_seed").mkdir()
        shutil.copyfile(HERE / "root_pointer.json", root / "00_root_seed/current_root_package.json")
        lock = root / "existing-integration.lock"; lock.touch()
        for row in plan["files"]:
            live, source = root / row["target"], stage / row["source"]
            live.parent.mkdir(parents=True, exist_ok=True); source.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE / "preimage" / row["target"], live)
            shutil.copyfile(HERE / row["source"], source)
        isolated = dict(plan, existing_locks=[str(lock)])
        program = {"program_id": fixture.original["params"]["research_program_id"],
                   "trials": [{"research_identity": {"test": "isolated"}}]}
        def populate(count):
            original = dict(fixture.original, _v8_commit_seq=1)
            rows = [original, fixture.task]
            while len(rows) < count - 1:
                rows.append({"task_id": "ordinary-" + str(len(rows)), "status": "pending",
                             "params": {"research_program_id": program["program_id"]}})
            rows.append({"task_id": "decisive-tail", "status": "completed", "params": {"research_program_id": program["program_id"]}})
            fixture.con.execute("DELETE FROM outbox")
            fixture.con.executemany("INSERT INTO outbox VALUES(?,?,?,1)", [
                (str(root / "14_ledgers/tasks.jsonl"), json.dumps(row), i + 1) for i, row in enumerate(rows)])
            fixture.con.commit()
        def behavior():
            active_gate = module("isolated_installed_gate", root / "10_scripts/paired_research_contract.py")
            sys.modules["paired_research_contract"] = active_gate
            path = root / "10_scripts/research_program_controller.py"
            fn = next(n for n in ast.parse(path.read_bytes()).body if isinstance(n, ast.FunctionDef) and n.name == "canonical_program_rows")
            ns = dict(ROOT=root, sqlite3=sqlite3, time=time, digest=active_gate.digest, json=json)
            exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), "exec"), ns)
            populate(3)
            active_gate.validate_live_preflight_task(fixture.task, root)
            tasks, _ = ns["canonical_program_rows"](program, root)
            assert [t["task_id"] for t in tasks] == [fixture.original["task_id"], "decisive-tail"]
            populate(1002)
            try:
                rows, _ = ns["canonical_program_rows"](program, root)
            except ValueError as error:
                assert str(error) == "program_history_budget_exceeded"
                return {"small_history_and_valid_probe": True, "large_history": "FAIL_CLOSED"}
            assert len(rows) == 1000 and all(t["task_id"] != "decisive-tail" for t in rows)
            return {"small_history_and_valid_probe": True, "large_history": "KNOWN_R1_TRUNCATION_REPRODUCED"}
        before_behavior = behavior()
        dry = helper.apply(root, stage, isolated, "dry-run")
        applied = helper.apply(root, stage, isolated, "apply")
        r2_behavior = behavior()
        assert r2_behavior["large_history"] == "FAIL_CLOSED"
        restored = helper.apply(root, stage, isolated, "restore-before-first-new-seal")
        restored_behavior = behavior()
        assert restored_behavior == before_behavior
        assert all(sha(root / r["target"]) == r["before_sha256"] for r in plan["files"])
        save("isolated-restore.json", {"dry_run": dry, "apply": applied, "restore": restored,
             "before_behavior": before_behavior, "r2_behavior": r2_behavior,
             "restored_behavior": restored_behavior, "exact_r1_bytes_restored": True,
             "helper": identity(HERE / "deploy_hub_delta.py"), "production_effects": False,
             "restored_old_defect_is_not_health": True})
    finally:
        sys.modules["paired_research_contract"] = saved_gate
        fixture.tearDown()
    assert all(sha(Path(r["source"]["path"])) == r["source"]["sha256"] and
               sha(Path(r["copy"]["path"])) == r["copy"]["sha256"] for r in COPIES)
    status = "READY_FOR_MAIN_CAS_INTEGRATION" if regression["pass"] else "PREPARED_WITH_RETAINED_TEST_FAILURE"
    save("manifest.json", {"at": at, "status": status,
         "remote_stage": "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/live-preflight-20260913/hub-integration/r3",
         "root_pointer_basis": "local exact pointer plus 14:26 UTC recorded R1 apply; Main must CAS fresh live pointer",
         "copies": COPIES, "loaded_modules": loaded,
         "files": [identity(p) for p in sorted(HERE.rglob("*")) if p.is_file() and "synthetic-roots" not in p.parts],
         "plan": identity(HERE / "plan.json"), "retained_regression": identity(HERE / "retained59.json"),
         "retained_boundary": identity(HERE / "retained25.json"),
         "supersedes_integration": identity(HERE.parent / "manifest.json"),
         "only_r2_source_delta": "deadline error classification retains runtime_deadline and history_deadline_exhausted",
         "functional_restore": identity(HERE / "isolated-restore.json"),
         "hub_writes": False, "api_restarts": False, "independent_acceptance": False})
    print(json.dumps({"status": status, "tests": regression["tests"], "regression_pass": regression["pass"],
                      "manifest": identity(HERE / "manifest.json")}))


if __name__ == "__main__":
    main()
