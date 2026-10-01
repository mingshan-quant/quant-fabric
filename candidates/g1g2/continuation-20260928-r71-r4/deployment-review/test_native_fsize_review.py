#!/usr/bin/env python3
"""Independent local subprocess regressions; never invokes Hermes or a service."""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

sys.dont_write_bytecode = True
REVIEW = Path(__file__).resolve().parent
R4 = REVIEW.parent
TOOLS = {
    "old": R4.parent / "continuation-20260928-r71-r3/native-run/native_run.py",
    "new": R4 / "native-run/native_run.py",
}
PINS = {
    "old": "b13c33e5589d8d5061b83a7e38373e3674020ae31e66de0e386af660b253baa1",
    "new": "7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975",
}
MIB = 1024 * 1024
CAPTURE = 8 * MIB
INITIAL_SIZE = 9 * MIB
APPEND = b"R" * 4096


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def json_file(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")


def emit(kind, **fields):
    print(json.dumps(dict(type=kind, session_id="review-synthetic-session", **fields)), flush=True)


def fixture_child(mode, destination):
    emit("system", fixture_only=True,
         fsize=list(resource.getrlimit(resource.RLIMIT_FSIZE)),
         address_space=list(resource.getrlimit(resource.RLIMIT_AS)))
    if mode == "append":
        try:
            with open(destination, "ab", buffering=0) as stream:
                assert stream.write(APPEND) == len(APPEND)
                os.fsync(stream.fileno())
        except OSError as exc:
            emit("result", is_error=True, status="error", error_errno=exc.errno,
                 artifact_bytes=os.stat(destination).st_size)
            return 23
        emit("result", is_error=False, status="completed", artifact_bytes=os.stat(destination).st_size)
        return 0
    if mode == "flood":
        line = (json.dumps({"type": "assistant", "delta": "x" * 4096}) + "\n").encode()
        for _ in range(4096):
            os.write(1, line)
            os.write(2, b"e" * 4096 + b"\n")
        return 0
    if mode == "native-fail":
        os.write(2, b"synthetic native failure, no external operation\n")
        emit("result", is_error=True, status="error", error="fixture_native_failure")
        return 37
    if mode == "native-signal":
        os.kill(os.getpid(), signal.SIGTERM)
        raise AssertionError("SIGTERM did not terminate fixture")
    raise ValueError("unknown fixture mode")


def main(output):
    output = Path(output)
    if not output.is_absolute() or output.parent.resolve() != REVIEW or output.exists():
        raise ValueError("new output directory must be directly within deployment-review")
    for version, path in TOOLS.items():
        assert digest(path) == PINS[version], "tool changed: " + version
    parent_fsize = resource.getrlimit(resource.RLIMIT_FSIZE)
    assert parent_fsize[1] == resource.RLIM_INFINITY or parent_fsize[1] >= 16 * MIB
    output.mkdir(mode=0o700)
    commands, checks = [], []

    def run(label, version, mode, inherited=(12 * MIB, 16 * MIB),
            state=None, binding=None, attempt="attempt-1", auth=True):
        directory = output / label
        directory.mkdir(mode=0o700)
        artifact = directory / "synthetic-native-artifact.bin"
        if mode == "append":
            with artifact.open("xb") as stream:
                stream.write(b"SYNTHETIC_REVIEW_ONLY\n")
                stream.truncate(INITIAL_SIZE)
                stream.flush()
                os.fsync(stream.fileno())
        state = state or directory / "state"
        binding = binding or label
        argv = [sys.executable, "-I", "-B", str(TOOLS[version]), "run",
                "--state-dir", str(state), "--task-id", "synthetic-review-only",
                "--source-id", "no-model-no-hub", "--run-id", binding,
                "--attempt-id", attempt, "--max-bytes", str(CAPTURE),
                "--timeout", "8", "--grace", "0.2", "--memory-mib", "4096"]
        if auth:
            argv += ["--authorization-ref", "synthetic-test-only-" + binding]
        argv += ["--", sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                 "--fixture-child", mode, str(artifact)]

        def limits():
            resource.setrlimit(resource.RLIMIT_FSIZE, inherited)

        started = time.monotonic()
        result = subprocess.run(argv, capture_output=True, timeout=20, check=False,
                                preexec_fn=limits,
                                env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent",
                                     "PYTHONDONTWRITEBYTECODE": "1"})
        (directory / "wrapper.stdout").write_bytes(result.stdout)
        (directory / "wrapper.stderr").write_bytes(result.stderr)
        command = dict(label=label, version=version, argv=argv, exit_code=result.returncode,
                       elapsed_seconds=time.monotonic() - started, inherited_fsize=list(inherited),
                       stdout_sha256=hashlib.sha256(result.stdout).hexdigest(),
                       stderr_sha256=hashlib.sha256(result.stderr).hexdigest())
        json_file(directory / "command.json", command)
        commands.append(command)
        record = dict(command=command, artifact=artifact, state=state, binding=binding)
        if result.stdout:
            reply = json.loads(result.stdout)
            receipt_path = Path(reply["receipt"])
            assert output in receipt_path.parents
            receipt = json.loads(receipt_path.read_bytes())
            manifest = json.loads((receipt_path.parent / "manifest.json").read_bytes())
            summary = json.loads((receipt_path.parent / "summary.json").read_bytes())
            raw = (receipt_path.parent / "stdout.raw").read_bytes()
            initial_event = json.loads(raw.splitlines()[0])
            assert initial_event["fixture_only"] is True
            assert receipt["authority"] == "capture_only_not_acceptance"
            assert receipt["execution"] == reply["execution"]
            assert manifest["input"]["argv_sha256"] == hashlib.sha256(
                (json.dumps(argv[argv.index("--") + 1:], sort_keys=True, separators=(",", ":"),
                            ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")).hexdigest()
            for name in ("stdout", "stderr"):
                path = receipt_path.parent / (name + ".raw")
                assert path.stat().st_size == receipt["raw"][name]["bytes"]
                assert digest(path) == receipt["raw"][name]["sha256"]
            assert sum(row["bytes"] for row in receipt["raw"].values()) <= CAPTURE
            resources = manifest["child_resources"]
            if version == "new":
                assert resources["native_file_size_limit"] == "inherited"
                assert resources["captured_stream_bytes"] == CAPTURE and "per_file_bytes" not in resources
                assert initial_event["fsize"] == list(inherited)
            else:
                assert resources["per_file_bytes"] == CAPTURE
                assert initial_event["fsize"] == [CAPTURE, CAPTURE]
            record.update(receipt=receipt, manifest=manifest, summary=summary, event=initial_event)
        return record

    def check_append(label, version, inherited, expected):
        row = run(label, version, "append", inherited)
        assert row["command"]["exit_code"] == expected
        execution = row["receipt"]["execution"]
        assert execution["native_exit_code"] == expected and execution["reason"] == "exited"
        assert row["receipt"]["result_available"] is True
        should_grow = expected == 0
        assert row["artifact"].stat().st_size == INITIAL_SIZE + (len(APPEND) if should_grow else 0)
        result_path = Path(json.loads((output / label / "wrapper.stdout").read_bytes())["receipt"]).parent / "result.jsonl"
        result = json.loads(result_path.read_bytes())
        assert result["is_error"] is not should_grow
        if not should_grow:
            assert result["error_errno"] == errno.EFBIG
        checks.append(dict(case=label, passed=True, wrapper_exit=expected, native_exit=expected,
                           existing_native_bytes=INITIAL_SIZE, final_native_bytes=row["artifact"].stat().st_size,
                           native_fsize=row["event"]["fsize"]))
        return row

    try:
        check_append("old-existing-over-8m", "old", (12 * MIB, 16 * MIB), 23)
        success = check_append("new-existing-over-8m", "new", (12 * MIB, 16 * MIB), 0)
        check_append("new-inherited-lower-limit", "new", (6 * MIB, 10 * MIB), 23)
        for version in ("old", "new"):
            row = run(version + "-output-flood", version, "flood")
            execution = row["receipt"]["execution"]
            assert execution["reason"] == "output_limit" and execution["raw_complete"] is False
            assert row["receipt"]["result_available"] is False and row["command"]["exit_code"] != 0
            size = sum(item["bytes"] for item in row["receipt"]["raw"].values())
            assert size == CAPTURE
            checks.append(dict(case=version + "-output-flood", passed=True, captured_bytes=size,
                               wrapper_exit=row["command"]["exit_code"], native_exit=execution["native_exit_code"],
                               reason=execution["reason"], raw_complete=execution["raw_complete"]))
        row = run("new-native-fail", "new", "native-fail")
        assert row["command"]["exit_code"] == row["receipt"]["execution"]["native_exit_code"] == 37
        assert row["receipt"]["result_available"] is True
        assert row["summary"]["native_result_flags"]["is_error"] is True
        assert row["summary"]["native_result_flags"]["status"] == "error"
        checks.append(dict(case="new-native-fail", passed=True, wrapper_exit=37, native_exit=37,
                           result_available=True, native_is_error=True))
        row = run("new-native-signal", "new", "native-signal")
        assert row["command"]["exit_code"] == 128 + signal.SIGTERM
        assert row["receipt"]["execution"]["native_exit_code"] == -signal.SIGTERM
        assert row["receipt"]["result_available"] is False
        checks.append(dict(case="new-native-signal", passed=True, wrapper_exit=row["command"]["exit_code"],
                           native_exit=row["receipt"]["execution"]["native_exit_code"]))
        row = run("new-missing-authorization", "new", "native-fail", auth=False)
        assert row["command"]["exit_code"] == 2 and not row["state"].exists()
        checks.append(dict(case="new-missing-authorization", passed=True, wrapper_exit=2, native_started=False))
        row = run("new-reused-authorization", "new", "native-fail", state=success["state"],
                  binding=success["binding"], attempt="attempt-2")
        assert row["command"]["exit_code"] == 73
        assert b"newly authorized reference" in (output / "new-reused-authorization/wrapper.stderr").read_bytes()
        attempts = list(success["state"].glob("*/attempts.json"))
        assert len(attempts) == 1 and len(json.loads(attempts[0].read_bytes())) == 1
        assert success["artifact"].stat().st_size == INITIAL_SIZE + len(APPEND)
        checks.append(dict(case="new-reused-authorization", passed=True, wrapper_exit=73, native_started=False))
        for version, path in TOOLS.items():
            assert digest(path) == PINS[version], "source changed during tests"
    except BaseException as exc:
        json_file(output / "failure.json", dict(error=type(exc).__name__ + ": " + str(exc),
                                                commands=commands, completed_checks=checks))
        raise
    report = dict(status="FOCUSED_REAL_SUBPROCESS_TESTS_PASSED", at_utc=datetime.now(timezone.utc).isoformat(),
                  tool_hashes=PINS, driver_sha256=digest(Path(__file__)), platform=sys.platform,
                  python=sys.version, parent_fsize=list(parent_fsize), checks=checks,
                  wrapper_invocations=len(commands), real_native_fixture_children=7,
                  commands=commands, capture_limit=CAPTURE, requested_memory_mib=4096,
                  linux_rlimit_as_exercised=sys.platform.startswith("linux"), cgroup_tested=False,
                  native_hermes_or_approval_prompt_executed=False, acceptance=False,
                  isolation="OS sandbox: network denied, writes only under deployment-review")
    json_file(output / "report.json", report)
    inventory = {str(p.relative_to(output)): dict(bytes=p.stat().st_size, sha256=digest(p))
                 for p in output.rglob("*") if p.is_file()}
    json_file(output / "artifact-hashes.json", inventory)
    print(json.dumps(dict(status=report["status"], report=str(output / "report.json"),
                          checks=checks, tool_hashes=PINS), indent=2, sort_keys=True))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fixture-child"]:
        raise SystemExit(fixture_child(sys.argv[2], sys.argv[3]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    main(parser.parse_args().output)
