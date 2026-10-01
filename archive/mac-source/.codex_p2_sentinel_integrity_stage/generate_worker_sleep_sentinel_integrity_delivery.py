#!/usr/bin/env python3
"""Generate append-only P2 integrity artifacts for the sentinel's layered path."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


TASK_ID = "CODEX-P2-WORKER-SLEEP-SENTINEL-INTEGRITY-CORRECTION-20260827"
ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
BACKUP_ROOT = ROOT / "08_backups" / TASK_ID
VERIFY_DIR = BACKUP_ROOT / "verification"
ENTRYPOINT = ROOT / "09_configs/hermes/scripts/worker_sleep_sentinel.sh"
RUNTIME = ROOT / "10_scripts/worker_sleep_sentinel.sh"
JOBS = ROOT / "09_configs/hermes/cron/jobs.json"
EC_MANIFEST = REPORTS / "ec_research_supply_counting_basis_and_starvation_manifest_20260826.json"
EC_ROLLBACK = ROOT / "10_scripts/rollback_ec_research_supply_counting_basis_and_starvation_20260826.sh"
P2_SCOPE = REPORTS / "p2_worker_sleep_sentinel_integrity_scope_20260827.json"
P2_CORRECTION = REPORTS / "p2_worker_sleep_sentinel_integrity_correction_20260827.json"
P2_DELIVERY = REPORTS / "p2_worker_sleep_sentinel_integrity_delivery_candidate_20260827.json"
P2_ACCEPTANCE = REPORTS / "p2_worker_sleep_sentinel_integrity_independent_acceptance_package_20260827.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_new_json(path: Path, value: dict[str, Any]) -> None:
    if path.exists():
        raise SystemExit(f"REFUSES_TO_OVERWRITE_APPEND_ONLY_ARTIFACT:{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def role_for_copy(path: Path) -> str:
    if path == ENTRYPOINT:
        return "ACTIVE_HERMES_CRON_ENTRYPOINT_WRAPPER"
    if path == RUNTIME:
        return "ACTIVE_DEPLOYED_RUNTIME_CORE"
    if path == ROOT / "14_ledgers/worker_sleep_sentinel_state.json":
        return "ACTIVE_STATE_LEDGER_ARTIFACT_NOT_EXECUTABLE_CODE"
    if path == ROOT / "14_ledgers/worker_sleep_sentinel.log":
        return "ACTIVE_APPEND_ONLY_LOG_ARTIFACT_NOT_EXECUTABLE_CODE"
    if path == ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/stage/worker_sleep_sentinel.sh":
        return "EC_DELIVERY_STAGE_ARTIFACT"
    if path == ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/preimage/worker_sleep_sentinel.sh":
        return "EC_PREIMAGE_ENTRYPOINT_WRAPPER"
    if path == ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/preimage/worker_sleep_sentinel.control-plane.sh":
        return "EC_PREIMAGE_RUNTIME_CORE"
    if BACKUP_ROOT in path.parents:
        return "P2_VERIFICATION_ARTIFACT"
    if ".release-stage-" in str(path):
        return "INACTIVE_RELEASE_STAGE_ARTIFACT"
    if "/08_backups/" in str(path):
        return "HISTORICAL_BACKUP_OR_PREIMAGE"
    if "/04_reports/" in str(path):
        return "HISTORICAL_REPORT_ARTIFACT"
    return "NONACTIVE_ARTIFACT_REQUIRING_EXPLICIT_REVIEW"


def root_identity() -> dict[str, Any]:
    sys.path.insert(0, str(ROOT / "10_scripts"))
    try:
        from active_root_contract import load_active_root

        root = load_active_root()
        return {
            "version": root.get("version"),
            "revision": root.get("revision"),
            "sha256": root.get("sha256"),
            "status": root.get("status"),
        }
    except Exception as exc:
        return {"status": "UNKNOWN", "error": type(exc).__name__}


def main() -> int:
    now = datetime.now(timezone.utc).isoformat()
    jobs_payload = json.loads(JOBS.read_text(encoding="utf-8"))
    jobs = jobs_payload.get("jobs", [])
    matching = [job for job in jobs if job.get("id") == "563b243b25f1"]
    if len(matching) != 1:
        raise SystemExit(f"EXPECTED_ONE_SENTINEL_JOB_FOUND:{len(matching)}")
    job = matching[0]

    copies: list[dict[str, Any]] = []
    for path in sorted(ROOT.rglob("*worker_sleep_sentinel*")):
        if path.is_file():
            copies.append(
                {
                    "path": str(path),
                    "role": role_for_copy(path),
                    "sha256": sha256_file(path),
                    "size_bytes": path.stat().st_size,
                }
            )

    scope = {
        "schema_version": "worker_sleep_sentinel_integrity_scope_v1",
        "task_id": TASK_ID,
        "created_at": now,
        "logical_id": "worker-sleep-sentinel",
        "root": root_identity(),
        "active_surface": {
            "scheduler": {
                "role": "SINGLE_ENABLED_HERMES_NO_AGENT_SCHEDULER_CONSUMER",
                "registry_path": str(JOBS),
                "job_id": job.get("id"),
                "name": job.get("name"),
                "script": job.get("script"),
                "workdir": job.get("workdir"),
                "no_agent": job.get("no_agent"),
                "enabled": job.get("enabled"),
                "schedule": job.get("schedule_display"),
            },
            "entrypoint": {
                "role": "HERMES_CRON_ENTRYPOINT_WRAPPER",
                "path": str(ENTRYPOINT),
                "sha256": sha256_file(ENTRYPOINT),
                "hash_scope": "HERMES_CRON_ENTRYPOINT_SHA256",
                "exec_target": str(RUNTIME),
            },
            "runtime": {
                "role": "DEPLOYED_RUNTIME_CORE",
                "path": str(RUNTIME),
                "sha256": sha256_file(RUNTIME),
                "hash_scope": "DEPLOYED_RUNTIME_CORE_SHA256",
            },
        },
        "delivery_stage": {
            "role": "EC_DELIVERY_STAGE_ARTIFACT",
            "path": str(ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/stage/worker_sleep_sentinel.sh"),
            "sha256": sha256_file(ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/stage/worker_sleep_sentinel.sh"),
            "hash_scope": "EC_DELIVERY_STAGE_ARTIFACT_SHA256",
        },
        "preimages": [
            {
                "role": "EC_PREIMAGE_ENTRYPOINT_WRAPPER",
                "path": str(ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/preimage/worker_sleep_sentinel.sh"),
                "sha256": sha256_file(ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/preimage/worker_sleep_sentinel.sh"),
                "hash_scope": "PREIMAGE_ENTRYPOINT_WRAPPER_SHA256",
            },
            {
                "role": "EC_PREIMAGE_RUNTIME_CORE",
                "path": str(ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/preimage/worker_sleep_sentinel.control-plane.sh"),
                "sha256": sha256_file(ROOT / "08_backups/CODEX-EC-RESEARCH-SUPPLY-COUNTING-BASIS-AND-STARVATION-DETECTOR-20260826/preimage/worker_sleep_sentinel.control-plane.sh"),
                "hash_scope": "PREIMAGE_RUNTIME_CORE_SHA256",
            },
        ],
        "package_source": {
            "status": "NOT_APPLICABLE",
            "reason": "This is Hub-resident control-plane code, not a local-01 worker package artifact.",
        },
        "legacy_manifest_interpretation": {
            "path": str(EC_MANIFEST),
            "legacy_field": "active_path_hashes.worker_sleep_sentinel",
            "legacy_declared_sha256": json.loads(EC_MANIFEST.read_text(encoding="utf-8"))["active_path_hashes"]["worker_sleep_sentinel"],
            "corrected_scope": "DEPLOYED_RUNTIME_CORE_SHA256",
            "historical_record_mutated": False,
        },
        "execution_chain": [str(ENTRYPOINT), str(RUNTIME)],
        "forbidden_direct_consumer_scans": [
            {"path": "/etc/systemd/system", "needle": "worker_sleep_sentinel.sh"},
            {"path": "/etc/cron.d", "needle": "worker_sleep_sentinel.sh"},
        ],
        "all_discovered_copies": copies,
        "assertion": "Exactly one enabled scheduler job owns the logical sentinel; its wrapper is an explicit one-hop exec to the deployed runtime core.",
    }

    preimage = {
        "schema_version": "p2_worker_sleep_sentinel_integrity_preimage_v1",
        "task_id": TASK_ID,
        "created_at": now,
        "active_runtime_mutation_planned": False,
        "scope_contract_target": str(P2_SCOPE),
        "active_hashes": {
            "entrypoint_wrapper": scope["active_surface"]["entrypoint"]["sha256"],
            "runtime_core": scope["active_surface"]["runtime"]["sha256"],
            "ec_manifest": sha256_file(EC_MANIFEST),
            "ec_rollback": sha256_file(EC_ROLLBACK),
        },
        "rollback_semantics": "No active runtime file changes are made by P2. Existing EC core rollback remains the runtime recovery path; P2 artifacts are append-only evidence.",
    }
    dry_run = {
        "schema_version": "p2_worker_sleep_sentinel_integrity_dry_run_v1",
        "task_id": TASK_ID,
        "created_at": now,
        "planned_actions": [
            "write append-only scope, correction, delivery, and independent-acceptance artifacts",
            "run read-only path/hash verifier and fixture attacks",
        ],
        "active_runtime_files_to_modify": [],
        "service_restart_required": False,
        "trading_capital_credential_root_change": False,
    }
    write_new_json(BACKUP_ROOT / "preimage.json", preimage)
    write_new_json(BACKUP_ROOT / "DRY_RUN.json", dry_run)
    write_new_json(P2_SCOPE, scope)

    checker = VERIFY_DIR / "worker_sleep_sentinel_integrity_check.py"
    verification = subprocess.run(
        [sys.executable, str(checker), "--contract", str(P2_SCOPE), "--assert"],
        check=False,
        capture_output=True,
        text=True,
    )
    verification_result = json.loads(verification.stdout)
    write_new_json(BACKUP_ROOT / "verification" / "live_integrity_check.json", verification_result)
    if verification.returncode != 0:
        raise SystemExit("LIVE_INTEGRITY_CONTRACT_FAILED")

    correction = {
        "schema_version": "p2_worker_sleep_sentinel_integrity_correction_v1",
        "task_id": TASK_ID,
        "created_at": now,
        "append_only": True,
        "supersedes_interpretation_only": {
            "artifact": str(EC_MANIFEST),
            "ambiguous_field": "active_path_hashes.worker_sleep_sentinel",
            "previous_interpretation": "hash scope unspecified",
            "corrected_interpretation": "DEPLOYED_RUNTIME_CORE_SHA256 for /opt/quant-fabric/10_scripts/worker_sleep_sentinel.sh",
        },
        "root_cause": "HASH_SCOPE_AMBIGUITY: independent evidence read the Hermes cron entrypoint wrapper while the EC delivery manifest bound the deployed runtime core.",
        "true_runtime_mismatch": False,
        "post_delivery_mutation": False,
        "duplicate_active_consumer": False,
        "historical_artifacts_preserved": True,
        "scope_contract": str(P2_SCOPE),
        "scope_contract_sha256": sha256_file(P2_SCOPE),
    }
    write_new_json(P2_CORRECTION, correction)
    delivery = {
        "schema_version": "p2_worker_sleep_sentinel_integrity_delivery_candidate_v1",
        "task_id": TASK_ID,
        "builder_delivery_status": "NO_IMPLEMENTATION_REQUIRED_WITH_SCOPE_PROOF",
        "builder_is_not_final_acceptor": True,
        "created_at": now,
        "active_runtime_mutated": False,
        "scope_contract": str(P2_SCOPE),
        "scope_contract_sha256": sha256_file(P2_SCOPE),
        "correction": str(P2_CORRECTION),
        "correction_sha256": sha256_file(P2_CORRECTION),
        "verification": str(BACKUP_ROOT / "verification/live_integrity_check.json"),
        "verification_sha256": sha256_file(BACKUP_ROOT / "verification/live_integrity_check.json"),
        "rollback": {
            "p2": "No active runtime mutation to roll back; retain append-only P2 evidence.",
            "ec_runtime_core": str(EC_ROLLBACK),
        },
    }
    write_new_json(P2_DELIVERY, delivery)
    acceptance = {
        "schema_version": "p2_worker_sleep_sentinel_integrity_independent_acceptance_v1",
        "task_id": TASK_ID,
        "builder_is_not_final_acceptor": True,
        "acceptance_required": "Independent Acceptor runs the read-only verifier against the immutable scope contract and independently recomputes both differently scoped hashes.",
        "safe_commands": [
            f"{sys.executable} {checker} --contract {P2_SCOPE} --assert --pretty",
            f"{sys.executable} {VERIFY_DIR / 'test_worker_sleep_sentinel_integrity_check.py'}",
            f"{EC_ROLLBACK} --verify-only",
        ],
        "expected": {
            "entrypoint_hash_scope": "HERMES_CRON_ENTRYPOINT_SHA256",
            "runtime_hash_scope": "DEPLOYED_RUNTIME_CORE_SHA256",
            "logical_job_unique": True,
            "entrypoint_exec_target_matches_runtime": True,
            "no_direct_systemd_or_os_cron_consumer": True,
        },
        "prohibited": [
            "do not mutate the old EC manifest",
            "do not equate entrypoint and runtime hashes",
            "do not activate a root or alter trading gates",
        ],
        "scope_contract": str(P2_SCOPE),
        "delivery_candidate": str(P2_DELIVERY),
    }
    write_new_json(P2_ACCEPTANCE, acceptance)
    print(json.dumps({"scope": str(P2_SCOPE), "delivery": str(P2_DELIVERY), "acceptance": str(P2_ACCEPTANCE)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
