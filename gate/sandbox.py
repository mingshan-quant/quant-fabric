"""Credential-free test worker and separately owned result supervisor."""
import importlib.util
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path("/tmp/fabric-job")
TREE = ROOT / "tree"
TRUSTED_SCRIPTS = ROOT / "trusted"
SUBJECT_UID = 65534
OUTPUT_LIMIT = 1_000_000


class Result(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.cases = {}

    def addSuccess(self, case):
        super().addSuccess(case)
        self.cases.setdefault(case.id(), "passed")

    def addFailure(self, case, error):
        super().addFailure(case, error)
        self.cases[case.id()] = "failed"

    def addError(self, case, error):
        super().addError(case, error)
        self.cases[case.id()] = "error"

    def addSkip(self, case, reason):
        super().addSkip(case, reason)
        self.cases[case.id()] = "skipped"

    def addExpectedFailure(self, case, error):
        super().addExpectedFailure(case, error)
        self.cases[case.id()] = "expected_failure"

    def addUnexpectedSuccess(self, case):
        super().addUnexpectedSuccess(case)
        self.cases[case.id()] = "unexpected_success"

    def addSubTest(self, case, subtest, error):
        super().addSubTest(case, subtest, error)
        if error is not None:
            self.cases[case.id()] = "error"


def run_worker(suite_path):
    if os.geteuid() != SUBJECT_UID or os.getgroups():
        raise SystemExit("test worker has unexpected credentials")
    path = TREE / suite_path
    if path.resolve() != path or not path.is_file():
        raise SystemExit("test module outside the staged tree")
    name = path.stem
    sys.path[:0] = [str(path.parent), str(TREE), str(TREE / "core/producer"), str(TREE / "core/runner")]
    spec = importlib.util.spec_from_file_location(name, path)
    if not spec or not spec.loader:
        raise SystemExit("invalid test loader")
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    with open(os.devnull, "w") as quiet:
        old_stdout, old_stderr = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = quiet
        try:
            spec.loader.exec_module(loaded)
            suite = unittest.defaultTestLoader.loadTestsFromModule(loaded)
            result = Result()
            suite.run(result)
        finally:
            sys.stdout, sys.stderr = old_stdout, old_stderr
    if result.testsRun == 0 or len(result.cases) != result.testsRun:
        raise SystemExit("test suite did not produce one outcome per executed case")
    print(json.dumps(result.cases, sort_keys=True))


def no_workers_left():
    uid = str(SUBJECT_UID)
    for process in Path("/proc").iterdir():
        if not process.name.isascii() or not process.name.isdecimal():
            continue
        try:
            identity = (process / "status").read_text().splitlines()
        except FileNotFoundError:
            continue
        for line in identity:
            if line.startswith("Uid:") and line.split()[1] == uid:
                raise ValueError("isolated test left a process running")


def supervisor():
    if os.geteuid() != 0 or Path(__file__).resolve() != TRUSTED_SCRIPTS / "sandbox.py":
        raise SystemExit("isolated supervisor must run from its root-owned directory")
    routes = Path("/proc/net/route").read_text().splitlines()[1:]
    if any(line.split()[1] == "00000000" for line in routes):
        raise SystemExit("isolated test must have no default network route")
    request = json.loads((TRUSTED_SCRIPTS / "request.json").read_bytes())
    suites = request["suites"]
    if not 1 <= len(suites) <= 40 or len(set(suites)) != len(suites):
        raise ValueError("invalid isolated suite selection")
    result = {}
    started = time.monotonic()
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/nonexistent", "TMPDIR": "/tmp"}
    for suite in suites:
        with tempfile.TemporaryFile() as output:
            with subprocess.Popen(
                    [sys.executable, "-I", "-B", str(TRUSTED_SCRIPTS / "sandbox.py"), "worker", suite],
                    cwd=TREE, env=env, stdout=output, stderr=subprocess.DEVNULL, close_fds=True,
                    start_new_session=True, user=SUBJECT_UID, group=SUBJECT_UID, extra_groups=[], umask=0o077) as worker:
                try:
                    worker.wait(timeout=35)
                except subprocess.TimeoutExpired:
                    # The container-wide deadline terminates stuck descendants too.
                    sys.stderr.write("isolated suite timeout\n")
                    os._exit(4)
            no_workers_left()
            if worker.returncode:
                raise ValueError(f"required test suite did not complete: {suite}")
            output.seek(0)
            data = output.read(OUTPUT_LIMIT + 1)
            if len(data) > OUTPUT_LIMIT:
                raise ValueError("isolated suite result exceeded its bound")
            result[suite] = json.loads(data)
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    print(json.dumps({"cases": result, "resources": {
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "cpu_seconds": round(usage.ru_utime + usage.ru_stime, 3),
        "max_rss_kib": usage.ru_maxrss,
    }}, sort_keys=True))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "worker":
        run_worker(sys.argv[2])
    elif len(sys.argv) == 1:
        supervisor()
    else:
        raise SystemExit(2)
