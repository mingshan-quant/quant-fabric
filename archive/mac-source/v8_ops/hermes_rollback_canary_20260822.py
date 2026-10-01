#!/usr/bin/env python3
"""Controlled Hermes N -> N-1 -> N rollback and recovery canary."""

from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
LINK = ROOT / "06_services/hermes/hermes-agent"
OLD = ROOT / "06_services/hermes/hermes-agent-v0.20.4-20260818T143500Z"
NEW = ROOT / "06_services/hermes/hermes-agent-v0.20.5-20260822T045623Z"
OUT = ROOT / "08_backups/hermes_v0205_upgrade_20260822T045623Z/rollback_canary.json"
SERVICES = ["hermes-gateway-cloud-hub.service", "hermes-dashboard-cloud-hub.service"]


def run(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def active(service: str) -> str:
    return run(["systemctl", "is-active", service], 20).stdout.strip()


def api_health() -> str:
    return run(["curl", "-sk", "--max-time", "8", "https://127.0.0.1:18443/health"], 20).stdout.strip()


def switch(target: Path) -> dict:
    tmp = LINK.parent / f".hermes-agent.rollback.{os.getpid()}"
    if tmp.exists() or tmp.is_symlink():
        tmp.unlink()
    tmp.symlink_to(target)
    os.replace(tmp, LINK)
    for service in SERVICES:
        run(["systemctl", "restart", service], 240)
        deadline = time.time() + 60
        while time.time() < deadline and active(service) != "active":
            time.sleep(2)
        if active(service) != "active":
            raise RuntimeError(f"{service} failed after switch to {target}")
    health = api_health()
    if '"status":"ok"' not in health:
        raise RuntimeError(f"API health failed after switch to {target}: {health}")
    pid = run(["systemctl", "show", "-p", "MainPID", "--value", "hermes-gateway-cloud-hub.service"], 20).stdout.strip()
    argv = ""
    if pid.isdigit() and Path(f"/proc/{pid}/cmdline").exists():
        argv = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
    return {
        "target": str(target),
        "resolved": os.path.realpath(LINK),
        "service_state": {s: active(s) for s in SERVICES},
        "api_health": health,
        "gateway_pid": pid,
        "gateway_argv": argv,
        "git_head": run(["git", "-C", str(target), "rev-parse", "HEAD"], 20).stdout.strip(),
        "git_describe": run(["git", "-C", str(target), "describe", "--tags", "--always"], 20).stdout.strip(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def main() -> int:
    if os.geteuid() != 0:
        raise SystemExit("root required")
    if not OLD.is_dir() or not NEW.is_dir():
        raise SystemExit("rollback targets missing")
    result = {"event": "hermes_rollback_recovery_canary", "from": str(NEW), "rollback": str(OLD), "return": str(NEW)}
    try:
        result["before"] = {"resolved": os.path.realpath(LINK), "services": {s: active(s) for s in SERVICES}}
        result["rollback_observed"] = switch(OLD)
        result["recovery_observed"] = switch(NEW)
        result["status"] = "PASS"
    except Exception as exc:
        result["status"] = "FAIL"
        result["error"] = str(exc)
        try:
            result["forced_return"] = switch(NEW)
        except Exception as return_exc:
            result["forced_return_error"] = str(return_exc)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": result["status"], "path": str(OUT), "resolved": os.path.realpath(LINK)}, ensure_ascii=False))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
