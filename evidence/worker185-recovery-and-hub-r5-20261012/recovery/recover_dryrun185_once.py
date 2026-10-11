"""One reviewed pre-intent185 dryrun recovery; unchanged original caller/runner."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import sys
import types

BASE = Path("/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release185-v7/main-transport")
HOME = BASE / "preintent-recovery-r1"
DEST = BASE / "runlogs/dryrun-recovery-1"
PYTHON = Path("/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python")
REVIEWER = "01a12469-ab95-7950-b017-861ed7189976"
TASK = "qf-r10r2-claimed-preflight185-v7-20261012-001"
GENERATION = "a6cf12455c2547ca9fb3e850ae122f63"
OLD_REVIEW = "8f5a4cae1d0203a17cb887abdebe0aafd172d97ea8693070758b7b6e50e5c358"
OLD_RETURN = "7687473f57a7b5a47bdd4a1f85c0ca3ffc1a2c19a5447bd36ddf7c2354d1998a"
TRACE = "c2dbf473c56e25bc2cfd1c657e7c5958b84d59f70f903e59e9462ce95d7c2921"
CLASSIFICATION = "c040be7092d88e099b5bea8be4860723d6585473a1776364a750a7ddb8e28120"
CLASS_REVIEW = "b78a7a34330ee94209a7a7f8393aaae80f299a89926958c1f67e54d10d0dd75b"
RUNNER_SHA = "4ad2ebb0296b3a70d6e854c511b735be68a47d3cc345efafe8dc39c8b9644cbd"
PINS = {
    "run_bounded185.py": RUNNER_SHA,
    "preflight185_once.py": "23eaafad4c55fca13b9457ef15eedb0e0de23d31b3d2c6f415cc1d91658ed165",
    "reuse/d_once.py": "dcc1e81f6500a32ad2b326bc702b2e9f7193639383590693bd233dc3d3482997",
    "preflight/CALLER_BINDING.json": "e60795081809b9fc5a626bc0635381f59af69e9602c381440f16d1e9aa273e74",
    "preflight/INPUT.json": "f48500ed980e25c3128c22f5b00b05928104918df994318e4e36a3e560f6012e",
    "preflight/ACTIVATION.json": "a31d996cb7f5af31a1f3ccccf9fec17189e2ed3cd63ef869103572a4439b77b9",
}
MATERIALS = {"CLASSIFICATION.json": CLASSIFICATION, "CLASSIFICATION_REVIEW.json": CLASS_REVIEW,
    "OLD_FAILURE_TRACE.txt": TRACE,
    "PUBLIC_ERROR_FINGERPRINTS.json": "c6fe857d15223580ea7c268568c96b4f2f6d531ce05a5ae39b2022bfbe13c890"}
VERDICT = "QUALIFIED_EXACT185_PREINTENT_DRYRUN_RECOVERY_ONCE"
FALSE_SCOPE = ("automatic_ingest", "automatic_retry", "Provider_authorized", "research_grant",
               "resource_grant", "Hermes_signature", "worker_reinstall")
SHA = lambda b: hashlib.sha256(b).hexdigest()
encode = lambda value: (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + "\n").encode()

def need(ok, code):
    if not ok:
        raise ValueError(code)

def trusted_directory(path, uid=0):
    for item in (path, *path.parents):
        info = item.lstat()
        need(stat.S_ISDIR(info.st_mode) and info.st_uid == uid and not info.st_mode & 0o022,
             "UNTRUSTED_DIRECTORY")

def read(path, limit=2 * 1024 * 1024):
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit,
         "PLAIN_BOUNDED_FILE_REQUIRED")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as file:
        raw = file.read(limit + 1)
        after = os.fstat(file.fileno())
    sig = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)
    need(len(raw) == before.st_size and sig(before) == sig(after) == sig(path.lstat()), "FILE_CHANGED")
    return raw

def pinned(path, digest, limit=2 * 1024 * 1024):
    raw = read(path, limit)
    need(SHA(raw) == digest, "SOURCE_OR_EVIDENCE_PIN_MISMATCH")
    return raw

def exclusive(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as file:
        file.write(encode(value)); file.flush(); os.fsync(file.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def load_runner():
    raw = pinned(BASE / "run_bounded185.py", RUNNER_SHA, 32768)
    runner = types.ModuleType("unchanged185_bounded_runner")
    runner.__file__ = str(BASE / "run_bounded185.py")
    exec(compile(raw, runner.__file__, "exec"), runner.__dict__)
    return runner

def validate(review_sha):
    need(re.fullmatch("[0-9a-f]{64}", review_sha) is not None, "REVIEW_SHA_REQUIRED")
    trusted_directory(HOME)
    trusted_directory(BASE / "runlogs")
    for name in ("RECOVERY_INTENT.json", "RECOVERY_RESULT.json"):
        need(not os.path.lexists(HOME / name), "RECOVERY_ALREADY_CONSUMED")
    need(not os.path.lexists(DEST), "RECOVERY_ALREADY_CONSUMED")
    material = {name: pinned(HOME / name, digest) for name, digest in MATERIALS.items()}
    need(len(material["OLD_FAILURE_TRACE.txt"]) == 1532, "TRACE_LENGTH_REQUIRED")
    review = json.loads(pinned(HOME / "RECOVERY_REVIEW.json", review_sha))
    need(review.get("verdict") == VERDICT and review.get("reviewer_thread_id") == REVIEWER
         and review.get("blocking_findings") == [], "INDEPENDENT_RECOVERY_REVIEW_REQUIRED")
    expected = {"phase": "dryrun", "task_id": TASK, "generation": GENERATION,
        "original_review_sha256": OLD_REVIEW, "old_return_sha256": OLD_RETURN,
        "trace_sha256": TRACE, "classification_sha256": CLASSIFICATION,
        "classification_review_sha256": CLASS_REVIEW, "recovery_path": str(DEST)}
    need(all(review.get(k) == v for k, v in expected.items()), "EXACT_RECOVERY_BINDING_REQUIRED")
    need(all(review.get(k) is False for k in FALSE_SCOPE), "TECHNICAL_DRYRUN_ONLY")
    for name in ("recover_dryrun185_once.py", *MATERIALS):
        need(review.get("files", {}).get(name) == SHA(read(HOME / name)), "RECOVERY_REVIEW_FILE_PIN")
    frozen = {name: pinned(BASE / name, digest) for name, digest in PINS.items()}
    binding = json.loads(frozen["preflight/CALLER_BINDING.json"])
    activation = json.loads(frozen["preflight/ACTIVATION.json"])
    need(binding["task_id"] == TASK and activation["worker"]["runtime_instance_id"] == GENERATION
         and activation["worker"]["worker_generation"] == GENERATION, "FIXED_TASK_GENERATION_REQUIRED")
    old = json.loads(pinned(BASE / "runlogs/dryrun-1/RETURN.json", OLD_RETURN, 16384))
    need(old.get("returncode") == 1 and old.get("error_type") is None and old.get("failure_code") is None
         and old.get("owned_child_exit_proven") is True and old.get("automatic_retry") is False
         and old.get("stderr") == {"observed_bytes": 1532, "observed_sha256": TRACE}
         and old.get("stdout", {}).get("observed_bytes") == 0, "EXACT_PREINTENT_FAILURE_REQUIRED")
    need(read(BASE / "runlogs/dryrun-1/stdout", 1) == b"", "OLD_STDOUT_NOT_EMPTY")
    for name in ("dryrun.intent.json", "dryrun.result.json", "dryrun.stdout", "dryrun.stderr", "ingest.intent.json"):
        need(not os.path.lexists(BASE / "preflight" / name), "BUSINESS_ARTIFACT_RECONCILE_REQUIRED")
    registry = json.loads(material["PUBLIC_ERROR_FINGERPRINTS.json"])
    runner = load_runner()
    runner.reviewed_launch(OLD_REVIEW)
    argv = runner.command("dryrun", OLD_REVIEW)
    need(argv == [str(PYTHON), "-B", str(BASE / "preflight185_once.py"), "--mode", "dryrun",
                  "--review-sha256", OLD_REVIEW], "UNCHANGED_DRYRUN_COMMAND_REQUIRED")
    return runner, argv, registry

def diagnostic(record, registry):
    result = {"classification": "UNKNOWN_HASH_RETAINED", "retry_authorized": False,
        "stderr": record.get("stderr"), "stdout": record.get("stdout"),
        "returncode": record.get("returncode"), "owned_child_exit_proven": record.get("owned_child_exit_proven")}
    if (record.get("returncode") == 1 and record.get("owned_child_exit_proven") is True
            and record.get("error_type") is None and record.get("failure_code") is None
            and record.get("stdout", {}).get("observed_bytes") == 0):
        fingerprint = record.get("stderr", {})
        matches = {(row["fixed_code"], row["stage"]) for row in registry["rows"]
            if row["bytes"] == fingerprint.get("observed_bytes") and row["sha256"] == fingerprint.get("observed_sha256")}
        if len(matches) == 1:
            code, stage = next(iter(matches))
            result.update(classification="EXACT_PUBLIC_PREINTENT_TRACE_MATCH", fixed_code=code, stage=stage)
    return result

def confirmed_dryrun(record):
    if record.get("state") != "CHILD_RETURNED_NOT_BUSINESS_QUALIFICATION" or record.get("returncode") != 0:
        return False
    need(record.get("owned_child_exit_proven") is True and record.get("error_type") is None,
         "CHILD_EXIT_REQUIRED")
    raw = pinned(DEST / "stdout", record["stored_stdout_sha256"])
    result = json.loads(raw)
    need(result == json.loads(read(BASE / "preflight/dryrun.result.json")), "ORIGINAL_RESULT_MISMATCH")
    need(result.get("state") == "RETURNED_CONFIRMED" and result.get("returncode") == 0
         and result.get("mode") == "dryrun" and result.get("task_id") == TASK
         and result.get("review_sha256") == OLD_REVIEW and result.get("commit_seq") is None,
         "ORIGINAL_DRYRUN_NOT_CONFIRMED")
    intent = json.loads(pinned(BASE / "preflight/dryrun.intent.json", result["intent_sha256"]))
    need(intent.get("mode") == "dryrun" and intent.get("task_id") == TASK
         and intent.get("review_sha256") == OLD_REVIEW and intent["worker"]["generation"] == GENERATION
         and intent.get("input_sha256") == PINS["preflight/INPUT.json"], "ORIGINAL_INTENT_BINDING")
    return True

def safe_error(exc, stage):
    raw = str(exc).encode("utf-8", "replace")
    return {"stage": stage, "classification": "CONTROLLER_REFUSAL_OR_UNKNOWN",
        "error_type": type(exc).__name__ if type(exc).__name__ in
            {"ValueError", "OSError", "FileNotFoundError", "FileExistsError", "PermissionError", "TimeoutError"} else "OTHER",
        "message_bytes": len(raw), "message_sha256": SHA(raw), "retry_authorized": False}

def recover(review_sha):
    stage, intent_written = "PRELAUNCH_VALIDATION", False
    result = {"schema": "exact185_preintent_dryrun_recovery_result_v1", "task_id": TASK,
        "generation": GENERATION, "original_review_sha256": OLD_REVIEW,
        "recovery_review_sha256": review_sha, "old_return_sha256": OLD_RETURN,
        "trace_sha256": TRACE, "classification_review_sha256": CLASS_REVIEW,
        "state": "UNKNOWN_RECONCILE_NO_RETRY", "automatic_retry": False,
        "automatic_ingest": False, "ingest_authorized": False,
        "recovery_intent_created": False, "bounded_run_invoked": False}
    try:
        runner, argv, registry = validate(review_sha)
        stage = "RECOVERY_INTENT_CREATE"
        exclusive(HOME / "RECOVERY_INTENT.json", dict(result, argv=argv,
            destination=str(DEST), started_utc=datetime.now(timezone.utc).isoformat(),
            state="ONE_DRYRUN_RECOVERY_NO_AUTOMATIC_RETRY"))
        intent_written = True
        result["recovery_intent_created"] = True
        stage = "ORIGINAL_BOUNDED_RUN"
        result["bounded_run_invoked"] = True
        record = runner.run(argv, DEST, deadline=180)
        stage = "RETURN_READBACK"
        returned = read(DEST / "RETURN.json", 16384)
        need(json.loads(returned) == record, "BOUNDED_RETURN_READBACK_REQUIRED")
        result["bounded_return_sha256"] = SHA(returned)
        result["diagnostic"] = diagnostic(record, registry)
        stage = "ORIGINAL_DRYRUN_CONFIRMATION"
        if confirmed_dryrun(record):
            result["state"] = "DRYRUN_RETURNED_CONFIRMED_NO_INGEST_AUTHORIZATION"
        elif result["diagnostic"]["classification"] == "EXACT_PUBLIC_PREINTENT_TRACE_MATCH":
            result["state"] = "CONFIRMED_PREINTENT_REFUSAL_RECOVERY_CONSUMED"
    except Exception as exc:
        result["controller_failure"] = safe_error(exc, stage)
    if intent_written:
        result["finished_utc"] = datetime.now(timezone.utc).isoformat()
        try:
            exclusive(HOME / "RECOVERY_RESULT.json", result)
        except Exception as exc:
            result["state"] = "UNKNOWN_RECONCILE_NO_RETRY"
            result["controller_failure"] = safe_error(exc, "RECOVERY_RESULT_CREATE")
    return result

def main():
    stage = "FIXED_RUNTIME"
    previous = None
    try:
        need(sys.platform == "linux" and Path(sys.executable).resolve() == PYTHON.resolve()
             and Path(__file__).resolve() == HOME / "recover_dryrun185_once.py", "FIXED_RUNTIME_REQUIRED")
        need(os.environ.get("QF_ROOT") in (None, "", "/opt/quant-fabric"), "ROOT_OVERRIDE_REFUSED")
        need(len(sys.argv) == 3 and sys.argv[1] == "--recovery-review-sha256", "FIXED_ARGUMENTS_REQUIRED")
        def timeout(_signum, _frame):
            raise TimeoutError("RECOVERY_CONTROLLER_DEADLINE")
        previous = signal.signal(signal.SIGALRM, timeout)
        signal.setitimer(signal.ITIMER_REAL, 200)
        sys.dont_write_bytecode = True
        stage = "RECOVERY_CONTROL"
        result = recover(sys.argv[2])
    except Exception as exc:
        result = {"state": "UNKNOWN_RECONCILE_NO_RETRY", "automatic_retry": False,
                  "automatic_ingest": False, "controller_failure": safe_error(exc, stage)}
    finally:
        if previous is not None:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
    output = json.dumps(result, sort_keys=True, separators=(",", ":"))
    need(len(output.encode()) <= 16384, "OUTPUT_BOUND")
    print(output)
    return 0 if result.get("state") == "DRYRUN_RETURNED_CONFIRMED_NO_INGEST_AUTHORIZATION" else 2

if __name__ == "__main__":
    raise SystemExit(main())
