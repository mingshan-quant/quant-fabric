"""Narrow recovery-delta review. Only local review fixtures are writable.
The real recovery functions and pinned maintenance AST execute with fake service,
lock, anchor and replay endpoints. No Hub, subprocess, service or network call.
"""
import ast
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
R9 = HERE.parents[1]
SOURCE = R9 / "run_versioned_probe_r9.py"
EXPECTED = "10781696d638f3e3d053ab2d102cf384d16b783b904992305bdcad209f8ec717"
assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == EXPECTED
assert hashlib.sha256((R9 / "run_versioned_probe_r9.before-recovery-fix.py").read_bytes()).hexdigest() == (
    "94856eacc9cf95ed6f3d84184ae5dbd45a2eadac3a3663e22608c5a8e2732764")
tmp = Path(tempfile.mkdtemp(prefix="fixtures-", dir=HERE))
tempfile.tempdir = str(tmp)


def local_only(event, args):
    if event.startswith("socket.") or event in {
            "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.fork", "os.forkpty"}:
        raise AssertionError("forbidden external action: " + event)
    paths = []
    if event == "open":
        path, mode, flags = args
        if (mode and any(c in mode for c in "wax+")) or flags & (
                os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            paths = [path]
    elif event in {"os.mkdir", "os.remove", "os.rmdir", "os.chmod", "os.utime", "os.chown"}:
        paths = [args[0]]
    elif event in {"os.rename", "os.link", "os.symlink"}:
        paths = args[:2]
    for path in paths:
        if event in {"os.remove", "os.rmdir"} and not Path(path).is_absolute() and args[1] >= 0:
            parent_stat = os.fstat(args[1])
            if any(p.is_dir() and os.path.samestat(p.stat(), parent_stat)
                   for p in [HERE, *HERE.rglob("*")]):
                continue
        if not isinstance(path, int) and not Path(path).resolve().is_relative_to(HERE):
            raise AssertionError("write outside review: " + str(path))


sys.addaudithook(local_only)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


probe = load("independent_recovery_probe", SOURCE)
provided = load("provided_recovery_tests", R9 / "test_versioned_probe_recovery.py")
provided_output = io.StringIO()
provided_result = unittest.TextTestRunner(stream=provided_output, verbosity=2).run(
    unittest.defaultTestLoader.loadTestsFromModule(provided))
assert provided_result.wasSuccessful(), provided_output.getvalue()
tree = ast.parse(SOURCE.read_bytes())
main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
selected = [n for n in main.body if n.lineno == 156 or 160 <= n.lineno <= 205]
assert [n.lineno for n in selected] == [156, 160, 205]
function = ast.FunctionDef(name="exercise", args=ast.arguments(
    posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]),
    body=selected, decorator_list=[])
control_code = compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])),
                       str(SOURCE), "exec")


def scenario(mode):
    root = tmp / mode
    root.mkdir()
    out = root / "out"
    out.mkdir()
    original = root / "protected.py"
    original.write_bytes(b"protected")
    source = root / "captured.py"
    source.write_bytes(b"captured")
    protected = {str(original): probe.sha(original)}
    events, held = [], {"outer": False}
    units = ["cron", "daemon", "api", "tls"]
    calls = []
    if mode == "restoration_receipt_failure":
        (out / "restoration.json").mkdir()
    if mode == "summary_receipt_failure":
        (out / "summary.json").mkdir()

    def systemctl(action, *args, **kwargs):
        calls.append([action, *args])
        events.append(action + (":" + args[0] if action == "show" else ""))
        if action == "stop":
            return ""
        if action == "start":
            if mode == "start_failure":
                raise subprocess.CalledProcessError(1, ["systemctl", "start"], stderr="unit failed")
            if mode in {"start_timeout", "timeout_but_healthy"}:
                raise subprocess.TimeoutExpired(["systemctl", "start"], 90)
            return ""
        if (mode == "first_read_failure" and args[0] == units[0]) or (
                mode == "last_read_failure" and args[0] == units[-1]):
            raise subprocess.CalledProcessError(1, ["systemctl", "show"], stderr="read failed")
        if mode in {"start_failure", "start_timeout"} and args[0] != "api":
            return "ActiveState=inactive\nMainPID=0\n"
        if mode == "malformed_pid" and args[0] == "daemon":
            return "ActiveState=active\nMainPID=invalid\n"
        return "ActiveState=active\nSubState=running\nMainPID=123\n"

    @contextmanager
    def locks(paths):
        outer = paths == [root / "outer.lock"]
        if outer:
            held["outer"] = True
        events.append("outer-enter" if outer else "inner-enter")
        try:
            yield lambda: None
        finally:
            events.append("outer-release" if outer else "inner-release")
            if outer:
                held["outer"] = False

    @contextmanager
    def anchor(root):
        yield

    def run(*args, **kwargs):
        events.append("replay")
        if mode == "changed_identity":
            original.write_bytes(b"changed")
        if mode == "missing_identity":
            original.unlink()
        return SimpleNamespace(returncode=1 if mode == "replay_failure" else 0,
            stdout=b'{"status":"READ_ONLY_HISTORICAL_REPLAY"}', stderr=b"diagnostic")

    original_save = probe.save

    def observed_save(path, value):
        events.append("save:" + path.name)
        if path.name in {"restoration.json", "summary.json"}:
            assert held["outer"], "receipt attempted after outer lock release"
        return original_save(path, value)

    helper = SimpleNamespace(UNITS=units, LOCKS=[root / "outer.lock"], systemctl=systemctl,
        services=lambda: {u: {"ActiveState": "inactive", "MainPID": "0"} for u in units},
        active_tasks=lambda: [], consumers=lambda names: [])
    env = dict(probe.__dict__)
    env.update(H=helper, G=SimpleNamespace(existing_locks=locks, canonical_read_anchor=anchor),
        ROOT=root, OUT=out, consumers=set(), protected=protected,
        protected_paths=[original], command=["NOT_EXECUTED_REPLAY"],
        subprocess=SimpleNamespace(run=run, DEVNULL=-3),
        captured=root, spec={"sources": [{"path": source.name}]}, save=observed_save)
    stdout, stderr = io.StringIO(), io.StringIO()
    with patch.object(probe, "save", observed_save), redirect_stdout(stdout), redirect_stderr(stderr):
        exec(control_code, env)
        returned = env["exercise"]()
    summary = json.loads(stdout.getvalue())
    assert [row[1] for row in calls if row[0] == "show"] == units
    assert sum(row[0] == "start" for row in calls) == 1
    assert events.count("replay") == 1
    assert events.index("save:restoration.json") < events.index("save:summary.json") < events.index("outer-release")
    expected_status = {
        "healthy": "REPLAY_QUALIFIED_NOT_DEPLOYED",
        "timeout_but_healthy": "REPLAY_QUALIFIED_NOT_DEPLOYED",
        "replay_failure": "REPLAY_FAILED_BASELINE_RESTORED",
        "summary_receipt_failure": "REPLAY_QUALIFIED_NOT_DEPLOYED",
    }.get(mode, "RECOVERY_REQUIRED")
    assert summary["status"] == expected_status
    assert returned == (0 if mode in {"healthy", "timeout_but_healthy"} else 1)
    if mode in {"first_read_failure", "last_read_failure"}:
        assert sum(v["ActiveState"] == "UNKNOWN" for v in summary["restoration"]["services"].values()) == 1
    if mode in {"restoration_receipt_failure", "summary_receipt_failure"}:
        fallback = json.loads(stderr.getvalue())
        assert fallback["error"]["type"] in {"IsADirectoryError", "FileExistsError"}
    else:
        assert not stderr.getvalue()
    return {"mode": mode, "returncode": returned, "status": summary["status"],
            "restoration_status": summary["restoration"]["status"],
            "restoration_errors": summary["restoration"]["restoration_errors"],
            "services": summary["restoration"]["services"],
            "protected_unchanged": summary["production_bytes_unchanged"],
            "events": events, "stderr_fallback": stderr.getvalue(),
            "summary_exists_as_file": (out / "summary.json").is_file()}


