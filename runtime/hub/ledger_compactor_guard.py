#!/usr/bin/env python3
"""Auditable hot/cold ledger compactor and restore drill.

Normal cron operation is check-only.  ``--restore-drill`` snapshots the active
results ledger under its writer lock, builds a cold gzip plus hot JSONL
candidate, reconstructs the exact snapshot, and proves byte-for-byte recovery.
It never replaces the active results ledger.  A real results apply remains
blocked until an approved quiet window uses the same lock and a post-cut
append-only baseline migration.
"""
# LEDGER_READER_MODE: streaming_compactor

from __future__ import annotations

import argparse
import fcntl
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jsonl_safe_reader import load_quarantine_index

ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
BACKUPS = ROOT / "08_backups" / "ledger_compactor_guard"
REPORTS = ROOT / "04_reports"
MANIFEST = LEDGERS / "compaction_manifest.jsonl"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"

TARGETS = {
    "heartbeats.jsonl": {
        "strategy": "line_tail",
        "hot_lines": 20000,
        "apply": True,
    },
    "results.jsonl": {
        "strategy": "time_and_byte_tail",
        "hot_days": 14,
        "min_hot_bytes": 256 * 1024 * 1024,
        "apply": False,
    },
    "evidence_index.jsonl": {
        "strategy": "line_tail",
        "hot_lines": 50000,
        "apply": False,
    },
}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def append_jsonl(path: Path, payload: dict):
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def atomic_json(path: Path, payload: dict):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def line_count(path: Path):
    with path.open("rb") as handle:
        return sum(1 for _ in handle)


def _quarantine(path: Path):
    return load_quarantine_index(path)


def validate_jsonl(path: Path, *, gzip_file=False, quarantine_source=None):
    quarantine = _quarantine(quarantine_source or path)
    opener = gzip.open if gzip_file else open
    valid = 0
    quarantined = 0
    errors = []
    with opener(path, "rb") as handle:
        for number, raw in enumerate(handle, 1):
            stripped = raw.strip()
            if not stripped:
                continue
            digest = hashlib.sha256(stripped).hexdigest()
            if digest in quarantine:
                quarantined += 1
                continue
            try:
                row = json.loads(stripped)
                if not isinstance(row, dict):
                    raise ValueError("JSONL_RECORD_NOT_OBJECT")
                valid += 1
            except Exception as exc:
                errors.append(
                    {
                        "line": number,
                        "sha256": digest,
                        "error": str(exc)[:300],
                    }
                )
    return {
        "status": "pass" if not errors else "fail",
        "valid_lines": valid,
        "quarantined_lines": quarantined,
        "errors": errors[:100],
    }


def _consistent_copy(path: Path, destination: Path):
    """Copy one exact active-ledger image while cooperative writers wait."""
    lock_path = path.with_name(path.name + ".lock")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as lock:
        started = time.monotonic()
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        before = path.stat()
        with path.open("rb") as source, destination.open("wb") as target:
            shutil.copyfileobj(source, target, length=4 * 1024 * 1024)
            target.flush()
            os.fsync(target.fileno())
        after = path.stat()
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    stable = (
        before.st_ino == after.st_ino
        and before.st_size == after.st_size
        and before.st_mtime_ns == after.st_mtime_ns
    )
    return {
        "stable_under_lock": stable,
        "lock_seconds": round(time.monotonic() - started, 3),
        "source_inode": before.st_ino,
        "source_size_bytes": before.st_size,
        "source_mtime_ns": before.st_mtime_ns,
        "snapshot_size_bytes": destination.stat().st_size,
        "snapshot_sha256": sha256(destination),
    }


