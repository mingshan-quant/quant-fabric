#!/usr/bin/env python3
"""Synchronize the loose release CA with the signed ZIP member and manifest."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
PACKAGES = ROOT / "11_packages"
ZIP = PACKAGES / "local-worker-client_windows_v1.zip"
MANIFEST = PACKAGES / "local-worker-client_windows_v1_manifest.json"
TARGET = PACKAGES / "local-worker-client_windows_v1" / "cloud_hub_worker_ca.pem"
BACKUP = ROOT / "08_backups" / "CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z" / "followup_release_ca"
REPORT = ROOT / "04_reports" / "codex_release_ca_contract_repair_20260816.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def atomic_write(path: Path, data: bytes, mode: int) -> None:
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temp.write_bytes(data)
    os.chmod(temp, mode)
    os.replace(temp, path)


def main() -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    expected = next((row.get("sha256") for row in manifest.get("files") or [] if row.get("path") == "cloud_hub_worker_ca.pem"), "")
    with zipfile.ZipFile(ZIP) as archive:
        zip_ca = archive.read("cloud_hub_worker_ca.pem")
    zip_hash = sha256_bytes(zip_ca)
    before = {"loose_release_ca_sha256": sha256(TARGET), "zip_member_ca_sha256": zip_hash, "manifest_ca_sha256": expected}
    if not expected or zip_hash != expected:
        raise SystemExit("manifest/ZIP CA contract is not valid")
    if before["loose_release_ca_sha256"] == zip_hash:
        print(json.dumps({"status": "ALREADY_SYNCHRONIZED", "before": before}, sort_keys=True))
        return 0
    BACKUP.mkdir(parents=True, exist_ok=False)
    os.chmod(BACKUP, 0o700)
    old = BACKUP / TARGET.name
    shutil.copy2(TARGET, old)
    os.chmod(old, TARGET.stat().st_mode & 0o777)
    atomic_write(BACKUP / "SHA256SUMS.before", f"{sha256(old)}  {old.name}\n".encode(), 0o600)
    atomic_write(TARGET, zip_ca, 0o644)
    after = {"loose_release_ca_sha256": sha256(TARGET), "zip_member_ca_sha256": zip_hash, "manifest_ca_sha256": expected}
    if len(set(after.values())) != 1:
        raise SystemExit("CA source drift remains after repair")
    rollback = BACKUP / "rollback.sh"
    atomic_write(rollback, f"#!/bin/bash\nset -euo pipefail\ninstall -m 0644 '{old}' '{TARGET}'\n".encode(), 0o700)
    payload = {"status": "RELEASE_CA_CONTRACT_REPAIRED", "timestamp": datetime.now(timezone.utc).isoformat(), "before": before, "after": after, "pre_image": str(BACKUP), "rollback": str(rollback), "trading_boundary": "unchanged"}
    atomic_write(REPORT, (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode(), 0o640)
    print(json.dumps({"status": payload["status"], "after": after, "rollback": str(rollback), "report": str(REPORT)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
