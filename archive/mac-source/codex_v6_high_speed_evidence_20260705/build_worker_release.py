#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
MANIFEST = ROOT / "11_packages/local-worker-client_windows_v1_manifest.json"
ZIP = ROOT / "11_packages/local-worker-client_windows_v1.zip"
PACKAGE_DIR = ROOT / "11_packages/local-worker-client_windows_v1"
SOURCE = ROOT / "11_packages/local-worker-client_windows_v1/local_worker_client.py"
BACKUP = ROOT / "08_backups/v6_high_speed_evidence_b11_b13_20260705"
VERSION = "V1.1.23.27"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_zip() -> None:
    temporary = ZIP.with_name(f".{ZIP.name}.{os.getpid()}.tmp")
    with zipfile.ZipFile(
        temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for path in sorted(PACKAGE_DIR.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(PACKAGE_DIR)
            if "__pycache__" in relative.parts or path.suffix == ".pyc":
                continue
            archive.write(path, relative.as_posix())
    os.replace(temporary, ZIP)


def main() -> int:
    build_zip()
    document = json.loads(MANIFEST.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc).isoformat()
    capabilities = {
        *document.get("capabilities", []),
        "freqtrade_fee_sensitivity_v1123_27",
        "fee_override_single_variable_v1123_27",
        "nested_fee_samples_v1123_27",
        "freqtrade_2026_6_disabled_service_schema_v1123_27",
    }
    required = {
        *document.get("required_capabilities", []),
        "freqtrade_fee_sensitivity_v1123_27",
        "freqtrade_2026_6_disabled_service_schema_v1123_27",
    }
    task_types = {
        *document.get("supported_task_types", []),
        "freqtrade_fee_sensitivity",
        "fee_sensitivity",
        "freqtrade_fee_matrix",
    }
    document.update(
        {
            "worker_version": VERSION,
            "current_worker_version": VERSION,
            "generated_at": now,
            "updated_at": now,
            "package_hash": sha256(ZIP),
            "source_hash": sha256(SOURCE),
            "capabilities": sorted(capabilities),
            "required_capabilities": sorted(required),
            "supported_task_types": sorted(task_types),
            "codex_patch": "v6_high_speed_evidence_b11_b12_b13_v1123_27",
            "rollback": {
                "worker_version": "V1.1.23.26",
                "backup_path": str(BACKUP / "preimage"),
                "reason": (
                    "restore V26 if fee sample isolation, config schema, "
                    "artifact gate, self-update, or evidence validation fails"
                ),
            },
            "release_notes": [
                "Adds a dedicated research-only fee-sensitivity handler with nested samples and strict fee-only variation.",
                "Requires strategy artifact and reproducible baseline lineage proof before fee research dispatch.",
                "Adds Freqtrade 2026.6 disabled Telegram/API schema-safe defaults without enabling services or trading.",
                "Preserves complete export, exit-reason, fee, command, stdout/stderr and trade-count evidence.",
                "No forward dry-run, live_small, live, authorization, API key, or strategy trading logic change.",
            ],
        }
    )
    note = (
        "V1.1.23.27: fee-sensitivity runs 2..8 nested samples while changing "
        "only --fee; every sample requires export trades, structured field "
        "completeness and baseline trade-count consistency. Generated configs "
        "satisfy Freqtrade 2026.6 disabled Telegram/API schema requirements."
    )
    if note not in str(document.get("notes") or ""):
        document["notes"] = (str(document.get("notes") or "").rstrip() + "\n" + note).lstrip()
    temporary = MANIFEST.with_name(f".{MANIFEST.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, MANIFEST)
    print(
        json.dumps(
            {
                "worker_version": VERSION,
                "package_hash": document["package_hash"],
                "source_hash": document["source_hash"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
