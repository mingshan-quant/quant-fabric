#!/bin/bash
# Daemon freshness watch: authoritative source is the live heartbeat, not the
# retired May-2026 status snapshot. Repeated alerts are suppressed for 6h.
set -euo pipefail

exec /root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11 - <<'PY'
import fcntl
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
HEARTBEAT = ROOT / "14_ledgers/self_operating_daemon/heartbeat.json"
STATE = ROOT / "14_ledgers/self_operating_daemon/daemon_status_watch_state.json"
ALERTS = ROOT / "14_ledgers/self_audit_alerts.jsonl"
LOG = ROOT / "05_logs/self_operating_daemon/watchdog.log"
SERVICE = "quant-fabric-self-operating-daemon.service"
MAX_AGE_SECONDS = 180
REPEAT_SECONDS = 6 * 3600


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def write_json_atomic(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    temp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temp, path)


def append_jsonl(path, payload):
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        fcntl.flock(lock, fcntl.LOCK_UN)


now_epoch = time.time()
active = subprocess.run(
    ["systemctl", "is-active", SERVICE],
    check=False,
    capture_output=True,
    text=True,
).stdout.strip() == "active"
age = int(now_epoch - HEARTBEAT.stat().st_mtime) if HEARTBEAT.exists() else None
status = (
    "service_down"
    if not active
    else "heartbeat_missing"
    if age is None
    else "heartbeat_stale"
    if age > MAX_AGE_SECONDS
    else "healthy"
)

previous = read_json(STATE, {})
last_alert_epoch = float(previous.get("last_alert_epoch") or 0)
should_alert = status != "healthy" and (
    status != previous.get("status")
    or now_epoch - last_alert_epoch >= REPEAT_SECONDS
)
if should_alert:
    append_jsonl(
        ALERTS,
        {
            "event": "self_audit_alert",
            "alert_type": "daemon_runtime_unhealthy",
            "timestamp": now_iso(),
            "status": status,
            "heartbeat_age_seconds": age,
            "service_active": active,
            "severity": "high" if not active else "warning",
            "source": "daemon_status_watch_v2",
        },
    )
    last_alert_epoch = now_epoch

state = {
    "event": "daemon_status_watch_state",
    "timestamp": now_iso(),
    "status": status,
    "service_active": active,
    "heartbeat_path": str(HEARTBEAT),
    "heartbeat_age_seconds": age,
    "max_age_seconds": MAX_AGE_SECONDS,
    "last_alert_epoch": last_alert_epoch,
    "repeat_suppression_seconds": REPEAT_SECONDS,
    "legacy_status_snapshot_ignored": (
        "/opt/quant-fabric/04_reports/self_operating_daemon_status.json"
    ),
}
write_json_atomic(STATE, state)
LOG.parent.mkdir(parents=True, exist_ok=True)
with LOG.open("a", encoding="utf-8") as handle:
    handle.write(
        f"{state['timestamp']} {status} age_seconds={age} "
        f"service_active={active} alert={should_alert}\n"
    )
print(json.dumps(state, ensure_ascii=False, sort_keys=True))
PY
