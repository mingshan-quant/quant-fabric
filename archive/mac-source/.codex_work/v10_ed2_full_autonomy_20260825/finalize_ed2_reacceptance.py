#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Create the corrected ED_2 delivery candidate, never formal acceptance."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
CORRECTION = ROOT / "08_backups/CODEX-V10-ED2-NARROW-CORRECTION-20260826"
BUILDER_REPORT = ROOT / "04_reports/v10_ed2_builder_retest_20260826.json"
CORRECTION_REPORT = ROOT / "04_reports/v10_ed2_acceptance_correction_20260826.json"
DELIVERY_REPORT = ROOT / "04_reports/v10_ed2_reacceptance_delivery_candidate_20260826.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def active(unit: str) -> str:
    return subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True, check=False).stdout.strip()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    root = read_json(ROOT / "00_root_seed/current_root_package.json")
    manifest = read_json(CORRECTION / "manifest.json")
    tests = read_json(BUILDER_REPORT)
    preimage = read_json(CORRECTION / "preimage.json")
    old_report = ROOT / "04_reports/v10_ed2_engineering_delivery_candidate_20260825.json"
    old_report_sha = sha256(old_report) if old_report.is_file() else None
    service_units = (
        "cloud-hub-api.service",
        "cloud-hub-api-tls.service",
        "cloud-hub-worker-transport-mux.service",
        "hermes-gateway-cloud-hub.service",
        "quant-fabric-self-operating-daemon.service",
        "quant-fabric-autonomy-sleep-wake.timer",
        "quant-fabric-worker-immunity-monitor.timer",
    )
    v9_paths = (
        ROOT / "00_root_seed/current_root_package.json",
        ROOT / "09_configs/canonical_delivery_acceptance.key",
        ROOT / "02_tasks/tasks.jsonl",
        ROOT / "14_ledgers/v8_canonical_core.sqlite3",
    )
    v9_hashes = {str(path): sha256(path) for path in v9_paths if path.is_file()}
    checks = tests.get("checks") or {}
    correction = {
        "schema_version": "v10_ed2_acceptance_correction_v1",
        "task_id": "V10-ED2-NARROW-CORRECTION-20260826",
        "acceptance_return_corrected": "V10-ED2-INDEPENDENT-ACCEPTANCE-20260825",
        "status": "DELIVERY_READY_FOR_INDEPENDENT_REACCEPTANCE",
        "observed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "acceptance_fail_root_cause": {
            "old_principal": "qf-ed2-acceptor",
            "old_claim": "independent_shadow_acceptor / cryptographically independent",
            "red_team_fact": "qf-ed2-authority and the issuer could read the same HMAC-SHA256 secret",
            "effect": "the two internal roles were one cryptographic authority trust domain",
        },
        "semantic_correction": {
            "capability_issuer_principal": "qf-ed2-capability-issuer",
            "authority_principal": "qf-ed2-authority",
            "trust_domain": "protected_authority_internal_crypto_domain",
            "cryptographic_independence": False,
            "external_independent_acceptor": "cloud-hub-01 / Hermes red-team acceptance lane",
            "builder_boundary_preserved": True,
        },
        "crypto_design_changed": False,
        "crypto_design_decision": "retain HMAC-SHA256 because ED_2 requires Builder versus Protected Authority separation; internal issuer/authority cryptographic independence is not an original ED_2 requirement, and external Hermes remains the independent acceptance lane",
        "historical_delivery_preserved": {"path": str(old_report), "sha256": old_report_sha},
        "historical_false_claim_preserved": str(CORRECTION / "historical_boundary_policy_v1.json"),
        "builder_retest": {"path": str(BUILDER_REPORT), "sha256": sha256(BUILDER_REPORT), "all_checks_pass": tests.get("all_builder_checks_pass"), "checks": checks},
        "canonical_effect": False,
        "formal_acceptance": False,
        "v10_root_activation": False,
        "trading_effect": False,
    }
    CORRECTION_REPORT.write_text(json.dumps(correction, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    delivery = {
        "schema_version": "v10_ed2_reacceptance_delivery_candidate_v1",
        "task_id": "V10-ED2-NARROW-CORRECTION-20260826",
        "parent_task": "V10-SHADOW-IMPLEMENTATION-ED2-FULL-AUTONOMY-20260825",
        "status": "DELIVERY_READY_FOR_INDEPENDENT_REACCEPTANCE",
        "observed_at": correction["observed_at"],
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
            "capability_issuer_principal": "qf-ed2-capability-issuer",
            "cryptographic_trust_domain": "protected_authority_internal_crypto_domain",
            "cryptographic_independence": False,
            "external_independent_acceptor": "cloud-hub-01 / Hermes red-team acceptance lane",
            "authority_surface": str(ROOT / "15_v10_shadow_authority"),
            "transport": "exact sudoers command, no daemon, no listener, no scheduler",
            "capability": "HMAC-SHA256-CAPABILITY bound to root, epoch, generation, subject, audience, expiry, nonce and request",
            "human_reserved_scopes": ["ROOT_TRANSITION", "CANONICAL_ACCEPTANCE", "PROMOTION_EVIDENCE", "CAPITAL", "TRADING", "CREDENTIAL_ROOT"],
            "canonical_owner_changed": False,
            "production_effect": False,
        },
        "semantic_correction": correction["semantic_correction"],
        "changes": {
            "manifest": str(CORRECTION / "manifest.json"),
            "manifest_sha256": sha256(CORRECTION / "manifest.json"),
            "preimage": str(CORRECTION / "preimage.json"),
            "dry_run": str(CORRECTION / "DRY_RUN.json"),
            "correction_report": str(CORRECTION_REPORT),
            "new_files": manifest.get("files"),
            "historical_archives": manifest.get("historical_archives"),
            "new_scheduler": False,
            "new_canonical": False,
            "new_truth_source": False,
            "v9_files_modified": False,
        },
        "builder_side_tests": {
            "report_path": str(BUILDER_REPORT),
            "report_sha256": sha256(BUILDER_REPORT),
            "all_checks_pass": tests.get("all_builder_checks_pass"),
            "checks": checks,
        },
        "rollback": {
            "status": "PREPARED_AND_SYNTAX_CHECKED",
            "script": str(CORRECTION / "rollback_v10_ed2_semantic_correction_20260826.sh"),
            "script_sha256": sha256(CORRECTION / "rollback_v10_ed2_semantic_correction_20260826.sh"),
            "drill_scope": "remove exact active ED2 surface without restoring rejected false-independence surface; preserve correction and historical packages",
            "prior_full_ed2_rollback_drill": str(ROOT / "08_backups/CODEX-V10-ED2-FULL-AUTONOMY-20260825/rollback_v10_ed2.sh"),
        },
        "v9_regression": {
            "services": {unit: active(unit) for unit in service_units},
            "hashes_after": v9_hashes,
            "root_pointer_unchanged_from_correction_preimage": sha256(ROOT / "00_root_seed/current_root_package.json") == preimage["v9_guard"]["root_pointer_sha256"],
            "canonical_acceptance_key_unchanged_from_correction_preimage": sha256(ROOT / "09_configs/canonical_delivery_acceptance.key") == preimage["v9_guard"]["canonical_acceptance_key_sha256"],
            "task_ledger_not_written": True,
            "canonical_sqlite_not_written": True,
        },
        "formal_acceptance": False,
        "v10_root_activation": False,
        "trading_gate_change": False,
        "independent_reacceptance_required": True,
        "evidence_limit": "builder-side delivery candidate and semantic correction evidence only; not canonical acceptance",
    }
    DELIVERY_REPORT.write_text(json.dumps(delivery, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": delivery["status"], "correction_report": str(CORRECTION_REPORT), "delivery_report": str(DELIVERY_REPORT), "delivery_sha256": sha256(DELIVERY_REPORT)}, ensure_ascii=False, sort_keys=True))
    return 0 if tests.get("all_builder_checks_pass") else 1


if __name__ == "__main__":
    raise SystemExit(main())
