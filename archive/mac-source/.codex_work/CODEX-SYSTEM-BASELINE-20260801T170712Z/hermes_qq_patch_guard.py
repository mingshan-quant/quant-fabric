#!/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python
"""Fail-closed governance check for the official Hermes QQ adapter baseline."""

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
    "version": "0.19.1",
    "official_tag": "v2026.7.30",
    "official_commit": "cc4cab2f592e60a197e796506de9168f74baf3ea",
    "official_release": "https://github.com/NousResearch/hermes-agent/releases/tag/v2026.7.30",
    "official_adapter_sha256": "4a9127fe35f5f3604efbe29043cb41a43b5e4db191c7e5d6bb572bab7b76faf7",
    "upstream_reconnect_signature": "async def connect(self, *, is_reconnect: bool = False) -> bool:",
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
    rc_version, version, version_err = run(str(HERMES / "venv" / "bin" / "hermes"), "version")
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
    adapter_source = ADAPTER.read_text(encoding="utf-8") if ADAPTER.is_file() else ""
    checks = {
        "official_commit": rc_head == 0 and head == BASELINE["official_commit"],
        "official_tag": rc_tag == 0 and tag == BASELINE["official_tag"],
        "official_version": rc_version == 0 and f"Hermes Agent v{BASELINE['version']}" in version,
        "clean_worktree": rc_status == 0 and not status_lines,
        "no_local_adapter_diff": rc_diff == 0 and not diff,
        "upstream_reconnect_signature": BASELINE["upstream_reconnect_signature"] in adapter_source,
        "official_adapter_hash": adapter_hash == BASELINE["official_adapter_sha256"],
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
        "errors": [
            value
            for value in (head_err, tag_err, status_err, diff_err, version_err, service.stderr.strip())
            if value
        ],
        "secrets_redacted": True,
        "rollback_boundary": "switch the stable hermes-agent symlink back to the retained pre-upgrade target and restore the pre-migration config/state snapshot",
    }
    atomic_write(REPORT, report)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
