#!/usr/bin/env python3
"""Transactional apply/rollback for the V7 R1 root review."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import py_compile
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
ROOT_SHA = "a3a61237789e4b986e4fea010811ad4fae6d86f3508d0bdefd08ecc0b70d3197"
POINTER = ROOT / "00_root_seed/current_root_package.json"
POINTER_TXT = ROOT / "00_root_seed/current_root_package.txt"
MIRROR = ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.bilingual.zh-CN.txt"
SYNC_STATE = ROOT / "04_reports/v7_root_bilingual_sync_latest.json"
SELF_AUDIT = ROOT / "14_ledgers/self_audit_actions.jsonl"
FAILURES = ROOT / "14_ledgers/failure_patterns.jsonl"
LOCK = Path(
    os.environ.get("QF_TRANSACTION_LOCK", "/run/lock/quant-fabric-v7-root-review.lock")
)
RUNTIME_PYTHON = os.environ.get("QF_PYTHON", sys.executable)

FILES = {
    "00_root_seed/distributed_quant_self_operating_root_v7.txt": 0o644,
    "10_scripts/research_identity_v7.py": 0o755,
    "10_scripts/v7_root_bilingual_sync.py": 0o755,
    "10_scripts/hypothesis_execution_gate.py": 0o755,
    "10_scripts/safe_task_ingestion.py": 0o755,
    "10_scripts/v7_market_opportunity_engine.py": 0o755,
    "10_scripts/observer_candidate_bridge.py": 0o755,
    "10_scripts/hub_cognitive_observer.py": 0o755,
    "10_scripts/daily_report.sh": 0o755,
    "10_scripts/daily_report_v5_drilldown.sh": 0o755,
    "09_configs/schemas/research_identity_v7.schema.json": 0o644,
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path: Path, payload: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, mode)
    os.replace(temporary, path)
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    atomic_write(
        path,
        (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected object: {path}")
    return value


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def validate_stage(stage: Path) -> None:
    for relative in FILES:
        path = stage / relative
        if not path.is_file():
            raise ValueError(f"staged file missing: {relative}")
    root_file = stage / "00_root_seed/distributed_quant_self_operating_root_v7.txt"
    if sha256(root_file) != ROOT_SHA:
        raise ValueError("staged root SHA mismatch")
    root_text = root_file.read_text(encoding="utf-8")
    for literal in (
        "STATUS=ACTIVE_ROOT_PACKAGE",
        "single_active_root=true",
        "research_only=true",
        "live_small=requires canonical evidence gate + authorization_scope + Mingshan approval",
        "failed_canary=automatic_restore_of_signed_preimage_pointer,never_hardcoded_version_downgrade",
    ):
        if literal not in root_text:
            raise ValueError(f"root literal missing: {literal}")
    for relative in FILES:
        if relative.endswith(".py"):
            py_compile.compile(str(stage / relative), doraise=True)
    for relative in FILES:
        if relative.endswith(".json"):
            json.loads((stage / relative).read_text(encoding="utf-8"))
    for relative in (
        "10_scripts/daily_report.sh",
        "10_scripts/daily_report_v5_drilldown.sh",
    ):
        subprocess.run(
            ["bash", "-n", str(stage / relative)],
            check=True,
            capture_output=True,
            text=True,
        )


def backup_targets(
    backup_dir: Path, extra_targets: list[Path] | None = None
) -> list[dict[str, Any]]:
    entries = []
    targets = [ROOT / relative for relative in FILES]
    targets.extend([POINTER, POINTER_TXT, MIRROR, SYNC_STATE])
    targets.extend(extra_targets or [])
    targets = list(dict.fromkeys(targets))
    for target in targets:
        relative = str(target.relative_to(ROOT))
        backup = backup_dir / "preimage" / relative
        existed = target.exists()
        entry = {
            "path": str(target),
            "relative_path": relative,
            "preimage_existed": existed,
            "preimage_sha256": sha256(target) if existed and target.is_file() else None,
            "preimage_size": target.stat().st_size if existed and target.is_file() else None,
            "preimage_mode": (target.stat().st_mode & 0o777) if existed else None,
            "backup_path": str(backup) if existed else None,
        }
        if existed:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup)
        entries.append(entry)
    return entries


def restore_entries(entries: list[dict[str, Any]]) -> None:
    pointer_paths = {str(POINTER), str(POINTER_TXT)}
    ordered = [entry for entry in entries if entry.get("path") not in pointer_paths]
    ordered.extend(entry for entry in entries if entry.get("path") in pointer_paths)
    for entry in ordered:
        target = Path(entry["path"])
        if entry.get("preimage_existed"):
            backup = Path(entry["backup_path"])
            atomic_write(
                target,
                backup.read_bytes(),
                int(entry.get("preimage_mode") or 0o644),
            )
        elif target.exists():
            target.unlink()


def compatibility_pointer(pointer: dict[str, Any]) -> bytes:
    text = (
        "POINTER_STATUS=GENERATED_NON_CANONICAL_COMPATIBILITY_VIEW\n"
        f"canonical_pointer={POINTER}\n"
        "current_root_package_version=V7.0\n"
        "review_revision=V7.0-R1-20260713\n"
        f"path={pointer['path']}\n"
        f"sha256={pointer['sha256']}\n"
        f"human_review_mirror={MIRROR}\n"
        "authority=read current_root_package.json; this file never activates a root\n"
    )
    return text.encode("utf-8")


def install_stage(stage: Path) -> None:
    for relative, mode in FILES.items():
        atomic_write(ROOT / relative, (stage / relative).read_bytes(), mode)


def apply(stage: Path, backup_dir: Path, manifest_path: Path, report_path: Path) -> None:
    validate_stage(stage)
    backup_dir.mkdir(parents=True, exist_ok=True)
    preimage_pointer_sha = sha256(POINTER)
    preimage_root_sha = sha256(ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt")
    entries = backup_targets(backup_dir, [manifest_path, report_path])
    try:
        install_stage(stage)
        if sha256(ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt") != ROOT_SHA:
            raise ValueError("installed root SHA mismatch")

        pointer = read_json(POINTER)
        pointer.update({
            "version": "V7.0",
            "current_root_package_version": "V7.0",
            "status": "active_root_package",
            "path": str(ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt"),
            "sha256": ROOT_SHA,
            "review_revision": "V7.0-R1-20260713",
            "reviewed_at": now_iso(),
            "updated_at": now_iso(),
            "canonical_pointer": str(POINTER),
            "legacy_text_pointer_status": "GENERATED_NON_CANONICAL_COMPATIBILITY_VIEW",
            "human_review_mirror": str(MIRROR),
            "human_review_mirror_authority": "NON_CANONICAL_HUMAN_REVIEW_MIRROR",
            "research_identity_contract": str(ROOT / "09_configs/schemas/research_identity_v7.schema.json"),
            "research_identity_state": str(ROOT / "14_ledgers/research_identity_v7_state.json"),
            "source_manifest": str(manifest_path),
            "review_report": str(report_path),
            "rollback_path": str(backup_dir / "rollback_v7_root_review.sh"),
            "review_preimage_pointer_sha256": preimage_pointer_sha,
            "review_preimage_root_sha256": preimage_root_sha,
            "desktop_copy": "/Users/dengmingshan/Desktop/分布式量化协作组_自组织运营根包V7.0正式落盘运行版_中英对照_20260713.txt",
        })
        atomic_json(POINTER, pointer)
        atomic_write(POINTER_TXT, compatibility_pointer(pointer))

        sync = subprocess.run(
            [RUNTIME_PYTHON, str(ROOT / "10_scripts/v7_root_bilingual_sync.py"), "--write"],
            check=True,
            capture_output=True,
            text=True,
        )
        sync_result = json.loads(sync.stdout)
        if sync_result.get("status") != "PASS":
            raise ValueError(f"bilingual sync failed: {sync_result}")
        pointer["human_review_mirror_sha256"] = sync_result["mirror_sha256"]
        pointer["bilingual_sync_state"] = str(SYNC_STATE)
        atomic_json(POINTER, pointer)
        atomic_write(POINTER_TXT, compatibility_pointer(pointer))

        initial_report = (
            "# V7 Root Bilingual Review 20260713\n\n"
            "status: APPLIED_PENDING_POST_SMOKE\n\n"
            f"canonical_root: {pointer['path']}\n\n"
            f"canonical_sha256: {ROOT_SHA}\n\n"
            "This report is replaced by the verified post-smoke report.\n"
        )
        atomic_write(report_path, initial_report.encode("utf-8"))

        installed = []
        installed_targets = [ROOT / relative for relative in FILES]
        installed_targets.extend([POINTER, POINTER_TXT, MIRROR, SYNC_STATE, report_path])
        for target in installed_targets:
            installed.append({
                "path": str(target),
                "sha256": sha256(target),
                "size": target.stat().st_size,
            })
        manifest = {
            "event": "v7_root_bilingual_review_apply",
            "status": "APPLIED",
            "timestamp": now_iso(),
            "root_version": "V7.0",
            "review_revision": "V7.0-R1-20260713",
            "canonical_root": pointer["path"],
            "canonical_sha256": ROOT_SHA,
            "single_active_root": True,
            "human_mirror_authority": "NON_CANONICAL_HUMAN_REVIEW_MIRROR",
            "preimage": entries,
            "installed": installed,
            "append_only_ledgers_rewritten": False,
            "worker_package_changed": False,
            "services_restarted": [],
            "trading_authorization_changed": False,
            "rollback": str(backup_dir / "rollback_v7_root_review.sh"),
        }
        atomic_json(manifest_path, manifest)
        atomic_json(backup_dir / "apply_manifest.json", manifest)
        rollback = (
            "#!/bin/bash\nset -euo pipefail\n"
            f"{RUNTIME_PYTHON} {backup_dir}/staging/v7_root_review_transaction.py rollback "
            f"--backup-dir {backup_dir} --manifest {backup_dir}/apply_manifest.json\n"
        )
        atomic_write(backup_dir / "rollback_v7_root_review.sh", rollback.encode("utf-8"), 0o755)
        append_jsonl(SELF_AUDIT, {
            "event": "self_audit_action",
            "action": "v7_root_bilingual_review_applied",
            "timestamp": now_iso(),
            "canonical_sha256": ROOT_SHA,
            "manifest": str(manifest_path),
            "rollback": str(backup_dir / "rollback_v7_root_review.sh"),
            "append_only_ledgers_rewritten": False,
            "hard_gates_changed": False,
        })
        append_jsonl(FAILURES, {
            "event": "failure_pattern",
            "pattern": "ROOT_POINTER_OR_IDENTITY_CONTRACT_DRIFT",
            "timestamp": now_iso(),
            "status": "mitigated",
            "observed": [
                "legacy text pointer remained on V6 while JSON pointer was V7",
                "economic mechanism lineage included source/config hashes",
                "conceptual asset_role_auction had no canonical implementation owner",
            ],
            "immunity": [
                "single JSON pointer plus generated non-canonical compatibility view",
                "research_identity_v7 layered keys",
                "SHA-pinned bilingual drift guard",
            ],
            "manifest": str(manifest_path),
        })
        print(json.dumps({
            "status": "APPLIED",
            "manifest": str(manifest_path),
            "pointer": pointer,
        }, ensure_ascii=False, indent=2))
    except Exception as exc:
        restore_entries(entries)
        atomic_json(backup_dir / "apply_failure.json", {
            "event": "v7_root_bilingual_review_apply_failure",
            "status": "AUTO_ROLLED_BACK",
            "timestamp": now_iso(),
            "error_type": type(exc).__name__,
            "error": str(exc),
            "restored_preimage_pointer_sha256": preimage_pointer_sha,
            "restored_preimage_root_sha256": preimage_root_sha,
        })
        raise


def rollback(backup_dir: Path, manifest_path: Path) -> None:
    manifest = read_json(manifest_path)
    entries = manifest.get("preimage") or []
    restore_entries(entries)
    append_jsonl(SELF_AUDIT, {
        "event": "self_audit_action",
        "action": "v7_root_bilingual_review_rolled_back",
        "timestamp": now_iso(),
        "manifest": str(manifest_path),
        "append_only_ledgers_rewritten": False,
    })
    print(json.dumps({"status": "ROLLED_BACK", "pointer": read_json(POINTER)}, ensure_ascii=False, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    apply_parser = sub.add_parser("apply")
    apply_parser.add_argument("--stage", required=True)
    apply_parser.add_argument("--backup-dir", required=True)
    apply_parser.add_argument("--manifest", required=True)
    apply_parser.add_argument("--report", required=True)
    rollback_parser = sub.add_parser("rollback")
    rollback_parser.add_argument("--backup-dir", required=True)
    rollback_parser.add_argument("--manifest", required=True)
    args = parser.parse_args()
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("w") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if args.command == "apply":
            apply(Path(args.stage), Path(args.backup_dir), Path(args.manifest), Path(args.report))
        else:
            rollback(Path(args.backup_dir), Path(args.manifest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
