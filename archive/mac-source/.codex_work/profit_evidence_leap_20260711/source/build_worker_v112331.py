#!/usr/bin/env python3
"""Build the V1.1.23.32 Windows worker package from a copied source tree."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path


VERSION = "V1.1.23.32"
CAPABILITIES = {
    "data_window_coverage_preflight_v1123_31",
    "strategy_class_text_scan_fix_v1123_31",
    "research_only_candidate_gate_semantics_v1123_32",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-tree", required=True)
    parser.add_argument("--patched-source", required=True)
    parser.add_argument("--manifest-input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--backup-path", required=True)
    args = parser.parse_args()

    source_tree = Path(args.source_tree)
    patched_source = Path(args.patched_source)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    work_tree = output / "local-worker-client_windows_v1"
    if work_tree.exists():
        shutil.rmtree(work_tree)
    shutil.copytree(source_tree, work_tree, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(patched_source, work_tree / "local_worker_client.py")

    removed = []
    strategies = work_tree / "strategies_to_deploy"
    for path in sorted(strategies.glob("*BTC*")) if strategies.exists() else []:
        removed.append(str(path.relative_to(work_tree)))
        path.unlink()

    package = output / "local-worker-client_windows_v1.zip"
    with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(work_tree.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(work_tree).as_posix())

    source_hash = sha256(work_tree / "local_worker_client.py")
    with zipfile.ZipFile(package) as archive:
        member_hash = hashlib.sha256(archive.read("local_worker_client.py")).hexdigest()
    if member_hash != source_hash:
        raise SystemExit("zip_source_hash_mismatch")

    manifest = json.loads(Path(args.manifest_input).read_text(encoding="utf-8"))
    timestamp = datetime.now(timezone.utc).isoformat()
    package_hash = sha256(package)
    manifest["worker_version"] = VERSION
    manifest["current_worker_version"] = VERSION
    manifest["generated_at"] = timestamp
    manifest["updated_at"] = timestamp
    manifest["source_hash"] = source_hash
    manifest["package_hash"] = package_hash
    manifest["zip_sha256"] = package_hash
    manifest["package_size_bytes"] = package.stat().st_size
    manifest["capabilities"] = sorted(set(manifest.get("capabilities") or []) | CAPABILITIES)
    manifest["required_capabilities"] = sorted(
        set(manifest.get("required_capabilities") or []) | CAPABILITIES
    )
    manifest["codex_patch"] = {
        "id": "codex_profit_evidence_factory_leap_v112332_20260711",
        "capability": "research_only_candidate_gate_semantics_v1123_32",
        "summary": (
            "Fail closed before backtesting when prepared OHLCV files do not "
            "cover the requested fixed timerange; keep research-only promotion "
            "semantics subordinate to frozen Hub candidate gates."
        ),
        "backup": args.backup_path,
    }
    manifest["codex_patch_notes"] = {
        "hub_only_changes": False,
        "purpose": "prevent no-data research churn and make custom strategy class evidence truthful",
        "trading_boundary": "research-only; no forward dry-run, live_small, live, funds, API key or authorization change",
    }
    manifest["rollback"] = {
        "path": f"{args.backup_path}/rollback_worker_v112332_to_v112331.sh",
        "preimage": f"{args.backup_path}/preimage_v112331",
        "restores_worker_version": "V1.1.23.31",
    }
    manifest["release_notes"] = [
        "Fixed custom strategy class text scan so valid inline artifacts no longer report class_found_in_file=false.",
        "Prepared OHLCV evidence now proves that every requested timeframe contains the fixed timerange and declared startup candles.",
        "A missing historical window fails before spawning Freqtrade and is classified as no_data_found for bounded Hub backfill routing.",
        "Research-only artifact evidence reports frozen gate checks but never self-promotes to dry-run/live.",
        "Removed three obsolete BTC strategy artifacts from the BNB-only worker package.",
        "No forward dry-run, live_small, live, authorization, API key, or trading logic activation.",
    ]
    manifest["package_content_removed"] = removed
    note = (
        "\nV1.1.23.32: research-only artifact decisions are subordinate to frozen Hub gates; "
        "thin positive samples cannot self-promote or declare dry-run candidacy."
    )
    manifest["notes"] = str(manifest.get("notes") or "") + note
    manifest_path = output / "local-worker-client_windows_v1_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    result = {
        "worker_version": VERSION,
        "source_hash": source_hash,
        "zip_member_source_hash": member_hash,
        "package_hash": package_hash,
        "package_size_bytes": package.stat().st_size,
        "manifest_path": str(manifest_path),
        "package_path": str(package),
        "removed": removed,
    }
    (output / "build_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
