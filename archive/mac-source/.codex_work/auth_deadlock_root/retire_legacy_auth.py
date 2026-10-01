#!/usr/bin/env python3
"""Retire unreachable legacy auth recovery paths without erasing audit material."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
SCRIPTS = ROOT / "09_configs/hermes/scripts"
SKILLS = ROOT / "09_configs/hermes/skills/devops"
REPORTS = ROOT / "04_reports"
BACKUP = ROOT / "08_backups/CODEX-HUB-AUTH-DEADLOCK-20260816T102145Z/legacy_retirement"
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

SCRIPT_NAMES = [
    "api_auth_fix.sh", "api_final_fix.sh", "api_from_daemon.sh", "api_restore.sh",
    "auth_bootstrap.py", "auth_check.py", "auth_test.py", "authoritative_test.py",
    "cred_final.py", "cred_rebuild.py", "credential_delivery.sh",
    "credential_preimage_audit.sh", "credential_recovery.sh", "credential_rollback.sh",
    "delivery_setup.py", "final_delivery.py", "fix_api.sh", "force_fix.sh",
    "force_restart.sh", "hmac_find.py", "hmac_variants.py", "key_restart.py",
    "kill_api.sh", "l01_delivery_prep.sh", "l01_rsa_encrypt.sh", "restart_api.sh",
    "restart_direct.py", "restart_with_env.sh", "restore_api.sh", "revive_api.sh",
    "root_fix.sh", "rotate_master.py", "start_api.sh", "touch_api.sh",
]
TARGETS = [SCRIPTS / name for name in SCRIPT_NAMES] + [
    ROOT / "09_configs/cloud-hub-api/credentials/l01_secret.json",
    ROOT / "09_configs/cloud-hub-api/credentials/l01_secret_v2.json",
    Path("/tmp/l01_cred_delivery.json"),
    Path("/tmp/l01_credential_delivery.json"),
]
SKILL_TARGETS = [
    SKILLS / "hub-credential-recovery/SKILL.md",
    SKILLS / "hub-incident-recovery/SKILL.md",
    SKILLS / "quant-fabric-worker-recovery/SKILL.md",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path: Path, data: bytes, mode: int) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(data)
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def record(path: Path) -> dict:
    return {"path": str(path), "sha256": sha256(path), "mode": oct(path.stat().st_mode & 0o777), "size": path.stat().st_size}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    present = [path for path in TARGETS if path.is_file()]
    skills = [path for path in SKILL_TARGETS if path.is_file()]
    plan = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "mode": "APPLY" if args.apply else "DRY_RUN",
        "targets": [record(path) for path in present],
        "skills": [record(path) for path in skills],
        "contract_sha256": sha256(args.contract),
        "rule": "move legacy material to root-only backup; do not delete or print credential material",
    }
    dry = REPORTS / f"codex_hub_auth_legacy_retirement_dry_run_{STAMP}.json"
    atomic_write(dry, (json.dumps(plan, ensure_ascii=False, indent=2) + "\n").encode(), 0o640)
    if not args.apply:
        print(json.dumps({"status": "DRY_RUN_READY", "dry_run": str(dry), "targets": len(present), "skills": len(skills)}))
        return 0
    for path in present:
        output = BACKUP / "retired" / path.as_posix().lstrip("/")
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(output))
    contract = args.contract.read_bytes()
    for path in skills:
        atomic_write(path, contract, 0o644)
    after = {
        "retired_count": len(present),
        "rewritten_skill_count": len(skills),
        "backup": str(BACKUP),
        "active_paths_remaining": [str(path) for path in TARGETS if path.exists()],
    }
    proof = REPORTS / f"codex_hub_auth_legacy_retirement_apply_{STAMP}.json"
    atomic_write(proof, (json.dumps({**plan, **after}, ensure_ascii=False, indent=2) + "\n").encode(), 0o640)
    print(json.dumps({"status": "LEGACY_AUTH_RETIRED", "proof": str(proof), **after}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
