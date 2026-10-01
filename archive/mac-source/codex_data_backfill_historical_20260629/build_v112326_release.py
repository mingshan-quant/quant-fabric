#!/usr/bin/env python3
"""Build V1.1.23.26 from V25 with historical backfill support."""

import hashlib
import json
import zipfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
SOURCE = HERE / "local_worker_client.py"
OLD_ZIP = HERE / "local-worker-client_windows_v1.v25.zip"
NEW_ZIP = HERE / "local-worker-client_windows_v1.v26.zip"
OLD_MANIFEST = HERE / "local-worker-client_windows_v1.v25_manifest.json"
NEW_MANIFEST = HERE / "local-worker-client_windows_v1.v26_manifest.json"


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
    manifest["worker_version"] = "V1.1.23.26"
    manifest["current_worker_version"] = "V1.1.23.26"
    manifest["package_hash"] = digest(NEW_ZIP)
    manifest["source_hash"] = source_hash
    capabilities = list(manifest.get("capabilities") or [])
    for capability in (
        "historical_timerange_backfill_v1123_26",
        "multi_timeframe_historical_backfill_v1123_26",
        "data_coverage_fingerprint_v1123_26",
    ):
        if capability not in capabilities:
            capabilities.append(capability)
    manifest["capabilities"] = capabilities
    manifest["codex_patch"] = "bnb_data_backfill_historical_v1123_26"
    manifest["rollback"] = {
        "worker_version": "V1.1.23.25",
        "backup_path": (
            "/opt/quant-fabric/08_backups/"
            "bnb_data_backfill_historical_20260629/packages_v112325"
        ),
        "reason": (
            "restore V25 if explicit historical range, conversion, "
            "self-update or evidence validation fails"
        ),
    }
    manifest["release_notes"] = [
        "Adds explicit inclusive historical date ranges to Binance Vision downloads.",
        "Adds bounded multi-timeframe 1h+4h backfill and immediate Freqtrade JSON conversion.",
        "Adds coverage fingerprint, missing-date evidence and strict completion gate.",
        "No live, authorization, strategy logic or Windows-direct operation change.",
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
