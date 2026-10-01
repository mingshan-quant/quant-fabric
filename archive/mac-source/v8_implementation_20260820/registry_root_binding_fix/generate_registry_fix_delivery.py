#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from active_root_contract import load_active_root


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
BASE = ROOT / "08_backups/v8_registry_root_binding_fix_20260820T062300Z"
DELIVERY_ID = "codex-v8-registry-root-binding-fix-20260820"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fact(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"path": str(path), "exists": False}
    return {
        "path": str(path),
        "exists": True,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def main() -> int:
    now = datetime.now(timezone.utc).isoformat()
    active = load_active_root(ROOT)
    state_path = ROOT / "14_ledgers/canonical_delivery_registry_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    ledger_path = ROOT / "14_ledgers/canonical_delivery_registry.jsonl"
    rows = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines()]
    correction_count = sum(
        row.get("event_type") == "ACTIVE_ROOT_REBIND_ARTIFACT_CORRECTION"
        for row in rows
    )
    level = json.loads((ROOT / "14_ledgers/level_gate_v2.json").read_text(encoding="utf-8"))
    services = subprocess.check_output(
        [
            "systemctl",
            "is-active",
            "cloud-hub-api.service",
            "cloud-hub-api-tls.service",
            "quant-fabric-self-operating-daemon.service",
            "hermes-gateway-cloud-hub.service",
            "crond.service",
        ],
        text=True,
    ).splitlines()
    counts = {
        key: state.get(key)
        for key in (
            "delivery_count",
            "canonical_accepted_count",
            "new_unreviewed_count",
            "legacy_assertion_count",
            "mutable_snapshot_count",
            "changed_this_refresh",
        )
    }
    p0 = {
        "schema_version": "v8-registry-fix-p0-v1",
        "fact_cutoff_utc": now,
        "active_root": {key: active[key] for key in ("version", "revision", "path", "sha256", "pointer_sha256")},
        "runtime_code": fact(ROOT / "10_scripts/canonical_delivery_registry.py"),
        "registry_ledger": fact(ledger_path),
        "registry_state": fact(state_path),
        "registry_counts": counts,
        "root_binding_correction_count": correction_count,
        "v8_delivery_accepted": any(
            row.get("delivery_identity")
            == "ba8eb29ef5679c3622c6ab2a04a991501ec88af40bced945d069c6069cccffe0"
            for row in state.get("canonical_accepted") or []
        ),
        "services": services,
        "hard_gates": {
            key: level.get(key)
            for key in (
                "current_level",
                "verified_positive",
                "forward_candidate",
                "live_small_readiness",
            )
        },
    }
    p1 = {
        "schema_version": "v8-registry-fix-p1-v1",
        "fact_cutoff_utc": now,
        "classification_invariant": "manifest content identity is bound to declared or first-recorded root, never the current unrelated root",
        "before_v8_activation": {
            "delivery_count": 68,
            "canonical_accepted_count": 4,
            "new_unreviewed_count": 12,
            "legacy_assertion_count": 3,
            "mutable_snapshot_count": 2,
        },
        "bug_after_v8_activation": {
            "delivery_count": 69,
            "canonical_accepted_count": 1,
            "new_unreviewed_count": 65,
            "legacy_assertion_count": 0,
            "mutable_snapshot_count": 2,
        },
        "corrected_current": counts,
        "append_only_semantics": {
            "correction_events": correction_count,
            "historical_rows_deleted_or_rewritten": 0,
            "projection_second_refresh_changed": counts["changed_this_refresh"],
        },
        "current_v8_delivery": {
            "delivery_identity": "ba8eb29ef5679c3622c6ab2a04a991501ec88af40bced945d069c6069cccffe0",
            "canonical_accepted": p0["v8_delivery_accepted"],
        },
        "trading_axis_changed": False,
    }
    p2 = {
        "schema_version": "v8-registry-fix-p2-v1",
        "fact_cutoff_utc": now,
        "preimage": fact(BASE / "preimage/canonical_delivery_registry.py"),
        "dry_run": fact(BASE / "DRY_RUN.json"),
        "dry_run_corrections": [
            fact(BASE / "DRY_RUN_CORRECTION_1.json"),
            fact(BASE / "DRY_RUN_CORRECTION_2.json"),
        ],
        "tests": fact(BASE / "tests_retry2.txt"),
        "first_refresh": fact(BASE / "first_refresh_retry2.json"),
        "idempotent_second_refresh": fact(BASE / "second_refresh_retry2.json"),
        "postimage_sums": fact(BASE / "POSTIMAGE_SHA256SUMS_RETRY2"),
        "rollback": fact(BASE / "rollback_registry_root_binding_fix_retry2.sh"),
        "failed_attempts": [
            {
                "attempt": 1,
                "result": "AUTO_ROLLED_BACK",
                "reason": "expected 12, observed one declared-root classification discrepancy",
            },
            {
                "attempt": 2,
                "result": "AUTO_ROLLED_BACK",
                "reason": "existing declared-root identity still carried mutation status",
            },
        ],
        "successful_attempt": {
            "attempt": 3,
            "result": "PASS",
            "runtime_code_sha256": p0["runtime_code"]["sha256"],
            "append_only_ledger_preserved": True,
        },
    }
    p0_path = REPORTS / "v8_registry_root_binding_fix_p0_20260820.json"
    p1_path = REPORTS / "v8_registry_root_binding_fix_p1_20260820.json"
    p2_path = REPORTS / "v8_registry_root_binding_fix_p2_20260820.json"
    atomic_json(p0_path, p0)
    atomic_json(p1_path, p1)
    atomic_json(p2_path, p2)
    manifest = {
        "schema_version": "v8-registry-root-binding-fix-manifest-v1",
        "manifest_id": DELIVERY_ID,
        "immutable_delivery_manifest": True,
        "generated_at": now,
        "status": "DELIVERED_FOR_HUB_INDEPENDENT_ACCEPTANCE",
        "engineering_value_gate_required": True,
        "active_root": fact(Path(active["path"])),
        "modified_file": {
            "preimage": p2["preimage"],
            "current": p0["runtime_code"],
        },
        "p0": fact(p0_path),
        "p1": fact(p1_path),
        "p2": fact(p2_path),
        "governance": {
            "dry_run": p2["dry_run"],
            "dry_run_corrections": p2["dry_run_corrections"],
            "rollback": p2["rollback"],
            "tests": p2["tests"],
            "postimage_sums": p2["postimage_sums"],
        },
        "runtime_proof": {
            "registry_counts": counts,
            "correction_count": correction_count,
            "idempotent_second_refresh": counts["changed_this_refresh"] == 0,
            "v8_delivery_accepted": p0["v8_delivery_accepted"],
        },
        "trading_boundary": p0["hard_gates"],
        "canonical_acceptance": "PENDING_HUB_INDEPENDENT_SIGNED_REVIEW",
    }
    manifest_path = REPORTS / "v8_registry_root_binding_fix_manifest_20260820.json"
    atomic_json(manifest_path, manifest)
    print(
        json.dumps(
            {
                "status": "V8_REGISTRY_FIX_DELIVERY_WRITTEN",
                "p0": fact(p0_path),
                "p1": fact(p1_path),
                "p2": fact(p2_path),
                "manifest": fact(manifest_path),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
