#!/usr/bin/env python3
"""Watchdog for the Quant Fabric self-operating daemon.

Cron runs this script.  It does not generate tasks; it only keeps the daemon
alive and records heartbeat failures into failure_patterns.
"""

from __future__ import annotations

import fcntl
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
HEARTBEAT = ROOT / "14_ledgers" / "self_operating_daemon" / "heartbeat.json"
FAILURE_PATTERNS = ROOT / "14_ledgers" / "failure_patterns.jsonl"
LOG = ROOT / "05_logs" / "self_operating_daemon" / "watchdog.log"
SERVICE = "quant-fabric-self-operating-daemon"
STALE_SECONDS = 180


def now() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now().isoformat()


def parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        fcntl.flock(lock, fcntl.LOCK_UN)


def service_active() -> bool:
    proc = subprocess.run(["systemctl", "is-active", SERVICE], text=True, capture_output=True, timeout=10)
    return proc.stdout.strip() == "active"


def restart_service(reason: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"{now_iso()} restart {SERVICE}: {reason}\n")
    append_jsonl(FAILURE_PATTERNS, {
        "event": "failure_pattern_observed",
        "created_at": now_iso(),
        "pattern_id": f"daemon_watchdog_{now().strftime('%Y%m%dT%H%M%S')}",
        "pattern_name": "self_operating_daemon_heartbeat_stale",
        "root_version": "V2.0",
        "source_status": "watchdog_restart",
        "description": reason,
        "task_layer": "repair_task",
        "immunity_rule": "cron watchdog restarts daemon when heartbeat is stale; cron does not generate business tasks",
        "detected_by": "self_operating_watchdog",
    })
    subprocess.run(["systemctl", "restart", SERVICE], timeout=30)


def main() -> int:
    active = service_active()
    if not active:
        restart_service("daemon service inactive")
        return 0
    try:
        data = json.loads(HEARTBEAT.read_text(encoding="utf-8"))
    except Exception:
        restart_service("daemon heartbeat missing or unreadable")
        return 0
    ts = parse_ts(data.get("timestamp") or data.get("daemon_last_heartbeat"))
    if not ts:
        restart_service("daemon heartbeat timestamp missing")
        return 0
    age = (now() - ts).total_seconds()
    if age > STALE_SECONDS:
        restart_service(f"daemon heartbeat stale age_seconds={age:.0f}")
    else:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(f"{now_iso()} ok age_seconds={age:.0f}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
