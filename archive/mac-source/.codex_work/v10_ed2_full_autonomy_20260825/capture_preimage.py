#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Capture the ED_2 pre-image and DRY_RUN record before mutation."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import subprocess
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups/CODEX-V10-ED2-FULL-AUTONOMY-20260825"


def sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(*args: str) -> str:
    result = subprocess.run(args, capture_output=True, text=True, check=False)
    return (result.stdout or "").strip()


def main() -> int:
    if os.geteuid() != 0:
        raise SystemExit("root_required")
    BACKUP.mkdir(parents=True, exist_ok=False)
    preimage = {
        "schema_version": "v10_ed2_preimage_v1",
        "task_id": "V10-SHADOW-IMPLEMENTATION-ED2-FULL-AUTONOMY-20260825",
        "captured_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "active_root_pointer": str(ROOT / "00_root_seed/current_root_package.json"),
        "active_root_pointer_sha256": sha256(ROOT / "00_root_seed/current_root_package.json"),
        "service_units": {
            name: sha256(Path("/etc/systemd/system") / name)
            for name in (
                "cloud-hub-api.service",
                "cloud-hub-api-tls.service",
                "cloud-hub-worker-transport-mux.service",
                "hermes-gateway-cloud-hub.service",
                "quant-fabric-self-operating-daemon.service",
            )
        },
        "existing_ed2_paths": {
            str(path): path.exists()
            for path in (
                ROOT / "10_scripts/v10_ed2_authority_boundary.py",
                ROOT / "10_scripts/v10_ed2_acceptor_sign.py",
                ROOT / "09_configs/v10_ed2",
                ROOT / "15_v10_shadow_authority",
                ROOT / "16_v10_shadow_builder",
                Path("/etc/sudoers.d/qf-ed2-builder"),
            )
        },
        "accounts_before": command("getent", "passwd"),
        "groups_before": command("getent", "group"),
        "sudoers_before_sha256": sha256(Path("/etc/sudoers.d/qf-ed2-builder")),
        "v9_guard": {
            "root_seed": str(ROOT / "00_root_seed"),
            "canonical_acceptance_key_sha256": sha256(ROOT / "09_configs/canonical_delivery_acceptance.key"),
            "canonical_acceptance_key_content_not_captured": True,
            "trading_state_not_modified": True,
        },
    }
    (BACKUP / "preimage.json").write_text(json.dumps(preimage, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    dry_run = {
        "schema_version": "v10_ed2_dry_run_v1",
        "task_id": preimage["task_id"],
        "status": "DRY_RUN_RECORDED_BEFORE_MUTATION",
        "targets": [
            "three dedicated OS principals",
            "one exact sudoers capability for the builder",
            "one non-networked authority verifier",
            "one isolated shadow protected-commit directory",
            "one test-only acceptor keypair",
        ],
        "not_targets": [
            "V9 active root",
            "V9 canonical acceptance key",
            "V9 task/result/evidence ledgers",
            "trading/capital/forward/live gates",
            "systemd scheduler and production services",
        ],
        "rollback": "rollback_v10_ed2.sh under this backup directory",
        "recovery": "remove only ED_2 exact paths and dedicated accounts; preserve V9 and this backup",
        "expected_effect": "future qf-ed2-builder may request only signed ED2_SHADOW_COMMIT effects",
    }
    (BACKUP / "DRY_RUN.json").write_text(json.dumps(dry_run, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"backup": str(BACKUP), "preimage": str(BACKUP / "preimage.json"), "dry_run": str(BACKUP / "DRY_RUN.json")}, ensure_ascii=False))


if __name__ == "__main__":
    raise SystemExit(main())
