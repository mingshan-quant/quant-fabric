"""Narrow original Worker maintenance; no result settlement or new execution."""
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import platform
import re

import qf_worker_lifecycle as custody
import qf_freqtrade_candidate_observation as observation
import qf_freqtrade_staged_upgrade as staged

CONTRACT = "freqtrade-upgrade-worker-lifecycle-20261008-v1"
ROOT = Path(r"C:\quant-fabric\workers\local-01\work")
_DIAGNOSTIC_CODES = frozenset({
    "native_original_worker_required", "maintenance_scope_required",
    "fixed_maintenance_required", "true_envelope_guards_required",
    "current_claim_required", "unsupported_operation",
    "original_work_directory_required", "original_outbox_directory_required",
    "hold_inventory_bound", "held_original_identity_mismatch",
    "held_filename_mismatch", "hold_semantics_mismatch",
    "held_payload_identity_mismatch", "held_original_mismatch",
    "held_pending_mismatch", "active_release_mismatch", "active_source_mismatch",
    "pointer_preimage_mismatch", "duplicate_json_key", "reparse_path_rejected",
    "hardlink_rejected", "nonregular_or_oversized_file", "file_changed_during_open",
    "file_changed_during_read", "immutable_bytes_conflict",
    "invalid_history_reference", "history_too_large", "history_hash_mismatch",
    "history_depth_mismatch", "invalid_history_pointer", "mixed_history_contract",
    "invalid_legacy_history", "current_pointer_too_large", "invalid_active_pointer",
    "pointer_changed_before_migration",
})
_DIAGNOSTIC_CLASSES = {
    custody.CustodyError: "CustodyError", OSError: "OSError",
    PermissionError: "PermissionError", FileNotFoundError: "FileNotFoundError",
    ValueError: "ValueError", json.JSONDecodeError: "JSONDecodeError",
    KeyError: "KeyError", TypeError: "TypeError", AttributeError: "AttributeError",
}


def _holds(outbox):
    directory = outbox / "result_conflicts"
    custody._plain(directory)
    found = []
    if not directory.exists():
        return found
    entries = list(directory.iterdir())
    custody._need(len(entries) <= 512, "hold_inventory_bound")
    expected = {"task_id": observation.TASK_ID, "node_id": observation.NODE_ID,
                "claim_id": observation.CLAIM_ID, "worker_generation": observation.GENERATION}
    for item in entries:
        custody._plain(item)
        marker = item / "hold.json"
        if not marker.exists():
            continue
        value = custody._json(custody._read(marker, custody.MAX_CURRENT_BYTES))
        if (value.get("identity") or {}).get("task_id") != observation.TASK_ID:
            continue
        custody._need(value["identity"] == expected, "held_original_identity_mismatch")
        custody._need(re.fullmatch("pending_result_" + re.escape(observation.TASK_ID) +
                      r"_[0-9]{1,12}\.json", value["filename"]) is not None and
                      item.name == custody._sha(value["filename"].encode()), "held_filename_mismatch")
        custody._need(value["status"] == "HELD_NOT_ACCEPTED" and value["reason"] in custody._FENCE_REASONS and
                      value["consumer"] in {"original_hub_governance_result_reconciliation",
                          "LocalWorker._flush_result_outbox; original Hub governance/authorized maintenance"} and
                      value["recovery"] == "explicit_original_identity_probe_after_authorized_hub_reconciliation",
                      "hold_semantics_mismatch")
        original = custody._read(item / "original.json", custody.MAX_RESULT_BYTES)
        payload = custody._json(original)["payload"]
        custody._need(all(payload.get(k) == v for k, v in expected.items()), "held_payload_identity_mismatch")
        custody._need(custody._sha(original) == value["original_sha256"] and
                      len(original) == value["size_bytes"], "held_original_mismatch")
        custody._need(custody._read(outbox / value["filename"], custody.MAX_RESULT_BYTES) == original,
                      "held_pending_mismatch")
        record = {k: value[k] for k in ("status", "original_sha256", "size_bytes", "filename", "reason")}
        record.update(identity=expected, credential_status="SET" if payload.get("lease_token") else "MISSING",
                      consumer="LocalWorker._flush_result_outbox; original Hub governance/authorized maintenance",
                      recovery="explicit_original_identity_probe_after_authorized_hub_reconciliation")
        timestamp = value.get("held_at")
        record["held_at"] = (timestamp if isinstance(timestamp, str) and
            re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+(?:Z|[+-][0-9:]+)", timestamp)
            else "UNPARSED_NOT_EXPORTED")
        record["marker_sha256"] = custody._sha(custody._read(marker, custody.MAX_CURRENT_BYTES))
        found.append(record)
    return found


def _configured_worker_path(value):
    value = str(value)
    if not PureWindowsPath(value).is_absolute():
        value = os.path.abspath(value)
    return staged._windows_path(value)


