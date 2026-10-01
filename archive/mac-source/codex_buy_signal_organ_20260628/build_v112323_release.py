#!/usr/bin/env python3
"""Build V1.1.23.23 by replacing only the worker source in the current ZIP."""

import hashlib
import json
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "local_worker_client.py"
OLD_ZIP = HERE / "local-worker-client_windows_v1.v22.zip"
NEW_ZIP = HERE / "local-worker-client_windows_v1.v23.zip"
OLD_MANIFEST = HERE / "manifest.v22.json"
NEW_MANIFEST = HERE / "manifest.v23.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    with zipfile.ZipFile(OLD_ZIP, "r") as source_zip, zipfile.ZipFile(
        NEW_ZIP, "w"
    ) as target_zip:
        for item in source_zip.infolist():
            data = (
                SOURCE.read_bytes()
                if item.filename == "local_worker_client.py"
                else source_zip.read(item.filename)
            )
            target_zip.writestr(item, data)

    source_hash = digest(SOURCE)
    with zipfile.ZipFile(NEW_ZIP) as archive:
        zip_source_hash = hashlib.sha256(
            archive.read("local_worker_client.py")
        ).hexdigest()
    if source_hash != zip_source_hash:
        raise RuntimeError("source hash differs inside ZIP")

    manifest = json.loads(OLD_MANIFEST.read_text(encoding="utf-8"))
    manifest["worker_version"] = "V1.1.23.23"
    manifest["current_worker_version"] = "V1.1.23.23"
    manifest["package_hash"] = digest(NEW_ZIP)
    manifest["source_hash"] = source_hash
    capabilities = list(manifest.get("capabilities") or [])
    for capability in (
        "event_triggered_regime_entry_v1123_23",
        "ema_cross_regime_entry_v1123_23",
        "ema8_reclaim_regime_entry_v1123_23",
        "adx_rising_entry_guard_v1123_23",
    ):
        if capability not in capabilities:
            capabilities.append(capability)
    manifest["capabilities"] = capabilities
    manifest["codex_patch"] = "event_triggered_regime_fee_aware_entry_v1123_23"
    manifest["rollback"] = {
        "worker_version": "V1.1.23.22",
        "backup_path": "/opt/quant-fabric/08_backups/v5_retrospective_leap_20260628/packages_v112322",
        "reason": "restore V22 if event-triggered generated strategies fail worker self-update or Freqtrade preflight",
    }
    manifest["release_notes"] = [
        "Adds EMA-cross, EMA8-reclaim and EMA-cross+ADX-rising entry modes under the proven 15m+1h regime guard.",
        "No new task type; existing research-only freqtrade_parameter_matrix protocol is reused.",
        "No live, deploy or authorization change.",
    ]
    NEW_MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "worker_version": manifest["worker_version"],
                "package_hash": manifest["package_hash"],
                "source_hash": source_hash,
                "zip_source_hash": zip_source_hash,
                "zip": str(NEW_ZIP),
                "manifest": str(NEW_MANIFEST),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
