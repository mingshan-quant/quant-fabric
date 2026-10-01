"""Portable offline runner; immutable inputs and fresh, separate result files."""
from __future__ import annotations

import datetime
import hashlib
import importlib.machinery
import io
import json
import os
from pathlib import Path
import sys
import sysconfig
import unittest

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
PRODUCTION = Path("/opt/quant-fabric")
FROZEN_FILES = (
    "run_offline.py", "test_serialization.py", "test-output.txt",
    "offline-test-receipt.json", "baseline-vs-candidate.json", "serialization.patch",
    "source-capture.json", "capture_sources.py", "candidate/hub_canonical_accept.py",
    "preimage/hub_canonical_accept.py", "preimage/canonical_delivery_registry.py",
    "preimage/active_root_contract.py", "HANDOFF.md",
)


def runtime_paths():
    """Interpreter-configured library directories, never the whole prefix/sys.path."""
    paths = sysconfig.get_paths()
    roots = {Path(paths[name]).resolve() for name in ("stdlib", "platstdlib", "purelib", "platlib")
             if paths.get(name)}
    if getattr(sys, "_stdlib_dir", None):
        roots.add(Path(sys._stdlib_dir).resolve())
    roots = {path for path in roots if path.is_dir()}
    expected_zip = "python%d%d.zip" % sys.version_info[:2]
    archives = {Path(entry).resolve() for entry in sys.path if entry
                and Path(entry).name == expected_zip
                and any(Path(entry).resolve().parent == root.parent for root in roots)}
    return tuple(sorted(roots)), tuple(sorted(archives))


def canonical_path(value, dir_fd=None):
    path = Path(os.fsdecode(value))
    if not path.is_absolute() and dir_fd not in (None, -1):
        if sys.platform.startswith("linux"):
            parent = os.readlink("/proc/self/fd/%d" % dir_fd)
        elif sys.platform == "darwin":
            import fcntl
            parent = os.fsdecode(fcntl.fcntl(dir_fd, 50, b"\0" * 1024).split(b"\0", 1)[0])
        else:
            raise PermissionError("unsupported_dir_fd_resolution")
        path = Path(parent) / path
    return path.resolve()


class ReadPolicy:
    def __init__(self, base, roots, archives=(), production=PRODUCTION, immutable=()):
        self.base = Path(base).resolve()
        self.production = Path(production).resolve()
        self.fixture = self.base / ".tmp"
        self.roots = tuple(Path(path).resolve() for path in roots)
        self.archives = frozenset(Path(path).resolve() for path in archives)
        self.immutable = frozenset(Path(path).resolve() for path in immutable)
        self.suffixes = tuple(importlib.machinery.SOURCE_SUFFIXES
                              + importlib.machinery.BYTECODE_SUFFIXES
                              + importlib.machinery.EXTENSION_SUFFIXES)
        if self.base.is_relative_to(self.production):
            raise ValueError("run copied fixtures outside production, for example under /tmp")
        if any(path == self.production or path == Path("/") for path in self.roots):
            raise ValueError("runtime roots must be library directories, not broad prefixes")

    def runtime_file(self, path):
        return path in self.archives or (
            str(path).endswith(self.suffixes)
            and any(path.is_relative_to(root) for root in self.roots))

    def open_reason(self, path, mode=None, flags=0):
        path = canonical_path(path)
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
            isinstance(flags, int) and bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT
                                                    | os.O_TRUNC | os.O_APPEND)))
        if path.name == "canonical_delivery_acceptance.key" and not path.is_relative_to(self.fixture):
            return "non_fixture_key_access"
        if writing:
            if path in self.immutable:
                return "frozen_input_write"
            return None if path.is_relative_to(self.base) else "write_outside_serialization_scope"
        if path.is_relative_to(self.base):
            return None
        if self.runtime_file(path):
            return None
        return "production_path_access" if path.is_relative_to(self.production) else "untrusted_read"

    def mutation_reason(self, path, dir_fd=None):
        path = canonical_path(path, dir_fd)
        if path in self.immutable:
            return "frozen_input_mutation"
        return None if path.is_relative_to(self.base) else "mutation_outside_serialization_scope"


