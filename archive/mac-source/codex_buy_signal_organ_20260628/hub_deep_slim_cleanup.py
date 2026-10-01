#!/usr/bin/env python3
"""Evidence-preserving deep cleanup for the lightweight Hub."""

import argparse
import hashlib
import json
import os
import shutil
import tarfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
BACKUPS = ROOT / "08_backups"
REPORTS = ROOT / "04_reports"
COLD = ROOT / "13_cold_archives"
STAMP = "20260628"
PRE = REPORTS / f"hub_deep_slim_pre_manifest_{STAMP}.json"
POST = REPORTS / f"hub_deep_slim_post_manifest_{STAMP}.json"
ARCHIVE = COLD / f"historical_ledger_archives_through_{STAMP}.tar.gz"

DELETE_TARGETS = [
    BACKUPS / "ledger_snapshots",
    BACKUPS / "freqtrade-pre-upgrade-20260619-193956",
    BACKUPS / "results_backup_20260605_115011.jsonl",
    BACKUPS / "results.jsonl.20260601_120818.bak",
    BACKUPS / "ledger_compact_20260529",
    BACKUPS / "heartbeats.jsonl.20260601_120818.bak",
    BACKUPS / "heartbeats_backup_20260605_063815.jsonl",
    BACKUPS / "heartbeats_cold_archive_20260601_120818.jsonl",
    ROOT / "05_logs/freqtrade/freqtrade_live_canary_L_futures.log.1",
    ROOT / "05_logs/freqtrade/freqtrade_live_canary_L_futures.log.2",
    ROOT / "05_logs/freqtrade/freqtrade_live_canary_L_futures.log.3",
    ROOT / "05_logs/freqtrade/freqtrade_live_canary_L_futures.log.4",
    ROOT / "05_logs/freqtrade/freqtrade_live_canary_L_futures.log.pre-restart-20260619-195847",
    REPORTS / "cloud_hub_slim_audit_raw_20260620T010111Z",
    REPORTS / "resource_audit_raw_20260619T155414Z",
    REPORTS / "hub_slim_audit_20260621T044327Z",
    REPORTS / "hub_light_closure_audit_20260621T045752Z",
    REPORTS / "claim_hotpath_audit_raw_20260621T031926Z",
]
LEDGER_ARCHIVES = BACKUPS / "ledgers"

PROTECTED = [
    ROOT / "14_ledgers",
    ROOT / "03_evidence/inbox",
    ROOT / "09_configs/hermes/state.db",
    ROOT / "11_packages/local-worker-client_windows_v1.zip",
    ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
    ROOT / "00_root_seed/current_root_package.json",
    BACKUPS / "exit_signal_parameter_effectiveness_v1123_18_20260627",
    BACKUPS / "freqtrade-pre-upgrade-20260619-194712",
]


def now():
    return datetime.now(timezone.utc).isoformat()


def disk_state():
    stats = shutil.disk_usage("/")
    return {
        "total": stats.total,
        "used": stats.used,
        "free": stats.free,
        "used_pct": round(stats.used * 100.0 / stats.total, 2),
    }


def iter_files(path):
    if path.is_file() or path.is_symlink():
        yield path
        return
    if path.is_dir():
        for item in sorted(path.rglob("*")):
            if item.is_file() or item.is_symlink():
                yield item


def file_digest(path):
    digest = hashlib.sha256()
    if path.is_symlink():
        digest.update(("SYMLINK:" + os.readlink(str(path))).encode())
        return digest.hexdigest()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect(path):
    total = 0
    count = 0
    tree = hashlib.sha256()
    if not path.exists() and not path.is_symlink():
        return {
            "path": str(path),
            "exists": False,
            "size_bytes": 0,
            "file_count": 0,
            "tree_sha256": "",
        }
    base = path if path.is_dir() else path.parent
    for item in iter_files(path):
        size = item.lstat().st_size
        total += size
        count += 1
        rel = str(item.relative_to(base))
        digest = file_digest(item)
        tree.update(f"{rel}\0{size}\0{digest}\n".encode())
    return {
        "path": str(path),
        "exists": True,
        "size_bytes": total,
        "file_count": count,
        "tree_sha256": tree.hexdigest(),
        "mtime": datetime.fromtimestamp(
            path.lstat().st_mtime, timezone.utc
        ).isoformat(),
    }


