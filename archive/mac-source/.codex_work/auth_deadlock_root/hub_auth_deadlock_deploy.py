#!/usr/bin/env python3
"""Transactional Hub-side repair for the worker-authentication split brain."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/opt/quant-fabric")
API = PROJECT / "06_services/cloud-hub-api"
PACKAGES = PROJECT / "11_packages"
CONFIG = PROJECT / "09_configs/cloud-hub-api"
REPORTS = PROJECT / "04_reports"
BACKUPS = PROJECT / "08_backups"
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
DELIVERY_ID = f"CODEX-HUB-AUTH-DEADLOCK-{STAMP}"

REMOTE_PATHS = {
    "main.py": API / "main.py",
    "run-tls.sh": API / "run-tls.sh",
    "cloud-hub-api-tls.service": Path("/etc/systemd/system/cloud-hub-api-tls.service"),
    "local_worker_client.py": PACKAGES / "local-worker-client_windows_v1/local_worker_client.py",
    "README_LOCAL_WINDOWS.txt": PACKAGES / "local-worker-client_windows_v1/README_LOCAL_WINDOWS.txt",
    "JOIN_LOCAL_01.txt": PACKAGES / "local-worker-client_windows_v1/JOIN_LOCAL_01.txt",
    "worker_config.local-01.example.json": PACKAGES / "local-worker-client_windows_v1/worker_config.local-01.example.json",
    "local-worker-client_windows_v1.zip": PACKAGES / "local-worker-client_windows_v1.zip",
    "local-worker-client_windows_v1_manifest.json": PACKAGES / "local-worker-client_windows_v1_manifest.json",
    "cloud-hub-api.env": CONFIG / ".env",
    "worker_transport_security.env": CONFIG / "worker_transport_security.env",
}

EXPECTED_BEFORE = {
    "main.py": "74f25502e7a47702cfaed6f6467eabccec391e2d254db3555f2b3502ed86cff9",
    "run-tls.sh": "6fb956514c549e78474adc999a43bb9721e9382fa353ec47c59527917fd3c32c",
    "cloud-hub-api-tls.service": "83a23dbb91f47c4a86188171d3a96e8593c7259d8f5fdab96c4488860948bb8a",
    "local_worker_client.py": "c2de67a64f188866dd15032486e2d2efa16e54e9f204ef77f6cbcad5642884e4",
    "local-worker-client_windows_v1.zip": "be68157f81d1518620eba02603cc0fc8b5da66eaed8cff02f183054e6e011716",
    "local-worker-client_windows_v1_manifest.json": "24d9ee7fa90e18c4dfb19a4809feab751c45341fc144e99a70824b4876922d3d",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(*args: str, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, text=True, check=check, capture_output=capture)


def atomic_write(path: Path, data: bytes, mode: int) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(data)
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def update_env(path: Path, updates: dict[str, str], *, require_master: bool = False) -> str:
    original = path.read_text(encoding="utf-8")
    values: dict[str, str] = {}
    for line in original.splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key] = value
    old_master = values.get("WORKER_API_TOKEN", "")
    if require_master and not old_master:
        raise RuntimeError(f"required configuration value missing: {path}")
    merged = {**values, **updates}
    retained: list[str] = []
    seen: set[str] = set()
    for line in original.splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, _ = line.split("=", 1)
            if key in merged:
                retained.append(f"{key}={merged[key]}")
                seen.add(key)
                continue
        retained.append(line)
    for key in sorted(set(merged) - seen):
        retained.append(f"{key}={merged[key]}")
    atomic_write(path, ("\n".join(retained).rstrip() + "\n").encode("utf-8"), path.stat().st_mode & 0o777)
    return old_master


def listener_pid() -> int | None:
    listing = run("ss", "-ltnp", capture=True).stdout
    if ":18443" not in listing:
        return None
    for pid in re.findall(r"pid=(\d+)", listing):
        command_path = Path(f"/proc/{pid}/cmdline")
        cgroup_path = Path(f"/proc/{pid}/cgroup")
        if not command_path.exists() or not cgroup_path.exists():
            continue
        command = command_path.read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        cgroup = cgroup_path.read_text(encoding="utf-8", errors="replace")
        if "uvicorn main:app" in command and "--port 18443" in command and "hermes-gateway-cloud-hub.service" in cgroup:
            return int(pid)
    raise RuntimeError("port 18443 owner is not the expected orphan TLS Uvicorn")


def wait_pid_exit(pid: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not Path(f"/proc/{pid}").exists():
            return True
        time.sleep(0.25)
    return not Path(f"/proc/{pid}").exists()


def curl_status(url: str, *, token: str = "", ca: Path | None = None) -> int:
    command = ["curl", "-sS", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "10"]
    if ca:
        command.extend(["--cacert", str(ca)])
    if token:
        command.extend(["-H", f"Authorization: Bearer {token}"])
    command.append(url)
    completed = run(*command, check=False, capture=True)
    text = completed.stdout.strip()
    return int(text) if text.isdigit() else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    stage: Path = args.stage
    required_stage = set(REMOTE_PATHS) - {"cloud-hub-api.env", "worker_transport_security.env"}
    absent = sorted(name for name in required_stage if not (stage / name).is_file())
    if absent:
        raise SystemExit(f"stage files missing: {','.join(absent)}")
    before: dict[str, dict] = {}
    for name, target in REMOTE_PATHS.items():
        if not target.exists():
            raise SystemExit(f"production path missing: {target}")
        before[name] = {"path": str(target), "sha256": sha256(target), "mode": oct(target.stat().st_mode & 0o777), "size": target.stat().st_size}
    drift = {name: current["sha256"] for name, current in before.items() if name in EXPECTED_BEFORE and current["sha256"] != EXPECTED_BEFORE[name]}
    if drift:
        raise SystemExit(f"pre-image drift: {json.dumps(drift, sort_keys=True)}")
    stage_hashes = {name: sha256(stage / name) for name in required_stage}
    plan = {
        "delivery_id": DELIVERY_ID,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "mode": "APPLY" if args.apply else "DRY_RUN",
        "scope": "Hub API authentication, managed TLS listener, local-01 credential-free package",
        "expected_before": EXPECTED_BEFORE,
        "before": before,
        "stage_sha256": stage_hashes,
        "actions": [
            "create root-only pre-image and rollback",
            "separate Hub-admin and bootstrap credentials without logging material",
            "retire legacy HMAC worker token acceptance",
            "replace orphan TLS listener with the managed TLS service",
            "publish V1.1.23.47 local-01 package and HTTPS-only contract",
            "run Hub-only smoke without issuing a node credential or forging worker proof",
        ],
        "non_actions": ["no task emission", "no local-01 direct access", "no forward/live/funds/API-key authorization"],
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    dry_run = REPORTS / f"codex_hub_auth_deadlock_dry_run_{STAMP}.json"
    atomic_write(dry_run, (json.dumps(plan, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), 0o640)
    if not args.apply:
        print(json.dumps({"status": "DRY_RUN_READY", "delivery_id": DELIVERY_ID, "dry_run": str(dry_run)}, sort_keys=True))
        return 0

    backup = BACKUPS / DELIVERY_ID
    backup.mkdir(parents=True, exist_ok=False)
    os.chmod(backup, 0o700)
    files_dir = backup / "files"
    files_dir.mkdir()
    for name, target in REMOTE_PATHS.items():
        saved = files_dir / name
        shutil.copy2(target, saved)
        os.chmod(saved, target.stat().st_mode & 0o777)
    atomic_write(backup / "pre_image.json", (json.dumps({"delivery_id": DELIVERY_ID, "before": before}, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), 0o600)
    checksums = "".join(f"{row['sha256']}  {name}\n" for name, row in sorted(before.items()))
    atomic_write(backup / "SHA256SUMS.before", checksums.encode("utf-8"), 0o600)
    rollback = backup / "rollback.sh"
    rollback_lines = [
        "#!/bin/bash", "set -euo pipefail", f"backup={backup}",
        "systemctl stop cloud-hub-api-tls.service || true",
        f"install -m 0644 $backup/files/main.py {API}/main.py",
        f"install -m 0755 $backup/files/run-tls.sh {API}/run-tls.sh",
        "install -m 0644 $backup/files/cloud-hub-api-tls.service /etc/systemd/system/cloud-hub-api-tls.service",
        f"install -m 0644 $backup/files/local_worker_client.py {PACKAGES}/local-worker-client_windows_v1/local_worker_client.py",
        f"install -m 0644 $backup/files/README_LOCAL_WINDOWS.txt {PACKAGES}/local-worker-client_windows_v1/README_LOCAL_WINDOWS.txt",
        f"install -m 0644 $backup/files/JOIN_LOCAL_01.txt {PACKAGES}/local-worker-client_windows_v1/JOIN_LOCAL_01.txt",
        f"install -m 0644 $backup/files/worker_config.local-01.example.json {PACKAGES}/local-worker-client_windows_v1/worker_config.local-01.example.json",
        f"install -m 0644 $backup/files/local-worker-client_windows_v1.zip {PACKAGES}/local-worker-client_windows_v1.zip",
        f"install -m 0644 $backup/files/local-worker-client_windows_v1_manifest.json {PACKAGES}/local-worker-client_windows_v1_manifest.json",
        f"install -m 0600 $backup/files/cloud-hub-api.env {CONFIG}/.env",
        f"install -m 0600 $backup/files/worker_transport_security.env {CONFIG}/worker_transport_security.env",
        "systemctl daemon-reload", "systemctl restart cloud-hub-api.service",
        "systemctl restart cloud-hub-api-tls.service", "systemctl restart cloud-hub-worker-transport-mux.service",
    ]
    atomic_write(rollback, ("\n".join(rollback_lines) + "\n").encode("utf-8"), 0o700)

    new_admin = secrets.token_urlsafe(48)
    updates = {
        "WORKER_API_TOKEN": new_admin, "WORKER_BOOTSTRAP_TOKEN_ACCEPT": "1",
        "WORKER_SHARED_TOKEN_ACCEPT": "0", "WORKER_DERIVED_NODE_TOKEN_ACCEPT": "0",
        "WORKER_NODE_IDS": "local-01", "WORKER_PUBLIC_BASE_URL": "https://47.239.19.85:18080",
        "WORKER_HTTPS_BASE_URL": "https://47.239.19.85:18080",
    }
    old_master = update_env(CONFIG / ".env", updates, require_master=True)
    update_env(CONFIG / "worker_transport_security.env", {key: value for key, value in updates.items() if key != "WORKER_API_TOKEN"})
    update_env(CONFIG / ".env", {"WORKER_BOOTSTRAP_TOKEN": old_master})
    for name in required_stage:
        target = REMOTE_PATHS[name]
        atomic_write(target, (stage / name).read_bytes(), target.stat().st_mode & 0o777)
    run(str(API / "venv/bin/python3"), "-m", "py_compile", str(API / "main.py"))
    run("bash", "-n", str(API / "run-tls.sh"))
    run("systemctl", "daemon-reload")
    run("systemctl", "stop", "cloud-hub-api-tls.service", check=False)
    run("systemctl", "reset-failed", "cloud-hub-api-tls.service")
    run("systemctl", "restart", "cloud-hub-api.service")
    rogue = listener_pid()
    if rogue is not None:
        os.kill(rogue, signal.SIGTERM)
        if not wait_pid_exit(rogue, 12):
            os.kill(rogue, signal.SIGKILL)
            if not wait_pid_exit(rogue, 5):
                raise RuntimeError("orphan TLS listener did not exit")
    if listener_pid() is not None:
        raise RuntimeError("orphan TLS listener remains after termination")
    run("systemctl", "start", "cloud-hub-api-tls.service")
    run("systemctl", "restart", "cloud-hub-worker-transport-mux.service")
    time.sleep(2)
    units = ("cloud-hub-api.service", "cloud-hub-api-tls.service", "cloud-hub-worker-transport-mux.service")
    active = {unit: run("systemctl", "is-active", unit, check=False, capture=True).stdout.strip() for unit in units}
    if any(state != "active" for state in active.values()):
        raise RuntimeError(f"required service inactive: {active}")
    ca = PACKAGES / "cloud_hub_worker_ca.pem"
    smoke = {
        "tls_health": curl_status("https://47.239.19.85:18080/health", ca=ca),
        "tls_admin": curl_status("https://47.239.19.85:18080/api/admin/summary", token=new_admin, ca=ca),
        "bootstrap_admin_denied": curl_status("https://47.239.19.85:18080/api/admin/summary", token=old_master, ca=ca),
        "retired_delivery_route": curl_status("https://47.239.19.85:18080/api/node/deliver-credential", ca=ca),
    }
    expected_smoke = {"tls_health": 200, "tls_admin": 200, "bootstrap_admin_denied": 403, "retired_delivery_route": 404}
    if smoke != expected_smoke:
        raise RuntimeError(f"post-switch smoke mismatch: {smoke}")
    after = {name: {"path": str(path), "sha256": sha256(path), "mode": oct(path.stat().st_mode & 0o777), "size": path.stat().st_size} for name, path in REMOTE_PATHS.items()}
    proof = {
        "delivery_id": DELIVERY_ID, "status": "HUB_AUTH_DEADLOCK_REPAIR_APPLIED",
        "pre_image": str(backup), "rollback": str(rollback), "dry_run": str(dry_run),
        "before": before, "after": after, "services": active, "smoke": smoke,
        "credential_material_logged": False, "node_credential_issued": False,
        "local01_runtime_proof": "PENDING_LOCAL01", "trading_boundary": "unchanged",
    }
    proof_path = REPORTS / f"codex_hub_auth_deadlock_apply_{STAMP}.json"
    atomic_write(proof_path, (json.dumps(proof, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), 0o640)
    print(json.dumps({"status": proof["status"], "delivery_id": DELIVERY_ID, "pre_image": str(backup), "rollback": str(rollback), "proof": str(proof_path), "smoke": smoke}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"status": "FAILED", "error": str(exc)[:500]}, sort_keys=True), file=sys.stderr)
        raise
