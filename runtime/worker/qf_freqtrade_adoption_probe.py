"""Fixed, non-economic task-scoped 2026.9 binding consumer.

This is a new maintenance selector, not an installer or research admission.
Main packages an actually acknowledged, short-lived custody record. The record
is not accepted from task params; it is not a replacement for the original
ingestion/claim/lease gate. No status file or arbitrary task path is read.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import time

CONTRACT = "freqtrade-2026.9-binding-probe-20261010-r1"
TASK_ID = "qf-r10r2-ft-binding-probe-20261010-001"
RECORD = "freqtrade-adoption/maintenance-custody.json"
SOP_SHA = "dddd8c78958e8fc13a6aaaac093fb6818c855b40dc91cabce44d9c0c3c0506b9"
CANDIDATE = r"D:\quant-fabric\freqtrade-candidates\2026.9-e31076b6e307a26c14a7-onsite-001"
MAX_SECONDS = 120


class ProbeError(ValueError):
    pass

# Run before any third-party import. This is a Python audit restriction, not an
# OS sandbox; Main must keep the authenticated source/venv immutable throughout.
READONLY_AUDIT = r'''
import os, sys
def adoption_audit(event, args):
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "ctypes.")) or event in {
        "os.system", "os.startfile", "os.fork", "os.posix_spawn", "os.remove",
        "os.rename", "os.mkdir", "os.rmdir", "os.link", "os.symlink", "os.truncate",
        "os.chmod", "os.chown", "os.utime", "shutil.copyfile", "shutil.copystat"
    }:
        raise RuntimeError("adoption_probe_forbidden_operation")
    if event == "open":
        mode, flags = args[1:3]
        if (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
            isinstance(flags, int) and flags & (
                os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
            raise RuntimeError("adoption_probe_write_forbidden")
sys.addaudithook(adoption_audit)
'''


def need(ok, reason):
    if not ok:
        raise ProbeError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_params(task_id, params):
    need(task_id == TASK_ID and type(params) is dict and set(params) ==
         {"runtime_adoption", "live_forbidden", "deploy_forbidden"} and
         params["runtime_adoption"] == CONTRACT and params["live_forbidden"] is True
         and params["deploy_forbidden"] is True, "fixed_adoption_contract_required")


def validate_custody(value, task_id, now=None):
    now = now or datetime.now(timezone.utc)
    need(type(value) is dict and set(value) == {
        "schema", "task_id", "sop_sha256", "candidate", "actor", "valid_from_utc",
        "expires_utc", "exclusive_surfaces", "acknowledgement", "control_write_receipt"},
        "custody_schema")
    need(value["schema"] == "qf_ft_maintenance_custody_v1" and value["task_id"] == task_id
         and value["sop_sha256"] == SOP_SHA and value["candidate"] == CANDIDATE
         and value["actor"] == "Main/Hub/original-Worker-claim", "custody_identity")
    need(value["exclusive_surfaces"] == [
        CANDIDATE, r"D:\quant-fabric\freqtrade-runtime",
        r"D:\quant-fabric\_handoff\freqtrade-adoption-20261010"],
        "exclusive_scope")
    start = datetime.fromisoformat(value["valid_from_utc"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(value["expires_utc"].replace("Z", "+00:00"))
    need(start.tzinfo is not None and end.tzinfo is not None and
         0 < (end-start).total_seconds() <= 1800 and start <= now < end
         and (end-now).total_seconds() >= MAX_SECONDS + 5, "custody_window")
    for field in ("acknowledgement", "control_write_receipt"):
        receipt = value[field]
        need(type(receipt) is dict and set(receipt) == {"reference", "sha256", "size_bytes"}
             and type(receipt["reference"]) is str and 1 <= len(receipt["reference"]) <= 256
             and re.fullmatch(r"[0-9a-f]{64}", str(receipt["sha256"])) is not None
             and receipt["sha256"] != "0"*64 and type(receipt["size_bytes"]) is int
             and 0 < receipt["size_bytes"] <= 1024**2, "custody_receipt:" + field)
    return end


def readonly_command(route, *, version=False):
    import qf_freqtrade_runtime_binding as binding
    argv = (binding.runtime_command(route, "--version") if version
            else binding.runtime_command(route, probe=True))
    need(argv[1:4] == ["-I", "-B", "-c"], "isolated_command_required")
    argv[4] = READONLY_AUDIT + "\n" + argv[4]
    return argv


def validate_process(result):
    receipt = result.get("tree_exit_receipt") or {}
    need(type(result.get("returncode")) is int and result["returncode"] == 0
         and result.get("timeout") is False and result.get("tree_exit_confirmed") is True
         and receipt.get("tree_exit_confirmed") is True
         and receipt.get("close_succeeded") is True, "child_exit_unproven")
    stdout = result.get("_stdout_full")
    stderr = result.get("_stderr_full")
    need(type(stdout) is str and type(stderr) is str and
         len(stdout.encode()) <= 256*1024 and len(stderr.encode()) <= 256*1024,
         "child_output_bound")
    return stdout, {"returncode": 0, "tree_exit_receipt": receipt,
                    "stdout_sha256": sha(stdout.encode()), "stdout_bytes": len(stdout.encode()),
                    "stderr_sha256": sha(stderr.encode()), "stderr_bytes": len(stderr.encode())}


def collect(task_id, params, *, worker):
    evidence = {"schema": "qf_ft_binding_probe_v1", "contract": CONTRACT,
        "status_ok": False, "result_status": "failed", "phase": "VALIDATING",
        "production_switched": False, "research_admission": False,
        "business_consumer_adopted": False, "global_default_changed": False,
        "installer_run": False, "model_calls": 0, "engine_backtest_run": False,
        "automatic_retry": False, "steps": [], "D_project_growth_bytes": None,
        "D_budget_qualified": False, "resolved_workspace_used": False,
        "cli_tested": False, "cli_status": "NOT_TESTED_METADATA_ONLY",
        "control_writes": "existing Worker lifecycle/evidence/outbox only"}
    started = time.monotonic()
    try:
        validate_params(task_id, params)
        need(platform.system() == "Windows", "native_windows_required")
        import qf_freqtrade_candidate_observation as observation
        import qf_freqtrade_runtime_binding as binding
        import qf_freqtrade_staged_upgrade as staged
        from qf_freqtrade_core_maintenance import current_context
        from qf_freqtrade_candidate_health import bounded_process
        package = Path(__file__).resolve().parent
        need(not getattr(getattr(worker, "_research_d_io", None), "active", None),
             "overlapping_D_execution")
        need(str(worker.evidence_dir) == r"C:\quant-fabric\workers\local-01\evidence",
             "unexpected_control_write_root")

        def context(manifest):
            identity = worker._identity_from_manifest(manifest, status="ft_binding_probe",
                                                     package_dir=package)
            return current_context(task_id, worker, identity)

        def prepare():
            reads = observation._Reads()
            manifest, manifest_info = reads.document(package/"worker_release_manifest.json", 4*1024**2)
            ctx = context(manifest)
            info_by_name = {}
            for name in (Path(__file__).name, RECORD):
                rows = [r for r in manifest["files"] if r.get("path") == name]
                need(len(rows) == 1, "maintenance_member_unbound")
                info_by_name[name] = rows[0]
            reads.file(package/Path(__file__).name, 1024**2,
                       expected=info_by_name[Path(__file__).name]["sha256"])
            custody, custody_info = reads.document(package/RECORD, 65536,
                                                  expected=info_by_name[RECORD]["sha256"])
            validate_custody(custody, task_id)
            policy, request, receipt, contract, candidate, files = observation._package_inputs(worker, reads)
            need(str(candidate) == CANDIDATE, "fixed_candidate_mismatch")
            observed = observation._candidate_observation(policy, request, receipt, contract,
                                                         candidate, files, reads)
            state, ready = reads.document(staged._local_path(str(candidate))/"state.json", 1024**2,
                                         expected=observed["ready_sha256"])
            route = binding.resolve_runtime_binding(binding.PROFILE, policy=policy, request=request,
                       receipt=receipt, ready_state=state, task_id=task_id)
            resolved_workspace = route["workspace"]
            # Explicit maintenance-only cwd. Do not create the future research
            # workspace or claim that its D output/temp mapping was exercised.
            route["cwd"] = str(candidate)
            checks = {str(candidate/"state.json"): ready["sha256"]}
            for rel in ("freqtrade/__init__.py", "freqtrade/__main__.py",
                        "ft_client/freqtrade_client/__init__.py", staged.BOT_FILE):
                checks[str(candidate/"repo"/rel)] = files[rel]["sha256"]
            checks[str(candidate/".venv/pyvenv.cfg")] = observed["venv_config"]["sha256"]
            checks[str(candidate/".venv/Scripts/python.exe")] = observed["executables"]["candidate_python"]["sha256"]
            route.update(launch_checks=checks, expected_loaded=state["loaded"])
            volume = staged._volume_probe(worker._run_process)
            need(volume.get("volume_id") == policy["volume_id"] and volume.get("drive_type") == 3
                 and volume.get("boot_volume") is False and volume.get("system_volume") is False,
                 "volume_identity")
            need(context(manifest) == ctx, "claim_changed")
            reads.file(package/"worker_release_manifest.json", 4*1024**2,
                       expected=manifest_info["sha256"])
            return route, ctx, custody_info["sha256"], resolved_workspace

        route, ctx, custody_sha, resolved = prepare()
        proof = (route, ctx, custody_sha, resolved)
        for version in (False,):
            remaining = MAX_SECONDS - (time.monotonic()-started)
            need(remaining >= 1, "maintenance_deadline")
            evidence["phase"] = "BINDING_CHILD"
            result = bounded_process(readonly_command(route, version=version),
                cwd=staged._local_path(route["cwd"]),
                env=binding.runtime_environment(route, os.environ),
                timeout=min(30, remaining), capture_full=True, require_tree_exit=True)
            output, step = validate_process(result)
            step["name"] = "cli_version" if version else "loaded_runtime"
            evidence["steps"].append(step)
            if version:
                need(re.search(r"(?im)^Freqtrade Version:\s*freqtrade\s+2026\.9\s*$", output),
                     "cli_version_mismatch")
            else:
                loaded = json.loads(output)
                need(loaded == route["expected_loaded"], "loaded_identity_changed")
                evidence["loaded"] = loaded
            need(prepare() == proof, "custody_or_source_changed")
        need(time.monotonic()-started <= MAX_SECONDS, "maintenance_deadline")
        evidence.update(status_ok=True, result_status="success",
            phase="TASK_SCOPED_2026_9_METADATA_VALIDATED_CLI_NOT_TESTED",
            runtime_profile=binding.PROFILE, actual_cwd=route["cwd"],
            resolved_future_workspace=resolved, custody_record_sha256=custody_sha,
            claim_id=ctx[0], worker_generation=ctx[1], package_hash=ctx[2],
            worker_source_hash=ctx[3], manifest_identity_hash=ctx[4],
            original_install_receipt_sha256=observation.RECEIPT_SHA256,
            temporary_process_selection_restored_on_exit=True)
    except Exception as exc:
        evidence.update(phase="HELD", exception_class=type(exc).__name__,
                        failure_reason=str(exc) if isinstance(exc, ProbeError) else "adoption_probe_unproven",
                        exception_text_exported=False)
        process = getattr(exc, "process_result", None)
        if isinstance(process, dict):
            evidence["failed_process"] = {k:process.get(k) for k in (
                "returncode", "timeout", "tree_exit_confirmed", "tree_exit_receipt")}
    return evidence
