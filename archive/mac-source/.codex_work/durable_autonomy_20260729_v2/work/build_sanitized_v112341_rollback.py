#!/usr/bin/env python3
"""Build a credential-free V1.1.23.41 rollback transport from the pre-image."""

from __future__ import annotations

import ast
import hashlib
import json
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PACKAGE_DIR = ROOT.parent / "current" / "package"
MANIFEST_BEFORE = ROOT / "worker_manifest.before.json"
ZIP_PATH = ROOT / "rollback_local-worker-client_windows_v1_v112341_sanitized.zip"
MANIFEST_PATH = ROOT / "rollback_local-worker-client_windows_v1_manifest_v112341_sanitized.json"
FIXED_ZIP_TIME = (2026, 7, 29, 3, 30, 0)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_lists(source: Path) -> dict[str, list[str]]:
    tree = ast.parse(source.read_text(encoding="utf-8"))
    result = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in {"capabilities", "supported_task_types"}:
            returned = next(item for item in ast.walk(node) if isinstance(item, ast.Return))
            result[node.name] = ast.literal_eval(returned.value)
    return result


def main():
    files = [
        path for path in sorted(PACKAGE_DIR.iterdir(), key=lambda item: item.name)
        if path.is_file() and not path.name.startswith("worker_config.")
    ]
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            info = zipfile.ZipInfo(path.name, FIXED_ZIP_TIME)
            info.create_system = 3
            info.external_attr = (0o100644 & 0xFFFF) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    source = PACKAGE_DIR / "local_worker_client.py"
    lists = source_lists(source)
    manifest = json.loads(MANIFEST_BEFORE.read_text(encoding="utf-8"))
    package_hash = sha256(ZIP_PATH)
    manifest.update({
        "package_hash": package_hash,
        "zip_sha256": package_hash,
        "package_size_bytes": ZIP_PATH.stat().st_size,
        "source_hash": sha256(source),
        "files": [
            {"path": path.name, "sha256": sha256(path), "size_bytes": path.stat().st_size}
            for path in files
        ],
        "capabilities": lists["capabilities"],
        "runtime_capabilities": lists["capabilities"],
        "routing_capabilities": lists["capabilities"],
        "required_capabilities": lists["capabilities"],
        "supported_task_types": lists["supported_task_types"],
        "public_package_credentials": False,
        "rollback_only": True,
        "rollback_reason": "Emergency restoration of V1.1.23.41 behavior without re-publishing node credentials.",
    })
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "version": manifest["worker_version"],
        "package_sha256": package_hash,
        "manifest_sha256": sha256(MANIFEST_PATH),
        "file_count": len(files),
        "credential_files": 0,
    }, indent=2))


if __name__ == "__main__":
    main()
