#!/usr/bin/env python3
"""Build the credential-free V1.1.23.84 Worker package deterministically."""

import argparse
import hashlib
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path


VERSION = "V1.1.23.84"
NEW_CAPABILITIES = [
    "freqtrade_offline_market_metadata_filename_contract_v1123_84",
    "freqtrade_offline_market_metadata_preflight_evidence_v1123_84",
    "deterministic_validator_metadata_semantics_v1",
]


def sha256_path(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_manifest_sha256(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def stable_files(source_dir):
    return [
        path for path in sorted(source_dir.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts and not path.name.endswith((".pyc", ".pyo"))
    ]


def write_zip(source_dir, paths, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in paths:
            relative = path.relative_to(source_dir).as_posix()
            info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o100644 & 0xFFFF) << 16
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def append_unique(values, additions):
    values = list(values) if isinstance(values, list) else []
    return list(dict.fromkeys([*values, *additions]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--base-manifest", required=True)
    parser.add_argument("--output-zip", required=True)
    parser.add_argument("--output-manifest", required=True)
    parser.add_argument("--preimage-path", required=True)
    args = parser.parse_args()

    source_dir = Path(args.source_dir)
    base_manifest = json.loads(Path(args.base_manifest).read_text(encoding="utf-8"))
    package_paths = stable_files(source_dir)
    if not (source_dir / "local_worker_client.py").is_file():
        raise RuntimeError("worker_source_missing")
    if not (source_dir / "qf_freqtrade_offline_launcher.py").is_file():
        raise RuntimeError("offline_launcher_missing")
    if not (source_dir / "qf_freqtrade_offline_metadata.py").is_file():
        raise RuntimeError("offline_support_missing")

    output_zip = Path(args.output_zip)
    write_zip(source_dir, package_paths, output_zip)
    manifest = dict(base_manifest)
    manifest["worker_version"] = VERSION
    manifest["current_worker_version"] = VERSION
    manifest["manifest_id"] = f"local-worker-client_windows_v1_{VERSION}"
    manifest["generated_at"] = utc_now()
    manifest["updated_at"] = manifest["generated_at"]
    manifest["source_hash"] = sha256_path(source_dir / "local_worker_client.py")
    manifest["files"] = [
        {"path": path.relative_to(source_dir).as_posix(), "sha256": sha256_path(path)}
        for path in package_paths
    ]
    manifest["package_hash"] = sha256_path(output_zip)
    manifest["zip_sha256"] = manifest["package_hash"]
    manifest["package_size_bytes"] = output_zip.stat().st_size
    for field in ("capabilities", "required_capabilities", "runtime_capabilities", "routing_capabilities"):
        manifest[field] = append_unique(manifest.get(field), NEW_CAPABILITIES)
    manifest["deterministic_validator_metadata_patch"] = {
        "id": "CODEX-DETERMINISTIC-VALIDATOR-METADATA-REPRODUCIBILITY-ROOT-CLOSURE-20260830",
        "capabilities": NEW_CAPABILITIES,
        "semantic_classes": [
            "HISTORICAL_TRUTH",
            "AS_OF_AUTHORITATIVE_SNAPSHOT",
            "PRE_REGISTERED_EXECUTION_ASSUMPTION",
        ],
        "summary": "A hash-pinned as-of market snapshot may satisfy Freqtrade startup metadata for a research-only offline replay. V1.1.23.84 fixes the filename validator and emits safe structured preflight failure facts without executing a blocked command. The snapshot is not historical economic truth and live CCXT fetches remain blocked.",
        "trading_boundary": "research-only; no economic promotion, forward, live, capital, credential, or trading authority change.",
    }
    notes = str(manifest.get("notes") or "").rstrip()
    manifest["notes"] = notes + "\nV1.1.23.84: fixes a fail-closed offline metadata filename validator and records safe structured preflight failure codes. A blocked preflight never constructs or executes a Freqtrade command; no live CCXT market fetch is allowed, and the snapshot is never historical economic truth."
    manifest["rollback"] = {
        "preimage": args.preimage_path,
        "restores_worker_version": "V1.1.23.83",
        "scope": "restore the V1.1.23.83 package, manifest, registry, and source directory captured before V1.1.23.84 publication",
    }
    manifest["manifest_identity_hash_semantics"] = "sha256 of canonical JSON manifest content, excluding no fields"
    output_manifest = Path(args.output_manifest)
    output_manifest.parent.mkdir(parents=True, exist_ok=True)
    output_manifest.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    manifest_identity = canonical_manifest_sha256(manifest)
    print(json.dumps({
        "worker_version": VERSION,
        "source_hash": manifest["source_hash"],
        "package_hash": manifest["package_hash"],
        "manifest_identity_hash": manifest_identity,
        "package_size_bytes": manifest["package_size_bytes"],
        "file_count": len(manifest["files"]),
        "capability_count": len(manifest["capabilities"]),
    }, ensure_ascii=True, sort_keys=True))


if __name__ == "__main__":
    main()
