#!/usr/bin/env python3
"""Non-destructive production and rollback verification for V7.0-R2."""

from __future__ import annotations

import hashlib
import json
import os
import py_compile
import shutil
import subprocess
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
SCRIPTS = ROOT / "10_scripts"
REPORTS = ROOT / "04_reports"
BACKUP = ROOT / "08_backups/v7_r2_research_supply_20260714"
PYTHON = ROOT / "06_services/cloud-hub-api/venv/bin/python"
REPORT = REPORTS / "v7_r2_production_closure_verification_20260714.json"

MODIFIED_SCRIPTS = (
    "strategy_family_proposer.py",
    "strategy_research_frontend.py",
    "strategy_family_candidate_engine.py",
    "hypothesis_execution_gate.py",
    "v7_market_opportunity_engine.py",
    "observer_candidate_bridge.py",
    "evidence_index_bnb_min_backtest_absorber.py",
    "hub_cognitive_observer.py",
    "safe_task_ingestion.py",
    "bnb_factory_state_v2.py",
    "daily_report_v6.py",
    "v7_root_bilingual_sync.py",
)
SERVICES = (
    "cloud-hub-api.service",
    "quant-fabric-self-operating-daemon.service",
    "hermes-gateway-cloud-hub.service",
    "hermes-dashboard-cloud-hub.service",
    "crond.service",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def command(args: list[str], timeout: int = 180) -> dict[str, Any]:
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    return {
        "command": args,
        "returncode": result.returncode,
        "stdout_tail": result.stdout[-4000:],
        "stderr_tail": result.stderr[-4000:],
        "passed": result.returncode == 0,
    }


def parse_sha_file(path: Path) -> list[dict[str, Any]]:
    rows = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        expected, filename = raw.split(maxsplit=1)
        source = Path(filename)
        actual = sha256(source) if source.is_file() else None
        rows.append(
            {
                "source": str(source),
                "expected_sha256": expected,
                "actual_sha256": actual,
                "passed": actual == expected,
            }
        )
    return rows


def tail_jsonl(path: Path, max_bytes: int = 32 * 1024 * 1024) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    size = path.stat().st_size
    with path.open("rb") as handle:
        handle.seek(max(0, size - max_bytes))
        data = handle.read()
    if size > max_bytes:
        data = data.split(b"\n", 1)[-1]
    rows = []
    for raw in data.splitlines():
        try:
            value = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def latest_task_counts() -> dict[str, int]:
    latest: dict[str, str] = {}
    for row in tail_jsonl(ROOT / "14_ledgers/tasks.jsonl"):
        task_id = str(row.get("task_id") or row.get("id") or "")
        if not task_id:
            continue
        latest[task_id] = str(row.get("status") or row.get("state") or "").lower()
    return {
        status: sum(1 for value in latest.values() if value == status)
        for status in ("pending", "claimed", "running", "completed", "success", "failed")
    }


compiled = []
for name in MODIFIED_SCRIPTS:
    path = SCRIPTS / name
    try:
        py_compile.compile(str(path), doraise=True)
        compiled.append({"path": str(path), "passed": True, "sha256": sha256(path)})
    except Exception as exc:  # pragma: no cover - receipt needs the exact production failure
        compiled.append({"path": str(path), "passed": False, "error": str(exc)})

rollback_syntax = []
for path in sorted(BACKUP.glob("rollback_*.sh")):
    result = command(["bash", "-n", str(path)])
    rollback_syntax.append({"path": str(path), "passed": result["passed"], "stderr": result["stderr_tail"]})

sha_checks = []
restore_checks = []
with tempfile.TemporaryDirectory(prefix="v7-r2-restore-drill-") as tmp:
    target_root = Path(tmp)
    for sums in sorted(BACKUP.rglob("SHA256SUMS.preimage")):
        rows = parse_sha_file(sums)
        sha_checks.append({"manifest": str(sums), "files": rows, "passed": all(row["passed"] for row in rows)})
        for index, row in enumerate(rows):
            source = Path(row["source"])
            target = target_root / sums.parent.name / f"{index:02d}-{source.name}"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            restored_sha = sha256(target)
            restore_checks.append(
                {
                    "source": str(source),
                    "isolated_copy": str(target),
                    "expected_sha256": row["expected_sha256"],
                    "restored_sha256": restored_sha,
                    "passed": restored_sha == row["expected_sha256"],
                }
            )

integrity = {
    "append_only": command([str(PYTHON), str(SCRIPTS / "append_only_guard.py"), "check"], timeout=240),
    "jsonl_incremental": command([str(PYTHON), str(SCRIPTS / "jsonl_incremental_integrity_guard.py")], timeout=240),
    "reader_audit": command([str(PYTHON), str(SCRIPTS / "ledger_reader_audit.py")], timeout=240),
    "root_bilingual_sync": command([str(PYTHON), str(SCRIPTS / "v7_root_bilingual_sync.py"), "--check"]),
    "daemon_runtime_hash": command([str(PYTHON), str(SCRIPTS / "daemon_runtime_hash_audit.py")]),
}

service_states = {}
for service in SERVICES:
    state = command(["systemctl", "is-active", service])
    service_states[service] = state["stdout_tail"].strip() or f"rc={state['returncode']}"

try:
    with urllib.request.urlopen("http://127.0.0.1:18080/health", timeout=10) as response:
        api_health = {
            "status": response.status,
            "body": response.read(32_768).decode("utf-8", errors="replace"),
            "passed": response.status == 200,
        }
except Exception as exc:  # pragma: no cover - production evidence path
    api_health = {"passed": False, "error": str(exc)}

pointer_path = ROOT / "00_root_seed/current_root_package.json"
pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
hard_gates = pointer.get("activation_preconditions", {}).get("hard_gates", {})

meminfo = {}
for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
    if ":" in line:
        key, value = line.split(":", 1)
        meminfo[key] = int(value.strip().split()[0]) * 1024
disk = os.statvfs("/")
resources = {
    "load_average_1m_5m_15m": list(os.getloadavg()),
    "mem_available_bytes": meminfo.get("MemAvailable"),
    "mem_total_bytes": meminfo.get("MemTotal"),
    "swap_used_bytes": (meminfo.get("SwapTotal", 0) - meminfo.get("SwapFree", 0)),
    "root_disk_total_bytes": disk.f_blocks * disk.f_frsize,
    "root_disk_free_bytes": disk.f_bavail * disk.f_frsize,
    "root_disk_used_pct": round((1 - disk.f_bavail / disk.f_blocks) * 100, 2),
}

reader_report = json.loads((REPORTS / "ledger_reader_audit_latest.json").read_text(encoding="utf-8"))
jsonl_report = json.loads((REPORTS / "jsonl_incremental_integrity_latest.json").read_text(encoding="utf-8"))
daemon_report = json.loads((REPORTS / "daemon_runtime_hash_audit_latest.json").read_text(encoding="utf-8"))

checks = {
    "production_py_compile": all(row["passed"] for row in compiled),
    "rollback_scripts_parse": bool(rollback_syntax) and all(row["passed"] for row in rollback_syntax),
    "preimage_sha_complete": bool(sha_checks) and all(row["passed"] for row in sha_checks),
    "isolated_restore_byte_exact": bool(restore_checks) and all(row["passed"] for row in restore_checks),
    "integrity_commands": all(row["passed"] for row in integrity.values()),
    "reader_blockers_zero": reader_report.get("blocking_reader_count") == 0,
    "jsonl_integrity_pass": jsonl_report.get("status") == "pass",
    "daemon_runtime_hash_match": daemon_report.get("restart_required") is False,
    "services_active": all(state == "active" for state in service_states.values()),
    "api_health": api_health.get("passed") is True,
    "hard_gates_unchanged": hard_gates == {
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "verified_positive": 0,
    },
}

report = {
    "event": "v7_r2_production_closure_verification",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "status": "PASS" if all(checks.values()) else "FAIL",
    "checks": checks,
    "compiled": compiled,
    "rollback_script_syntax": rollback_syntax,
    "preimage_sha_checks": sha_checks,
    "isolated_restore_checks": restore_checks,
    "integrity": integrity,
    "reader_audit": {
        "blocking_reader_count": reader_report.get("blocking_reader_count"),
        "reader_apply_ready": reader_report.get("reader_apply_ready"),
        "compactor_decision": reader_report.get("compactor_decision"),
    },
    "jsonl_integrity": {
        "status": jsonl_report.get("status"),
        "registered_ledger_count": jsonl_report.get("registered_ledger_count"),
        "validated_line_count_this_run": jsonl_report.get("validated_line_count_this_run"),
        "unquarantined_error_count": jsonl_report.get("unquarantined_error_count"),
        "quarantined_line_count_this_run": jsonl_report.get("quarantined_line_count_this_run"),
    },
    "services": service_states,
    "api_health": api_health,
    "task_status_counts": latest_task_counts(),
    "hard_gates": hard_gates,
    "resources": resources,
    "root": {
        "path": pointer.get("path"),
        "revision": pointer.get("review_revision"),
        "sha256": sha256(Path(pointer["path"])),
        "pointer_sha256": sha256(pointer_path),
        "mirror_sha256": sha256(Path(pointer["human_review_mirror"])),
    },
    "production_files_mutated_by_restore_drill": False,
}
REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"status": report["status"], "checks": checks, "report": str(REPORT)}, ensure_ascii=False))
raise SystemExit(0 if report["status"] == "PASS" else 1)
