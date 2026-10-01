#!/usr/bin/env python3
"""Repair a stale public manifest field without changing worker source or ZIP content."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
PACKAGES = ROOT / "11_packages"
BACKUP = ROOT / "08_backups" / "CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z" / "followup_package_contract"
REPORTS = ROOT / "04_reports"
ZIP = PACKAGES / "local-worker-client_windows_v1.zip"
MANIFEST = PACKAGES / "local-worker-client_windows_v1_manifest.json"
RELEASE_JOIN = PACKAGES / "local-worker-client_windows_v1" / "JOIN_LOCAL_01.txt"
PUBLIC_JOIN = PACKAGES / "JOIN_LOCAL_01.txt"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha256(value: object) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def atomic_write(path: Path, data: bytes, mode: int) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def main() -> int:
    for path in (ZIP, MANIFEST, RELEASE_JOIN, PUBLIC_JOIN):
        if not path.is_file():
            raise SystemExit(f"missing production package file: {path}")

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    zip_hash = sha256(ZIP)
    before = {
        "zip_sha256": zip_hash,
        "manifest_raw_sha256": sha256(MANIFEST),
        "manifest_identity_sha256": canonical_sha256(manifest),
        "manifest_package_hash": manifest.get("package_hash"),
        "manifest_zip_sha256": manifest.get("zip_sha256"),
        "public_join_sha256": sha256(PUBLIC_JOIN),
        "release_join_sha256": sha256(RELEASE_JOIN),
    }
    if str(manifest.get("worker_version")) != "V1.1.23.47":
        raise SystemExit("unexpected worker version; refuse package contract repair")
    if str(manifest.get("package_hash")) != zip_hash:
        raise SystemExit("package_hash does not identify the published ZIP; manual root-cause review required")
    if str(manifest.get("zip_sha256")) == zip_hash and before["public_join_sha256"] == before["release_join_sha256"]:
        print(json.dumps({"status": "ALREADY_REPAIRED", "before": before}, ensure_ascii=False, sort_keys=True))
        return 0

    BACKUP.mkdir(parents=True, exist_ok=False)
    os.chmod(BACKUP, 0o700)
    for path in (MANIFEST, PUBLIC_JOIN):
        target = BACKUP / path.name
        shutil.copy2(path, target)
        os.chmod(target, path.stat().st_mode & 0o777)
    atomic_write(BACKUP / "SHA256SUMS.before", "".join(
        f"{sha256(path)}  {path.name}\n" for path in (BACKUP / MANIFEST.name, BACKUP / PUBLIC_JOIN.name)
    ).encode(), 0o600)

    manifest["zip_sha256"] = zip_hash
    manifest["updated_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    manifest["package_contract_repair"] = {
        "id": "CODEX-PACKAGE-CONTRACT-20260816",
        "reason": "zip_sha256 was a stale pre-publication transport hash while package_hash matched the published credential-free ZIP",
        "effective_fields": ["package_hash", "zip_sha256", "source_hash", "files", "capabilities"],
        "trading_boundary": "unchanged",
    }
    atomic_write(MANIFEST, (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode(), 0o644)
    atomic_write(PUBLIC_JOIN, RELEASE_JOIN.read_bytes(), 0o644)

    after_manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    after = {
        "zip_sha256": sha256(ZIP),
        "manifest_raw_sha256": sha256(MANIFEST),
        "manifest_identity_sha256": canonical_sha256(after_manifest),
        "manifest_package_hash": after_manifest.get("package_hash"),
        "manifest_zip_sha256": after_manifest.get("zip_sha256"),
        "public_join_sha256": sha256(PUBLIC_JOIN),
        "release_join_sha256": sha256(RELEASE_JOIN),
    }
    if not (after["zip_sha256"] == after["manifest_package_hash"] == after["manifest_zip_sha256"]):
        raise SystemExit("post-write package contract mismatch")
    if after["public_join_sha256"] != after["release_join_sha256"]:
        raise SystemExit("public JOIN pointer does not match immutable release JOIN")

    rollback = BACKUP / "rollback.sh"
    atomic_write(rollback, (
        "#!/bin/bash\nset -euo pipefail\n"
        f"install -m 0644 '{BACKUP / MANIFEST.name}' '{MANIFEST}'\n"
        f"install -m 0644 '{BACKUP / PUBLIC_JOIN.name}' '{PUBLIC_JOIN}'\n"
    ).encode(), 0o700)
    report = {
        "status": "PACKAGE_CONTRACT_REPAIRED",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "scope": "manifest and public local-01 join pointer only; ZIP and worker source unchanged",
        "before": before,
        "after": after,
        "rollback": str(rollback),
        "pre_image": str(BACKUP),
        "trading_boundary": "unchanged",
    }
    report_path = REPORTS / "codex_package_contract_repair_20260816.json"
    atomic_write(report_path, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode(), 0o640)
    print(json.dumps({"status": report["status"], "report": str(report_path), "rollback": str(rollback), "after": after}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
