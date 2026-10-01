"""Local-only integration suite; never load the real owner gate or spawn work."""

from datetime import datetime, timezone
import difflib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
BASE = HERE.parent
SOURCE = BASE.parent / "fresh-source/09_configs/hermes/scripts/dual_machine_flow.py"
DEPENDENCIES = BASE.parent / "fresh-dependencies/10_scripts"
GATE_SOURCE = DEPENDENCIES / "owner_attention_gate.py"
EVOLUTION_SOURCE = DEPENDENCIES / "evolution_sentinel.py"
BLOCKED = []
PROTECTED = [SOURCE, BASE / "r70_complete_tail.py", BASE / "test_r70_complete_tail.py",
             BASE / "run_offline_tests.py", BASE / "INTEGRATION.md", GATE_SOURCE, EVOLUTION_SOURCE]
before = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in PROTECTED}


def guard(event, args):
    if (event.startswith(("socket.", "subprocess.", "http.client.", "urllib."))
            or event in {"os.system", "os.fork", "os.forkpty", "os.posix_spawn", "os.exec", "pty.spawn",
                         "sqlite3.connect"}):
        BLOCKED.append(event)
        raise PermissionError("offline candidate forbids " + event)
    if event == "import" and args[0].split(".")[0] in {"owner_attention_gate", "dual_machine_flow"}:
        BLOCKED.append("import:" + args[0])
        raise PermissionError("real script/gate import forbidden")
    if event == "open":
        path, mode, flags = args
        if isinstance(path, (str, bytes, os.PathLike)):
            resolved = Path(os.fsdecode(path)).resolve()
            if (resolved.is_relative_to("/opt/quant-fabric")
                    or (resolved.name == "owner_attention_gate.py" and resolved != GATE_SOURCE)):
                BLOCKED.append("open:production_read")
                raise PermissionError("production source/data read forbidden")
            writing = (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
                       or (mode and any(letter in mode for letter in "wa+")))
            if writing and not resolved.is_relative_to(HERE):
                BLOCKED.append("open:out_of_scope_write")
                raise PermissionError("write outside candidate")
    mutation_paths = {"os.remove": 1, "os.rmdir": 1, "os.mkdir": 1, "os.chmod": 1,
                      "os.utime": 1, "os.truncate": 1, "os.rename": 2,
                      "os.link": 2, "os.symlink": 2}
    for path in args[:mutation_paths.get(event, 0)]:
        if isinstance(path, (str, bytes, os.PathLike)):
            if not Path(os.fsdecode(path)).resolve().is_relative_to(HERE):
                BLOCKED.append(event + ":out_of_scope_mutation")
                raise PermissionError("mutation outside candidate")


os.chdir(HERE)
sys.addaudithook(guard)
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
os.environ["R70_OFFLINE_GUARD"] = "active"

import unittest
import test_script_boundary as boundary
import test_gate_contract as gate_contract

spec = importlib.util.spec_from_file_location("frozen_tail_tests", BASE / "test_r70_complete_tail.py")
tail_tests = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tail_tests)
tail_tests.HERE = HERE  # Relocate only synthetic temp fixtures, not frozen source.

suite = unittest.TestSuite([
    unittest.defaultTestLoader.loadTestsFromModule(tail_tests),
    unittest.defaultTestLoader.loadTestsFromModule(boundary),
    unittest.defaultTestLoader.loadTestsFromTestCase(gate_contract.FreshGateContractTests),
])
output = io.StringIO()
result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
expected_probes = ["socket.connect", "socket.__new__", "subprocess.Popen", "os.system",
                   "os.posix_spawn", "os.fork", "open:out_of_scope_write",
                   "import:owner_attention_gate", "import:dual_machine_flow"]
guard_ok = sorted(BLOCKED) == sorted(expected_probes)
after = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in PROTECTED}
unchanged = before == after
success = result.wasSuccessful() and guard_ok and unchanged
run_dir = HERE / ("test-run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ"))
run_dir.mkdir()
report = {
    "status": "OFFLINE_INTEGRATION_SELF_TEST_PASS" if success else "OFFLINE_INTEGRATION_SELF_TEST_FAIL",
    "deployment": False, "production_fixed": False, "independent_acceptance": False,
    "python": sys.version, "tests_run": result.testsRun,
    "failures": len(result.failures), "errors": len(result.errors),
    "guard_exactly_synthetic_probes_only": guard_ok,
    "blocked_events_from_synthetic_probes": BLOCKED,
    "protected_inputs_unchanged": unchanged,
    "protected_inputs_sha256_before": before, "protected_inputs_sha256_after": after,
    "candidate_sha256": {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
                         for name in ("dual_machine_flow.py", "r70_complete_tail.py",
                                      "test_script_boundary.py", "test_gate_contract.py",
                                      "run_isolated_tests.py")},
    "tail_measurements": tail_tests.MEASUREMENTS,
    "script_boundary_measurements": boundary.MEASUREMENTS,
    "fresh_gate_contract_measurements": gate_contract.MEASUREMENTS,
}
with (run_dir / "test-output.txt").open("x") as handle:
    handle.write(output.getvalue())
with (run_dir / "test-report.json").open("x") as handle:
    json.dump(report, handle, indent=2)
    handle.write("\n")
diff = difflib.unified_diff(SOURCE.read_text().splitlines(keepends=True),
                            (HERE / "dual_machine_flow.py").read_text().splitlines(keepends=True),
                            fromfile="fresh-source/09_configs/hermes/scripts/dual_machine_flow.py",
                            tofile="candidate/dual_machine_flow.py")
with (run_dir / "dual_machine_flow.diff").open("x") as handle:
    handle.writelines(diff)
sys.stdout.write(output.getvalue())
print(json.dumps(report, indent=2))
print("Evidence directory:", run_dir)
raise SystemExit(0 if success else 1)
