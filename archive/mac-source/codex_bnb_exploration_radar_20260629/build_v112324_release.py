#!/usr/bin/env python3
"""Build V1.1.23.24 by replacing only the worker source in the V23 ZIP."""

import hashlib
import json
import zipfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
SOURCE = HERE / "local_worker_client.py"
OLD_ZIP = HERE / "local-worker-client_windows_v1.zip"
NEW_ZIP = HERE / "local-worker-client_windows_v1.v24.zip"
OLD_MANIFEST = HERE / "local-worker-client_windows_v1_manifest.json"
NEW_MANIFEST = HERE / "local-worker-client_windows_v1.v24_manifest.json"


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
    manifest["worker_version"] = "V1.1.23.24"
    manifest["current_worker_version"] = "V1.1.23.24"
    manifest["package_hash"] = digest(NEW_ZIP)
    manifest["source_hash"] = source_hash
    capabilities = list(manifest.get("capabilities") or [])
    for capability in (
        "bnb_strategy_family_radar_v1123_24",
        "donchian_breakout_family_v1123_24",
        "bollinger_mean_reversion_family_v1123_24",
        "radar_cost_adjusted_gate_v1123_24",
    ):
        if capability not in capabilities:
            capabilities.append(capability)
    manifest["capabilities"] = capabilities
    manifest["codex_patch"] = "bnb_strategy_family_radar_v1123_24"
    manifest["rollback"] = {
        "worker_version": "V1.1.23.23",
        "backup_path": "/opt/quant-fabric/08_backups/bnb_exploration_radar_20260629/packages_v112323",
        "reason": "restore V23 if family strategy generation, self-update or Freqtrade preflight fails",
    }
    manifest["release_notes"] = [
        "Adds bounded BNB-only Donchian breakout and Bollinger mean-reversion family generation.",
        "Adds discovery/OOS radar evidence with sample, PF, drawdown, exit-parser and cost-adjusted gates.",
        "Reuses freqtrade_parameter_matrix; no live, deploy, dry-run or authorization change.",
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
