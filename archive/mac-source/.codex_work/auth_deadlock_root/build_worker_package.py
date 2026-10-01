#!/usr/bin/env python3
"""Build the credential-free local-01 worker release from the accepted package."""

from __future__ import annotations

import hashlib
import json
import shutil
import stat
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
STAGING = ROOT / "staging"
PREFLIGHT = ROOT / "remote_preflight"
OUT = ROOT / "build"
VERSION = "V1.1.23.47"
PUBLIC_BASE = "https://47.239.19.85:18080"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha256(value: object) -> str:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    package_in = PREFLIGHT / "current_package.zip"
    manifest_in = PREFLIGHT / "current_manifest.json"
    if not package_in.exists() or not manifest_in.exists():
        raise SystemExit("missing remote preflight package or manifest")

    OUT.mkdir(parents=True, exist_ok=True)
    package_out = OUT / "local-worker-client_windows_v1.zip"
    manifest_out = OUT / "local-worker-client_windows_v1_manifest.json"

    with tempfile.TemporaryDirectory(prefix="qf-worker-package-") as tmp:
        release = Path(tmp) / "release"
        with zipfile.ZipFile(package_in) as archive:
            archive.extractall(release)

        replacements = {
            "local_worker_client.py": STAGING / "local_worker_client.py",
            "README_LOCAL_WINDOWS.txt": STAGING / "README_LOCAL_WINDOWS.txt",
            "JOIN_LOCAL_01.txt": STAGING / "JOIN_LOCAL_01.txt",
            "worker_config.local-01.example.json": STAGING / "worker_config.local-01.example.json",
        }
        for relative, source in replacements.items():
            shutil.copy2(source, release / relative)

        # Package identity is a security boundary.  Avoid source mtime and host
        # metadata changing the transport hash for an otherwise identical release.
        with zipfile.ZipFile(package_out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for path in sorted(release.rglob("*")):
                if path.is_file():
                    info = zipfile.ZipInfo(path.relative_to(release).as_posix())
                    info.date_time = (1980, 1, 1, 0, 0, 0)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = (stat.S_IMODE(path.stat().st_mode) & 0xFFFF) << 16
                    archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)

        manifest = json.loads(manifest_in.read_text(encoding="utf-8"))
        files = []
        for path in sorted(release.rglob("*")):
            if path.is_file():
                files.append(
                    {
                        "path": path.relative_to(release).as_posix(),
                        "sha256": sha256(path),
                        "size_bytes": path.stat().st_size,
                    }
                )

        capabilities = list(manifest.get("capabilities") or [])
        capability = "worker_bootstrap_to_random_credential_v1123_47"
        if capability not in capabilities:
            capabilities.append(capability)

        generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        transport_zip_sha256 = sha256(package_out)
        manifest.update(
            {
                "worker_version": VERSION,
                "current_worker_version": VERSION,
                "source_hash": sha256(release / "local_worker_client.py"),
                # Both legacy fields are consumed by existing WorkerHost versions.
                # Keep them identical so strict clients never see two package identities.
                "package_hash": transport_zip_sha256,
                "zip_sha256": transport_zip_sha256,
                "package_size_bytes": package_out.stat().st_size,
                "files": files,
                "capabilities": capabilities,
                "download_url": f"{PUBLIC_BASE}/api/package/local-worker-client_windows_v1.zip",
                "manifest_url": f"{PUBLIC_BASE}/api/package/local-worker-client_windows_v1_manifest.json",
                "generated_at": generated_at,
                "credential_delivery_contract": "node-local bootstrap material over pinned HTTPS; Hub promotes to one random node-bound credential after complete registration proof; public ZIP contains no credential",
            }
        )
        manifest["auth_deadlock_root_patch"] = {
            "id": "CODEX-HUB-AUTH-DEADLOCK-20260816",
            "summary": "V1.1.23.47 uses the unique managed TLS transport and atomically promotes an already-proven bootstrap session to a random node-bound credential before task claim.",
            "trading_boundary": "engineering-only; no OOS, forward, live, capital, or exchange API authorization change",
        }
        notes = str(manifest.get("notes") or "")
        note = "V1.1.23.47: bootstrap credentials are accepted only through pinned HTTPS for full runtime registration; Hub then atomically issues one random node-bound credential and the worker re-registers before heartbeat, poll, or claim."
        if note not in notes:
            manifest["notes"] = f"{notes}\n{note}".strip()
        releases = list(manifest.get("release_notes") or [])
        if note not in releases:
            releases.append(note)
        manifest["release_notes"] = releases
        manifest_out.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "package": str(package_out),
        "manifest": str(manifest_out),
        "package_sha256": sha256(package_out),
        "manifest_raw_sha256": sha256(manifest_out),
        "manifest_identity_sha256": canonical_sha256(json.loads(manifest_out.read_text(encoding="utf-8"))),
        "source_sha256": json.loads(manifest_out.read_text(encoding="utf-8"))["source_hash"],
        "file_count": len(json.loads(manifest_out.read_text(encoding="utf-8"))["files"]),
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
