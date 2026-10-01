#!/usr/bin/env python3
"""Build the immutable V1.1.23.40 worker release and its manifest."""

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


VERSION = "V1.1.23.40"
CAPABILITIES = (
    "freqtrade_python_module_launcher_v1123_39",
    "historical_calendar_date_normalization_v1123_40",
    "backtest_export_sidecar_exclusion_v1123_40",
)
FIXED_ZIP_TIME = (2026, 7, 26, 0, 0, 0)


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
            "id": "codex_research_input_contract_v112340_20260726",
            "summary": (
                "Retain the Python module launcher, normalize compact or "
                "dashed historical dates, and exclude feature sidecars from "
                "Freqtrade export discovery."
            ),
            "capability": "research_input_contract_v112340",
            "backup": (
                "/opt/quant-fabric/08_backups/"
                "CODEX-INTERRUPTION-CLEANUP-HERMES-V0190-TRUTH-CLOSURE-20260726"
            ),
        },
        "codex_patch_notes": {
            "hub_only_changes": False,
            "purpose": (
                "restore executable research-only Freqtrade tasks without "
                "changing strategy, config, data, fee or trading semantics"
            ),
            "trading_boundary": (
                "research-only; no sealed OOS read, forward dry-run, "
                "live_small, live, funds, API key or authorization change"
            ),
        },
        "rollback": {
            "path": str(Path(args.rollback).resolve()),
            "preimage": str(Path(args.rollback).resolve().parent / "preimage"),
            "restores_worker_version": "V1.1.23.39",
        },
    })
    release_note = (
        "V1.1.23.40: accept YYYYMMDD and YYYY-MM-DD historical range dates "
        "and restrict export parsing to genuine Freqtrade backtest artifacts. "
        "This prevents sidecar JSON from becoming false zero-trade evidence; "
        "no trading, strategy or hard-gate semantics changed."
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
