"""Run only this sidecar's synthetic tests, with network/process audit guards."""

import hashlib
import io
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone


HERE = Path(__file__).resolve().parent
BLOCKED_EVENTS = []


def guard(event, args):
    if (event.startswith(("socket.", "subprocess.", "http.client.", "urllib."))
            or event in {"os.system", "os.fork", "os.forkpty", "os.posix_spawn",
                         "os.exec", "pty.spawn"}):
        BLOCKED_EVENTS.append(event)
        raise PermissionError("offline sidecar forbids " + event)
    if event == "import" and args[0].split(".")[0] in {
        "owner_attention_gate", "dual_machine_flow",
    }:
        BLOCKED_EVENTS.append("import:" + args[0])
        raise PermissionError("production module import forbidden")
    if event == "open":
        path, mode, flags = args
        writing = (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
                   or (mode and any(letter in mode for letter in "wa+")))
        if writing and isinstance(path, (str, bytes, os.PathLike)):
            if not Path(os.fsdecode(path)).resolve().is_relative_to(HERE):
                BLOCKED_EVENTS.append("open:out_of_scope_write")
                raise PermissionError("write outside reliability directory")


sys.addaudithook(guard)
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
os.environ["R70_OFFLINE_GUARD"] = "active"

import unittest
import test_r70_complete_tail as tests


output = io.StringIO()
suite = unittest.defaultTestLoader.loadTestsFromModule(tests)
result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
expected_probes = [
    "socket.connect", "socket.__new__", "subprocess.Popen", "os.system",
    "os.posix_spawn", "os.fork", "open:out_of_scope_write",
    "import:owner_attention_gate", "import:dual_machine_flow",
]
guard_ok = sorted(BLOCKED_EVENTS) == sorted(expected_probes)
success = result.wasSuccessful() and guard_ok
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
run_dir = HERE / ("test-run-" + stamp)
run_dir.mkdir()
report = {
    "status": "OFFLINE_SELF_TEST_PASS" if success else "OFFLINE_SELF_TEST_FAIL",
    "independent_acceptance": False, "production_fixed": False,
    "python": sys.version, "tests_run": result.testsRun,
    "failures": len(result.failures), "errors": len(result.errors),
    "guard_exactly_synthetic_probes_only": guard_ok,
    "blocked_events_from_synthetic_guard_probes": BLOCKED_EVENTS,
    "measurements": tests.MEASUREMENTS,
    "artifacts_sha256": {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
                         for name in ("r70_complete_tail.py", "test_r70_complete_tail.py",
                                      "run_offline_tests.py")},
}
with (run_dir / "test-output.txt").open("x") as handle:
    handle.write(output.getvalue())
with (run_dir / "test-report.json").open("x") as handle:
    json.dump(report, handle, indent=2)
    handle.write("\n")
sys.stdout.write(output.getvalue())
print(json.dumps(report, indent=2))
print("Evidence directory:", run_dir)
raise SystemExit(0 if success else 1)