def _parse_timestamp(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def choose_results_cut(snapshot: Path, policy: dict):
    """Keep both a recent time window and a minimum byte tail."""
    size = snapshot.stat().st_size
    min_hot = min(size, int(policy["min_hot_bytes"]))
    byte_target = max(0, size - min_hot)
    cutoff_time = datetime.now(timezone.utc) - timedelta(days=policy["hot_days"])
    quarantine = _quarantine(LEDGERS / "results.jsonl")
    byte_cut = None
    time_cut = None
    offset = 0
    lines = 0
    with snapshot.open("rb") as handle:
        for raw in handle:
            start = offset
            offset += len(raw)
            lines += 1
            if byte_cut is None and start >= byte_target:
                byte_cut = start
            if time_cut is None:
                stripped = raw.strip()
                digest = hashlib.sha256(stripped).hexdigest()
                if digest in quarantine:
                    continue
                try:
                    row = json.loads(stripped)
                except Exception:
                    continue
                timestamp = _parse_timestamp(
                    row.get("timestamp") or row.get("created_at")
                )
                if timestamp and timestamp >= cutoff_time:
                    time_cut = start
    candidates = [value for value in (byte_cut, time_cut) if value is not None]
    cut = min(candidates) if candidates else 0
    return {
        "cut_offset": cut,
        "source_lines": lines,
        "source_size_bytes": size,
        "hot_bytes": size - cut,
        "cold_bytes": cut,
        "byte_cut_offset": byte_cut,
        "time_cut_offset": time_cut,
        "hot_days": policy["hot_days"],
        "min_hot_bytes": min_hot,
        "cutoff_time": cutoff_time.isoformat(),
    }


def split_snapshot(snapshot: Path, cut: int, archive: Path, hot: Path):
    with snapshot.open("rb") as source, gzip.open(
        archive, "wb", compresslevel=6
    ) as cold, hot.open("wb") as hot_handle:
        remaining = cut
        while remaining:
            chunk = source.read(min(4 * 1024 * 1024, remaining))
            if not chunk:
                raise RuntimeError("SNAPSHOT_SHORTER_THAN_CUT")
            cold.write(chunk)
            remaining -= len(chunk)
        shutil.copyfileobj(source, hot_handle, length=4 * 1024 * 1024)
        hot_handle.flush()
        os.fsync(hot_handle.fileno())


def reconstruct(archive: Path, hot: Path, restored: Path):
    with restored.open("wb") as target:
        with gzip.open(archive, "rb") as cold:
            shutil.copyfileobj(cold, target, length=4 * 1024 * 1024)
        with hot.open("rb") as source:
            shutil.copyfileobj(source, target, length=4 * 1024 * 1024)
        target.flush()
        os.fsync(target.fileno())


def results_restore_drill(stamp: str):
    source = LEDGERS / "results.jsonl"
    target_dir = BACKUPS / f"results_restore_drill_{stamp}"
    target_dir.mkdir(parents=True, exist_ok=False)
    snapshot = target_dir / "results.jsonl.full.rollback"
    archive = target_dir / "results.jsonl.cold.prefix.jsonl.gz"
    hot = target_dir / "results.jsonl.hot.candidate"
    restored = target_dir / "results.jsonl.restored.tmp"

    copy_proof = _consistent_copy(source, snapshot)
    if not copy_proof["stable_under_lock"]:
        raise RuntimeError("UNCOOPERATIVE_WRITER_CHANGED_RESULTS_DURING_LOCK")
    source_validation = validate_jsonl(
        snapshot, quarantine_source=source
    )
    if source_validation["status"] != "pass":
        raise RuntimeError(
            "SNAPSHOT_HAS_UNQUARANTINED_JSONL_ERRORS: "
            + json.dumps(source_validation["errors"][:3])
        )
    cut = choose_results_cut(snapshot, TARGETS["results.jsonl"])
    if cut["cut_offset"] <= 0:
        raise RuntimeError("NO_COLD_PREFIX_SELECTED")
    split_snapshot(snapshot, cut["cut_offset"], archive, hot)
    cold_validation = validate_jsonl(
        archive, gzip_file=True, quarantine_source=source
    )
    hot_validation = validate_jsonl(hot, quarantine_source=source)
    reconstruct(archive, hot, restored)
    restored_sha = sha256(restored)
    exact = (
        restored.stat().st_size == snapshot.stat().st_size
        and restored_sha == copy_proof["snapshot_sha256"]
    )
    restore_validation = validate_jsonl(
        restored, quarantine_source=source
    )
    restored.unlink()

    manifest = {
        "event": "results_compactor_restore_drill",
        "timestamp": now_iso(),
        "status": (
            "pass"
            if exact
            and cold_validation["status"] == "pass"
            and hot_validation["status"] == "pass"
            and restore_validation["status"] == "pass"
            else "fail"
        ),
        "active_results_mutated": False,
        "source": str(source),
        "copy_proof": copy_proof,
        "selection": cut,
        "artifacts": {
            "full_rollback": str(snapshot),
            "full_rollback_sha256": copy_proof["snapshot_sha256"],
            "cold_archive": str(archive),
            "cold_archive_sha256": sha256(archive),
            "cold_archive_size_bytes": archive.stat().st_size,
            "hot_candidate": str(hot),
            "hot_candidate_sha256": sha256(hot),
            "hot_candidate_size_bytes": hot.stat().st_size,
        },
        "validation": {
            "source": source_validation,
            "cold": cold_validation,
            "hot": hot_validation,
            "restored": restore_validation,
            "restored_sha256": restored_sha,
            "byte_exact_restore": exact,
        },
        "potential_release_bytes": snapshot.stat().st_size - hot.stat().st_size,
        "apply_gate": {
            "restore_drill_passed": exact,
            "quiet_window_required": True,
            "approved_window_required": True,
            "append_only_baseline_migration_required": True,
            "active_apply_performed": False,
        },
    }
    manifest_path = target_dir / "restore_drill_manifest.json"
    atomic_json(manifest_path, manifest)
    report_path = REPORTS / "results_compactor_restore_drill_latest.json"
    manifest["manifest_path"] = str(manifest_path)
    manifest["report_path"] = str(report_path)
    atomic_json(manifest_path, manifest)
    atomic_json(report_path, manifest)
    append_jsonl(MANIFEST, manifest)
    append_jsonl(
        SELF_AUDIT,
        {
            "event": "self_audit_action",
            "timestamp": manifest["timestamp"],
            "organ": "results_compactor_restore_drill",
            "action": "non_destructive_restore_drill",
            "status": manifest["status"],
            "report_path": str(report_path),
            "active_results_mutated": False,
        },
    )
    return manifest


def _load_apply_approval(path: Path):
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("approval_type") != "results_compactor_apply":
        raise RuntimeError("INVALID_APPROVAL_TYPE")
    if document.get("approved") is not True:
        raise RuntimeError("APPROVAL_NOT_GRANTED")
    if document.get("approved_by") != "mingshan":
        raise RuntimeError("APPROVAL_OWNER_MUST_BE_MINGSHAN")
    expires = _parse_timestamp(document.get("expires_at"))
    if not expires or expires <= datetime.now(timezone.utc):
        raise RuntimeError("APPROVAL_EXPIRED")
    return document


def _service_state(name: str):
    result = subprocess.run(
        ["systemctl", "is-active", name],
        text=True,
        capture_output=True,
        timeout=10,
    )
    return (result.stdout or result.stderr or "").strip()


def _reset_incremental_results_state():
    state_path = LEDGERS / "jsonl_incremental_integrity_state.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {"state_path": str(state_path), "entry_removed": False}
    files = state.get("files")
    removed = isinstance(files, dict) and files.pop("results.jsonl", None) is not None
    if removed:
        atomic_json(state_path, state)
    return {"state_path": str(state_path), "entry_removed": removed}


def apply_results_compaction(stamp: str, approval_path: Path):
    """Apply only inside a separately approved, already-stopped API window."""
    approval = _load_apply_approval(approval_path)
    service_states = {
        name: _service_state(name)
        for name in (
            "cloud-hub-api.service",
            "quant-fabric-self-operating-daemon.service",
        )
    }
    if any(state == "active" for state in service_states.values()):
        raise RuntimeError(
            "QUIET_WINDOW_SERVICES_STILL_ACTIVE: "
            + json.dumps(service_states, sort_keys=True)
        )

    source = LEDGERS / "results.jsonl"
    lock_path = source.with_name(source.name + ".lock")
    target_dir = BACKUPS / f"results_apply_{stamp}"
    target_dir.mkdir(parents=True, exist_ok=False)
    rollback = target_dir / "results.jsonl.full.rollback"
    archive = target_dir / "results.jsonl.cold.prefix.jsonl.gz"
    hot_tmp = source.with_name(source.name + ".compactor.apply.tmp")
    prepared_manifest = target_dir / "prepared_manifest.json"
    original_mode = source.stat().st_mode & 0o777

    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        before = source.stat()
        before_sha = sha256(source)
        expected_sha = str(approval.get("expected_source_sha256") or "")
        if expected_sha and expected_sha != before_sha:
            raise RuntimeError("SOURCE_SHA_DOES_NOT_MATCH_APPROVAL")
        source_validation = validate_jsonl(source)
        if source_validation["status"] != "pass":
            raise RuntimeError("SOURCE_HAS_UNQUARANTINED_JSONL_ERRORS")
        shutil.copy2(source, rollback)
        cut = choose_results_cut(source, TARGETS["results.jsonl"])
        split_snapshot(source, cut["cut_offset"], archive, hot_tmp)
        cold_validation = validate_jsonl(
            archive, gzip_file=True, quarantine_source=source
        )
        hot_validation = validate_jsonl(hot_tmp, quarantine_source=source)
        if (
            cold_validation["status"] != "pass"
            or hot_validation["status"] != "pass"
        ):
            raise RuntimeError("CANDIDATE_VALIDATION_FAILED")
        prepared = {
            "event": "results_compactor_apply_prepared",
            "timestamp": now_iso(),
            "approval_path": str(approval_path),
            "approval_window_id": approval.get("window_id"),
            "service_states": service_states,
            "before": {
                "inode": before.st_ino,
                "size_bytes": before.st_size,
                "sha256": before_sha,
            },
            "selection": cut,
            "rollback": str(rollback),
            "rollback_sha256": sha256(rollback),
            "archive": str(archive),
            "archive_sha256": sha256(archive),
            "hot_candidate_sha256": sha256(hot_tmp),
            "cold_validation": cold_validation,
            "hot_validation": hot_validation,
            "status": "prepared_not_switched",
        }
        atomic_json(prepared_manifest, prepared)
        os.chmod(hot_tmp, original_mode)
        os.replace(hot_tmp, source)
        after = source.stat()
        after_sha = sha256(source)
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    integrity_reset = _reset_incremental_results_state()
    rollback_script = target_dir / "rollback_results_compaction.sh"
    rollback_script.write_text(
        "#!/bin/bash\n"
        "set -euo pipefail\n"
        "test \"$(systemctl is-active cloud-hub-api.service || true)\" != active\n"
        "test \"$(systemctl is-active quant-fabric-self-operating-daemon.service || true)\" != active\n"
        "(\n"
        "  flock -x 9\n"
        f"  cp -a {rollback} {source}.rollback.tmp\n"
        f"  chmod {oct(original_mode)[2:]} {source}.rollback.tmp\n"
        f"  mv {source}.rollback.tmp {source}\n"
        f") 9>{source}.lock\n"
        f"{ROOT}/06_services/cloud-hub-api/venv/bin/python "
        f"{ROOT}/10_scripts/append_only_guard.py snapshot\n"
        "systemctl start cloud-hub-api.service\n"
        "systemctl start quant-fabric-self-operating-daemon.service\n",
        encoding="utf-8",
    )
    os.chmod(rollback_script, 0o700)
    report = {
        **prepared,
        "event": "results_compactor_applied",
        "timestamp": now_iso(),
        "status": "applied_requires_post_restart_smoke",
        "after": {
            "inode": after.st_ino,
            "size_bytes": after.st_size,
            "sha256": after_sha,
        },
        "released_bytes": before.st_size - after.st_size,
        "integrity_state_reset": integrity_reset,
        "rollback_script": str(rollback_script),
        "active_results_mutated": True,
    }
    report_path = REPORTS / "results_compactor_apply_latest.json"
    atomic_json(target_dir / "apply_manifest.json", report)
    atomic_json(report_path, report)
    append_jsonl(MANIFEST, {**report, "report_path": str(report_path)})
    append_jsonl(
        SELF_AUDIT,
        {
            "event": "self_audit_action",
            "timestamp": report["timestamp"],
            "organ": "results_compactor",
            "action": "approved_quiet_window_apply",
            "status": report["status"],
            "report_path": str(report_path),
            "rollback_script": str(rollback_script),
        },
    )
    return report


def quiet_check(seconds: int):
    path = LEDGERS / "results.jsonl"
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a+") as lock:
        started = time.monotonic()
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        before = path.stat()
        time.sleep(max(1, seconds))
        after = path.stat()
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    stable = (
        before.st_ino == after.st_ino
        and before.st_size == after.st_size
        and before.st_mtime_ns == after.st_mtime_ns
    )
    report = {
        "event": "results_compactor_quiet_window_check",
        "timestamp": now_iso(),
        "status": "pass" if stable else "fail",
        "seconds": round(time.monotonic() - started, 3),
        "lock_path": str(lock_path),
        "source_inode": before.st_ino,
        "before_size": before.st_size,
        "after_size": after.st_size,
        "cooperative_writers_quiet": stable,
        "active_results_mutated": False,
    }
    report_path = REPORTS / "results_compactor_quiet_window_latest.json"
    atomic_json(report_path, report)
    report["report_path"] = str(report_path)
    return report


def compact_line_tail(path: Path, hot_lines: int, stamp: str):
    total_lines = line_count(path)
    if total_lines <= hot_lines:
        return {
            "path": str(path),
            "status": "below_threshold",
            "lines_kept": total_lines,
        }
    cold_lines = total_lines - hot_lines
    validation = validate_jsonl(path)
    if validation["status"] != "pass":
        raise RuntimeError("UNQUARANTINED_JSONL_ERRORS")
    target_dir = BACKUPS / stamp
    target_dir.mkdir(parents=True, exist_ok=True)
    rollback = target_dir / f"{path.name}.full.rollback"
    archive = target_dir / f"{path.name}.cold.jsonl.gz"
    shutil.copy2(path, rollback)
    tmp = path.with_name(path.name + ".compactor.tmp")
    with path.open("rb") as source, gzip.open(
        archive, "wb", compresslevel=6
    ) as cold_handle, tmp.open("wb") as hot_handle:
        for line_no, line in enumerate(source, 1):
            if line_no <= cold_lines:
                cold_handle.write(line)
            else:
                hot_handle.write(line)
        hot_handle.flush()
        os.fsync(hot_handle.fileno())
    before = {"size": path.stat().st_size, "sha256": sha256(path)}
    os.replace(tmp, path)
    after = {"size": path.stat().st_size, "sha256": sha256(path)}
    return {
        "path": str(path),
        "status": "compacted",
        "cold_lines": cold_lines,
        "hot_lines": hot_lines,
        "archive": str(archive),
        "archive_sha256": sha256(archive),
        "rollback": str(rollback),
        "rollback_sha256": sha256(rollback),
        "before": before,
        "after": after,
        "released_bytes": before["size"] - after["size"],
    }


def check_report(apply: bool, stamp: str):
    targets = []
    for name, policy in TARGETS.items():
        path = LEDGERS / name
        if not path.exists():
            targets.append({"path": str(path), "status": "missing"})
            continue
        record = {
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "sha256": sha256(path),
            "strategy": policy["strategy"],
            "apply_allowed": policy["apply"],
        }
        if policy["strategy"] == "line_tail":
            record["hot_lines_policy"] = policy["hot_lines"]
        else:
            record.update(
                {
                    "hot_days_policy": policy["hot_days"],
                    "min_hot_bytes_policy": policy["min_hot_bytes"],
                }
            )
        if apply and policy["apply"]:
            record.update(
                compact_line_tail(path, policy["hot_lines"], stamp)
            )
        elif apply:
            record["status"] = "apply_blocked_pending_approved_quiet_window"
        else:
            record["status"] = "check_only"
        targets.append(record)
    return {
        "event": "ledger_compactor_guard",
        "timestamp": now_iso(),
        "mode": "apply" if apply else "check_only",
        "targets": targets,
        "safety": {
            "evidence_inbox_deleted": False,
            "results_mutated": False,
            "results_restore_drill_command": "--restore-drill",
            "results_apply_requires_approved_quiet_window": True,
            "archive_preserves_original_bytes": True,
        },
    }


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--restore-drill", action="store_true")
    mode.add_argument("--quiet-check", action="store_true")
    mode.add_argument("--apply-results", action="store_true")
    parser.add_argument("--quiet-seconds", type=int, default=5)
    parser.add_argument("--approval-file", type=Path)
    args = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    if args.apply_results:
        if not args.approval_file:
            parser.error("--apply-results requires --approval-file")
        report = apply_results_compaction(stamp, args.approval_file)
    elif args.restore_drill:
        report = results_restore_drill(stamp)
    elif args.quiet_check:
        report = quiet_check(args.quiet_seconds)
    else:
        report = check_report(bool(args.apply), stamp)
        report_path = REPORTS / "ledger_compactor_guard_latest.json"
        atomic_json(report_path, report)
        append_jsonl(MANIFEST, {**report, "report_path": str(report_path)})
        append_jsonl(
            SELF_AUDIT,
            {
                "event": "self_audit_action",
                "timestamp": report["timestamp"],
                "organ": "ledger_compactor_guard",
                "action": report["mode"],
                "status": "completed",
                "report_path": str(report_path),
                "silent": True,
            },
        )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.get("status", "pass") != "fail" else 1


if __name__ == "__main__":
    raise SystemExit(main())
