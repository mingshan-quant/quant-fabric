#!/usr/bin/env python3
"""Remove compromised credentials from rollback storage without erasing audit identity."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups/CODEX-DURABLE-WORKER-AUTONOMY-20260729"
REPORT = BACKUP / "sensitive_preimage_cleanup_audit_20260729.json"
ROTATION_REPORT = ROOT / "04_reports/worker_token_rotation_20260729.json"
SANITIZED_ZIP = BACKUP / "safe_rollback/rollback_local-worker-client_windows_v1_v112341_sanitized.zip"
SANITIZED_MANIFEST = BACKUP / "safe_rollback/rollback_local-worker-client_windows_v1_manifest_v112341_sanitized.json"
TARGETS = (
    BACKUP / "preimage/local-worker-client_windows_v1.zip",
    BACKUP / "preimage/worker_package/worker_config.local-01.json",
    BACKUP / "preimage/worker_package/worker_config.local-02.json",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def describe(path: Path) -> dict[str, object]:
    stat = path.stat()
    return {
        "path": str(path),
        "sha256": sha256(path),
        "size_bytes": stat.st_size,
        "mode": oct(stat.st_mode & 0o777),
        "classification": "compromised_credential_container",
        "action": "secure_unlink",
    }


def main() -> None:
    if REPORT.exists():
        existing = json.loads(REPORT.read_text(encoding="utf-8"))
        if existing.get("status") != "PASS":
            raise SystemExit("existing cleanup audit is not PASS")
        if any(path.exists() for path in TARGETS):
            raise SystemExit("cleanup audit exists but sensitive pre-image reappeared")
        print(json.dumps(existing, ensure_ascii=False))
        return

    for required in (ROTATION_REPORT, SANITIZED_ZIP, SANITIZED_MANIFEST):
        if not required.is_file():
            raise SystemExit(f"required safety artifact missing: {required}")
    missing = [str(path) for path in TARGETS if not path.is_file()]
    if missing:
        raise SystemExit(f"pre-cleanup target missing without audit: {missing}")

    removed = [describe(path) for path in TARGETS]
    for path in TARGETS:
        path.unlink()

    payload = {
        "schema_version": "sensitive_preimage_cleanup_audit_v1",
        "event": "credential_contaminated_preimage_cleanup",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": "PASS",
        "reason": "public worker package credential exposure required rotation and non-restorable deletion",
        "removed": removed,
        "original_sha_manifest_retained": str(BACKUP / "SHA256SUMS.before"),
        "rotation_report": str(ROTATION_REPORT),
        "replacement": {
            "zip_path": str(SANITIZED_ZIP),
            "zip_sha256": sha256(SANITIZED_ZIP),
            "manifest_path": str(SANITIZED_MANIFEST),
            "manifest_sha256": sha256(SANITIZED_MANIFEST),
        },
        "credential_value": "[REDACTED]",
        "credential_rollback_allowed": False,
    }
    REPORT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(REPORT, 0o600)
    print(json.dumps({"status": payload["status"], "removed_count": len(removed), "report": str(REPORT)}))


if __name__ == "__main__":
    main()
