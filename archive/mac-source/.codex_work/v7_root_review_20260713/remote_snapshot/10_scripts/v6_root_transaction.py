#!/usr/bin/env python3
"""Atomically install or roll back the V6 root package pointer."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_SEED = Path("/opt/quant-fabric/00_root_seed")
POINTER = ROOT_SEED / "current_root_package.json"
POINTER_TXT = ROOT_SEED / "current_root_package.txt"
TARGET = ROOT_SEED / "distributed_quant_self_operating_root_v6.txt"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def atomic_write(path: Path, payload: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def backup_once(path: Path, backup_dir: Path) -> None:
    target = backup_dir / path.name
    if path.exists() and not target.exists():
        shutil.copy2(path, target)


def apply(staged: Path, backup_dir: Path) -> None:
    text = staged.read_text(encoding="utf-8")
    required = [
        "自组织运营根包 V6.0",
        "ACTIVE_ROOT_PACKAGE",
        "根包不构成交易授权",
        "BNB/USDT:USDT",
        "交易证据轴 L1-L9",
        "工程自治轴 F1-F9",
    ]
    missing = [item for item in required if item not in text]
    if missing:
        raise SystemExit(f"V6 root validation failed, missing: {missing}")

    current = read_json(POINTER)
    current_path = Path(current["path"])
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_once(POINTER, backup_dir)
    backup_once(POINTER_TXT, backup_dir)
    backup_once(current_path, backup_dir)

    previous_pointer_sha = sha256(POINTER)
    previous_root_sha = sha256(current_path)
    atomic_write(TARGET, staged.read_bytes())
    installed_sha = sha256(TARGET)
    if installed_sha != sha256(staged):
        raise SystemExit("installed V6 root hash mismatch")

    now = datetime.now(timezone.utc).isoformat()
    line_count = len(text.splitlines())
    manifest = {
        "version": "V6.0",
        "status": "active_root_package",
        "current_root_package_version": "V6.0",
        "current_root_package_title": "分布式量化协作组｜自组织运营根包 V6.0｜正式落盘版",
        "path": str(TARGET),
        "sha256": installed_sha,
        "line_count": line_count,
        "landed_at": now,
        "updated_at": now,
        "desktop_copy": "/Users/dengmingshan/Desktop/分布式量化协作组_自组织运营根包_V6.0_正式落盘版_20260702.txt",
        "source_manifest": "/opt/quant-fabric/04_reports/cloud-hub-01_root_v6_source_manifest_20260702.json",
        "landing_report": "/opt/quant-fabric/04_reports/cloud-hub-01_root_v6_landing_20260702.md",
        "migration_report": "/opt/quant-fabric/04_reports/cloud-hub-01_root_v5_to_v6_migration_20260702.md",
        "previous_version": current.get("current_root_package_version") or current.get("version"),
        "previous_root_path": str(current_path),
        "previous_root_sha256": previous_root_sha,
        "previous_pointer_sha256": previous_pointer_sha,
        "previous_root_archive_path": str(
            ROOT_SEED / "archive" / "v5_freeze_20260702" / current_path.name
        ),
        "rollback_path": str(backup_dir / "rollback_v6_to_v5.sh"),
        "boundary": (
            "root package is operating constitution, not task dispatch, trading authorization, "
            "API key authorization, forward dry-run authorization, live_small authorization, or live command"
        ),
        "live_small_default": "NOT_READY_UNTIL_EVIDENCE_AUTHORIZATION_AND_MINGSHAN_GATES_PASS",
        "primary_asset": "BNB/USDT:USDT",
        "market_type": "Binance USDT-M Futures perpetual",
        "daily_report_time_bjt": "06:00",
    }
    pointer_text = (
        "current_root_package_version=V6.0\n"
        f"path={TARGET}\n"
        f"sha256={installed_sha}\n"
        f"landed_at={now}\n"
        f"rollback_path={manifest['rollback_path']}\n"
    )
    atomic_write(POINTER_TXT, pointer_text.encode())
    atomic_write(
        POINTER,
        (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(),
    )

    committed = read_json(POINTER)
    if committed.get("sha256") != sha256(Path(committed["path"])):
        raise SystemExit("post-commit root pointer validation failed")
    print(json.dumps(committed, ensure_ascii=False, indent=2, sort_keys=True))


def rollback(backup_dir: Path) -> None:
    old_pointer = read_json(backup_dir / POINTER.name)
    old_target = Path(old_pointer["path"])
    if not old_target.exists() or sha256(old_target) != old_pointer.get("sha256"):
        backup_root = backup_dir / old_target.name
        if not backup_root.exists() or sha256(backup_root) != old_pointer.get("sha256"):
            raise SystemExit("rollback root is missing or hash-mismatched")
        atomic_write(old_target, backup_root.read_bytes())
    old_txt = backup_dir / POINTER_TXT.name
    if old_txt.exists():
        atomic_write(POINTER_TXT, old_txt.read_bytes())
    atomic_write(
        POINTER,
        (json.dumps(old_pointer, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(),
    )
    print(json.dumps(read_json(POINTER), ensure_ascii=False, indent=2, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    apply_parser = sub.add_parser("apply")
    apply_parser.add_argument("--staged", required=True)
    apply_parser.add_argument("--backup-dir", required=True)
    rollback_parser = sub.add_parser("rollback")
    rollback_parser.add_argument("--backup-dir", required=True)
    args = parser.parse_args()
    if args.command == "apply":
        apply(Path(args.staged), Path(args.backup_dir))
    else:
        rollback(Path(args.backup_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
