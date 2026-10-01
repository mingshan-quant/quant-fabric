"""Record offline results and enforce filesystem/network isolation for fixtures."""
import datetime
import difflib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import test_serialization as tests

audit = {"blocked_operations": [], "fixture_key_reads": 0}


def confined(event, args):
    reason = None
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        path = Path(os.fsdecode(args[0])).absolute()
        mode, flags = args[1], args[2]
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
            isinstance(flags, int) and bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)))
        if str(path).startswith("/opt/quant-fabric"):
            reason = "production_path_access"
        elif path.name == "canonical_delivery_acceptance.key":
            if not path.is_relative_to(BASE / ".tmp"):
                reason = "non_fixture_key_access"
            elif not writing:
                audit["fixture_key_reads"] += 1
        if writing and not path.is_relative_to(BASE):
            reason = "write_outside_serialization_scope"
    elif event in {"socket.connect", "subprocess.Popen", "os.system"}:
        reason = "network_or_process_launch"
    elif event in {"os.mkdir", "os.remove", "os.rmdir", "os.chmod", "os.rename"}:
        for arg in args[:2] if event == "os.rename" else args[:1]:
            if isinstance(arg, (str, bytes, os.PathLike)):
                path = Path(os.fsdecode(arg))
                if path.is_absolute() and not path.is_relative_to(BASE):
                    reason = "mutation_outside_serialization_scope"
    if reason:
        audit["blocked_operations"].append({"event": event, "reason": reason})
        raise PermissionError(reason)


sys.addaudithook(confined)
started = datetime.datetime.now(datetime.timezone.utc).isoformat()
stream = io.StringIO()
suite = unittest.defaultTestLoader.loadTestsFromTestCase(tests.SerializationTests)
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
(BASE / "test-output.txt").write_text(stream.getvalue())
print(stream.getvalue(), end="")

probe = tests.SerializationTests("test_03_baseline_legacy_failure_exact")
try:
    probe.setUp()
    baseline = probe.build(baseline=True)
    old_errors = probe.registry.acceptance_contract_errors(baseline)
    old_event = probe.consume(baseline)
    candidate = probe.build()
    new_errors = probe.registry.acceptance_contract_errors(candidate)
    new_event = probe.consume(candidate)
    evidence = {
        "fixture_only": True, "real_acceptance": False,
        "production_signer_main_invocations": 0,
        "payload_generation": "Actual source AST payload construction only; no signer main",
        "hmac": "Test harness only; synthetic temporary file key",
        "verifier": "Unmodified captured registry validation and consumer functions",
        "baseline": {"optional_field_present": tests.FIELD in baseline,
            "optional_field_value": baseline.get(tests.FIELD), "validation_errors": old_errors,
            "synthetic_event_type": old_event["event_type"]},
        "candidate": {"optional_field_present": tests.FIELD in candidate,
            "validation_errors": new_errors, "synthetic_event_type": new_event["event_type"]},
        "required_null": {},
    }
    required = probe.build(required=True, mutation=None)
    evidence["required_null"] = {"optional_field_present": tests.FIELD in required,
        "optional_field_value": required[tests.FIELD],
        "validation_errors": probe.registry.acceptance_contract_errors(required)}
    (BASE / "baseline-vs-candidate.json").write_text(json.dumps(evidence, indent=2) + "\n")
finally:
    probe.doCleanups()

old = (BASE / "preimage/hub_canonical_accept.py").read_text()
new = (BASE / "candidate/hub_canonical_accept.py").read_text()
diff = "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
    fromfile="a/10_scripts/hub_canonical_accept.py", tofile="b/10_scripts/hub_canonical_accept.py"))
(BASE / "serialization.patch").write_text(diff)
files = ["source-capture.json", "preimage/hub_canonical_accept.py",
    "preimage/canonical_delivery_registry.py", "preimage/active_root_contract.py",
    "candidate/hub_canonical_accept.py", "serialization.patch", "test_serialization.py",
    "run_offline.py", "capture_sources.py", "test-output.txt", "baseline-vs-candidate.json"]
receipt = {
    "started_at": started, "finished_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "status": "OFFLINE_TESTS_PASSED" if result.wasSuccessful() else "OFFLINE_TESTS_FAILED",
    "tests_run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
    "audit": audit, "production_writes": False, "real_key_read": False,
    "signer_main_executed": False, "acceptance_criteria_changed": False,
    "verifier_changed": False, "qualified_independent_review": "PENDING_MAIN",
    "files": {name: {"sha256": hashlib.sha256((BASE / name).read_bytes()).hexdigest(),
                     "bytes": (BASE / name).stat().st_size} for name in files},
}
(BASE / "offline-test-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
print(json.dumps(receipt, indent=2))
raise SystemExit(0 if result.wasSuccessful() and not audit["blocked_operations"] else 1)
