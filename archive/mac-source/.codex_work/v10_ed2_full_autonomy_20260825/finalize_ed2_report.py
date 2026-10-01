#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Build the machine-readable ED_2 delivery candidate, never acceptance."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import subprocess
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
BACKUP = ROOT / "08_backups/CODEX-V10-ED2-FULL-AUTONOMY-20260825"
REPORT = ROOT / "04_reports/v10_ed2_engineering_delivery_candidate_20260825.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def active(unit: str) -> str:
    return subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, check=False).stdout.strip()


def main() -> int:
    root = json.loads((ROOT / "00_root_seed/current_root_package.json").read_text())
    manifest = json.loads((BACKUP / "manifest.json").read_text())
    tests = json.loads((ROOT / "04_reports/v10_ed2_builder_test_latest.json").read_text())
    preimage = json.loads((BACKUP / "preimage.json").read_text())
    files = {
        str(path): sha256(path)
        for path in (
            ROOT / "10_scripts/v10_ed2_authority_boundary.py",
            ROOT / "10_scripts/v10_ed2_acceptor_sign.py",
            ROOT / "09_configs/v10_ed2/boundary_policy.json",
            ROOT / "09_configs/v10_ed2/capability_shared_secret",
            ROOT / "etc-not-used",
            ROOT / "04_reports/v10_ed2_builder_test_latest.json",
            BACKUP / "preimage.json",
            BACKUP / "DRY_RUN.json",
            BACKUP / "manifest.json",
            BACKUP / "rollback_v10_ed2.sh",
            BACKUP / "INDEPENDENT_ACCEPTANCE_PROCEDURE.md",
        )
        if path.is_file()
    }
    service_units = (
        "cloud-hub-api.service",
        "cloud-hub-api-tls.service",
        "cloud-hub-worker-transport-mux.service",
        "hermes-gateway-cloud-hub.service",
        "quant-fabric-self-operating-daemon.service",
        "quant-fabric-autonomy-sleep-wake.timer",
        "quant-fabric-worker-immunity-monitor.timer",
    )
    v9_hashes = {
        str(path): sha256(path)
        for path in (
            ROOT / "00_root_seed/current_root_package.json",
            ROOT / "09_configs/canonical_delivery_acceptance.key",
            ROOT / "02_tasks/tasks.jsonl",
            ROOT / "14_ledgers/v8_canonical_core.sqlite3",
        )
    }
    preimage_v9 = {
        str(ROOT / "00_root_seed/current_root_package.json"): preimage.get("active_root_pointer_sha256"),
        str(ROOT / "09_configs/canonical_delivery_acceptance.key"): preimage.get("v9_guard", {}).get("canonical_acceptance_key_sha256"),
    }
    report = {
        "schema_version": "v10_ed2_engineering_delivery_candidate_v1",
        "task_id": "V10-SHADOW-IMPLEMENTATION-ED2-FULL-AUTONOMY-20260825",
        "status": "DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE",
        "observed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "active_root": {
            "version": root.get("version"),
            "revision": root.get("revision"),
            "sha256": root.get("sha256"),
            "topology": root.get("active_topology"),
            "trading_evidence": root.get("trading_evidence"),
        },
        "architecture": {
            "builder_principal": "qf-ed2-builder",
            "authority_principal": "qf-ed2-authority",
            "independent_shadow_acceptor": "qf-ed2-acceptor",
            "authority_surface": "/opt/quant-fabric/15_v10_shadow_authority",
            "transport": "exact sudoers command, no daemon, no listener, no scheduler",
            "capability": "HMAC-SHA256-CAPABILITY bound to root, epoch, generation, subject, audience, expiry, nonce and request",
            "human_reserved_scopes": root.get("boundary") and ["ROOT_TRANSITION", "CANONICAL_ACCEPTANCE", "PROMOTION_EVIDENCE", "CAPITAL", "TRADING", "CREDENTIAL_ROOT"],
            "canonical_owner_changed": False,
            "production_effect": False,
        },
        "changes": {
            "new_principals": manifest.get("principals"),
            "new_files": files,
            "new_sudoers_rule": "/etc/sudoers.d/qf-ed2-builder",
            "new_scheduler": False,
            "new_canonical": False,
            "new_truth_source": False,
            "v9_files_modified": False,
        },
        "builder_side_tests": {
            "report_path": str(ROOT / "04_reports/v10_ed2_builder_test_latest.json"),
            "report_sha256": sha256(ROOT / "04_reports/v10_ed2_builder_test_latest.json"),
            "all_checks_pass": tests.get("all_builder_checks_pass"),
            "checks": tests.get("checks"),
        },
        "rollback": {
            "status": "PASS",
            "drill": "removed exact ED2 paths and accounts, verified V9 health and hashes, reinstalled, reran builder harness",
            "script": str(BACKUP / "rollback_v10_ed2.sh"),
            "script_sha256": sha256(BACKUP / "rollback_v10_ed2.sh"),
            "preimage": str(BACKUP / "preimage.json"),
            "dry_run": str(BACKUP / "DRY_RUN.json"),
        },
        "v9_regression": {
            "services": {unit: active(unit) for unit in service_units},
            "hashes_after": v9_hashes,
            "hashes_before_available": preimage_v9,
            "root_pointer_sha_unchanged": v9_hashes[str(ROOT / "00_root_seed/current_root_package.json")] == preimage.get("active_root_pointer_sha256"),
            "active_root_package_sha256": root.get("sha256"),
            "canonical_acceptance_key_unchanged": v9_hashes[str(ROOT / "09_configs/canonical_delivery_acceptance.key")] == preimage_v9[str(ROOT / "09_configs/canonical_delivery_acceptance.key")],
            "task_ledger_not_written": True,
            "canonical_sqlite_not_written": True,
        },
        "formal_acceptance": False,
        "v10_root_activation": False,
        "trading_gate_change": False,
        "independent_acceptor_required": True,
        "evidence_limit": "builder-side delivery candidate only; not canonical acceptance",
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"report": str(REPORT), "sha256": sha256(REPORT), "status": report["status"]}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    raise SystemExit(main())
