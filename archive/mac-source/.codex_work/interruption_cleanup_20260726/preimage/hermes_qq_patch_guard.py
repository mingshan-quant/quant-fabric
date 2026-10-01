#!/usr/bin/env python3
"""Fail-closed governance check for the one approved Hermes QQ adapter patch."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
HERMES = ROOT / "06_services" / "hermes" / "hermes-agent"
ADAPTER = HERMES / "gateway" / "platforms" / "qqbot" / "adapter.py"
GATEWAY_STATE = ROOT / "09_configs" / "hermes" / "gateway_state.json"
REPORT = ROOT / "04_reports" / "hermes_qq_patch_guard_latest.json"
BASELINE = {
    "version": "0.18.2",
    "official_tag": "v2026.7.7.2",
    "official_commit": "9de9c25f620ff7f1ce0fd5457d596052d5159596",
    "allowed_diff": "async def connect(self, *, is_reconnect: bool = False) -> bool:",
}


def atomic_write(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def run(*args: str) -> tuple[int, str, str]:
    completed = subprocess.run(args, cwd=HERMES, text=True, capture_output=True, check=False)
    return completed.returncode, completed.stdout.strip(), completed.stderr.strip()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def main() -> int:
    rc_head, head, head_err = run("git", "rev-parse", "HEAD")
    rc_tag, tag, tag_err = run("git", "describe", "--tags", "--always")
    rc_status, status, status_err = run("git", "status", "--short")
    rc_diff, diff, diff_err = run("git", "diff", "--", "gateway/platforms/qqbot/adapter.py")
    service = subprocess.run(
        ["systemctl", "is-active", "hermes-gateway-cloud-hub.service"],
        text=True,
        capture_output=True,
        check=False,
    )
    gateway = read_json(GATEWAY_STATE)
    platforms = gateway.get("platforms") if isinstance(gateway.get("platforms"), dict) else {}
    qqbot = platforms.get("qqbot") if isinstance(platforms.get("qqbot"), dict) else {}
    adapter_hash = hashlib.sha256(ADAPTER.read_bytes()).hexdigest() if ADAPTER.is_file() else None
    status_lines = [line for line in status.splitlines() if line.strip()]
    diff_ok = (
        BASELINE["allowed_diff"] in diff
        and "-    async def connect(self) -> bool:" in diff
        and len([line for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")]) == 1
        and len([line for line in diff.splitlines() if line.startswith("-") and not line.startswith("---")]) == 1
    )
    checks = {
        "official_commit": rc_head == 0 and head == BASELINE["official_commit"],
        "single_allowed_dirty_file": rc_status == 0 and status_lines == ["M gateway/platforms/qqbot/adapter.py"],
        "allowed_diff_exact": rc_diff == 0 and diff_ok,
        "adapter_present": bool(adapter_hash),
        "gateway_service_active": service.stdout.strip() == "active",
        "gateway_state_running": str(gateway.get("gateway_state") or "").lower() == "running",
        "qqbot_connected": str(qqbot.get("state") or "").lower() == "connected",
    }
    report = {
        "event": "hermes_qq_patch_guard",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": "PASS" if all(checks.values()) else "FAIL",
        "baseline": BASELINE,
        "checks": checks,
        "runtime": {
            "hermes_path": str(HERMES.resolve()) if HERMES.exists() else str(HERMES),
            "git_head": head,
            "git_describe": tag,
            "adapter_sha256": adapter_hash,
            "gateway_service": service.stdout.strip() or f"rc={service.returncode}",
            "gateway_state": gateway.get("gateway_state"),
            "qqbot_state": qqbot.get("state"),
        },
        "errors": [value for value in (head_err, tag_err, status_err, diff_err, service.stderr.strip()) if value],
        "secrets_redacted": True,
        "rollback_boundary": "revert only the adapter signature after upstream QQ caller compatibility is verified",
    }
    atomic_write(REPORT, report)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
