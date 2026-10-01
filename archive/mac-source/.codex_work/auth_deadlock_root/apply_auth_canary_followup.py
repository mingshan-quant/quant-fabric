#!/usr/bin/env python3
"""Publish the post-registration non-trading auth canary without changing credentials."""

from __future__ import annotations

import argparse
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
API = ROOT / "06_services/cloud-hub-api"
PKG = ROOT / "11_packages"
REPORTS = ROOT / "04_reports"
BACKUP = ROOT / "08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/followup_current_snapshot"
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
FILES = {
    "main.py": API / "main.py",
    "README_LOCAL_WINDOWS.txt": PKG / "local-worker-client_windows_v1/README_LOCAL_WINDOWS.txt",
    "local-worker-client_windows_v1.zip": PKG / "local-worker-client_windows_v1.zip",
    "local-worker-client_windows_v1_manifest.json": PKG / "local-worker-client_windows_v1_manifest.json",
}
EXPECTED = {
    "main.py": "1c3c2c97ea7330bd4bef2a6d4c80c0deebdfed82d3b35c729c6110154fd2ec9c",
    "README_LOCAL_WINDOWS.txt": "c8b56d494b329a2ae6cb7c18cec8f1320f4f0b49acde9b8ba42e49546e5f28bd",
    "local-worker-client_windows_v1.zip": "fde88a733c4873ff3386b653834cea3930c830f221be6908704594d9ed4e172b",
    "local-worker-client_windows_v1_manifest.json": "d0148c6805f78ecf2f817c7102b9bf02f6d22d849dfe2df4fc63c36e42ddc823",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path: Path, data: bytes, mode: int) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(data)
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def run(*args: str, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, text=True, check=check, capture_output=capture)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    stage = args.stage
    missing = [name for name in FILES if not (stage / name).is_file()]
    if missing:
        raise SystemExit(f"missing stage: {missing}")
    before = {name: {"sha256": sha256(path), "mode": oct(path.stat().st_mode & 0o777), "size": path.stat().st_size} for name, path in FILES.items()}
    drift = {name: row["sha256"] for name, row in before.items() if row["sha256"] != EXPECTED[name]}
    if drift:
        raise SystemExit(f"pre-image drift: {drift}")
    plan = {"timestamp": datetime.now(timezone.utc).isoformat(), "mode": "APPLY" if args.apply else "DRY_RUN", "before": before, "stage": {name: sha256(stage / name) for name in FILES}, "purpose": "emit exactly one non-trading smoke task only after real node-bound registration"}
    dry = REPORTS / f"codex_auth_canary_followup_dry_run_{STAMP}.json"
    atomic_write(dry, (json.dumps(plan, ensure_ascii=False, indent=2) + "\n").encode(), 0o640)
    if not args.apply:
        print(json.dumps({"status": "DRY_RUN_READY", "dry_run": str(dry)}))
        return 0
    BACKUP.mkdir(parents=True, exist_ok=False)
    os.chmod(BACKUP, 0o700)
    for name, path in FILES.items():
        shutil.copy2(path, BACKUP / name)
    atomic_write(BACKUP / "SHA256SUMS.before", "".join(f"{row['sha256']}  {name}\n" for name, row in sorted(before.items())).encode(), 0o600)
    rollback = BACKUP / "rollback.sh"
    lines = ["#!/bin/bash", "set -euo pipefail"]
    for name, path in FILES.items():
        lines.append(f"install -m 0644 {BACKUP}/{name} {path}")
    lines.extend(["systemctl restart cloud-hub-api.service", "systemctl restart cloud-hub-api-tls.service", "systemctl restart cloud-hub-worker-transport-mux.service"])
    atomic_write(rollback, ("\n".join(lines) + "\n").encode(), 0o700)
    for name, path in FILES.items():
        atomic_write(path, (stage / name).read_bytes(), path.stat().st_mode & 0o777)
    run(str(API / "venv/bin/python3"), "-m", "py_compile", str(API / "main.py"))
    for unit in ("cloud-hub-api.service", "cloud-hub-api-tls.service", "cloud-hub-worker-transport-mux.service"):
        run("systemctl", "restart", unit)
    time.sleep(2)
    services = {unit: run("systemctl", "is-active", unit, check=False, capture=True).stdout.strip() for unit in ("cloud-hub-api.service", "cloud-hub-api-tls.service", "cloud-hub-worker-transport-mux.service")}
    if any(value != "active" for value in services.values()):
        raise RuntimeError(f"service failure: {services}")
    refresh_code = """
import importlib.util
spec = importlib.util.spec_from_file_location('qf_snapshot_refresh', '/opt/quant-fabric/06_services/cloud-hub-api/main.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
print(','.join(sorted(module.rebuild_latest_node_state().keys())))
"""
    refreshed_workers = run(
        str(API / "venv/bin/python3"), "-c", refresh_code, capture=True
    ).stdout.strip().splitlines()[-1]
    after = {name: {"sha256": sha256(path), "mode": oct(path.stat().st_mode & 0o777), "size": path.stat().st_size} for name, path in FILES.items()}
    report = REPORTS / f"codex_auth_canary_followup_apply_{STAMP}.json"
    atomic_write(report, (json.dumps({**plan, "after": after, "rollback": str(rollback), "services": services, "current_snapshot_workers": refreshed_workers, "local01_runtime_proof": "PENDING_LOCAL01"}, ensure_ascii=False, indent=2) + "\n").encode(), 0o640)
    print(json.dumps({"status": "AUTH_CANARY_FOLLOWUP_APPLIED", "report": str(report), "rollback": str(rollback), "services": services}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"status": "FAILED", "error": str(exc)[:500]}), file=sys.stderr)
        raise
