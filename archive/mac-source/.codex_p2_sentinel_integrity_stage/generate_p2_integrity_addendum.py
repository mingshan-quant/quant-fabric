#!/usr/bin/env python3
"""Append regression results to the P2 sentinel-integrity delivery."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


TASK_ID = "CODEX-P2-WORKER-SLEEP-SENTINEL-INTEGRITY-CORRECTION-20260827"
ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
BASE = ROOT / "08_backups" / TASK_ID
VERIFY = BASE / "verification"
SCOPE = REPORTS / "p2_worker_sleep_sentinel_integrity_scope_20260827.json"
DELIVERY = REPORTS / "p2_worker_sleep_sentinel_integrity_delivery_candidate_20260827.json"
ADDENDUM = REPORTS / "p2_worker_sleep_sentinel_integrity_verification_addendum_20260827.json"
DELIVERY_R1 = REPORTS / "p2_worker_sleep_sentinel_integrity_delivery_candidate_r1_20260827.json"
ACCEPTANCE_R1 = REPORTS / "p2_worker_sleep_sentinel_integrity_independent_acceptance_package_r1_20260827.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_new(path: Path, value: dict) -> None:
    if path.exists():
        raise SystemExit(f"REFUSES_TO_OVERWRITE_APPEND_ONLY_ARTIFACT:{path}")
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    now = datetime.now(timezone.utc).isoformat()
    required_logs = {
        "sentinel_fixture_attack_tests": VERIFY / "fixture_attack_tests.log",
        "live_scope_verification": VERIFY / "live_integrity_check_recheck.json",
        "owner_attention_regression": VERIFY / "owner_attention_gate_regression.log",
        "ec_counting_and_starvation_regression": VERIFY / "ec_counting_and_starvation_regression.log",
        "ec_rollback_verify": VERIFY / "ec_rollback_verify.log",
    }
    missing = [name for name, path in required_logs.items() if not path.is_file()]
    if missing:
        raise SystemExit(f"MISSING_REQUIRED_VERIFICATION_LOGS:{','.join(missing)}")
    addendum = {
        "schema_version": "p2_worker_sleep_sentinel_integrity_verification_addendum_v1",
        "task_id": TASK_ID,
        "created_at": now,
        "append_only": True,
        "parent_delivery": str(DELIVERY),
        "parent_delivery_sha256": sha256(DELIVERY),
        "scope_contract": str(SCOPE),
        "scope_contract_sha256": sha256(SCOPE),
        "tests": {name: {"path": str(path), "sha256": sha256(path)} for name, path in required_logs.items()},
        "active_runtime_mutated": False,
        "result": "BUILDER_SIDE_REGRESSION_AND_SCOPE_PROOF_COMPLETE",
    }
    write_new(ADDENDUM, addendum)
    delivery = {
        "schema_version": "p2_worker_sleep_sentinel_integrity_delivery_candidate_v1",
        "task_id": TASK_ID,
        "builder_delivery_status": "NO_IMPLEMENTATION_REQUIRED_WITH_SCOPE_PROOF",
        "builder_is_not_final_acceptor": True,
        "created_at": now,
        "parent_delivery": str(DELIVERY),
        "parent_delivery_sha256": sha256(DELIVERY),
        "verification_addendum": str(ADDENDUM),
        "verification_addendum_sha256": sha256(ADDENDUM),
        "active_runtime_mutated": False,
        "reason": "The reported mismatch compared the active entrypoint wrapper with the separately scoped deployed runtime core.",
    }
    write_new(DELIVERY_R1, delivery)
    acceptance = {
        "schema_version": "p2_worker_sleep_sentinel_integrity_independent_acceptance_v1",
        "task_id": TASK_ID,
        "builder_is_not_final_acceptor": True,
        "parent_package": str(REPORTS / "p2_worker_sleep_sentinel_integrity_independent_acceptance_package_20260827.json"),
        "scope_contract": str(SCOPE),
        "delivery_candidate": str(DELIVERY_R1),
        "required_read_only_checks": [
            f"/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11 {VERIFY / 'worker_sleep_sentinel_integrity_check.py'} --contract {SCOPE} --assert --pretty",
            f"/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11 {VERIFY / 'test_worker_sleep_sentinel_integrity_check.py'}",
            f"/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11 {VERIFY / 'test_owner_attention_gate_regression.py'}",
            "/opt/quant-fabric/10_scripts/rollback_ec_research_supply_counting_basis_and_starvation_20260826.sh --verify-only",
        ],
        "acceptance_assertions": [
            "The only enabled Hermes no-agent job resolves to the entrypoint wrapper.",
            "The wrapper's HERMES_CRON_ENTRYPOINT_SHA256 is not compared to the core's DEPLOYED_RUNTIME_CORE_SHA256.",
            "The wrapper has exactly one exec target, which equals the declared runtime core.",
            "The core hash equals the legacy EC manifest's corrected scope interpretation.",
            "No direct systemd or OS cron consumer bypasses the Hermes entrypoint.",
            "Owner-attention and EC fixture regressions remain green without sending QQ.",
        ],
        "prohibited_conclusions": [
            "This package is not independent acceptance.",
            "Do not modify the old EC manifest or any trading/root/credential authority.",
        ],
    }
    write_new(ACCEPTANCE_R1, acceptance)
    print(json.dumps({"addendum": str(ADDENDUM), "delivery": str(DELIVERY_R1), "acceptance": str(ACCEPTANCE_R1)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