modes = ("healthy", "start_failure", "start_timeout", "timeout_but_healthy",
         "first_read_failure", "last_read_failure", "malformed_pid",
         "changed_identity", "missing_identity", "restoration_receipt_failure",
         "summary_receipt_failure", "replay_failure")
results = [scenario(mode) for mode in modes]

# Execute exactly the new runtime-manifest construction with synthetic preloaded
# modules and real local file identities; this is not a Hub import-closure claim.
venv = tmp / "site-packages"
venv.mkdir()
package = venv / "preloaded.py"
package.write_bytes(b"preloaded = True\n")
other = tmp / "stdlib.py"
other.write_bytes(b"stdlib = True\n")
lookalike = tmp / "site-packages-other"
lookalike.mkdir()
lookalike_file = lookalike / "outside.py"
lookalike_file.write_bytes(b"outside = True\n")
runtime_saved, identities = {}, []

def identity(path):
    identities.append(str(path))
    return {"path": str(Path(path).resolve()), "sha256": probe.sha(Path(path))}

runtime_nodes = [n for n in main.body if 145 <= n.lineno <= 151]
runtime_env = {"R": SimpleNamespace(runtime_header=lambda: {"dependency_paths": [str(venv)]},
                                  file_identity=identity),
               "Path": Path, "sys": SimpleNamespace(modules={
                   "preloaded": SimpleNamespace(__file__=str(package)),
                   "stdlib": SimpleNamespace(__file__=str(other)),
                   "builtin": SimpleNamespace(),
                   "namespace": SimpleNamespace(__file__=None),
                   "lookalike": SimpleNamespace(__file__=str(lookalike_file))}),
               "save": lambda path, value: runtime_saved.update(value),
               "runtime": tmp / "mock-runtime.json"}
exec(compile(ast.Module(body=runtime_nodes, type_ignores=[]), str(SOURCE), "exec"), runtime_env)
assert set(runtime_saved["modules"]) == {"preloaded"}
assert identities == [str(package)]
assert runtime_saved["modules"]["preloaded"]["sha256"] == probe.sha(package)
assert probe.sha(SOURCE) == EXPECTED

print(json.dumps({"source_sha256": EXPECTED, "provided_tests_run": provided_result.testsRun,
    "provided_tests_success": provided_result.wasSuccessful(),
    "provided_output": provided_output.getvalue(), "maintenance_scenarios": results,
    "runtime_manifest": {"status": "PASS", "included": list(runtime_saved["modules"]),
                         "scope": "PRELOADED_ONLY_SYNTHETIC"},
    "known_finding": "summary write failure returns 1 but stdout still says REPLAY_QUALIFIED_NOT_DEPLOYED",
    "external_calls": 0, "production_actions": 0, "Linux_real_replay": "NOT_RUN"},
    ensure_ascii=True, indent=2))
