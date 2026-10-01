#!/usr/bin/env python3
"""Cold-archive superseded V44 recovery instructions after V45 publication."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
ARCHIVE = ROOT / "13_cold_archives/codex_durable_autonomy_20260729/superseded_v44"
TARGETS = (
    REPORTS / "Bootstrap-QuantFabricWorker-V112344.ps1",
    REPORTS / "MINGSHAN_ADMIN_RECOVERY_README_20260729.txt",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    records = []
    for source in TARGETS:
        target = ARCHIVE / source.name
        if source.exists():
            record = {
                "source": str(source),
                "archive": str(target),
                "sha256": sha256(source),
                "size_bytes": source.stat().st_size,
                "reason": "superseded_by_V1.1.23.45_credential_rotation_contract",
            }
            shutil.move(str(source), str(target))
        elif target.exists():
            record = {
                "source": str(source),
                "archive": str(target),
                "sha256": sha256(target),
                "size_bytes": target.stat().st_size,
                "reason": "already_archived",
            }
        else:
            raise SystemExit(f"missing superseded artifact without archive: {source}")
        records.append(record)

    payload = {
        "schema_version": "superseded_recovery_artifact_archive_v1",
        "event": "superseded_recovery_artifact_archive",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": "PASS",
        "active_recovery_version": "V1.1.23.45",
        "active_control_plane": False,
        "artifacts": records,
    }
    output = ARCHIVE / "manifest.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "PASS", "archived": len(records), "manifest": str(output)}))


if __name__ == "__main__":
    main()
