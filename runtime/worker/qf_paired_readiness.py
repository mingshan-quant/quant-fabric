"""Authenticated real-input quality only; fixed synthetic CLI custody exercise.

No research allocation, real cashflow calculation, model call or market fetch.
The only calculable input is the release-pinned fictitious fixture. Recovery
verifies stored originals without fetching or starting any child process.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlsplit

from qf_paired_worker import (
    ExecutionError, active_claim, allocation_lock, canonical_bytes,
    confirmed_upload, immutable, input_download_auth, now, parse, process_once,
    read_bounded, require, sha, verify_output,
)
from qf_research_artifact_transport import download_atomic

TASK_TYPE = "worker_paired_readiness"
CAPABILITY = "worker_paired_readiness_v1"
SCHEMA = "qf_worker_paired_readiness_v1"
EVIDENCE_SCHEMA = "qf_worker_paired_readiness_evidence_v1"
AUTHORITY = "NON_ECONOMIC_ENGINEERING"
MAX_INPUT = 8 * 1024 * 1024
MAX_RECORD = 2 * 1024 * 1024
MODULES = (
    "qf_research_cashflow.py", "qf_paired_calibration.py", "qf_paired_worker.py",
    "qf_native_execution_artifact.py", "qf_native_execution_contract.py", "qf_research_artifact_transport.py",
    "qf_paired_readiness.py",
)
FIXTURE = "qf_paired_readiness_synthetic.json"
PIN_KEYS = {"bundle_sha256", "spec_sha256", "schedule_sha256", "cost_spec_sha256",
            "research_id", "semantic_sha256", "lineage_sha256", "consumer_node"}
IDENTITY = {"version": "worker_version", "source_hash": "runtime_source_hash",
            "package_hash": "package_hash", "manifest_identity_hash": "manifest_identity_hash"}
SHA = re.compile(r"[0-9a-f]{64}\Z")
TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}\Z")
COMMON = {"schema", "action", "engineering_only", "increment_economic_trial",
          "model_calls", "require_worker_identity", "module_sha256"}


def exact(value, fields, code):
    require(type(value) is dict and set(value) == set(fields), code)


def file_bytes(path, limit=MAX_RECORD):
    return read_bounded(path, limit, "readiness_custody")


def stored(path):
    return parse(file_bytes(path))


def write_bytes(path, raw):
    """Publish exact bytes without replacement; all callers hold custody lock."""
    require(not path.is_symlink(), "custody_link")
    if path.exists():
        require(file_bytes(path, MAX_INPUT) == raw, "immutable_custody_conflict")
        return
    temporary = path.with_name(path.name + ".part")
    require(not temporary.exists() and not temporary.is_symlink(), "partial_custody_gap")
    with temporary.open("xb") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    os.link(temporary, path, follow_symlinks=False)
    if os.name != "nt":
        fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    temporary.unlink()


def directory_under(root, name):
    require(root.is_absolute() and root.resolve() == root, "custody_root_alias")
    path = root / name
    require(not path.is_symlink(), "custody_directory_link")
    path.mkdir(exist_ok=True)
    require(path.resolve() == path, "custody_directory_alias")
    return path


def validate_contract(task, base_url):
    """Pure shared grammar for Hub admission and the reduced Worker claim task."""
    require(type(task) is dict and task.get("task_type") == TASK_TYPE and
            task.get("target_node") == "local-01", "engineering_task_target")
    require(type(task.get("task_id")) is str and TASK_ID.fullmatch(task["task_id"]), "task_id_invalid")
    p = task.get("params")
    require(type(p) is dict, "params_required")
    action = p.get("action")
    require(action in {"prove", "recover_only"}, "action_invalid")
    extras = ({"private_input", "synthetic_fixture_sha256", "max_seconds"} if action == "prove"
              else {"original_task_id", "original_binding_sha256"})
    exact(p, COMMON | extras, "parameter_contract")
    require(p["schema"] == SCHEMA and p["engineering_only"] is True and
            p["increment_economic_trial"] is False and type(p["model_calls"]) is int and
            p["model_calls"] == 0, "engineering_scope_required")
    expected = p["require_worker_identity"]
    exact(expected, IDENTITY, "worker_identity_contract")
    require(type(expected["version"]) is str and re.fullmatch(r"1\.1\.23\.\d+", expected["version"])
            and int(expected["version"].rsplit(".", 1)[1]) > 115, "new_release_required")
    for key in set(IDENTITY) - {"version"}:
        require(type(expected[key]) is str and SHA.fullmatch(expected[key]), "worker_identity_hash")
    exact(p["module_sha256"], MODULES, "fixed_module_set_required")
    for name, digest in p["module_sha256"].items():
        require(type(digest) is str and SHA.fullmatch(digest), "module_hash_invalid")
    if action == "prove":
        require(type(p["max_seconds"]) is int and p["max_seconds"] == 120, "fixed_time_bound")
        require(type(p["synthetic_fixture_sha256"]) is str and SHA.fullmatch(p["synthetic_fixture_sha256"]),
                "synthetic_fixture_hash")
        s = p["private_input"]
        exact(s, {"url", "sha256", "bytes", "pins"}, "private_input_contract")
        require(type(s["sha256"]) is str and SHA.fullmatch(s["sha256"]), "input_hash")
        require(type(s["bytes"]) is int and 0 < s["bytes"] <= MAX_INPUT, "input_byte_bound")
        require(type(s["url"]) is str and len(s["url"]) <= 512, "private_url")
        u = urlsplit(s["url"])
        origin = urlsplit(base_url)
        require(u.scheme == origin.scheme == "https" and u.hostname and
                u.hostname == origin.hostname and (u.port or 443) == (origin.port or 443),
                "private_origin_mismatch")
        require(re.fullmatch(r"/api/research-artifact/private/[0-9a-f]{64}/qf_research_artifact_" + s["sha256"] + r"\.json", u.path)
                and not u.query and not u.fragment and not u.username and not u.password,
                "exact_private_content_address_required")
        exact(s["pins"], PIN_KEYS, "input_pins_contract")
        require(s["pins"]["bundle_sha256"] == s["sha256"] and
                s["pins"]["consumer_node"] == task["target_node"], "input_consumer_binding")
        for key, value in s["pins"].items():
            require(type(value) is str and 0 < len(value) <= 200, "input_pin_type")
            if key.endswith("sha256"):
                require(SHA.fullmatch(value), "input_pin_hash")
    else:
        require(type(p["original_task_id"]) is str and TASK_ID.fullmatch(p["original_task_id"])
                and p["original_task_id"] != task["task_id"], "recovery_original_task")
        require(type(p["original_binding_sha256"]) is str and SHA.fullmatch(p["original_binding_sha256"]),
                "recovery_binding_hash")
    return p


def contract(worker, task):
    p = validate_contract(task, worker.client.base_url)
    claim = active_claim(worker, task, task_type=TASK_TYPE)
    expected = p["require_worker_identity"]
    current = worker._local_package_identity(force=True)
    require(current.get("identity_proven") is True and
            all(current.get(v) == expected[k] for k, v in IDENTITY.items()), "worker_identity_mismatch")
    base = Path(__file__).absolute().parent
    require(base.resolve() == base, "package_directory_alias")
    for name, digest in p["module_sha256"].items():
        require(sha(file_bytes(base / name)) == digest, "module_hash_mismatch")
    if p["action"] == "prove":
        input_download_auth(worker, p["private_input"])
    return claim, p, base


def freeze_image(base, directory, p):
    image = directory_under(directory, "image")
    require(all(x.name in set(MODULES) | {FIXTURE} and x.is_file() and not x.is_symlink()
                for x in image.iterdir()), "unexpected_image_member")
    for name, expected in p["module_sha256"].items():
        raw = file_bytes(base / name)
        require(sha(raw) == expected, "module_changed_before_snapshot")
        write_bytes(image / name, raw)
    fixture = file_bytes(base / FIXTURE, 65536)
    require(sha(fixture) == p["synthetic_fixture_sha256"], "synthetic_fixture_mismatch")
    # The fixture is part of the verified package, never supplied by a task.
    b = parse(fixture)
    require(b["research"]["research_id"] == "SYNTHETIC-PAIR-001" and
            b["consumer_node"] == "synthetic-worker" and
            all(i["source"]["identity"] == "synthetic_fixture_no_external_source" for i in b["inputs"]),
            "synthetic_scope_invalid")
    write_bytes(image / FIXTURE, fixture)
    return image, fixture


def child_command(image, filename, *args):
    # -I ignores user site/PYTHONPATH; only this hash-pinned, fresh image is added.
    runner = "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_path(sys.argv.pop(1),run_name='__main__')"
    return [sys.executable, "-I", "-B", "-c", runner, str(image), str(image / filename), *map(str, args)]


def child_env():
    return {k: v for k, v in os.environ.items() if k in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL"}}


def run_child(command, directory, label, timeout):
    with (directory / (label + ".stdout")).open("xb") as out, (directory / (label + ".stderr")).open("xb") as err:
        proc = process_once(command, timeout=timeout, stdout=out, stderr=err,
                            cwd=str(directory), env=child_env(), stdin=subprocess.DEVNULL)
    require(proc.returncode == 0, label + "_child_failed")
    return {"pid": proc.started_pid, "returncode": proc.returncode}


def synthetic_pins(raw):
    b = parse(raw)
    return dict(b["research"], consumer_node=b["consumer_node"], bundle_sha256=sha(raw),
                **{k + "_sha256": b[k]["sha256"] for k in ("spec", "schedule", "cost_spec")})


def verify_original(directory, binding, deadline):
    from qf_paired_calibration import validate_bundle
    require(time.monotonic() < deadline, "proof_deadline")
    require(stored(directory / "binding.json") == binding, "original_binding_conflict")
    require(binding["params"]["action"] == "prove", "original_not_prove")
    p = binding["params"]
    image = directory / "image"
    require(image.resolve() == image and set(x.name for x in image.iterdir()) == set(MODULES) | {FIXTURE},
            "stored_image_scope")
    for name, digest in p["module_sha256"].items():
        require(sha(file_bytes(image / name)) == digest, "stored_module_mutation")
    require(sha(file_bytes(image / FIXTURE)) == p["synthetic_fixture_sha256"], "stored_fixture_mutation")
    real = file_bytes(directory / "real-input.json", MAX_INPUT)
    require(sha(real) == p["private_input"]["sha256"] and len(real) == p["private_input"]["bytes"],
            "stored_real_input_mutation")
    transport = stored(directory / "transport.json")
    require(transport["authenticated_private"] is True and
            transport["receipt"]["sha256"] == p["private_input"]["sha256"] and
            transport["receipt"]["bytes"] == len(real), "transport_binding_conflict")
    quality = stored(directory / "quality.json")
    expected_quality = validate_bundle(real, p["private_input"]["pins"], deadline_monotonic=min(deadline, time.monotonic() + 25))
    require(quality["binding_sha256"] == sha(canonical_bytes(binding)) and
            quality["loaded_module_sha256"] == p["module_sha256"] and
            quality["quality"]["no_economic_results_computed"] is True and
            quality["quality"] == expected_quality, "quality_binding_conflict")
    synthetic = directory / "synthetic"
    require(synthetic.resolve() == synthetic, "synthetic_directory_alias")
    sb = stored(synthetic / "binding.json")
    require(sb == {"schema": "qf_readiness_synthetic_binding_v1", "parent_binding_sha256": sha(canonical_bytes(binding)),
                   "authority_class": AUTHORITY, "input": {"sha256": p["synthetic_fixture_sha256"],
                   "pins": synthetic_pins(file_bytes(image / FIXTURE))}, "contract": {"max_seconds": 60}},
            "synthetic_binding_conflict")
    require(file_bytes(synthetic / "input.json") == file_bytes(image / FIXTURE), "synthetic_input_substitution")
    report, raw = verify_output(synthetic, sb)
    require(time.monotonic() < deadline, "proof_deadline")
    return {"private_quality": quality, "private_transport": transport, "synthetic_original": report,
            "synthetic_output_sha256": sha(raw), "synthetic_output_bytes": len(raw)}


def prove(worker, task, directory, binding, base, deadline):
    p = binding["params"]
    image, fixture = freeze_image(base, directory, p)
    source = p["private_input"]
    if not (directory / "quality.json").exists():
        require(not (directory / "quality-reserved.json").exists(), "quality_attempt_recover_only")
        immutable(directory / "quality-reserved.json", {"at": now(), "binding_sha256": sha(canonical_bytes(binding))})
        download = download_atomic(source["url"], directory / "real-input.json", source["sha256"],
            stage="bundle", ca_file=worker.client.ca_file, user_agent="quant-fabric-worker/readiness",
            max_bytes=source["bytes"], total_seconds=min(40, max(0, deadline - time.monotonic())),
            **input_download_auth(worker, source))
        require(sha(file_bytes(directory / "real-input.json", MAX_INPUT)) == source["sha256"] and
                (directory / "real-input.json").stat().st_size == source["bytes"], "download_content_mismatch")
        immutable(directory / "transport.json", {"authenticated_private": True, "receipt": download})
        active_claim(worker, task, task_type=TASK_TYPE)
        require(time.monotonic() < deadline, "proof_deadline")
        run_child(child_command(image, "qf_paired_readiness.py", "--quality", directory), directory,
                  "quality", min(30, deadline - time.monotonic()))
    synthetic = directory_under(directory, "synthetic")
    sb = {"schema": "qf_readiness_synthetic_binding_v1", "parent_binding_sha256": sha(canonical_bytes(binding)),
          "authority_class": AUTHORITY, "input": {"sha256": sha(fixture), "pins": synthetic_pins(fixture)},
          "contract": {"max_seconds": 60}}
    immutable(synthetic / "binding.json", sb)
    write_bytes(synthetic / "input.json", fixture)
    immutable(synthetic / "pins.json", sb["input"]["pins"])
    if not (synthetic / "engine-output.json").exists():
        require(not (synthetic / "started.json").exists(), "synthetic_attempt_recover_only")
        require(deadline - time.monotonic() >= 50, "proof_deadline_before_synthetic")
        active_claim(worker, task, task_type=TASK_TYPE)
        immutable(synthetic / "started.json", {"at": now(), "binding_sha256": sha(canonical_bytes(sb)), "execution_attempt": 1})
        cmd = child_command(image, "qf_paired_calibration.py", "--input", synthetic / "input.json",
            "--input-sha256", sha(fixture), "--pins", synthetic / "pins.json",
            "--execution-binding-sha256", sha(canonical_bytes(sb)), "--output", synthetic / "engine-output.json",
            "--timeout-seconds", "45")
        immutable(synthetic / "process.json", run_child(cmd, synthetic, "engine", 48))
    first = verify_original(directory, binding, deadline)
    second = verify_original(directory, binding, deadline)
    require(first == second, "original_replay_changed")
    return first


def deliver(worker, task, directory, evidence):
    path = immutable(directory / "evidence.json", evidence)
    raw = file_bytes(path)
    active_claim(worker, task, task_type=TASK_TYPE)
    upload = worker.upload_evidence(task["task_id"], str(path), TASK_TYPE)
    if type(upload) is dict and upload.get("status") == "skipped_duplicate":
        upload = worker._upload_evidence_once(task["task_id"], str(path), TASK_TYPE)
    require(confirmed_upload(upload, raw), "engineering_evidence_receipt_unconfirmed")
    return {"status": "success", "task_id": task["task_id"], "node_id": worker.node_id,
            "summary": "Engineering readiness only; real input quality, synthetic custody",
            "details": evidence, "evidence_id": upload.get("file_id") or upload.get("evidence_id"),
            "evidence_file": str(path), "evidence_count": 1, "upload": upload}


def execute(worker, task):
    deadline = time.monotonic() + 120
    try:
        claim, p, base = contract(worker, task)
        root = Path(worker.work_dir).absolute()
        root = directory_under(root, "paired_readiness")
        directory = directory_under(root, sha(task["task_id"].encode()))
        with allocation_lock(directory):
            binding = {"schema": SCHEMA, "task_id": task["task_id"], "node_id": worker.node_id,
                       "claim": claim, "params": p}
            immutable(directory / "binding.json", binding)
            if p["action"] == "prove":
                result = prove(worker, task, directory, binding, base, deadline)
                original = binding
            else:
                original_dir = root / sha(p["original_task_id"].encode())
                require(original_dir.is_dir() and original_dir.resolve() == original_dir, "original_custody_missing")
                with allocation_lock(original_dir):
                    original = stored(original_dir / "binding.json")
                    require(original.get("task_id") == p["original_task_id"] and original.get("node_id") == worker.node_id and
                            sha(canonical_bytes(original)) == p["original_binding_sha256"], "original_binding_mismatch")
                    require(original["params"]["module_sha256"] == p["module_sha256"], "recovery_code_mismatch")
                    result = verify_original(original_dir, original, deadline)
            # No timestamp here: duplicate same-claim delivery is byte-identical.
            evidence = {"schema": EVIDENCE_SCHEMA, "authority_class": AUTHORITY,
                "task_id": task["task_id"], "node_id": worker.node_id, "execution_binding": binding,
                "original_binding_sha256": sha(canonical_bytes(original)), "status_ok": True,
                "real_input_cashflow_calculated": False, "economic_trial_increment": 0,
                "independent_economic_evidence_increment": 0, "model_calls": 0,
                "synthetic_only": True, "stored_original_replay_identical": True, **result}
            contract(worker, task)
            require(time.monotonic() < deadline, "proof_deadline")
            return deliver(worker, task, directory, evidence)
    except Exception as exc:
        # Error values, paths, tokens and raw input never enter failure output.
        code = str(exc) if isinstance(exc, ExecutionError) and re.fullmatch(r"[a-z0-9_]{1,100}", str(exc)) else type(exc).__name__
        return {"status": "failed", "task_id": task.get("task_id", ""), "node_id": worker.node_id,
                "summary": "Non-economic readiness failed closed", "details": {
                    "schema": EVIDENCE_SCHEMA, "authority_class": AUTHORITY, "failure_code": code,
                    "real_input_cashflow_calculated": False, "economic_trial_increment": 0,
                    "automatic_retry": False, "recover_original_only": True}}


def quality_child(directory):
    """Fixed child only: load exact image source, validate real data, never calculate."""
    binding = stored(directory / "binding.json")
    p = binding["params"]
    base = Path(__file__).absolute().parent
    loaded = {}
    for name, expected in p["module_sha256"].items():
        loaded[name] = sha(file_bytes(base / name))
        require(loaded[name] == expected, "loaded_image_hash_mismatch")
    import qf_paired_calibration as core
    require(Path(core.__file__).absolute() == base / "qf_paired_calibration.py", "loaded_core_path")
    raw = file_bytes(directory / "real-input.json", MAX_INPUT)
    require(sha(raw) == p["private_input"]["sha256"] and len(raw) == p["private_input"]["bytes"], "real_input_hash")
    quality = core.validate_bundle(raw, p["private_input"]["pins"], deadline_monotonic=time.monotonic() + 25)
    require(quality["no_economic_results_computed"] is True, "quality_only_required")
    immutable(directory / "quality.json", {"binding_sha256": sha(canonical_bytes(binding)),
        "loaded_module_sha256": loaded, "engine_source": "verified_release_image",
        "execution_platform": sys.platform, "python_version": sys.version.split()[0],
        "quality": quality})


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--quality":
        raise SystemExit(2)
    try:
        quality_child(Path(sys.argv[2]).absolute())
    except Exception:
        raise SystemExit(2) from None
