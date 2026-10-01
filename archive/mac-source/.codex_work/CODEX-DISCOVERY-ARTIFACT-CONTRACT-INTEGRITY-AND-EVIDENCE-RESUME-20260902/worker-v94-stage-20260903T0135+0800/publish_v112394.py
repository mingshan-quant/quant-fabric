#!/usr/bin/env python3
"""Atomically publish the reviewed V1.1.23.94 Worker release on the Hub.

The manifest is deliberately published last. A Worker can therefore only see
the old complete release or a temporary hash mismatch that fails closed; it
cannot accept a new manifest before its pinned ZIP and expanded source surface
are present.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path


TASK_ID = "CODEX-DISCOVERY-ARTIFACT-CONTRACT-INTEGRITY-AND-EVIDENCE-RESUME-20260902"
HERE = Path(__file__).resolve().parent
RELEASE = HERE / "release_v112394"
PACKAGE_DIR = Path("/opt/quant-fabric/11_packages")
PREIMAGE = Path(
    "/opt/quant-fabric/04_reports/"
    "CODEX-DISCOVERY-ARTIFACT-CONTRACT-INTEGRITY-AND-EVIDENCE-RESUME-20260902/"
    "worker-v94-publication-preimage-20260902T173504Z"
)
VERSION = "V1.1.23.94"
EXPECTED_PACKAGE_SHA256 = "1ea9901435250759ffcb16155eb0429b60384b2813d92e50aa5fb15ed5bf2d12"
EXPECTED_SOURCE_SHA256 = "16cff14d47094f61bc13943ce17d9c350245762a7b922d601058d79b8bd4a351"
EXPECTED_MANIFEST_IDENTITY_SHA256 = "3fa13d4e43304b0ae8a0e8adce59b92c53107a533980867db54c86f293d58c25"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_hash(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()


def atomic_copy(source: Path, destination: Path) -> None:
    temporary = destination.with_name(
        f".{destination.name}.v112394.{os.getpid()}.tmp"
    )
    with source.open("rb") as input_handle, temporary.open("xb") as output_handle:
        shutil.copyfileobj(input_handle, output_handle, length=1024 * 1024)
        output_handle.flush()
        os.fsync(output_handle.fileno())
    os.replace(temporary, destination)


def atomic_json(path: Path, value: object) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def snapshot_hashes(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def main() -> int:
    release_zip = RELEASE / "local-worker-client_windows_v1.zip"
    release_manifest_path = RELEASE / "local-worker-client_windows_v1_manifest.json"
    manifest = json.loads(release_manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise RuntimeError("release_manifest_files_missing")
    if manifest.get("worker_version") != VERSION:
        raise RuntimeError("release_manifest_worker_version_mismatch")
    if sha256_file(release_zip) != EXPECTED_PACKAGE_SHA256:
        raise RuntimeError("release_package_hash_mismatch")
    source = HERE / "local_worker_client.py"
    if sha256_file(source) != EXPECTED_SOURCE_SHA256:
        raise RuntimeError("release_source_hash_mismatch")
    if manifest.get("package_hash") != EXPECTED_PACKAGE_SHA256:
        raise RuntimeError("release_manifest_package_hash_mismatch")
    if manifest.get("source_hash") != EXPECTED_SOURCE_SHA256:
        raise RuntimeError("release_manifest_source_hash_mismatch")
    if canonical_hash(manifest) != EXPECTED_MANIFEST_IDENTITY_SHA256:
        raise RuntimeError("release_manifest_identity_mismatch")
    if not PREIMAGE.is_dir():
        raise RuntimeError("publication_preimage_missing")

    preimage_manifest = {
        "schema_version": "worker_release_publication_preimage_v1",
        "task_id": TASK_ID,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "purpose": "rollback_preimage_before_v112394_compact_metadata_workspace_release",
        "source_worker_identity": {
            "version": "V1.1.23.93",
            "package_hash": sha256_file(PREIMAGE / "local-worker-client_windows_v1.zip"),
            "manifest_file_sha256": sha256_file(
                PREIMAGE / "local-worker-client_windows_v1_manifest.json"
            ),
        },
        "rollback": (
            "restore the preimage ZIP, manifest, and active_expanded_runtime as one "
            "pinned V93 release surface, then verify hashes before task admission"
        ),
        "hashes": snapshot_hashes(PREIMAGE),
    }
    atomic_json(PREIMAGE / "preimage_manifest.json", preimage_manifest)

    active_source = PACKAGE_DIR / "local-worker-client_windows_v1"
    staged_source = PACKAGE_DIR / f".local-worker-client_windows_v1.v112394.{os.getpid()}"
    retired_source = PREIMAGE / "retired_active_expanded_runtime_v112393"
    if staged_source.exists() or retired_source.exists():
        raise RuntimeError("publication_target_or_retired_surface_already_exists")
    staged_source.mkdir(parents=True)
    try:
        for item in files:
            relative = str(item.get("path") or "").replace("\\", "/")
            source_path = HERE / relative
            destination = staged_source / relative
            if not relative or relative.startswith("/") or ".." in Path(relative).parts:
                raise RuntimeError(f"release_manifest_path_invalid:{relative}")
            if not source_path.is_file():
                raise RuntimeError(f"release_declared_source_missing:{relative}")
            if sha256_file(source_path) != str(item.get("sha256") or ""):
                raise RuntimeError(f"release_declared_source_hash_mismatch:{relative}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, destination)
        if sha256_file(staged_source / "local_worker_client.py") != EXPECTED_SOURCE_SHA256:
            raise RuntimeError("staged_source_hash_mismatch")
        # The package endpoint serves ZIP plus manifest. Publish their pinned
        # bytes first; publish manifest last so an in-flight Worker poll fails
        # closed on a temporary ZIP mismatch rather than accepting mixed state.
        atomic_copy(release_zip, PACKAGE_DIR / "local-worker-client_windows_v1.zip")
        if active_source.exists():
            os.replace(active_source, retired_source)
        os.replace(staged_source, active_source)
        atomic_copy(
            release_manifest_path,
            PACKAGE_DIR / "local-worker-client_windows_v1_manifest.json",
        )
    except Exception:
        if staged_source.exists():
            shutil.rmtree(staged_source)
        raise

    active_manifest_path = PACKAGE_DIR / "local-worker-client_windows_v1_manifest.json"
    active_manifest = json.loads(active_manifest_path.read_text(encoding="utf-8"))
    verification = {
        "zip_sha256": sha256_file(PACKAGE_DIR / "local-worker-client_windows_v1.zip"),
        "source_sha256": sha256_file(active_source / "local_worker_client.py"),
        "manifest_file_sha256": sha256_file(active_manifest_path),
        "manifest_identity_sha256": canonical_hash(active_manifest),
    }
    if verification["zip_sha256"] != EXPECTED_PACKAGE_SHA256:
        raise RuntimeError("post_publish_package_hash_mismatch")
    if verification["source_sha256"] != EXPECTED_SOURCE_SHA256:
        raise RuntimeError("post_publish_source_hash_mismatch")
    if verification["manifest_identity_sha256"] != EXPECTED_MANIFEST_IDENTITY_SHA256:
        raise RuntimeError("post_publish_manifest_identity_mismatch")

    publication = {
        "schema_version": "worker_release_publication_v1",
        "task_id": TASK_ID,
        "published_at": datetime.now(timezone.utc).isoformat(),
        "active_surface": {
            "package": str(PACKAGE_DIR / "local-worker-client_windows_v1.zip"),
            "manifest": str(active_manifest_path),
            "expanded_runtime": str(active_source),
        },
        "rollback_preimage": str(PREIMAGE),
        "rollback": preimage_manifest["rollback"],
        "to_identity": {
            "worker_version": VERSION,
            "package_hash": EXPECTED_PACKAGE_SHA256,
            "source_hash": EXPECTED_SOURCE_SHA256,
            "manifest_identity_hash": EXPECTED_MANIFEST_IDENTITY_SHA256,
            "capabilities": [
                "freqtrade_offline_market_metadata_compact_workspace_v1123_94"
            ],
        },
        "verification": verification,
        "trading_boundary": (
            "research-only Worker metadata path repair; no trading, capital, "
            "credential, root, or economic-gate change"
        ),
    }
    atomic_json(PREIMAGE / "publication_manifest.json", publication)
    print(json.dumps(publication, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover - operational entrypoint
    raise SystemExit(main())
