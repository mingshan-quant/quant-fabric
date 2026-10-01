#!/usr/bin/env python3
"""Daemon runtime/disk hash audit for cloud-hub-01.

Cloud-hub engineering only.  The script does not restart anything.  It answers:
which daemon PID is running, which file it was started from, whether the process
started before the current disk code, and what smoke should be run after a
restart.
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
LOG_DIR = ROOT / "05_logs" / "self_operating_daemon"

SERVICE = "quant-fabric-self-operating-daemon.service"
SCRIPT = ROOT / "10_scripts" / "self_operating_daemon.py"
PYTHON = ROOT / "06_services" / "cloud-hub-api" / "venv" / "bin" / "python"
DESIRED_STATE = DAEMON_DIR / "daemon_desired_state.json"
REGISTRY = DAEMON_DIR / "daemon_process_registry.json"
AUDIT_JSON = REPORTS / "daemon_runtime_hash_audit_latest.json"
AUDIT_MD = REPORTS / "daemon_runtime_hash_audit_latest.md"
SELF_AUDIT_ACTIONS = LEDGERS / "self_audit_actions.jsonl"
FAILURE_PATTERNS = LEDGERS / "failure_patterns.jsonl"
RULE_SELF_AUDIT = LEDGERS / "rule_self_audit.jsonl"
START_MTIME_GRACE_SECONDS = 2.0


def now() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now().isoformat()


def run(cmd, timeout=10):
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
        return {
            "cmd": cmd,
            "returncode": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
            "ok": proc.returncode == 0,
        }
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


def parse_lstart(text):
    # ps lstart format: Fri Jun 26 17:10:03 2026
    try:
        local_tz = datetime.now().astimezone().tzinfo
        return datetime.strptime(text.strip(), "%a %b %d %H:%M:%S %Y").replace(
            tzinfo=local_tz
        ).astimezone(timezone.utc)
    except Exception:
        return None


def proc_start_time(pid):
    """Return process start in UTC without relying on localized `ps` output."""
    try:
        raw = Path("/proc/%s/stat" % pid).read_text(encoding="utf-8")
        fields = raw.rsplit(") ", 1)[1].split()
        start_ticks = int(fields[19])  # proc(5) field 22; fields starts at field 3.
        boot_seconds = None
        for line in Path("/proc/stat").read_text(encoding="utf-8").splitlines():
            if line.startswith("btime "):
                boot_seconds = int(line.split()[1])
                break
        if boot_seconds is None:
            return None
        ticks_per_second = int(os.sysconf("SC_CLK_TCK"))
        return datetime.fromtimestamp(
            boot_seconds + (start_ticks / float(ticks_per_second)),
            timezone.utc,
        )
    except Exception:
        return None


def systemd_main_pid():
    out = run(["systemctl", "show", SERVICE, "--property=MainPID", "--value"])
    try:
        pid = int(out.get("stdout") or "0")
        return pid or None
    except Exception:
        return None


def process_info(pid):
    if not pid:
        return {"pid": None, "exists": False}
    cmdline = ""
    cwd = ""
    exe = ""
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode(errors="replace").strip()
    except Exception:
        pass
    try:
        cwd = os.readlink(f"/proc/{pid}/cwd")
    except Exception:
        pass
    try:
        exe = os.readlink(f"/proc/{pid}/exe")
    except Exception:
        pass
    ps_out = run(["ps", "-p", str(pid), "-o", "pid=,ppid=,lstart=,etime=,rss=,cmd="])
    raw = ps_out.get("stdout", "")
    # /proc is timezone-independent. Localized ps output is only a fallback.
    start_dt = proc_start_time(pid)
    start_time_source = "proc_boot_time_and_ticks" if start_dt else "ps_lstart_local_timezone"
    if raw:
        parts = raw.split(None, 8)
        if start_dt is None and len(parts) >= 7:
            start_dt = parse_lstart(" ".join(parts[2:7]))
    return {
        "pid": pid,
        "exists": Path(f"/proc/{pid}").exists(),
        "cmdline": cmdline,
        "cwd": cwd,
        "exe": exe,
        "ps": raw,
        "start_time": start_dt.isoformat() if start_dt else "",
        "start_time_source": start_time_source if start_dt else "unavailable",
    }


def file_mtime_iso(path: Path) -> str:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    except Exception:
        return ""


def age_seconds(path):
    try:
        return int(time.time() - path.stat().st_mtime)
    except Exception:
        return None


def build_desired(script_hash):
    desired = {
        "event": "daemon_desired_state",
        "updated_at": now_iso(),
        "service": SERVICE,
        "working_directory": str(ROOT),
        "python": str(PYTHON),
        "script": str(SCRIPT),
        "desired_script_sha256": script_hash,
        "restart_command": "systemctl restart %s" % SERVICE,
        "post_restart_smoke": str(ROOT / "10_scripts" / "daemon_post_restart_smoke.py"),
        "live_forbidden": True,
        "authorization_scope_changed": False,
        "notes": "Daemon lifecycle only; does not touch Freqtrade, workers, API keys, or live_small gates.",
    }
    write_json(DESIRED_STATE, desired)
    return desired


def process_predates_disk(
    process_start: str,
    disk_mtime: str,
    grace_seconds: float = START_MTIME_GRACE_SECONDS,
) -> tuple[bool, float | None]:
    try:
        delta = (
            datetime.fromisoformat(disk_mtime)
            - datetime.fromisoformat(process_start)
        ).total_seconds()
        return delta > grace_seconds, delta
    except Exception:
        return False, None


def main() -> int:
    REPORTS.mkdir(parents=True, exist_ok=True)
    DAEMON_DIR.mkdir(parents=True, exist_ok=True)
    previous_registry = read_json(REGISTRY, {}) or {}
    script_hash = sha256(SCRIPT) if SCRIPT.exists() else ""
    desired = build_desired(script_hash)
    pid = systemd_main_pid()
    proc = process_info(pid)
    service_status = run(["systemctl", "is-active", SERVICE])
    unit_show = run(["systemctl", "show", SERVICE, "--property=ExecMainStartTimestamp,ExecMainPID,ActiveState,SubState,FragmentPath", "--no-pager"])
    script_mtime = file_mtime_iso(SCRIPT)
    proc_start = proc.get("start_time") or ""
    runtime_older_than_disk, start_mtime_delta_seconds = process_predates_disk(
        proc_start, script_mtime
    )
    status_file = REPORTS / "self_operating_daemon_status.json"
    heartbeat_file = DAEMON_DIR / "heartbeat.json"
    registry = {
        "event": "daemon_process_registry",
        "timestamp": now_iso(),
        "service": SERVICE,
        "desired_state_path": str(DESIRED_STATE),
        "service_active": service_status.get("stdout"),
        "unit_show": unit_show.get("stdout"),
        "process": proc,
        "disk": {
            "script": str(SCRIPT),
            "script_sha256": script_hash,
            "script_mtime": script_mtime,
        },
        "health_files": {
            "status_path": str(status_file),
            "status_age_seconds": age_seconds(status_file),
            "status_authoritative": False,
            "status_note": "legacy snapshot retained for audit only",
            "heartbeat_path": str(heartbeat_file),
            "heartbeat_age_seconds": age_seconds(heartbeat_file),
            "heartbeat_authoritative": True,
        },
        "runtime_mismatch": runtime_older_than_disk,
        "process_start_to_disk_mtime_delta_seconds": start_mtime_delta_seconds,
        "process_start_clock_grace_seconds": START_MTIME_GRACE_SECONDS,
        "clock_grace_tolerated": bool(
            start_mtime_delta_seconds is not None
            and 0 < start_mtime_delta_seconds <= START_MTIME_GRACE_SECONDS
        ),
        "restart_required": runtime_older_than_disk or service_status.get("stdout") != "active",
        "restart_reason": (
            "running_process_started_before_current_disk_code"
            if runtime_older_than_disk else
            ("service_not_active" if service_status.get("stdout") != "active" else "")
        ),
        "boundary": "cloud-hub daemon lifecycle only; no worker/live/API-key changes",
    }
    write_json(REGISTRY, registry)
    write_json(AUDIT_JSON, registry)
    md = [
        "# Daemon Runtime Hash Audit",
        "",
        f"- service: `{SERVICE}`",
        f"- active: `{service_status.get('stdout')}`",
        f"- pid: `{proc.get('pid')}`",
        f"- process_start: `{proc_start}`",
        f"- disk_script_mtime: `{script_mtime}`",
        f"- disk_script_sha256: `{script_hash}`",
        f"- runtime_mismatch: `{runtime_older_than_disk}`",
        f"- process_start_to_disk_mtime_delta_seconds: `{start_mtime_delta_seconds}`",
        f"- process_start_clock_grace_seconds: `{START_MTIME_GRACE_SECONDS}`",
        f"- restart_required: `{registry['restart_required']}`",
        f"- restart_reason: `{registry['restart_reason']}`",
        f"- desired_state: `{DESIRED_STATE}`",
        f"- registry: `{REGISTRY}`",
        "",
    ]
    AUDIT_MD.write_text("\n".join(md), encoding="utf-8")
    append_jsonl(SELF_AUDIT_ACTIONS, {
        "event": "self_audit_action",
        "timestamp": registry["timestamp"],
        "source": "daemon_runtime_hash_audit",
        "action": "daemon_runtime_hash_audit",
        "status": "restart_required" if registry["restart_required"] else "ok",
        "runtime_mismatch": registry["runtime_mismatch"],
        "report_path": str(AUDIT_JSON),
        "registry_path": str(REGISTRY),
        "silent": not registry["restart_required"],
    })
    append_jsonl(RULE_SELF_AUDIT, {
        "event": "rule_self_audit",
        "timestamp": registry["timestamp"],
        "source": "daemon_runtime_hash_audit",
        "rule": "DAEMON_PROCESS_MUST_NOT_PREDATE_DISK_CODE_BEYOND_CLOCK_GRACE",
        "status": "active",
        "registry_path": str(REGISTRY),
    })
    if registry["restart_required"]:
        append_jsonl(FAILURE_PATTERNS, {
            "event": "failure_pattern",
            "timestamp": registry["timestamp"],
            "source": "daemon_runtime_hash_audit",
            "pattern": "daemon_disk_code_runtime_mismatch",
            "status": "active",
            "summary": registry["restart_reason"],
            "registry_path": str(REGISTRY),
        })
    elif previous_registry.get("runtime_mismatch"):
        append_jsonl(FAILURE_PATTERNS, {
            "event": "failure_pattern",
            "timestamp": registry["timestamp"],
            "source": "daemon_runtime_hash_audit",
            "pattern": "daemon_disk_code_runtime_mismatch",
            "status": "resolved",
            "summary": (
                "service active and process start is not older than disk code "
                "beyond the bounded clock grace"
            ),
            "process_start_to_disk_mtime_delta_seconds": start_mtime_delta_seconds,
            "clock_grace_seconds": START_MTIME_GRACE_SECONDS,
            "registry_path": str(REGISTRY),
        })
    print(json.dumps(registry, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
