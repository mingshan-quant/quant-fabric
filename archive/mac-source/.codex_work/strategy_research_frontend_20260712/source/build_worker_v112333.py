#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path


VERSION = "V1.1.23.33"
NEW_CAPABILITIES = {
    "strategy_family_bias_analysis_v1123_33",
    "freqtrade_lookahead_analysis_v1123_33",
    "freqtrade_recursive_analysis_v1123_33",
    "frozen_walk_forward_validation_v1123_33",
    "ephemeral_research_artifact_cleanup_v1123_33",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def runtime_contract(source: Path) -> tuple[list[str], list[str]]:
    spec = importlib.util.spec_from_file_location("worker_build_contract", source)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules["worker_build_contract"] = module
    spec.loader.exec_module(module)
    return (
        sorted(set(module.LocalWorker.supported_task_types(None))),
        sorted(set(module.LocalWorker.capabilities(None))),
    )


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
    supported, runtime_capabilities = runtime_contract(work_tree / "local_worker_client.py")
    for cache_dir in work_tree.rglob("__pycache__"):
        shutil.rmtree(cache_dir)

    package = output / "local-worker-client_windows_v1.zip"
    with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(work_tree.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(work_tree).as_posix())
    source_hash = sha256(work_tree / "local_worker_client.py")
    package_hash = sha256(package)
    with zipfile.ZipFile(package) as archive:
        member_hash = hashlib.sha256(archive.read("local_worker_client.py")).hexdigest()
    if member_hash != source_hash:
        raise SystemExit("zip_source_hash_mismatch")

    manifest = json.loads(Path(args.manifest_input).read_text(encoding="utf-8"))
    timestamp = datetime.now(timezone.utc).isoformat()
    manifest.update({
        "worker_version": VERSION,
        "current_worker_version": VERSION,
        "generated_at": timestamp,
        "updated_at": timestamp,
        "source_hash": source_hash,
        "package_hash": package_hash,
        "zip_sha256": package_hash,
        "package_size_bytes": package.stat().st_size,
        "supported_task_types": supported,
        "runtime_capabilities": runtime_capabilities,
        "routing_capabilities": runtime_capabilities,
    })
    manifest["capabilities"] = sorted(
        set(manifest.get("capabilities") or []) | set(runtime_capabilities) | NEW_CAPABILITIES
    )
    manifest["required_capabilities"] = sorted(
        set(manifest.get("required_capabilities") or []) | NEW_CAPABILITIES
    )
    manifest["files"] = [
        {
            "path": path.relative_to(work_tree).as_posix(),
            "sha256": sha256(path),
            "size_bytes": path.stat().st_size,
        }
        for path in sorted(work_tree.rglob("*")) if path.is_file()
    ]
    manifest["codex_patch"] = {
        "id": "codex_strategy_research_frontend_v112333_20260712",
        "capability": "strategy_family_bias_analysis_v1123_33",
        "summary": "Add one generic post-OOS bias handler and one frozen walk-forward handler; preserve research-only and hard-gate boundaries.",
        "backup": args.backup_path,
    }
    manifest["codex_patch_notes"] = {
        "hub_only_changes": False,
        "purpose": "complete strategy artifact discovery -> OOS -> lookahead -> recursive -> frozen walk-forward research evidence chain",
        "trading_boundary": "research-only; no forward dry-run, live_small, live, funds, API key or authorization change",
    }
    manifest["rollback"] = {
        "path": f"{args.backup_path}/rollback_worker_v112333_to_v112332.sh",
        "preimage": f"{args.backup_path}/preimage/11_packages/local-worker-client_windows_v1",
        "restores_worker_version": "V1.1.23.32",
    }
    manifest["release_notes"] = [
        "Generic freqtrade_bias_analysis handler executes hash-pinned lookahead or recursive analysis and records structured evidence.",
        "Frozen-parameter walk-forward handler reuses structured backtests across non-overlapping OOS folds; it cannot open forward/live gates.",
        "Inline research artifacts are removed after each hash-pinned execution to avoid worker strategy residue.",
        "Manifest now separates runtime/routing capabilities from descriptive capability history and records package files with hashes.",
        "No forward dry-run, live_small, live, authorization, API key, or trading activation.",
    ]
    manifest_path = output / "local-worker-client_windows_v1_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    result = {
        "worker_version": VERSION,
        "source_hash": source_hash,
        "zip_member_source_hash": member_hash,
        "package_hash": package_hash,
        "package_size_bytes": package.stat().st_size,
        "supported_task_type_count": len(supported),
        "runtime_capability_count": len(runtime_capabilities),
        "manifest_path": str(manifest_path),
        "package_path": str(package),
    }
    (output / "build_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