def run_maintenance(task_id, params, *, worker):
    evidence = {"status_ok": False, "contract": CONTRACT, "phase": "VALIDATING",
                "result_accepted": False, "research_run": False, "pointer_modified": False}
    path = None
    before_hash = None
    try:
        evidence['failure_stage'] = 'VALIDATING_NATIVE_SCOPE_AND_PARAMS'
        custody._need(platform.system() == "Windows" and worker.node_id == "local-01",
                      "native_original_worker_required")
        custody._need(task_id.startswith("qf-ft-upgrade-capacity-20261007-"), "maintenance_scope_required")
        allowed = {"worker_lifecycle_maintenance", "operation", "expected_pointer_sha256",
                   "live_forbidden", "deploy_forbidden"}
        custody._need(isinstance(params, dict) and set(params) <= allowed and
                      params.get("worker_lifecycle_maintenance") == CONTRACT, "fixed_maintenance_required")
        custody._need(all(params[k] is True for k in ("live_forbidden", "deploy_forbidden")
                          if k in params), "true_envelope_guards_required")
        evidence['failure_stage'] = 'VALIDATING_CURRENT_CLAIM'
        claim = worker._current_claim_context
        custody._need(worker.config.get("current_task") == task_id and claim.get("task_id") == task_id and
                      all(isinstance(claim.get(k), str) and 0 < len(claim[k]) <= 256
                          for k in ("claim_id", "lease_token", "worker_generation")) and
                      claim["worker_generation"] == worker._runtime_instance_id, "current_claim_required")
        operation = params.get("operation")
        custody._need(operation in ("inspect", "compact"), "unsupported_operation")
        evidence['failure_stage'] = 'VALIDATING_FIXED_WORK_AND_OUTBOX'
        work = Path(os.path.abspath(str(worker.work_dir)))
        custody._plain(work)
        custody._need(work == ROOT, "original_work_directory_required")
        configured_outbox = _configured_worker_path(worker.outbox_dir)
        result_outbox = _configured_worker_path(worker.result_outbox_dir)
        custody._need(result_outbox == configured_outbox / "results" and
                      observation.WORKER_ROOT in result_outbox.parents,
                      "original_outbox_directory_required")
        outbox = staged._local_path(str(result_outbox))
        custody._plain(outbox)
        evidence['failure_stage'] = 'VERIFYING_HELD_ORIGINAL_CUSTODY'
        holds = _holds(outbox)
        path = work / "active_worker_release.json"
        evidence['failure_stage'] = 'VERIFYING_ACTIVE_POINTER_SOURCE'
        raw = custody._read(path, custody.MAX_HISTORY_BYTES)
        pointer = custody._json(raw)
        release = Path(pointer["release_dir"])
        custody._plain(release)
        custody._need(release == Path(__file__).resolve().parent, "active_release_mismatch")
        source = custody._read(release / "local_worker_client.py", 4 * 1024 * 1024)
        custody._need(custody._sha(source) == pointer.get("source_hash") == worker._runtime_source_hash,
                      "active_source_mismatch")
        before_hash = custody._sha(raw)
        evidence.update(operation=operation, before_sha256=before_hash, before_bytes=len(raw),
                        source_hash=worker._runtime_source_hash, maintenance_claim_verified=True,
                        maintenance_claim_id=claim["claim_id"], worker_generation=claim["worker_generation"])
        evidence['failure_stage'] = 'COMPACTING_EXACT_POINTER' if operation == 'compact' else 'INSPECTING_POINTER'
        if operation == "compact":
            expected = params.get("expected_pointer_sha256")
            custody._need(isinstance(expected, str) and re.fullmatch("[0-9a-f]{64}", expected)
                          and expected == before_hash, "pointer_preimage_mismatch")
            pointer = custody.migrate_active_pointer(work, expected)
            evidence["pointer_modified"] = True
        elif "expected_pointer_sha256" in params:
            custody._need(params["expected_pointer_sha256"] == before_hash, "pointer_preimage_mismatch")
        after = custody._read(path, custody.MAX_HISTORY_BYTES)
        evidence.update(after_sha256=custody._sha(after), after_bytes=len(after),
                        status_ok=True, phase="MAINTENANCE_COMPLETED_NOT_ACCEPTANCE",
                        historical_reference=pointer.get("previous_release_ref"), holds=holds)
        evidence['failure_stage'] = None
        return evidence
    except (custody.CustodyError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        evidence.update(status_ok=False, phase="MAINTENANCE_HELD", failure_reason="LIFECYCLE_MAINTENANCE_FAILED")
        if isinstance(exc, custody.CustodyError) and str(exc) in _DIAGNOSTIC_CODES:
            evidence['failure_reason'] = str(exc)
        evidence['error_category'] = _DIAGNOSTIC_CLASSES.get(type(exc), "UNCLASSIFIED_MAINTENANCE_ERROR")
        if before_hash is not None and path is not None:
            try:
                current = custody._read(path, custody.MAX_HISTORY_BYTES)
                evidence.update(pointer_modified=custody._sha(current) != before_hash,
                                after_sha256=custody._sha(current), after_bytes=len(current))
            except (custody.CustodyError, OSError, ValueError):
                evidence.update(pointer_modified=None, pointer_state="UNKNOWN_REQUIRES_RECOVERY_READBACK")
        return evidence
