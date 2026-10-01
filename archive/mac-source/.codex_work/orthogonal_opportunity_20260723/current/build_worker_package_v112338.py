#!/usr/bin/env python3
"""Build the immutable V1.1.23.38 worker release and its manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


VERSION = "V1.1.23.38"
CAPABILITIES = (
    "futures_microstructure_sidecar_v1123_38",
    "microstructure_source_quality_proof_v1123_38",
)
FIXED_ZIP_TIME = (2026, 7, 23, 0, 0, 0)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, raw = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(raw)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def build_zip(source_dir: Path, target: Path) -> None:
    files = sorted(path for path in source_dir.iterdir() if path.is_file())
    if not files:
        raise ValueError("worker_source_directory_empty")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with zipfile.ZipFile(
            temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=9
        ) as archive:
            for path in files:
                info = zipfile.ZipInfo(path.name, FIXED_ZIP_TIME)
                info.create_system = 3
                info.external_attr = 0o644 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, path.read_bytes(), compresslevel=9)
        with zipfile.ZipFile(temporary, "r") as archive:
            if archive.testzip() is not None:
                raise ValueError("worker_package_zip_crc_failed")
            if archive.namelist() != [path.name for path in files]:
                raise ValueError("worker_package_member_set_mismatch")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def sorted_capabilities(value: object) -> list[str]:
    items = {str(item) for item in (value or [])}
    items.update(CAPABILITIES)
    return sorted(items)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--zip", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--rollback", required=True)
    parser.add_argument("--build-result", required=True)
    args = parser.parse_args()

    source_dir = Path(args.source_dir).resolve()
    zip_path = Path(args.zip).resolve()
    manifest_path = Path(args.manifest).resolve()
    worker = source_dir / "local_worker_client.py"
    source = worker.read_text(encoding="utf-8")
    match = re.search(r'^VERSION = "([^"]+)"$', source, re.MULTILINE)
    if not match or f"V{match.group(1)}" != VERSION:
        raise ValueError("worker_source_version_mismatch")

    build_zip(source_dir, zip_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_hash = sha256_file(worker)
    package_hash = sha256_file(zip_path)
    generated_at = datetime.now(timezone.utc).isoformat()
    for key in (
        "capabilities",
        "routing_capabilities",
        "runtime_capabilities",
        "required_capabilities",
    ):
        manifest[key] = sorted_capabilities(manifest.get(key))
    manifest.update({
        "current_worker_version": VERSION,
        "worker_version": VERSION,
        "source_hash": source_hash,
        "package_hash": package_hash,
        "zip_sha256": package_hash,
        "package_size_bytes": zip_path.stat().st_size,
        "generated_at": generated_at,
        "updated_at": generated_at,
        "files": [
            {
                "path": path.name,
                "sha256": sha256_file(path),
                "size_bytes": path.stat().st_size,
            }
            for path in sorted(source_dir.iterdir())
            if path.is_file()
        ],
        "codex_patch": {
            "id": "codex_orthogonal_opportunity_truth_v112338_20260723",
            "summary": (
                "Source-quality-aware Binance USD-M metrics sidecar with "
                "consumed-feature continuity separated from raw-grid anomalies."
            ),
            "capability": "futures_microstructure_sidecar_v1123_38",
            "backup": (
                "/opt/quant-fabric/08_backups/"
                "codex_microstructure_continuity_v112338_20260723T052038Z"
            ),
        },
        "codex_patch_notes": {
            "hub_only_changes": False,
            "purpose": (
                "convert typed open-interest/taker opportunities into "
                "research-only worker evidence with exact input hashes"
            ),
            "trading_boundary": (
                "research-only; no sealed OOS read, forward dry-run, "
                "live_small, live, funds, API key or authorization change"
            ),
        },
        "rollback": {
            "path": str(Path(args.rollback).resolve()),
            "preimage": (
                "/opt/quant-fabric/08_backups/"
                "codex_microstructure_continuity_v112338_20260723T052038Z/preimage"
            ),
            "restores_worker_version": "V1.1.23.37",
        },
    })
    release_note = (
        "V1.1.23.38: last_complete_bucket sidecars separately prove raw 5m "
        "source quality and the exact consumed 1h feature continuity. "
        "Unconsumed source-boundary gaps and duplicate conflicts remain "
        "visible but no longer create false feature_sidecar_not_ready; a "
        "missing or conflicting consumed 55-minute sample remains fail-closed."
    )
    notes = str(manifest.get("notes") or "")
    if release_note not in notes:
        manifest["notes"] = (notes.rstrip() + "\n" + release_note).lstrip()
    release_notes = list(manifest.get("release_notes") or [])
    if release_note not in release_notes:
        release_notes.append(release_note)
    manifest["release_notes"] = release_notes
    atomic_json(manifest_path, manifest)

    result = {
        "schema_version": "worker_package_build_result_v1",
        "worker_version": VERSION,
        "source_path": str(worker),
        "source_sha256": source_hash,
        "zip_path": str(zip_path),
        "zip_sha256": package_hash,
        "zip_size_bytes": zip_path.stat().st_size,
        "manifest_path": str(manifest_path),
        "manifest_sha256": sha256_file(manifest_path),
        "file_count": len(manifest["files"]),
        "capabilities_added": list(CAPABILITIES),
        "built_at": generated_at,
    }
    atomic_json(Path(args.build_result).resolve(), result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
