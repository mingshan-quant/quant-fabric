#!/usr/bin/env python3
import hashlib
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PACKAGE_DIR = ROOT / "package_complete"
ZIP_PATH = ROOT / "local-worker-client_windows_v1_v112341.zip"
MANIFEST_BEFORE = ROOT / "manifest.before.json"
MANIFEST_AFTER = ROOT / "manifest.v112341.json"
VERSION = "V1.1.23.41"
CAPABILITY = "freqtrade_list_strategies_one_column_exact_v1123_41"
FIXED_ZIP_TIME = (2026, 7, 28, 16, 45, 0)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def add_unique(values, value):
    if value not in values:
        values.append(value)
    values.sort()


def build_zip():
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(PACKAGE_DIR.iterdir(), key=lambda item: item.name):
            if not path.is_file():
                continue
            info = zipfile.ZipInfo(path.name, FIXED_ZIP_TIME)
            info.create_system = 3
            info.external_attr = (0o100644 & 0xFFFF) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def main():
    source = PACKAGE_DIR / "local_worker_client.py"
    if 'VERSION = "1.1.23.41"' not in source.read_text(encoding="utf-8"):
        raise SystemExit("worker source version mismatch")
    build_zip()

    manifest = json.loads(MANIFEST_BEFORE.read_text(encoding="utf-8"))
    generated_at = datetime.now(timezone.utc).isoformat()
    source_hash = sha256(source)
    package_hash = sha256(ZIP_PATH)
    manifest.update({
        "current_worker_version": VERSION,
        "worker_version": VERSION,
        "source_hash": source_hash,
        "package_hash": package_hash,
        "zip_sha256": package_hash,
        "package_size_bytes": ZIP_PATH.stat().st_size,
        "generated_at": generated_at,
        "updated_at": generated_at,
        "codex_patch": {
            "id": "codex_freqtrade_list_strategies_exact_v112341_20260728",
            "summary": "Use Freqtrade --one-column output and exact class-name parsing so long strategy classes cannot be truncated into false negatives.",
            "capability": CAPABILITY,
            "backup": "/opt/quant-fabric/08_backups/CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z",
        },
        "codex_patch_notes": {
            "hub_only_changes": False,
            "purpose": "remove Rich-table rendering from worker strategy loadability truth",
            "trading_boundary": "research-only; no strategy, config, fee, OOS, forward, live or authorization change",
        },
        "rollback": {
            "path": "/opt/quant-fabric/08_backups/CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z/rollback_open_research_frontier.sh",
            "preimage": "/opt/quant-fabric/08_backups/CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z/preimage/worker_package",
            "restores_worker_version": "V1.1.23.40",
        },
    })
    for key in ("capabilities", "runtime_capabilities", "routing_capabilities", "required_capabilities"):
        add_unique(manifest[key], CAPABILITY)
    note = (
        "V1.1.23.41: all worker strategy discovery uses Freqtrade --one-column and exact class-name parsing; "
        "long generated class names no longer become Rich-table truncation false negatives."
    )
    manifest["notes"] = str(manifest.get("notes") or "").rstrip() + "\n" + note
    manifest.setdefault("release_notes", []).append(note)
    manifest["files"] = [
        {"path": path.name, "sha256": sha256(path), "size_bytes": path.stat().st_size}
        for path in sorted(PACKAGE_DIR.iterdir(), key=lambda item: item.name)
        if path.is_file()
    ]
    MANIFEST_AFTER.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "version": VERSION,
        "source_sha256": source_hash,
        "package_sha256": package_hash,
        "package_size_bytes": ZIP_PATH.stat().st_size,
        "capability_count": len(manifest["capabilities"]),
        "file_count": len(manifest["files"]),
    }, indent=2))


if __name__ == "__main__":
    main()
