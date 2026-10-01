#!/usr/bin/env python3
"""Create a reproducible, credential-free V1.1.23.82 Worker publication."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path


CAPABILITY = "futures_microstructure_sidecar_gap_exclusion_v1123_82"
VERSION = "V1.1.23.82"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def build_zip(source_dir: Path, target: Path) -> None:
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(source_dir.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            info = zipfile.ZipInfo(path.relative_to(source_dir).as_posix())
            info.date_time = (1980, 1, 1, 0, 0, 0)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    os.replace(temporary, target)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--current-package-dir", required=True)
    parser.add_argument("--current-manifest", required=True)
    parser.add_argument("--worker-source", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    source_dir = Path(args.current_package_dir)
    old_manifest = json.loads(Path(args.current_manifest).read_text(encoding="utf-8"))
    worker_source = Path(args.worker_source)
    output = Path(args.output_dir)
    package_dir = output / "local-worker-client_windows_v1"
    if package_dir.exists():
        shutil.rmtree(package_dir)
    shutil.copytree(source_dir, package_dir, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(worker_source, package_dir / "local_worker_client.py")
    expected_version_line = 'VERSION = "' + VERSION.lstrip("V") + '"'
    if expected_version_line not in (package_dir / "local_worker_client.py").read_text(encoding="utf-8"):
        raise SystemExit("worker_source_version_not_v82")
    package_zip = output / "local-worker-client_windows_v1.zip"
    build_zip(package_dir, package_zip)
    manifest = dict(old_manifest)
    for key in ("capabilities", "required_capabilities", "routing_capabilities", "runtime_capabilities"):
        values = [str(item) for item in manifest.get(key) or []]
        if CAPABILITY not in values:
            values.append(CAPABILITY)
        manifest[key] = values
    files = []
    for path in sorted(package_dir.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            files.append({"path": path.relative_to(package_dir).as_posix(), "sha256": sha256(path)})
    now = datetime.now(timezone.utc).isoformat()
    source_hash = sha256(package_dir / "local_worker_client.py")
    manifest.update({
        "manifest_id": f"local-worker-client_windows_v1_{VERSION}",
        "worker_version": VERSION,
        "current_worker_version": VERSION,
        "source_hash": source_hash,
        "package_hash": sha256(package_zip),
        "zip_sha256": sha256(package_zip),
        "package_size_bytes": package_zip.stat().st_size,
        "files": files,
        "generated_at": now,
        "updated_at": now,
        "sidecar_data_quality_patch": {
            "id": "CODEX-PROFIT-ENGINE-SIDECAR-DATA-QUALITY-GAP-SEMANTICS-CLOSURE-20260830",
            "capability": CAPABILITY,
            "summary": "Versioned v2 sidecar output accounting: a missing or conflicting consumed source observation is either fail-closed or explicitly excluded, never filled; DSL v2 propagates missing values without pandas forward fill.",
            "trading_boundary": "research-only; no economic promotion, trading, capital, credential, forward, or live authorization change.",
        },
    })
    manifest["notes"] = str(manifest.get("notes") or "") + (
        "\nV1.1.23.82: versioned feature-sidecar data-quality v2 supports explicit "
        "exclude_incomplete_bucket for missing/conflicting consumed 5m observations, "
        "binds excluded buckets and archive provenance, and never fills stale or future values; "
        "DSL v2 uses pct_change(fill_method=None). No trading semantics changed."
    )
    manifest.setdefault("release_notes", {})["sidecar_data_quality_v2"] = manifest["sidecar_data_quality_patch"]["summary"]
    manifest_path = output / "local-worker-client_windows_v1_manifest.json"
    write_json(manifest_path, manifest)
    unpack = output / "verify_unpack"
    with zipfile.ZipFile(package_zip, "r") as archive:
        archive.extractall(unpack)
    mismatches = []
    for row in files:
        path = unpack / row["path"]
        if not path.is_file() or sha256(path) != row["sha256"]:
            mismatches.append(row["path"])
    if mismatches:
        raise SystemExit("package_file_hash_mismatch:" + ",".join(mismatches))
    result = {
        "worker_version": VERSION,
        "package_hash": manifest["package_hash"],
        "source_hash": source_hash,
        "manifest_identity_hash": canonical_hash(manifest),
        "manifest_sha256": sha256(manifest_path),
        "file_count": len(files),
        "capability": CAPABILITY,
        "package_path": str(package_zip),
        "manifest_path": str(manifest_path),
    }
    write_json(output / "worker_publication_build.json", result)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
