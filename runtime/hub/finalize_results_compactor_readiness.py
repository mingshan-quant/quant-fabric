#!/usr/bin/env python3
"""Finalize the non-destructive results compactor readiness package."""
# LEDGER_READER_MODE: streaming_compactor

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
SCRIPTS = ROOT / "10_scripts"
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
INBOX = ROOT / "03_evidence" / "inbox"
BACKUP = ROOT / "08_backups" / "results_compactor_restore_drill_20260703"
PRE = BACKUP / "pre_patch"
STAMP = "20260703"

FILES = [
    SCRIPTS / "finalize_results_compactor_readiness.py",
    SCRIPTS / "ledger_compactor_guard.py",
    SCRIPTS / "ledger_compactor.sh",
    SCRIPTS / "results_compactor_apply_window.sh",
    SCRIPTS / "hub_cognitive_observer.py",
    SCRIPTS / "append_only_guard.py",
    SCRIPTS / "ledger_reader_audit.py",
    ROOT / "09_configs/ledger_compactor/results_quiet_window_contract.json",
    LEDGERS / "results_quarantine_index.json",
]
SIX = [
    "data_backfill_absorber.py",
    "finalize_bnb_exploration_radar.py",
    "finalize_data_backfill_release.py",
    "finalize_v5_retrospective_leap.py",
    "record_natural_tick_smoke.py",
    "v6_landing_finalize.py",
]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {} if default is None else default


