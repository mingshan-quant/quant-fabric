#!/usr/bin/env python3
"""Remove only rebuildable caches and superseded restore-drill payloads."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
REPORT = ROOT / "04_reports/v7_root_transformation_cleanup_manifest_20260713.json"
BACKUP_DIR = ROOT / "08_backups/v7_root_transformation_20260713T111232Z"
RESTORE_DIR = ROOT / "08_backups/ledger_compactor_guard/results_restore_drill_20260703T151200Z"
APPLY_DIR = ROOT / "08_backups/ledger_compactor_guard/results_apply_20260703T154623Z"
RESTORE_MANIFEST = RESTORE_DIR / "restore_drill_manifest.json"
APPLY_MANIFEST = APPLY_DIR / "apply_manifest.json"

CACHE_DIRS = (
    Path("/root/.cache/pip"),
    Path("/root/.npm"),
)
RESTORE_PAYLOADS = (
    RESTORE_DIR / "results.jsonl.full.rollback",
    RESTORE_DIR / "results.jsonl.hot.candidate",
    RESTORE_DIR / "results.jsonl.cold.prefix.jsonl.gz",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def tree_stats(path: Path) -> dict[str, Any]:
    logical = 0
    allocated = 0
    files = 0
    if not path.exists():
        return {"exists": False, "logical_bytes": 0, "allocated_bytes": 0, "file_count": 0}
    for base, dirs, names in os.walk(path, followlinks=False):
        dirs[:] = [name for name in dirs if not (Path(base) / name).is_symlink()]
        for name in names:
            item = Path(base) / name
            try:
                stat = item.lstat()
            except FileNotFoundError:
                continue
            files += 1
            logical += stat.st_size
            allocated += stat.st_blocks * 512
    return {
        "exists": True,
        "logical_bytes": logical,
        "allocated_bytes": allocated,
        "file_count": files,
    }


def disk_state() -> dict[str, int]:
    state = shutil.disk_usage(ROOT)
    return {"total_bytes": state.total, "used_bytes": state.used, "free_bytes": state.free}


def main() -> int:
    restore = json.loads(RESTORE_MANIFEST.read_text(encoding="utf-8"))
    applied = json.loads(APPLY_MANIFEST.read_text(encoding="utf-8"))
    if restore.get("status") != "pass" or not restore.get("validation", {}).get("byte_exact_restore"):
        raise SystemExit("restore drill is not a verified pass")
    if not applied.get("active_results_mutated"):
        raise SystemExit("production compaction apply was not recorded")

    protected_rollback = Path(str(applied["rollback"]))
    if protected_rollback != APPLY_DIR / "results.jsonl.full.rollback":
        raise SystemExit("unexpected protected rollback path")
    if not protected_rollback.is_file():
        raise SystemExit("protected production rollback is missing")
    protected_sha = sha256(protected_rollback)
    if protected_sha != applied.get("rollback_sha256"):
        raise SystemExit("protected production rollback hash mismatch")

    expected = restore.get("artifacts", {})
    hash_fields = {
        "results.jsonl.full.rollback": "full_rollback_sha256",
        "results.jsonl.hot.candidate": "hot_candidate_sha256",
        "results.jsonl.cold.prefix.jsonl.gz": "cold_archive_sha256",
    }
    payload_records = []
    for path in RESTORE_PAYLOADS:
        if not path.is_file() or path.is_symlink():
            raise SystemExit(f"restore payload is not a regular file: {path}")
        actual_sha = sha256(path)
        expected_sha = expected.get(hash_fields[path.name])
        if actual_sha != expected_sha:
            raise SystemExit(f"restore payload hash mismatch: {path}")
        payload_records.append({
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "sha256": actual_sha,
            "reason": "superseded restore-drill payload; verified production apply rollback remains protected",
        })

    cache_records = []
    for path in CACHE_DIRS:
        if path.exists() and (not path.is_dir() or path.is_symlink()):
            raise SystemExit(f"cache target is not a plain directory: {path}")
        cache_records.append({
            "path": str(path),
            **tree_stats(path),
            "reason": "rebuildable package-manager cache",
            "hash_policy": "not_hashed_rebuildable_cache",
        })

    before = disk_state()
    logical = sum(item["size_bytes"] for item in payload_records)
    logical += sum(item["logical_bytes"] for item in cache_records)

    for path in RESTORE_PAYLOADS:
        path.unlink()
    for path in CACHE_DIRS:
        if path.exists():
            shutil.rmtree(path)
    os.sync()
    after = disk_state()

    payload = {
        "event": "v7_root_transformation_safe_cleanup",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": "APPLIED",
        "scope": "cloud-hub-01 rebuildable caches and superseded restore-drill payloads only",
        "disk_before": before,
        "disk_after": after,
        "logical_removed_bytes": logical,
        "filesystem_released_bytes": after["free_bytes"] - before["free_bytes"],
        "deleted_restore_payloads": payload_records,
        "deleted_caches": cache_records,
        "preserved": {
            "production_apply_rollback": str(protected_rollback),
            "production_apply_rollback_sha256": protected_sha,
            "production_apply_manifest": str(APPLY_MANIFEST),
            "restore_drill_manifest": str(RESTORE_MANIFEST),
            "active_results": str(ROOT / "14_ledgers/results.jsonl"),
            "active_ledgers": str(ROOT / "14_ledgers"),
            "state_db": str(ROOT / "09_configs/hermes/state.db"),
        },
        "restore": "use production_apply_rollback and rollback_results_compaction.sh; deleted caches are rebuilt on demand",
        "trading_scope_changed": False,
    }
    atomic_json(REPORT, payload)
    atomic_json(BACKUP_DIR / REPORT.name, payload)
    print(json.dumps(payload, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
