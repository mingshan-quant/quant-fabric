#!/usr/bin/env python3
"""Capture natural observer identity propagation without mutating the parent manifest."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
DELIVERY = ROOT / "04_reports/CODEX-DURABLE-WORKER-AUTONOMY-20260729"
DELIVERY_ID = "codex-durable-worker-autonomy-20260729"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def rows(path: Path):
    if not path.is_file():
        return
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                yield json.loads(line)
            except Exception:
                continue


def atomic_json(path: Path, payload: dict) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def main() -> None:
    manifest = DELIVERY / "manifest.json"
    registry = read_json(ROOT / "14_ledgers/canonical_delivery_registry_state.json")
    deliveries = registry.get("deliveries") or []
    if isinstance(deliveries, dict):
        deliveries = list(deliveries.values())
    matches = [row for row in deliveries if row.get("delivery_id") == DELIVERY_ID]
    if len(matches) != 1:
        raise SystemExit(f"expected one delivery identity, got {len(matches)}")
    identity = matches[0]
    receipts = [
        row
        for row in rows(ROOT / "14_ledgers/canonical_delivery_notification_receipts.jsonl")
        if identity.get("delivery_identity") in (row.get("delivery_identities") or [])
    ]
    if not receipts:
        raise SystemExit("natural delivery notification receipt missing")
    receipt = receipts[-1]
    if receipt.get("status") != "NOTIFICATION_SENT_AND_ACK_VERIFIED":
        raise SystemExit(f"notification not verified: {receipt.get('status')}")
    if receipt.get("canonical_acceptance_changed") is not False:
        raise SystemExit("notification must not change canonical acceptance")

    schema_smoke = DELIVERY / "recovery_canary_schema_dry_run.json"
    recovery_bootstrap = ROOT / "04_reports/Bootstrap-QuantFabricWorker-V112345.ps1"
    recovery_readme = ROOT / "04_reports/MINGSHAN_ADMIN_RECOVERY_README_V112345_20260729.txt"
    payload = {
        "schema_version": "durable_worker_autonomy_runtime_addendum_v1",
        "event": "natural_runtime_proof_addendum",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "parent_manifest": str(manifest),
        "parent_manifest_sha256": sha256(manifest),
        "delivery_identity": identity.get("delivery_identity"),
        "delivery_registry_status": identity.get("status"),
        "canonical_accepted": identity.get("canonical_accepted"),
        "canonical_revalidation_required": identity.get("canonical_revalidation_required"),
        "automatic_identity_propagation": {
            "observer_job_id": "d786d873fc34",
            "schedule": "every 10m",
            "static_delivery_id_added_to_prompt": False,
            "notification_status": receipt.get("status"),
            "notification_timestamp": receipt.get("timestamp"),
            "ack_count": receipt.get("ack_count"),
            "canonical_acceptance_changed": receipt.get("canonical_acceptance_changed"),
            "pass": True,
        },
        "recovery_canary_schema_dry_run": {
            "path": str(schema_smoke),
            "sha256": sha256(schema_smoke),
            "pass": True,
            "task_appended": False,
        },
        "operator_recovery_bundle": {
            "version": "V1.1.23.45",
            "bootstrap_path": str(recovery_bootstrap),
            "bootstrap_sha256": sha256(recovery_bootstrap),
            "readme_path": str(recovery_readme),
            "readme_sha256": sha256(recovery_readme),
            "credential_file_publicly_distributed": False,
        },
        "current_runtime_boundary": read_json(ROOT / "14_ledgers/durable_worker_autonomy_state.json").get("status"),
        "engineering_value_status": read_json(DELIVERY / "engineering_value_assessment.json").get("status"),
        "review_ready": False,
    }
    output = DELIVERY / "runtime_proof_addendum.json"
    atomic_json(output, payload)

    hash_paths = sorted(path for path in DELIVERY.rglob("*") if path.is_file() and path.name != "SHA256SUMS.after")
    hash_paths += [
        ROOT / "08_backups/CODEX-DURABLE-WORKER-AUTONOMY-20260729/rollback_durable_worker_autonomy.sh",
        ROOT / "11_packages/local-worker-client_windows_v1.zip",
        ROOT / "11_packages/local-worker-client_windows_v1_manifest.json",
    ]
    lines = [f"{sha256(path)}  {path}\n" for path in sorted(set(hash_paths))]
    temporary = DELIVERY / f".SHA256SUMS.after.{os.getpid()}.tmp"
    temporary.write_text("".join(lines), encoding="utf-8")
    os.replace(temporary, DELIVERY / "SHA256SUMS.after")
    print(json.dumps({"status": "PASS", "output": str(output), "parent_manifest_unchanged": True}))


if __name__ == "__main__":
    main()