def fingerprints():
    return {name: {"sha256": hashlib.sha256((BASE / name).read_bytes()).hexdigest(),
                   "bytes": (BASE / name).stat().st_size} for name in FROZEN_FILES}


def main():
    roots, archives = runtime_paths()
    policy = ReadPolicy(BASE, roots, archives, immutable=(BASE / name for name in FROZEN_FILES))
    before = fingerprints()
    started = datetime.datetime.now(datetime.timezone.utc)
    output = BASE / "portability-results" / (started.strftime("%Y%m%dT%H%M%S.%fZ") + "-%d" % os.getpid())
    output.mkdir(parents=True, exist_ok=False)
    audit = {"blocked_operations": [], "fixture_key_reads": 0, "runtime_read_paths": []}

    def confined(event, args):
        reason = None
        if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
            reason = policy.open_reason(args[0], args[1], args[2])
            path = canonical_path(args[0])
            if not reason and policy.runtime_file(path) and not path.is_relative_to(BASE):
                if str(path) not in audit["runtime_read_paths"]:
                    audit["runtime_read_paths"].append(str(path))
            if not reason and path.name == "canonical_delivery_acceptance.key":
                if not (args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)):
                    audit["fixture_key_reads"] += 1
        elif event in {"socket.connect", "subprocess.Popen", "os.system"}:
            reason = "network_or_process_launch"
        elif event in {"os.mkdir", "os.remove", "os.rmdir", "os.chmod"}:
            fd_index = 2 if event in {"os.mkdir", "os.chmod"} else 1
            reason = policy.mutation_reason(args[0], args[fd_index] if len(args) > fd_index else None)
        elif event == "os.rename":
            reason = (policy.mutation_reason(args[0], args[2])
                      or policy.mutation_reason(args[1], args[3]))
        if reason:
            audit["blocked_operations"].append({"event": event, "reason": reason})
            raise PermissionError(reason)

    sys.addaudithook(confined)
    sys.path.insert(0, str(BASE))
    sys.modules["run_offline_linux"] = sys.modules[__name__]
    import test_serialization
    import test_portability

    results = {}
    for name, case in (("serialization", test_serialization.SerializationTests),
                       ("portability", test_portability.PortabilityTests)):
        stream = io.StringIO()
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(case))
        with (output / (name + "-output.txt")).open("x") as handle:
            handle.write(stream.getvalue())
        print(stream.getvalue(), end="")
        results[name] = {"tests_run": result.testsRun, "failures": len(result.failures),
                         "errors": len(result.errors), "successful": result.wasSuccessful()}

    after = fingerprints()
    unchanged = before == after
    successful = all(item["successful"] for item in results.values()) and unchanged and not audit["blocked_operations"]
    receipt = {
        "started_at": started.isoformat(), "finished_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "status": "OFFLINE_TESTS_PASSED" if successful else "OFFLINE_TESTS_FAILED",
        "platform": sys.platform, "python_version": sys.version,
        "python_executable": sys.executable, "runtime_roots": [str(p) for p in roots],
        "runtime_archives": [str(p) for p in archives], "results": results, "audit": audit,
        "frozen_inputs_unchanged": unchanged, "frozen_inputs_before": before, "frozen_inputs_after": after,
        "production_writes": False, "real_key_read": False, "signer_main_executed": False,
        "acceptance_criteria_changed": False, "verifier_changed": False,
        "qualified_independent_review": "PENDING_MAIN",
        "new_files": {name: hashlib.sha256((BASE / name).read_bytes()).hexdigest()
                      for name in ("run_offline_linux.py", "test_portability.py")},
    }
    with (output / "receipt.json").open("x") as handle:
        json.dump(receipt, handle, indent=2)
        handle.write("\n")
    print(json.dumps({"status": receipt["status"], "results": results,
                      "frozen_inputs_unchanged": unchanged, "receipt": str(output / "receipt.json")}, indent=2))
    return 0 if successful else 1


if __name__ == "__main__":
    raise SystemExit(main())
