#!/usr/bin/env python3
"""Post-restart smoke for the self-operating daemon.

This script verifies the daemon lifecycle after a systemd restart without
touching workers, strategies, API keys, or live trading.
"""
import hashlib
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
DAEMON_DIR = LEDGERS / "self_operating_daemon"
SERVICE = "quant-fabric-self-operating-daemon.service"
SCRIPT = ROOT / "10_scripts" / "self_operating_daemon.py"
SMOKE_JSON = REPORTS / "daemon_post_restart_smoke_latest.json"
SMOKE_MD = REPORTS / "daemon_post_restart_smoke_latest.md"
SELF_AUDIT_ACTIONS = LEDGERS / "self_audit_actions.jsonl"
FAILURE_PATTERNS = LEDGERS / "failure_patterns.jsonl"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def run(cmd, timeout=10):
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
        return {"cmd": cmd, "returncode": proc.returncode, "stdout": proc.stdout.strip(), "stderr": proc.stderr.strip(), "ok": proc.returncode == 0}
    except Exception as exc:
        return {"cmd": cmd, "returncode": -1, "stdout": "", "stderr": str(exc), "ok": False}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


def append_jsonl(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def file_age(path):
    try:
        return int(time.time() - path.stat().st_mtime)
    except Exception:
        return None


def main_pid():
    out = run(["systemctl", "show", SERVICE, "--property=MainPID", "--value"])
    try:
        pid = int(out.get("stdout") or "0")
        return pid or None
    except Exception:
        return None


def process_cmdline(pid):
    if not pid:
        return ""
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode(errors="replace").strip()
    except Exception:
        return ""


def load_latest_node_state():
    doc = read_json(LEDGERS / "latest_node_state.json", {}) or {}
    workers = doc.get("workers", {}) if isinstance(doc, dict) else {}
    out = {}
    for node_id in ("local-01", "local-02"):
        row = workers.get(node_id, {}) if isinstance(workers, dict) else {}
        out[node_id] = {
            "timestamp": row.get("timestamp"),
            "status": row.get("status"),
            "worker_version": row.get("worker_version"),
            "current_task": row.get("current_task"),
            "hostname": row.get("hostname"),
        }
    return out


def smoke(wait_seconds, previous_pid=None):
    # Wait briefly so daemon can write heartbeat/state after restart.
    if wait_seconds > 0:
        time.sleep(wait_seconds)
    pid = main_pid()
    active = run(["systemctl", "is-active", SERVICE]).get("stdout")
    status_path = REPORTS / "self_operating_daemon_status.json"
    heartbeat_path = DAEMON_DIR / "heartbeat.json"
    watchdog_path = ROOT / "05_logs" / "daemon_status_watch.log"
    state_path = DAEMON_DIR / "state.json"
    registry = read_json(DAEMON_DIR / "daemon_process_registry.json", {}) or {}
    script_hash = sha256(SCRIPT) if SCRIPT.exists() else ""
    cmdline = process_cmdline(pid)
    status_recent = (file_age(status_path) is not None and file_age(status_path) < 300)
    heartbeat_recent = (file_age(heartbeat_path) is not None and file_age(heartbeat_path) < 300)
    watchdog_recent = (file_age(watchdog_path) is not None and file_age(watchdog_path) < 900)
    checks = {
        "service_active": active == "active",
        "pid_exists": bool(pid and Path(f"/proc/{pid}").exists()),
        "pid_changed": previous_pid is None or (pid is not None and pid != previous_pid),
        "cmdline_points_to_daemon": "self_operating_daemon.py" in cmdline,
        "status_recent": status_recent,
        "heartbeat_recent": heartbeat_recent,
        "watchdog_recent": watchdog_recent,
        "heartbeat_or_watchdog_recent": heartbeat_recent or watchdog_recent,
        "state_exists": state_path.exists(),
        "script_hash_matches_desired": script_hash == (read_json(DAEMON_DIR / "daemon_desired_state.json", {}) or {}).get("desired_script_sha256", script_hash),
    }
    required_checks = [
        "service_active",
        "pid_exists",
        "pid_changed",
        "cmdline_points_to_daemon",
        "heartbeat_or_watchdog_recent",
        "state_exists",
        "script_hash_matches_desired",
    ]
    ok = all(checks.get(key) for key in required_checks)
    return {
        "event": "daemon_post_restart_smoke",
        "timestamp": now_iso(),
        "service": SERVICE,
        "ok": ok,
        "previous_pid": previous_pid,
        "current_pid": pid,
        "cmdline": cmdline,
        "checks": checks,
        "script_sha256": script_hash,
        "status_age_seconds": file_age(status_path),
        "heartbeat_age_seconds": file_age(heartbeat_path),
        "watchdog_age_seconds": file_age(watchdog_path),
        "latest_node_state": load_latest_node_state(),
        "registry_path": str(DAEMON_DIR / "daemon_process_registry.json"),
        "registry_runtime_mismatch_before": registry.get("runtime_mismatch"),
        "live_forbidden": True,
        "authorization_scope_changed": False,
    }


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--wait-seconds", type=int, default=90)
    parser.add_argument("--previous-pid", type=int, default=0)
    args = parser.parse_args()
    result = smoke(args.wait_seconds, args.previous_pid or None)
    write_json(SMOKE_JSON, result)
    md = [
        "# Daemon Post Restart Smoke",
        "",
        f"- ok: `{result['ok']}`",
        f"- previous_pid: `{result.get('previous_pid')}`",
        f"- current_pid: `{result.get('current_pid')}`",
        f"- status_age_seconds: `{result.get('status_age_seconds')}`",
        f"- heartbeat_age_seconds: `{result.get('heartbeat_age_seconds')}`",
        "",
        "## Checks",
    ]
    for key, value in result["checks"].items():
        md.append(f"- {key}: `{value}`")
    SMOKE_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    append_jsonl(SELF_AUDIT_ACTIONS, {
        "event": "self_audit_action",
        "timestamp": result["timestamp"],
        "source": "daemon_post_restart_smoke",
        "action": "daemon_post_restart_smoke",
        "status": "completed" if result["ok"] else "failed",
        "smoke_path": str(SMOKE_JSON),
        "previous_pid": result.get("previous_pid"),
        "current_pid": result.get("current_pid"),
        "silent": result["ok"],
    })
    if not result["ok"]:
        append_jsonl(FAILURE_PATTERNS, {
            "event": "failure_pattern",
            "timestamp": result["timestamp"],
            "source": "daemon_post_restart_smoke",
            "pattern": "daemon_post_restart_smoke_failed",
            "status": "active",
            "checks": result["checks"],
            "smoke_path": str(SMOKE_JSON),
        })
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
