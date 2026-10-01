#!/usr/bin/env python3
"""Atomic Hermes v0.20.5 deployment for cloud-hub-01.

The script keeps the current version as the rollback target, builds the
official tagged tree in an isolated directory, switches one symlink, then
restarts only the Hermes gateway/dashboard services and verifies the Hub API.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
SERVICE_ROOT = ROOT / "06_services" / "hermes"
LINK = SERVICE_ROOT / "hermes-agent"
CONFIG = ROOT / "09_configs" / "hermes"
BACKUP_ROOT = ROOT / "08_backups"
REPORT_ROOT = ROOT / "04_reports"
LOG_ROOT = ROOT / "05_logs" / "hermes"
REPO = "https://github.com/NousResearch/hermes-agent.git"
TAG = "v2026.8.19"
EXPECTED_VERSION = "0.20.5"
SERVICE_NAMES = ["hermes-gateway-cloud-hub.service", "hermes-dashboard-cloud-hub.service"]


def run(args: list[str], *, timeout: int = 120, check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, text=True, capture_output=True, timeout=timeout, check=check)


def shell(command: str, *, timeout: int = 120, check: bool = False) -> subprocess.CompletedProcess[str]:
    return run(["bash", "-lc", command], timeout=timeout, check=check)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def service_state() -> dict[str, str]:
    result = {}
    for service in SERVICE_NAMES:
        r = run(["systemctl", "is-active", service])
        result[service] = (r.stdout or r.stderr).strip()
    return result


def current_target() -> str:
    return os.path.realpath(LINK)


def hermes_version(binary: Path) -> str:
    r = run(["timeout", "45", str(binary), "--version"], timeout=60)
    text = (r.stdout or r.stderr).strip()
    return text.splitlines()[0] if text else f"rc={r.returncode}"


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def git_value(path: str, *args: str) -> str:
    r = run(["git", "-C", path, *args])
    return (r.stdout or r.stderr).strip()


def capture_runtime() -> dict:
    unit_files = [Path("/etc/systemd/system") / name for name in SERVICE_NAMES]
    return {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "active_link": str(LINK),
        "resolved_target": current_target(),
        "active_git_head": git_value(current_target(), "rev-parse", "HEAD"),
        "active_git_describe": git_value(current_target(), "describe", "--tags", "--always"),
        "active_git_status": git_value(current_target(), "status", "--porcelain"),
        "active_version": hermes_version(LINK / "venv" / "bin" / "hermes"),
        "service_state": service_state(),
        "launcher_sha256": sha256(ROOT / "10_scripts" / "hermes_gateway_cloud_hub_run.sh"),
        "service_unit_sha256": {str(p): sha256(p) for p in unit_files},
        "config_inventory": {
            str(p.relative_to(CONFIG)): {"mode": oct(p.stat().st_mode & 0o777), "size": p.stat().st_size}
            for p in sorted(CONFIG.iterdir())
            if p.is_file() and p.name not in {".env", "state.db"}
        },
        "config_secret_file_metadata": {
            str(p.relative_to(CONFIG)): {"mode": oct(p.stat().st_mode & 0o777), "size": p.stat().st_size}
            for p in [CONFIG / ".env", CONFIG / "state.db"]
            if p.exists()
        },
        "disk_root": shell("df -B1 / | tail -1", timeout=20).stdout.strip(),
        "memory": shell("free -b", timeout=20).stdout.strip(),
    }


def restart_and_verify() -> dict:
    result: dict[str, object] = {"before": service_state()}
    for service in SERVICE_NAMES:
        subprocess.run(["systemctl", "restart", service], check=True, timeout=240)
        deadline = time.time() + 60
        state = ""
        while time.time() < deadline:
            state = run(["systemctl", "is-active", service]).stdout.strip()
            if state == "active":
                break
            time.sleep(2)
        result.setdefault("after", {})[service] = state
        if state != "active":
            raise RuntimeError(f"{service} did not become active: {state}")
    health = run(["curl", "-sk", "--max-time", "8", "https://127.0.0.1:18443/health"], timeout=20)
    result["api_health_rc"] = health.returncode
    result["api_health"] = (health.stdout or health.stderr).strip()
    if health.returncode != 0 or '"status":"ok"' not in health.stdout:
        raise RuntimeError(f"Hub API health failed: {result['api_health']}")
    return result


def main() -> int:
    if os.geteuid() != 0:
        print("must run as root", file=sys.stderr)
        return 2
    if not LINK.is_symlink():
        print(f"active Hermes pointer is not a symlink: {LINK}", file=sys.stderr)
        return 2

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = BACKUP_ROOT / f"hermes_v0205_upgrade_{timestamp}"
    backup.mkdir(parents=True, exist_ok=False)
    log_path = LOG_ROOT / f"hermes_v0205_upgrade_{timestamp}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    new_tree = SERVICE_ROOT / f"hermes-agent-v0.20.5-{timestamp}"
    old_target = current_target()
    preimage = capture_runtime()
    write_json(backup / "preimage.json", preimage)
    (backup / "preimage_pointer.txt").write_text(old_target + "\n")
    (backup / "preimage_link.txt").write_text(os.readlink(LINK) + "\n")

    try:
        print(json.dumps({"phase": "preimage", "backup": str(backup), "old_target": old_target}, ensure_ascii=False))
        clone = run(["git", "clone", "--depth", "1", "--branch", TAG, REPO, str(new_tree)], timeout=600)
        if clone.returncode != 0:
            raise RuntimeError(f"official clone failed: {(clone.stdout + clone.stderr)[-2000:]}")
        head = git_value(str(new_tree), "rev-parse", "HEAD")
        describe = git_value(str(new_tree), "describe", "--tags", "--always")
        pyproject = (new_tree / "pyproject.toml").read_text()
        if 'version = "0.20.5"' not in pyproject:
            raise RuntimeError(f"unexpected pyproject version for {TAG}")
        uv = shutil.which("uv") or "/root/.local/bin/uv"
        sync = shell(
            f"cd {new_tree} && UV_PROJECT_ENVIRONMENT={new_tree / 'venv'} {uv} sync --extra all --locked",
            timeout=1800,
        )
        if sync.returncode != 0:
            raise RuntimeError(f"uv sync failed: {(sync.stdout + sync.stderr)[-4000:]}")
        version = hermes_version(new_tree / "venv" / "bin" / "hermes")
        if EXPECTED_VERSION not in version:
            raise RuntimeError(f"unexpected staged version: {version}")
        (backup / "staged_git.txt").write_text(f"tag={TAG}\nhead={head}\ndescribe={describe}\nversion={version}\n")

        staged_link = SERVICE_ROOT / f".hermes-agent.next.{os.getpid()}"
        if staged_link.exists() or staged_link.is_symlink():
            staged_link.unlink()
        staged_link.symlink_to(new_tree)
        os.replace(staged_link, LINK)
        switch = {"new_target": current_target(), "staged_version": hermes_version(LINK / "venv" / "bin" / "hermes")}
        write_json(backup / "switch.json", switch)
        restart = restart_and_verify()
        post = capture_runtime()
        post["upgrade_tag"] = TAG
        post["upgrade_expected_version"] = EXPECTED_VERSION
        post["restart_verification"] = restart
        write_json(backup / "postimage.json", post)
        report = {
            "event": "hermes_official_patch_upgrade",
            "status": "PASS",
            "timestamp": timestamp,
            "from": preimage,
            "to": post,
            "rollback": {
                "target": old_target,
                "command": f"ln -sfn {old_target} {LINK} && systemctl restart hermes-gateway-cloud-hub.service hermes-dashboard-cloud-hub.service",
                "backup": str(backup),
            },
        }
        write_json(REPORT_ROOT / f"hermes_official_patch_upgrade_{timestamp}.json", report)
        print(json.dumps({"status": "PASS", "backup": str(backup), "report": str(REPORT_ROOT / f"hermes_official_patch_upgrade_{timestamp}.json"), "active": post["resolved_target"], "version": post["active_version"]}, ensure_ascii=False))
        return 0
    except Exception as exc:
        rollback = {"status": "attempted", "error": str(exc), "target": old_target}
        try:
            if LINK.is_symlink() or LINK.exists():
                LINK.unlink()
            LINK.symlink_to(old_target)
            restart = restart_and_verify()
            rollback["restart"] = restart
            rollback["status"] = "PASS"
        except Exception as rollback_exc:
            rollback["status"] = "FAIL"
            rollback["rollback_error"] = str(rollback_exc)
        write_json(backup / "rollback.json", rollback)
        print(json.dumps({"status": "FAIL", "error": str(exc), "rollback": rollback, "backup": str(backup)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