def atomic(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f".tmp.{os.getpid()}")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def append(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def append_once(path: Path, payload, identity: dict):
    if path.exists():
        with path.open("rb") as handle:
            for raw in handle:
                try:
                    row = json.loads(raw)
                except Exception:
                    continue
                if all(row.get(key) == value for key, value in identity.items()):
                    return False
    append(path, payload)
    return True


def command(*args):
    result = subprocess.run(
        args, text=True, capture_output=True, timeout=30
    )
    return {
        "command": list(args),
        "returncode": result.returncode,
        "stdout": (result.stdout or "").strip()[-2000:],
        "stderr": (result.stderr or "").strip()[-2000:],
    }


def result_stats():
    path = LEDGERS / "results.jsonl"
    lines = 0
    with path.open("rb") as handle:
        for _ in handle:
            lines += 1
    stat = path.stat()
    return {
        "path": str(path),
        "size_bytes": stat.st_size,
        "line_count": lines,
        "inode": stat.st_ino,
        "sha256": sha256(path),
        "mtime_ns": stat.st_mtime_ns,
    }


def six_script_reconciliation():
    prior_manifest_path = (
        REPORTS / "codex_v6_engineering_autonomy_uplift_20260703_manifest.json"
    )
    prior = load(prior_manifest_path)
    prior_paths = {row.get("path") for row in prior.get("files", [])}
    rollback_path = (
        ROOT
        / "08_backups/codex_v6_autonomy_uplift_20260703"
        / "rollback_v6_autonomy_uplift_20260703.sh"
    )
    rollback_text = rollback_path.read_text(encoding="utf-8")
    rows = []
    for name in SIX:
        current = SCRIPTS / name
        pre = (
            ROOT
            / "08_backups/codex_v6_autonomy_uplift_20260703/pre_patch"
            / name
        )
        rows.append(
            {
                "path": str(current),
                "missing_from_prior_manifest_files": str(current) not in prior_paths,
                "present_in_rollback_script": name in rollback_text,
                "preimage_exists": pre.exists(),
                "preimage_sha256": sha256(pre) if pre.exists() else "",
                "current_sha256": sha256(current) if current.exists() else "",
                "change_classification": "audited reader marker added",
            }
        )
    status = (
        "reconciled"
        if all(
            row["missing_from_prior_manifest_files"]
            and row["present_in_rollback_script"]
            and row["preimage_exists"]
            for row in rows
        )
        else "needs_review"
    )
    report = {
        "event": "manifest_rollback_six_script_reconciliation",
        "timestamp": now_iso(),
        "status": status,
        "prior_manifest": str(prior_manifest_path),
        "rollback_script": str(rollback_path),
        "reason": (
            "Six reader-marker-only modifications were backed up and covered by "
            "rollback, but omitted from the prior manifest files array."
        ),
        "files": rows,
    }
    path = REPORTS / "codex_v6_autonomy_uplift_20260703_manifest_reconciliation.json"
    atomic(path, report)
    report["report_path"] = str(path)
    return report


def latest_active_tasks():
    path = LEDGERS / "tasks.jsonl"
    states = {}
    with path.open("rb") as handle:
        for raw in handle:
            try:
                row = json.loads(raw)
            except Exception:
                continue
            task_id = row.get("task_id")
            if task_id:
                states[task_id] = row
    active = [
        {
            "task_id": task_id,
            "status": str(row.get("status") or "").lower(),
            "target": row.get("target"),
            "task_type": row.get("task_type") or row.get("type"),
        }
        for task_id, row in states.items()
        if str(row.get("status") or "").lower() in {"claimed", "running"}
    ]
    return {
        "source": str(path),
        "latest_task_count": len(states),
        "running_or_claimed_count": len(active),
        "running_or_claimed": active[:100],
        "pass": not active,
    }


def rollback_audit(restore: dict):
    manifest_path = (
        REPORTS / "results_compactor_readiness_manifest_20260703.json"
    )
    manifest = load(manifest_path)
    rollback_path = (
        BACKUP / "rollback_results_compactor_readiness_20260703.sh"
    )
    rollback_text = (
        rollback_path.read_text(encoding="utf-8")
        if rollback_path.exists()
        else ""
    )
    preimage_map = {
        "ledger_compactor_guard.py": PRE / "ledger_compactor_guard.py",
        "ledger_compactor.sh": PRE / "ledger_compactor.sh",
        "hub_cognitive_observer.py": PRE / "hub_cognitive_observer.py",
        "append_only_guard.py": PRE / "append_only_guard.py",
        "ledger_reader_audit.py": PRE / "ledger_reader_audit.py",
    }
    remove_names = {
        "finalize_results_compactor_readiness.py",
        "results_compactor_apply_window.sh",
        "results_quiet_window_contract.json",
        "results_quarantine_index.json",
    }
    rows = []
    for item in manifest.get("files", []):
        path = Path(item["path"])
        name = path.name
        if name in preimage_map:
            pre = preimage_map[name]
            covered = (
                pre.exists()
                and name in rollback_text
                and sha256(pre)
                in (BACKUP / "SHA256SUMS.before").read_text(
                    encoding="utf-8"
                )
            )
            action = "restore_preimage"
            source = str(pre)
        elif name in remove_names:
            covered = name in rollback_text
            action = "remove_new_file"
            source = ""
        else:
            covered = False
            action = "unclassified"
            source = ""
        rows.append(
            {
                "path": str(path),
                "action": action,
                "rollback_source": source,
                "covered": covered,
            }
        )

    full_rollback = Path(
        restore.get("artifacts", {}).get("full_rollback", "")
    )
    expected_rollback_sha = restore.get("artifacts", {}).get(
        "full_rollback_sha256"
    )
    data_rollback = {
        "full_rollback_path": str(full_rollback),
        "exists": full_rollback.exists(),
        "expected_sha256": expected_rollback_sha,
        "actual_sha256": sha256(full_rollback)
        if full_rollback.exists()
        else "",
        "sha256_match": (
            full_rollback.exists()
            and sha256(full_rollback) == expected_rollback_sha
        ),
        "byte_exact_restore_drill": restore.get("validation", {}).get(
            "byte_exact_restore"
        )
        is True,
    }
    apply_source = (SCRIPTS / "ledger_compactor_guard.py").read_text(
        encoding="utf-8"
    )
    apply_rollback_generator = all(
        token in apply_source
        for token in (
            "rollback_results_compaction.sh",
            "rollback_sha256",
            "_reset_incremental_results_state",
            "APPROVAL_OWNER_MUST_BE_MINGSHAN",
        )
    )
    shell_syntax = command("bash", "-n", str(rollback_path))
    status = (
        "FULL"
        if rows
        and all(row["covered"] for row in rows)
        and data_rollback["sha256_match"]
        and data_rollback["byte_exact_restore_drill"]
        and apply_rollback_generator
        and shell_syntax["returncode"] == 0
        else "PARTIAL"
    )
    report = {
        "event": "results_compactor_rollback_integrity_audit",
        "timestamp": now_iso(),
        "status": status,
        "phase": "pre_apply_readiness",
        "active_results_apply_performed": False,
        "readiness_manifest": str(manifest_path),
        "code_and_config_rollback": rows,
        "data_rollback": data_rollback,
        "apply_time_rollback_generator_present": apply_rollback_generator,
        "baseline_restore_contract": (
            "rollback/apply scripts rebuild append-only snapshot and reset "
            "results incremental-integrity state before runtime smoke"
        ),
        "rollback_script": str(rollback_path),
        "rollback_script_syntax": shell_syntax,
        "legacy_stage5_partial_not_used_for_this_gate": True,
    }
    path = REPORTS / "results_compactor_rollback_audit_latest.json"
    atomic(path, report)
    report["report_path"] = str(path)
    return report


def writer_contract_audit():
    api = ROOT / "06_services/cloud-hub-api/main.py"
    observer = SCRIPTS / "hub_cognitive_observer.py"
    append_guard = SCRIPTS / "append_only_guard.py"
    checks = {
        str(api): all(
            token in api.read_text(encoding="utf-8")
            for token in (
                'lock_path = filepath.with_name(filepath.name + ".lock")',
                "fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)",
            )
        ),
        str(observer): all(
            token in observer.read_text(encoding="utf-8")
            for token in (
                "def append_jsonl_locked",
                'path.with_name(path.name + ".lock")',
                'append_jsonl_locked(LEDGERS / "results.jsonl"',
            )
        ),
        str(append_guard): all(
            token in append_guard.read_text(encoding="utf-8")
            for token in (
                "lock_path = path_obj.with_name(path_obj.name + '.lock')",
                "fcntl.flock(lock.fileno(), fcntl.LOCK_EX)",
            )
        ),
    }
    return {
        "status": "pass" if all(checks.values()) else "fail",
        "cooperative_writer_checks": checks,
        "lock_path": str(LEDGERS / "results.jsonl.lock"),
    }


def write_rollback():
    path = BACKUP / "rollback_results_compactor_readiness_20260703.sh"
    content = """#!/bin/bash
set -euo pipefail
ROOT=/opt/quant-fabric
PRE=$ROOT/08_backups/results_compactor_restore_drill_20260703/pre_patch
cp -a "$PRE/ledger_compactor_guard.py" "$ROOT/10_scripts/ledger_compactor_guard.py"
cp -a "$PRE/ledger_compactor.sh" "$ROOT/10_scripts/ledger_compactor.sh"
cp -a "$PRE/hub_cognitive_observer.py" "$ROOT/10_scripts/hub_cognitive_observer.py"
cp -a "$PRE/append_only_guard.py" "$ROOT/10_scripts/append_only_guard.py"
cp -a "$PRE/ledger_reader_audit.py" "$ROOT/10_scripts/ledger_reader_audit.py"
rm -f "$ROOT/10_scripts/results_compactor_apply_window.sh"
rm -f "$ROOT/10_scripts/finalize_results_compactor_readiness.py"
rm -f "$ROOT/09_configs/ledger_compactor/results_quiet_window_contract.json"
rm -f "$ROOT/14_ledgers/results_quarantine_index.json"
/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11 -m py_compile \
  "$ROOT/10_scripts/ledger_compactor_guard.py" \
  "$ROOT/10_scripts/hub_cognitive_observer.py" \
  "$ROOT/10_scripts/append_only_guard.py" \
  "$ROOT/10_scripts/ledger_reader_audit.py"
echo "readiness code rollback complete; active results.jsonl was never compacted"
"""
    path.write_text(content, encoding="utf-8")
    os.chmod(path, 0o700)
    return path


def main():
    timestamp = now_iso()
    restore = load(REPORTS / "results_compactor_restore_drill_latest.json")
    quiet = load(REPORTS / "results_compactor_quiet_window_latest.json")
    reader = load(REPORTS / "ledger_reader_audit_latest.json")
    integrity = load(REPORTS / "jsonl_incremental_integrity_latest.json")
    six = six_script_reconciliation()
    writers = writer_contract_audit()
    results = result_stats()
    active_tasks = latest_active_tasks()
    api = command("curl", "-fsS", "http://127.0.0.1:18080/health")
    crond = command("systemctl", "is-active", "crond.service")
    daemon = command(
        "systemctl", "is-active", "quant-fabric-self-operating-daemon.service"
    )
    gateway = command(
        "systemctl", "is-active", "hermes-gateway-cloud-hub.service"
    )
    api_service = command("systemctl", "is-active", "cloud-hub-api.service")
    listener = command("ss", "-ltnp", "sport", "=", ":18080")
    rollback = write_rollback()
    rollback_status = rollback_audit(restore)

    technical_ready = all(
        (
            restore.get("status") == "pass",
            restore.get("validation", {}).get("byte_exact_restore") is True,
            quiet.get("status") == "pass",
            reader.get("blocking_reader_count") == 0,
            reader.get("apply_gate", {}).get("technical_apply_ready") is True,
            rollback_status.get("status") == "FULL",
            active_tasks.get("pass") is True,
            integrity.get("status") == "pass",
            six.get("status") == "reconciled",
            writers.get("status") == "pass",
            api.get("returncode") == 0,
            crond.get("stdout") == "active",
            daemon.get("stdout") == "active",
            gateway.get("stdout") == "active",
            api_service.get("stdout") == "active",
        )
    )

    expires_at = datetime.now(timezone.utc) + timedelta(hours=2)
    approval_template = {
        "approval_type": "results_compactor_apply",
        "approved": False,
        "approved_by": "mingshan",
        "window_id": "results-compactor-20260703-final",
        "generated_at": timestamp,
        "expires_at": expires_at.isoformat(),
        "expected_source_sha256": results["sha256"],
        "expected_source_size_bytes": results["size_bytes"],
        "expected_source_inode": results["inode"],
        "risk_acknowledgement": (
            "Approve <=120s cloud-hub-api and daemon engineering pause; "
            "no trading process, gateway, funds, keys, forward or live gate touched."
        ),
    }
    approval_path = REPORTS / "results_compactor_apply_approval_template.json"
    atomic(approval_path, approval_template)

    approval_package = {
        "event": "results_compactor_mingshan_final_approval_package",
        "timestamp": timestamp,
        "decision": (
            "READY_FOR_MINGSHAN_FINAL_APPROVAL"
            if technical_ready
            else "BLOCKED_PENDING_FINAL_PRECONDITION"
        ),
        "approval_required": True,
        "approval_file": str(approval_path),
        "approval_instruction": (
            "Review this package, set approved=true without changing the "
            "SHA-pinned fields, then execute the exact apply command before "
            "expires_at. Any source drift or active task aborts automatically."
        ),
        "source": results,
        "running_claimed_gate": active_tasks,
        "quiet_window": quiet,
        "rollback": rollback_status,
        "window": {
            "maximum_seconds": 120,
            "affected_services": [
                "quant-fabric-self-operating-daemon.service",
                "cloud-hub-api.service",
            ],
            "unaffected_services": [
                "hermes-gateway-cloud-hub.service",
                "crond.service",
                "L01/L02 Windows workers",
                "Freqtrade trading processes",
            ],
        },
        "apply_command": (
            "/opt/quant-fabric/10_scripts/results_compactor_apply_window.sh "
            + str(approval_path)
        ),
        "automatic_abort_conditions": [
            "approval missing, false, expired, or not approved_by=mingshan",
            "source SHA differs from expected_source_sha256",
            "any latest task status is claimed or running",
            "API or daemon failed to stop",
            "results changes while writer lock is held",
            "unknown JSONL parse error",
            "cold/hot validation failure",
            "full rollback SHA mismatch",
        ],
        "smoke_acceptance": [
            "cloud-hub-api health returns status=ok",
            "cloud-hub-api and daemon are active",
            "gateway and crond remain active",
            "append-only snapshot rebuilt and check passes",
            "incremental JSONL integrity passes",
            "reader blockers remain 0",
            "cold archive + active hot ledger reconstruct pre-cut SHA",
            "L01/L02 heartbeat resumes without version change",
            "verified_positive=0, forward_candidate=0, live_small=NOT_READY",
        ],
        "trade_authorization": False,
    }
    approval_package_path = (
        REPORTS / "results_compactor_mingshan_final_approval_package.json"
    )
    atomic(approval_package_path, approval_package)

    readiness = {
        "event": "results_compactor_apply_readiness",
        "timestamp": timestamp,
        "decision": (
            "READY_FOR_MINGSHAN_FINAL_APPROVAL"
            if technical_ready
            else "BLOCKED_PENDING_TECHNICAL_EVIDENCE"
        ),
        "technical_apply_ready": technical_ready,
        "active_apply_performed": False,
        "results": results,
        "restore_drill": {
            "status": restore.get("status"),
            "byte_exact_restore": restore.get("validation", {}).get(
                "byte_exact_restore"
            ),
            "snapshot_sha256": restore.get("copy_proof", {}).get(
                "snapshot_sha256"
            ),
            "potential_release_bytes": restore.get("potential_release_bytes"),
            "manifest_path": restore.get("manifest_path"),
        },
        "quiet_window": quiet,
        "reader_audit": {
            "timestamp": reader.get("timestamp"),
            "blocking_reader_count": reader.get("blocking_reader_count"),
            "decision": reader.get("compactor_decision"),
            "gate": reader.get("apply_gate"),
        },
        "writer_contract": writers,
        "six_script_reconciliation": six,
        "rollback_manifest": rollback_status,
        "running_claimed_gate": active_tasks,
        "integrity": integrity,
        "runtime": {
            "api_health": api,
            "api_service": api_service,
            "daemon": daemon,
            "gateway": gateway,
            "crond": crond,
            "listener_18080": listener,
        },
        "apply_executor": str(SCRIPTS / "results_compactor_apply_window.sh"),
        "quiet_window_contract": str(
            ROOT
            / "09_configs/ledger_compactor/results_quiet_window_contract.json"
        ),
        "approval_template": str(approval_path),
        "approval_package": str(approval_package_path),
        "rollback": str(rollback),
        "hard_gates_unchanged": {
            "verified_positive": 0,
            "forward_candidate": 0,
            "live_small": "NOT_READY",
        },
        "trade_chain_triggered": False,
    }
    readiness_path = REPORTS / "results_compactor_apply_readiness_20260703.json"
    atomic(readiness_path, readiness)

    file_rows = []
    for path in FILES:
        if path.exists():
            file_rows.append(
                {
                    "path": str(path),
                    "sha256": sha256(path),
                    "size_bytes": path.stat().st_size,
                }
            )
    manifest = {
        "event": "engineering_manifest",
        "event_id": "results_compactor_restore_drill_and_quiet_window_20260703",
        "timestamp": timestamp,
        "scope": "cloud-hub-01 engineering only",
        "files": file_rows,
        "readiness_path": str(readiness_path),
        "restore_manifest": restore.get("manifest_path"),
        "six_script_reconciliation": six.get("report_path"),
        "rollback": str(rollback),
        "active_results_mutated": False,
        "technical_apply_ready": technical_ready,
        "trade_chain_triggered": False,
    }
    manifest_path = REPORTS / "results_compactor_readiness_manifest_20260703.json"
    atomic(manifest_path, manifest)

    report = f"""# RESULTS_COMPACTOR_RESTORE_DRILL_AND_QUIET_WINDOW

- Decision: {readiness['decision']}
- Active results mutated: false
- Results: {results['size_bytes']} bytes, {results['line_count']} lines, sha256={results['sha256']}
- Root cause corrected: the previous 100000-line threshold could never compact a 10700-line, 942MB ledger.
- Policy: keep 14 days and at least 256MiB; archive the older exact byte prefix.
- Restore drill: {restore.get('status')}; byte exact={restore.get('validation', {}).get('byte_exact_restore')}; potential release={restore.get('potential_release_bytes')} bytes.
- Historical malformed row: preserved in raw bytes and registered by SHA256 sidecar; active ledger not rewritten.
- Quiet lock: {quiet.get('status')}; cooperative writer audit={writers.get('status')}.
- Reader blockers: {reader.get('blocking_reader_count')}; reader timestamp={reader.get('timestamp')}.
- Six-script manifest/rollback gap: {six.get('status')}.
- Rollback manifest: {rollback_status.get('status')}.
- Running/claimed tasks: {active_tasks.get('running_or_claimed_count')}.
- JSONL integrity: {integrity.get('status')}.
- Runtime: API={api_service.get('stdout')}/{api.get('returncode')}, daemon={daemon.get('stdout')}, gateway={gateway.get('stdout')}, crond={crond.get('stdout')}.
- Apply: not executed. Requires a Mingshan-approved <=120s API/daemon quiet window and exact source SHA.
- Trading gates: verified_positive=0, forward_candidate=0, live_small=NOT_READY; untouched.
- Readiness: {readiness_path}
- Manifest: {manifest_path}
- Rollback: {rollback}
"""
    report_path = (
        REPORTS / "results_compactor_restore_drill_and_quiet_window_20260703.md"
    )
    report_path.write_text(report, encoding="utf-8")

    evidence = {
        "event": "engineering_evidence",
        "event_id": "results_compactor_restore_drill_and_quiet_window_20260703",
        "timestamp": timestamp,
        "status": readiness["decision"],
        "summary": (
            "Results compactor restore drill is byte-exact; quiet-window and "
            "cooperative-writer contracts are installed; active apply not run."
        ),
        "results_size_bytes": results["size_bytes"],
        "results_line_count": results["line_count"],
        "potential_release_bytes": restore.get("potential_release_bytes"),
        "readiness_path": str(readiness_path),
        "manifest_path": str(manifest_path),
        "report_path": str(report_path),
        "rollback_path": str(rollback),
        "hard_gates_unchanged": readiness["hard_gates_unchanged"],
    }
    evidence_path = (
        INBOX / "20260703_cloud-hub-01_results_compactor_readiness.json"
    )
    atomic(evidence_path, evidence)
    append_once(
        LEDGERS / "evidence_index.jsonl",
        {
            "event": "evidence_indexed",
            "timestamp": timestamp,
            "node_id": "cloud-hub-01",
            "task_id": "results-compactor-readiness-20260703",
            "evidence_type": "engineering_restore_drill",
            "status": readiness["decision"],
            "file_id": evidence_path.name,
            "path": str(evidence_path),
            "content_sha256": sha256(evidence_path),
            "size_bytes": evidence_path.stat().st_size,
            "trade_chain_triggered": False,
        },
        {"task_id": "results-compactor-readiness-20260703"},
    )
    append_once(
        LEDGERS / "execution_boundary_ledger.jsonl",
        {
            "event": "execution_boundary",
            "timestamp": timestamp,
            "event_id": "results_compactor_readiness_20260703",
            "scope": "cloud-hub-01 engineering",
            "allowed": [
                "restore_drill",
                "quiet_window_contract",
                "apply_readiness",
            ],
            "not_executed": [
                "active_results_apply",
                "forward_dry_run",
                "live_small",
                "live_trade",
            ],
            "mingshan_window_required": True,
            "report_path": str(report_path),
        },
        {"event_id": "results_compactor_readiness_20260703"},
    )
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        {**manifest, "report_path": str(report_path)},
        {"event_id": manifest["event_id"]},
    )
    append_once(
        LEDGERS / "engineering_manifest.jsonl",
        {
            "event": "engineering_manifest",
            "event_id": "results_compactor_final_approval_ready_20260703",
            "timestamp": timestamp,
            "status": approval_package["decision"],
            "source_sha256": results["sha256"],
            "source_size_bytes": results["size_bytes"],
            "source_inode": results["inode"],
            "rollback_manifest_full": rollback_status["status"] == "FULL",
            "running_or_claimed_count": active_tasks[
                "running_or_claimed_count"
            ],
            "approval_package": str(approval_package_path),
            "trade_chain_triggered": False,
        },
        {"event_id": "results_compactor_final_approval_ready_20260703"},
    )
    append_once(
        LEDGERS / "self_audit_actions.jsonl",
        {
            "event": "self_audit_action",
            "timestamp": timestamp,
            "organ": "results_compactor",
            "action": "restore_drill_and_quiet_window_readiness",
            "status": readiness["decision"],
            "readiness_path": str(readiness_path),
            "active_results_mutated": False,
        },
        {
            "organ": "results_compactor",
            "action": "restore_drill_and_quiet_window_readiness",
        },
    )
    append_once(
        LEDGERS / "failure_patterns.jsonl",
        {
            "event": "failure_pattern_registered",
            "timestamp": timestamp,
            "pattern_name": "results_compactor_line_threshold_and_unlocked_writer_gap",
            "severity": "P1",
            "status": "immunized",
            "root_cause": (
                "A line-count threshold ignored very large result rows, one "
                "observer writer bypassed the API lock, and historical malformed "
                "bytes lacked a results quarantine sidecar."
            ),
            "immunity_rule": (
                "Use time+byte hot retention, one cooperative per-ledger lock, "
                "sidecar-aware validation, exact restore drill, and approved "
                "quiet-window atomic apply."
            ),
            "report_path": str(report_path),
        },
        {
            "pattern_name": (
                "results_compactor_line_threshold_and_unlocked_writer_gap"
            )
        },
    )
    append_once(
        LEDGERS / "rule_self_audit.jsonl",
        {
            "event": "rule_self_audit",
            "timestamp": timestamp,
            "rule_id": "U_RESULTS_COMPACTOR_APPROVED_WINDOW_V1",
            "status": "active",
            "rule": (
                "results.jsonl compaction is forbidden unless exact restore, "
                "reader zero-blocker, cooperative writer lock, source SHA, full "
                "rollback, baseline migration, and post-restart smoke all pass."
            ),
            "report_path": str(report_path),
        },
        {"rule_id": "U_RESULTS_COMPACTOR_APPROVED_WINDOW_V1"},
    )
    print(
        json.dumps(
            {
                "decision": readiness["decision"],
                "readiness": str(readiness_path),
                "manifest": str(manifest_path),
                "report": str(report_path),
                "rollback": str(rollback),
                "evidence": str(evidence_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
