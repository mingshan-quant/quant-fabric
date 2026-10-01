#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Project Codex delivery manifests into an append-only canonical review registry.

This registry does not grant canonical acceptance.  It records exact manifest
identities, discovers new deliveries, and consumes only explicit structured
acceptance files.  Legacy prompt assertions are migrated as duplicate
suppression entries that remain marked for deterministic revalidation.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
ROOT_PACKAGE = ROOT / "00_root_seed" / "distributed_quant_self_operating_root_v7.txt"
SEED = ROOT / "09_configs" / "schemas" / "canonical_delivery_seed_20260723.json"
LEDGER = LEDGERS / "canonical_delivery_registry.jsonl"
STATE = LEDGERS / "canonical_delivery_registry_state.json"
REPORT = REPORTS / "canonical_delivery_registry_latest.json"
LOCK = LEDGERS / ".canonical_delivery_registry.lock"
SCHEMA_VERSION = "canonical_delivery_registry_v1"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_hash(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                try:
                    value = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise RuntimeError(
                        f"canonical_registry_jsonl_invalid path={path} line={line_number}: {exc}"
                    ) from exc
                if isinstance(value, dict):
                    rows.append(value)
    except OSError:
        pass
    return rows


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def root_sha256() -> str:
    return sha256_file(ROOT_PACKAGE) if ROOT_PACKAGE.exists() else "MISSING"


def manifest_id(path: Path, payload: dict[str, Any]) -> str:
    return str(
        payload.get("manifest_id")
        or payload.get("delivery_id")
        or path.stem
    )


def manifest_identity(path: Path) -> dict[str, Any]:
    payload = read_json(path)
    mid = manifest_id(path, payload)
    manifest_sha = sha256_file(path)
    root_sha = root_sha256()
    identity = stable_hash({
        "manifest_id": mid,
        "manifest_sha256": manifest_sha,
        "active_root_sha256": root_sha,
    })
    return {
        "delivery_id": mid,
        "manifest_path": str(path),
        "manifest_sha256": manifest_sha,
        "active_root_sha256": root_sha,
        "delivery_identity": identity,
    }


def manifest_paths() -> list[Path]:
    paths = {
        path.resolve()
        for pattern in ("**/*manifest*.json", "**/*MANIFEST*.json")
        for path in REPORTS.glob(pattern)
        if path.is_file()
    }
    return sorted(paths, key=lambda path: str(path))


def acceptance_paths() -> list[Path]:
    return sorted(
        {
            path.resolve()
            for pattern in ("**/*acceptance*.json", "**/*ACCEPTANCE*.json")
            for path in REPORTS.glob(pattern)
            if path.is_file()
        },
        key=lambda path: str(path),
    )


def accepted_marker(payload: dict[str, Any]) -> bool:
    accepted = {
        "ACCEPTED",
        "ACCEPTED_WITH_NOTES",
        "CANONICAL_ACCEPTED",
        "PASS_ACCEPTED",
    }
    return any(
        str(payload.get(key) or "").upper() in accepted
        for key in ("decision", "status", "canonical_status", "verdict")
    )


def append_event(event: dict[str, Any], *, known_ids: set[str]) -> bool:
    event = {
        "schema_version": SCHEMA_VERSION,
        "recorded_at": now_iso(),
        **event,
    }
    event["event_id"] = stable_hash({
        key: event.get(key)
        for key in (
            "event_type", "delivery_identity", "acceptance_evidence_sha256",
            "source", "status",
        )
    })
    if event["event_id"] in known_ids:
        return False
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    known_ids.add(event["event_id"])
    return True


def initialize(known_ids: set[str]) -> int:
    changed = 0
    for path in manifest_paths():
        identity = manifest_identity(path)
        changed += int(append_event({
            **identity,
            "event_type": "DISCOVERED_AT_MIGRATION_BASELINE",
            "status": "BASELINE_EXISTING_UNREVIEWED",
            "canonical_accepted": False,
            "suppress_duplicate": True,
            "canonical_revalidation_required": True,
            "source": "filesystem_baseline_20260723",
        }, known_ids=known_ids))
    seed = read_json(SEED)
    by_path = {str(path): path for path in manifest_paths()}
    for row in seed.get("legacy_deliveries") or []:
        path = by_path.get(str(Path(str(row.get("manifest_path") or "")).resolve()))
        if not path:
            continue
        identity = manifest_identity(path)
        changed += int(append_event({
            **identity,
            "event_type": "MIGRATED_LEGACY_ACCEPTANCE_ASSERTION",
            "status": "LEGACY_ACCEPTANCE_ASSERTION",
            "canonical_accepted": False,
            "suppress_duplicate": True,
            "canonical_revalidation_required": True,
            "aliases": sorted(set(row.get("aliases") or [])),
            "legacy_accepted_at": row.get("legacy_accepted_at"),
            "restore_contract": row.get("restore_contract") or {},
            "source": "legacy_hermes_prompt_migration",
        }, known_ids=known_ids))
    changed += int(append_event({
        "event_type": "REGISTRY_INITIALIZED",
        "delivery_identity": "registry",
        "status": "INITIALIZED",
        "canonical_accepted": False,
        "suppress_duplicate": True,
        "source": "canonical_delivery_registry_v1",
    }, known_ids=known_ids))
    return changed


def delivery_key(row: dict[str, Any]) -> str:
    path = str(row.get("manifest_path") or "")
    delivery_id = str(row.get("delivery_id") or "")
    return f"{path}|{delivery_id}" if path else str(row.get("delivery_identity") or "")


def mutable_snapshot_manifest(path: Path, payload: dict[str, Any]) -> bool:
    if payload.get("immutable_delivery_manifest") is True:
        return False
    stem = path.stem.lower()
    delivery_id = manifest_id(path, payload).lower()
    rollback_audit_snapshot = bool(
        str(payload.get("event") or "").lower() == "rollback_manifest"
        and str(payload.get("audit_report") or "").lower().endswith("_latest.json")
        and payload.get("production_files_overwritten") is False
    )
    return (
        stem.endswith("_latest")
        or delivery_id.endswith("_latest")
        or rollback_audit_snapshot
    )


def discover_new(known_ids: set[str], rows: list[dict[str, Any]]) -> int:
    changed = 0
    latest_by_key: dict[str, dict[str, Any]] = {}
    known_identities = {
        str(row.get("delivery_identity") or "")
        for row in rows
        if row.get("delivery_identity") not in {None, "", "registry"}
    }
    rows_by_identity = {
        str(row.get("delivery_identity") or ""): row
        for row in rows
        if row.get("delivery_identity") not in {None, "", "registry"}
    }
    for row in rows:
        key = delivery_key(row)
        if key:
            latest_by_key[key] = row
    for path in manifest_paths():
        payload = read_json(path)
        identity = manifest_identity(path)
        previous = latest_by_key.get(delivery_key(identity))
        mutable = mutable_snapshot_manifest(path, payload)
        declared_supersedes = str(payload.get("supersedes_delivery_identity") or "")
        if identity["delivery_identity"] in known_identities:
            existing = rows_by_identity.get(identity["delivery_identity"], {})
            if declared_supersedes and declared_supersedes not in known_identities:
                changed += int(append_event({
                    **identity,
                    "event_type": "SUPERSEDE_CONTRACT_REJECTED",
                    "status": "IDENTITY_MISMATCH",
                    "canonical_accepted": False,
                    "suppress_duplicate": False,
                    "canonical_revalidation_required": True,
                    "supersedes_delivery_identity": None,
                    "supersede_contract_errors": ["declared_supersedes_identity_not_found"],
                    "source": "filesystem_discovery",
                }, known_ids=known_ids))
            elif (
                declared_supersedes
                and existing.get("supersedes_delivery_identity") != declared_supersedes
            ):
                changed += int(append_event({
                    **identity,
                    "event_type": "DELIVERY_SUPERSEDE_LINK_CORRECTION",
                    "status": existing.get("status") or "NEW_UNREVIEWED",
                    "canonical_accepted": False,
                    "suppress_duplicate": False,
                    "canonical_revalidation_required": True,
                    "supersedes_delivery_identity": declared_supersedes,
                    "source": "filesystem_declared_supersede_contract",
                }, known_ids=known_ids))
            if (
                mutable
                and previous
                and previous.get("status")
                != "MUTABLE_SNAPSHOT_NOT_A_DELIVERY"
            ):
                changed += int(append_event({
                    **identity,
                    "event_type": "MUTABLE_SNAPSHOT_RECLASSIFIED",
                    "status": "MUTABLE_SNAPSHOT_NOT_A_DELIVERY",
                    "canonical_accepted": False,
                    "suppress_duplicate": True,
                    "canonical_revalidation_required": False,
                    "supersedes_delivery_identity": previous.get(
                        "delivery_identity"
                    ),
                    "source": "filesystem_discovery",
                }, known_ids=known_ids))
            continue
        event_type = "DISCOVERED_NEW_DELIVERY"
        status = "NEW_UNREVIEWED"
        suppress_duplicate = False
        if previous:
            if mutable:
                event_type = "MUTABLE_SNAPSHOT_REFRESH"
                status = "MUTABLE_SNAPSHOT_NOT_A_DELIVERY"
                suppress_duplicate = True
            else:
                event_type = "DELIVERY_MANIFEST_MUTATION"
        changed += int(append_event({
            **identity,
            "event_type": event_type,
            "status": status,
            "canonical_accepted": False,
            "suppress_duplicate": suppress_duplicate,
            "canonical_revalidation_required": True,
            "supersedes_delivery_identity": (
                previous.get("delivery_identity")
                if previous
                else declared_supersedes or None
            ),
            "source": "filesystem_discovery",
        }, known_ids=known_ids))
        known_identities.add(identity["delivery_identity"])
    return changed


def consume_acceptances(known_ids: set[str]) -> int:
    changed = 0
    for path in acceptance_paths():
        payload = read_json(path)
        if not accepted_marker(payload):
            continue
        if payload.get("schema_version") != "canonical_delivery_acceptance_v2":
            continue
        manifest_field = payload.get("manifest")
        manifest_object = manifest_field if isinstance(manifest_field, dict) else {}
        manifest_path = str(
            payload.get("manifest_path")
            or payload.get("source_manifest_path")
            or manifest_object.get("path")
            or (manifest_field if isinstance(manifest_field, str) else "")
            or ""
        )
        manifest = Path(manifest_path)
        if not manifest.is_file():
            continue
        identity = manifest_identity(manifest.resolve())
        manifest_payload = read_json(manifest)
        contract_errors = []
        for key in (
            "delivery_identity",
            "manifest_sha256",
            "active_root_sha256",
        ):
            if str(payload.get(key) or "") != str(identity.get(key) or ""):
                contract_errors.append(f"{key}_mismatch")
        for key in ("reviewed_by", "reviewed_at", "decision"):
            if not payload.get(key):
                contract_errors.append(f"{key}_missing")
        if manifest_payload.get("engineering_value_gate_required"):
            assessment_path = Path(str(payload.get("engineering_value_assessment_path") or ""))
            if not assessment_path.is_file():
                contract_errors.append("engineering_value_assessment_missing")
                assessment = {}
            else:
                assessment = read_json(assessment_path)
                expected_assessment_sha = str(payload.get("engineering_value_assessment_sha256") or "")
                if sha256_file(assessment_path) != expected_assessment_sha:
                    contract_errors.append("engineering_value_assessment_sha256_mismatch")
                if assessment.get("status") != "VALUE_PROVEN":
                    contract_errors.append("engineering_value_not_proven")
                if assessment.get("delivery_identity") != identity["delivery_identity"]:
                    contract_errors.append("engineering_value_delivery_identity_mismatch")
                if assessment.get("manifest_sha256") != identity["manifest_sha256"]:
                    contract_errors.append("engineering_value_manifest_sha256_mismatch")
        acceptance_sha = sha256_file(path)
        if contract_errors:
            changed += int(append_event({
                **identity,
                "event_type": "ACCEPTANCE_CONTRACT_REJECTED",
                "status": "IDENTITY_MISMATCH",
                "canonical_accepted": False,
                "suppress_duplicate": False,
                "canonical_revalidation_required": True,
                "acceptance_evidence_path": str(path),
                "acceptance_evidence_sha256": acceptance_sha,
                "acceptance_contract_errors": contract_errors,
                "source": "structured_canonical_acceptance_v2",
            }, known_ids=known_ids))
            continue
        changed += int(append_event({
            **identity,
            "event_type": "CANONICAL_ACCEPTED",
            "status": "CANONICAL_ACCEPTED",
            "canonical_accepted": True,
            "suppress_duplicate": True,
            "canonical_revalidation_required": False,
            "acceptance_evidence_path": str(path),
            "acceptance_evidence_sha256": acceptance_sha,
            "engineering_value_assessment_path": payload.get("engineering_value_assessment_path", ""),
            "engineering_value_assessment_sha256": payload.get("engineering_value_assessment_sha256", ""),
            "canonical_decision": next(
                (
                    str(payload.get(key) or "").upper()
                    for key in (
                        "decision", "status", "canonical_status", "verdict"
                    )
                    if payload.get(key)
                ),
                "ACCEPTED",
            ),
            "source": "structured_canonical_acceptance_v2",
        }, known_ids=known_ids))
    return changed


def acknowledge_notification(delivery_identity: str) -> bool:
    if not delivery_identity or delivery_identity == "registry":
        raise ValueError("delivery_identity_required")
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        rows = read_jsonl(LEDGER)
        known_ids = {str(row.get("event_id") or "") for row in rows}
        known_delivery_ids = {
            str(row.get("delivery_identity") or "")
            for row in rows
            if row.get("event_type") in {
                "DISCOVERED_NEW_DELIVERY",
                "DELIVERY_MANIFEST_MUTATION",
            }
        }
        if delivery_identity not in known_delivery_ids:
            raise ValueError("unknown_delivery_identity")
        return append_event({
            "event_type": "DELIVERY_NOTIFICATION_ACK",
            "delivery_identity": delivery_identity,
            "status": "NOTIFIED",
            "canonical_accepted": False,
            "suppress_duplicate": True,
            "canonical_revalidation_required": True,
            "source": "hermes_delivery_observer_ack",
        }, known_ids=known_ids)


def project(rows: list[dict[str, Any]], changed: int) -> dict[str, Any]:
    latest: dict[str, dict[str, Any]] = {}
    initialized = False
    notified_identities: set[str] = set()
    acceptance_contract_violations: list[dict[str, Any]] = []
    for row in rows:
        if row.get("event_type") == "REGISTRY_INITIALIZED":
            initialized = True
            continue
        if row.get("event_type") == "DELIVERY_NOTIFICATION_ACK":
            notified_identities.add(str(row.get("delivery_identity") or ""))
            continue
        if row.get("event_type") == "ACCEPTANCE_CONTRACT_REJECTED":
            acceptance_contract_violations.append(row)
        key = delivery_key(row)
        if key:
            latest[key] = row
    accepted = [row for row in latest.values() if row.get("canonical_accepted")]
    legacy = [
        row for row in latest.values()
        if row.get("status") == "LEGACY_ACCEPTANCE_ASSERTION"
    ]
    new = [
        row for row in latest.values()
        if row.get("status") in {"NEW_UNREVIEWED", "IDENTITY_MISMATCH"}
    ]
    pending_notifications = [
        row for row in new
        if str(row.get("delivery_identity") or "") not in notified_identities
    ]
    mutable = [
        row for row in latest.values()
        if row.get("status") == "MUTABLE_SNAPSHOT_NOT_A_DELIVERY"
    ]
    current = sorted(latest.values(), key=lambda row: (
        str(row.get("delivery_id") or ""), str(row.get("delivery_identity") or "")
    ))
    core = {
        "schema_version": SCHEMA_VERSION,
        "event": "canonical_delivery_registry_state",
        "initialized": initialized,
        "active_root_sha256": root_sha256(),
        "ledger_path": str(LEDGER),
        "delivery_count": len(current),
        "canonical_accepted_count": len(accepted),
        "legacy_assertion_count": len(legacy),
        "new_unreviewed_count": len(new),
        "pending_notification_count": len(pending_notifications),
        "mutable_snapshot_count": len(mutable),
        "canonical_accepted": accepted,
        "legacy_duplicate_suppression_pending_revalidation": legacy,
        "new_unreviewed": new,
        "pending_notifications": pending_notifications,
        "notified_delivery_identities": sorted(notified_identities),
        "acceptance_contract_violation_count": len(
            acceptance_contract_violations
        ),
        "acceptance_contract_violations": acceptance_contract_violations[-20:],
        "mutable_snapshots_not_deliveries": mutable,
        "deliveries": current,
        "changed_this_refresh": changed,
        "hard_gate_authority": "none",
    }
    core["state_fingerprint"] = stable_hash(core)
    return {**core, "generated_at": now_iso()}


def refresh(*, initialize_registry: bool = False) -> dict[str, Any]:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        rows = read_jsonl(LEDGER)
        known_ids = {str(row.get("event_id") or "") for row in rows}
        initialized = any(row.get("event_type") == "REGISTRY_INITIALIZED" for row in rows)
        changed = 0
        if initialize_registry and not initialized:
            changed += initialize(known_ids)
            rows = read_jsonl(LEDGER)
        if initialized or initialize_registry:
            changed += discover_new(known_ids, rows)
            changed += consume_acceptances(known_ids)
        rows = read_jsonl(LEDGER)
        state = project(rows, changed)
        atomic_json(STATE, state)
        atomic_json(REPORT, state)
        return state


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--initialize", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--ack-notification")
    args = parser.parse_args()
    if args.ack_notification:
        acknowledge_notification(args.ack_notification)
    state = refresh(initialize_registry=args.initialize)
    print(json.dumps(state, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