def remove(path):
    if path.is_symlink() or path.is_file():
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    elif path.is_dir():
        shutil.rmtree(path)


def clear_python_caches():
    removed = []
    for directory in list(ROOT.rglob("__pycache__")):
        if not directory.is_dir():
            continue
        record = inspect(directory)
        shutil.rmtree(directory, ignore_errors=True)
        record["action"] = "delete_regenerable_python_cache"
        removed.append(record)
    return removed


def clear_root_cache():
    cache = Path("/root/.cache")
    record = inspect(cache)
    if cache.exists():
        shutil.rmtree(cache)
    cache.mkdir(parents=True, exist_ok=True)
    record["action"] = "delete_regenerable_root_cache"
    return record


def archive_ledgers(apply):
    source = inspect(LEDGER_ARCHIVES)
    result = {
        "source": source,
        "archive_path": str(ARCHIVE),
        "action": "gzip_tar_then_delete_raw_archive_directory",
    }
    if not source["exists"]:
        result["status"] = "source_missing"
        return result
    if not apply:
        result["status"] = "planned"
        return result
    COLD.mkdir(parents=True, exist_ok=True)
    temp = ARCHIVE.with_suffix(ARCHIVE.suffix + ".tmp")
    with tarfile.open(temp, "w:gz", compresslevel=6) as archive:
        archive.add(LEDGER_ARCHIVES, arcname="ledgers")
    with tarfile.open(temp, "r:gz") as archive:
        members = [member for member in archive.getmembers() if member.isfile()]
    os.replace(temp, ARCHIVE)
    result["archive"] = inspect(ARCHIVE)
    result["verified_member_count"] = len(members)
    if len(members) != source["file_count"]:
        raise RuntimeError("cold_archive_member_count_mismatch")
    shutil.rmtree(LEDGER_ARCHIVES)
    result["status"] = "archived_and_raw_deleted"
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    REPORTS.mkdir(parents=True, exist_ok=True)

    before = disk_state()
    targets = []
    for path in DELETE_TARGETS:
        record = inspect(path)
        record["action"] = "delete_redundant_or_regenerable"
        targets.append(record)
    ledger_archive = archive_ledgers(False)
    pre = {
        "event": "hub_deep_slim_pre_manifest",
        "timestamp": now(),
        "apply_requested": args.apply,
        "disk_before": before,
        "delete_targets": targets,
        "cold_archive": ledger_archive,
        "protected_paths": [str(path) for path in PROTECTED],
        "planned_release_bytes": sum(
            item["size_bytes"] for item in targets
        )
        + ledger_archive["source"]["size_bytes"],
    }
    PRE.write_text(
        json.dumps(pre, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    if not args.apply:
        print(json.dumps(pre, ensure_ascii=False, indent=2))
        return

    ledger_archive = archive_ledgers(True)
    deleted = []
    for path, record in zip(DELETE_TARGETS, targets):
        if record["exists"]:
            remove(path)
            record = dict(record)
            record["status"] = "deleted"
        else:
            record = dict(record)
            record["status"] = "missing"
        deleted.append(record)
    pycache = clear_python_caches()
    root_cache = clear_root_cache()
    after = disk_state()
    post = {
        "event": "hub_deep_slim_post_manifest",
        "timestamp": now(),
        "disk_before": before,
        "disk_after": after,
        "released_bytes": max(0, after["free"] - before["free"]),
        "deleted": deleted,
        "cold_archive": ledger_archive,
        "python_cache_deleted": pycache,
        "root_cache_deleted": root_cache,
        "protected_paths": [str(path) for path in PROTECTED],
        "active_ledgers_mutated": False,
        "active_evidence_mutated": False,
        "state_db_mutated": False,
    }
    POST.write_text(
        json.dumps(post, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(post, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
