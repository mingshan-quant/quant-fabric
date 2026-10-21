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
import hmac
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from active_root_contract import load_active_root


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
REPORTS = ROOT / "04_reports"
HUB_ACCEPTANCE_DIR = ROOT / "15_hub_acceptance"
LEDGERS = ROOT / "14_ledgers"
SEED = ROOT / "09_configs" / "schemas" / "canonical_delivery_seed_20260723.json"
LEDGER = LEDGERS / "canonical_delivery_registry.jsonl"
STATE = LEDGERS / "canonical_delivery_registry_state.json"
REPORT = REPORTS / "canonical_delivery_registry_latest.json"
LOCK = LEDGERS / ".canonical_delivery_registry.lock"
SCHEMA_VERSION = "canonical_delivery_registry_v1"
ACCEPTANCE_SCHEMA_VERSION = "canonical_delivery_acceptance_v3"
ACCEPTANCE_SIGNING_KEY_ENV = "QF_HUB_ACCEPTANCE_SIGNING_KEY"
ACCEPTANCE_SIGNING_KEY_FILE = ROOT / "09_configs" / "canonical_delivery_acceptance.key"
ACCEPTANCE_SNAPSHOT_DIR = HUB_ACCEPTANCE_DIR / "review_snapshots"
V9_R2_COMPATIBILITY_CONTRACT = ROOT / "09_configs" / "v9_r2_compatibility_contract.json"
ACCEPTANCE_REVIEWER_ALLOWLIST = frozenset({
    "cloud-hub-01 / Hermes",
    "cloud-hub-01/Hermes",
})
ACCEPTANCE_REQUIRED_FIELDS = frozenset({
    "schema_version",
    "decision",
    "delivery_id",
    "delivery_identity",
    "manifest_path",
    "manifest_sha256",
    "active_root_sha256",
    "p0_snapshot_sha256",
    "p0_snapshot_path",
    "p1_snapshot_sha256",
    "p1_snapshot_path",
    "p2_snapshot_sha256",
    "p2_snapshot_path",
    "reviewed_at",
    "reviewed_by",
    "signature_algorithm",
    "signature",
})
ACCEPTANCE_OPTIONAL_FIELDS = frozenset({
    "engineering_value_assessment_path",
    "engineering_value_assessment_sha256",
    "criteria_path",
    "criteria_sha256",
    "judge_runtime_attestation_path",
    "judge_runtime_attestation_sha256",
    "judge_runtime_mutated_after_criteria_freeze",
    "review_independence_state",
    "notes",
    "review_id",
})
ACCEPTANCE_PROJECTION_FIELDS = (
    "acceptance_evidence_path",
    "acceptance_evidence_sha256",
    "engineering_value_assessment_path",
    "engineering_value_assessment_sha256",
    "canonical_decision",
    "reviewed_at",
    "reviewed_by",
    "p0_snapshot_sha256",
    "p1_snapshot_sha256",
    "p2_snapshot_sha256",
)
MUTABLE_SNAPSHOT_VOLATILE_FIELDS = frozenset({
    "generated_at",
    "last_seen_at",
    "observed_at",
    "recorded_at",
    "refreshed_at",
    "run_at",
    "state_fingerprint",
    "timestamp",
    "updated_at",
})

CURRENT_DELIVERY_TASK_ID = "CODEX_HUB_RESILIENT_EVIDENCE_FLOW_20260905"
PACKAGE_MANIFEST_SCHEMA = "quant_fabric_worker_package_manifest_v2"
HISTORICAL_ATTACHMENT_MARKERS = frozenset({
    "preimage", "preimages", "stage", "staging", "rollback", "backups",
})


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
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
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
    return load_active_root(ROOT)["sha256"]


def manifest_id(path: Path, payload: dict[str, Any]) -> str:
    return str(
        payload.get("manifest_id")
        or payload.get("delivery_id")
        or path.stem
    )


def declared_root_sha256(payload: dict[str, Any]) -> str:
    candidates: list[Any] = [
        payload.get("active_root_sha256"),
        payload.get("root_sha256"),
    ]
    for key in ("active_root", "root", "root_package", "canonical_root"):
        value = payload.get(key)
        if isinstance(value, dict):
            candidates.extend((value.get("sha256"), value.get("root_sha256")))
    return next((str(value) for value in candidates if valid_sha256(value)), "")


def prior_root_binding(
    path: Path,
    delivery_id: str,
    manifest_sha: str,
    rows: list[dict[str, Any]],
) -> str:
    key = f"{path.resolve()}|{delivery_id}"
    matches = [
        row
        for row in rows
        if delivery_key(row) == key
        and str(row.get("manifest_sha256") or "") == manifest_sha
        and valid_sha256(row.get("active_root_sha256"))
    ]
    accepted = [row for row in matches if row.get("canonical_accepted") is True]
    selected = accepted[-1] if accepted else (matches[0] if matches else {})
    return str(selected.get("active_root_sha256") or "")


def manifest_identity(
    path: Path,
    *,
    rows: list[dict[str, Any]] | None = None,
    root_binding: str = "",
) -> dict[str, Any]:
    payload = read_json(path)
    mid = manifest_id(path, payload)
    manifest_sha = sha256_file(path)
    root_sha = str(root_binding or "")
    if not valid_sha256(root_sha):
        root_sha = declared_root_sha256(payload)
    if not root_sha and rows:
        root_sha = prior_root_binding(path, mid, manifest_sha, rows)
    if not root_sha:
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
        if path.is_file() and not path.name.startswith("._")
    }
    return sorted(paths, key=lambda path: str(path))


def manifest_role(path: Path, payload: dict[str, Any]) -> str:
    """Classify a discovered manifest without treating every JSON as a delivery.

    The registry remains append-only.  This role only controls discovery and
    notification semantics; it never grants acceptance or deletes history.
    Explicit role metadata wins, then immutable package/attachment structure,
    and finally the known current delivery path.  Unrecognised top-level
    manifests remain historical deliveries requiring revalidation.
    """
    explicit = str(payload.get("registry_role") or "").strip().upper()
    if explicit in {
        "CURRENT_FROZEN_DELIVERY",
        "HISTORICAL_FROZEN_DELIVERY",
        "HISTORICAL_ATTACHMENT",
        "PACKAGE_MANIFEST_DEPENDENCY",
    }:
        return explicit
    if payload.get("schema_version") == PACKAGE_MANIFEST_SCHEMA:
        return "PACKAGE_MANIFEST_DEPENDENCY"
    lower_name = path.name.lower()
    lower_parts = {part.lower() for part in path.parts}
    if (
        any(marker in lower_parts for marker in HISTORICAL_ATTACHMENT_MARKERS)
        or "draft_pre_freeze" in lower_name
        or "pre_rollback_verify" in lower_name
        or lower_name.startswith("preimage")
    ):
        return "HISTORICAL_ATTACHMENT"
    if (
        CURRENT_DELIVERY_TASK_ID in lower_parts
        and lower_name in {"delivery_manifest.json", "r1_delivery_manifest.json"}
    ):
        return "CURRENT_FROZEN_DELIVERY"
    if str(payload.get("task_id") or "") == CURRENT_DELIVERY_TASK_ID:
        return "CURRENT_FROZEN_DELIVERY"
    return "HISTORICAL_FROZEN_DELIVERY"


def role_policy(role: str) -> dict[str, Any]:
    if role == "CURRENT_FROZEN_DELIVERY":
        return {
            "status": "NEW_UNREVIEWED",
            "canonical_revalidation_required": True,
            "suppress_duplicate": False,
        }
    if role == "HISTORICAL_FROZEN_DELIVERY":
        return {
            "status": "HISTORICAL_FROZEN_DELIVERY",
            "canonical_revalidation_required": True,
            "suppress_duplicate": True,
        }
    return {
        "status": role,
        "canonical_revalidation_required": False,
        "suppress_duplicate": True,
    }


def acceptance_paths() -> list[Path]:
    if not HUB_ACCEPTANCE_DIR.is_dir():
        return []
    return sorted(
        (
            path.resolve()
            for path in HUB_ACCEPTANCE_DIR.glob("*.json")
            if path.is_file() and path_is_within(path, HUB_ACCEPTANCE_DIR)
        ),
        key=lambda path: str(path),
    )


def acceptance_already_consumed(
    payload: dict[str, Any], acceptance_sha: str, rows: list[dict[str, Any]]
) -> bool:
    """Keep a signed acceptance bound to the delivery identity it reviewed."""
    return any(
        row.get("event_type") == "CANONICAL_ACCEPTED"
        and row.get("canonical_accepted") is True
        and str(row.get("acceptance_evidence_sha256") or "") == acceptance_sha
        and str(row.get("delivery_identity") or "")
        == str(payload.get("delivery_identity") or "")
        for row in rows
    )


def acceptance_projection_fields(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: row[key]
        for key in ACCEPTANCE_PROJECTION_FIELDS
        if key in row
    }


def stale_acceptance_rejection(
    identity: dict[str, Any], rows: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Find a rejection caused only by replaying an old acceptance on a successor."""
    accepted_bindings = {
        (
            str(row.get("acceptance_evidence_sha256") or ""),
            str(row.get("delivery_identity") or ""),
        )
        for row in rows
        if row.get("event_type") == "CANONICAL_ACCEPTED"
        and row.get("canonical_accepted") is True
    }
    allowed_errors = {"delivery_identity_mismatch", "manifest_sha256_mismatch"}
    candidates = [
        row
        for row in rows
        if row.get("event_type") == "ACCEPTANCE_CONTRACT_REJECTED"
        and str(row.get("delivery_identity") or "")
        == str(identity.get("delivery_identity") or "")
        and set(row.get("acceptance_contract_errors") or [])
        and set(row.get("acceptance_contract_errors") or []).issubset(allowed_errors)
        and any(
            sha == str(row.get("acceptance_evidence_sha256") or "")
            and accepted_identity != str(identity.get("delivery_identity") or "")
            for sha, accepted_identity in accepted_bindings
        )
    ]
    return candidates[-1] if candidates else None


def path_is_within(path: Path, directory: Path) -> bool:
    try:
        path.resolve().relative_to(directory.resolve())
    except (OSError, ValueError):
        return False
    return True


def valid_sha256(value: Any) -> bool:
    text = str(value or "")
    return len(text) == 64 and text == text.lower() and all(
        character in "0123456789abcdef" for character in text
    )


def valid_utc_timestamp(value: Any) -> bool:
    text = str(value or "")
    if not text:
        return False
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def acceptance_signing_payload(payload: dict[str, Any]) -> bytes:
    unsigned = {key: value for key, value in payload.items() if key != "signature"}
    return json.dumps(
        unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def expected_acceptance_signature(payload: dict[str, Any]) -> str | None:
    signing_key = str(os.environ.get(ACCEPTANCE_SIGNING_KEY_ENV) or "").strip()
    if not signing_key:
        try:
            signing_key = ACCEPTANCE_SIGNING_KEY_FILE.read_text(
                encoding="utf-8"
            ).strip()
        except OSError:
            signing_key = ""
    if len(signing_key) < 64:
        return None
    return hmac.new(
        signing_key.encode("utf-8"),
        acceptance_signing_payload(payload),
        hashlib.sha256,
    ).hexdigest()


def acceptance_contract_errors(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    keys = set(payload)
    for field in sorted(ACCEPTANCE_REQUIRED_FIELDS - keys):
        errors.append(f"{field}_missing")
    for field in sorted(keys - ACCEPTANCE_REQUIRED_FIELDS - ACCEPTANCE_OPTIONAL_FIELDS):
        errors.append(f"unexpected_field:{field}")
    for field in sorted(ACCEPTANCE_REQUIRED_FIELDS & keys):
        if not isinstance(payload.get(field), str):
            errors.append(f"{field}_type_invalid")
    for field in sorted((ACCEPTANCE_OPTIONAL_FIELDS & keys) - {
        "notes", "judge_runtime_mutated_after_criteria_freeze",
    }):
        if not isinstance(payload.get(field), str):
            errors.append(f"{field}_type_invalid")
    if "judge_runtime_mutated_after_criteria_freeze" in payload and not isinstance(
        payload.get("judge_runtime_mutated_after_criteria_freeze"), bool
    ):
        errors.append("judge_runtime_mutated_after_criteria_freeze_type_invalid")
    notes = payload.get("notes")
    if notes is not None and not (
        isinstance(notes, str)
        or (
            isinstance(notes, list)
            and all(isinstance(note, str) for note in notes)
        )
    ):
        errors.append("notes_type_invalid")
    if payload.get("schema_version") != ACCEPTANCE_SCHEMA_VERSION:
        errors.append("schema_version_invalid")
    if str(payload.get("decision") or "") not in {"ACCEPTED", "ACCEPTED_WITH_NOTES"}:
        errors.append("decision_invalid")
    if str(payload.get("reviewed_by") or "") not in ACCEPTANCE_REVIEWER_ALLOWLIST:
        errors.append("reviewed_by_not_allowed")
    if not valid_utc_timestamp(payload.get("reviewed_at")):
        errors.append("reviewed_at_invalid")
    for field in (
        "delivery_identity",
        "manifest_sha256",
        "active_root_sha256",
        "p0_snapshot_sha256",
        "p1_snapshot_sha256",
        "p2_snapshot_sha256",
    ):
        if not valid_sha256(payload.get(field)):
            errors.append(f"{field}_invalid")
    if not str(payload.get("delivery_id") or ""):
        errors.append("delivery_id_empty")
    manifest_path = Path(str(payload.get("manifest_path") or ""))
    if not manifest_path.is_absolute():
        errors.append("manifest_path_not_absolute")
    elif not path_is_within(manifest_path, REPORTS):
        errors.append("manifest_path_outside_reports")
    if payload.get("signature_algorithm") != "HMAC-SHA256":
        errors.append("signature_algorithm_invalid")
    if not valid_sha256(payload.get("signature")):
        errors.append("signature_invalid")
    for layer in ("p0", "p1", "p2"):
        snapshot_path = Path(str(payload.get(f"{layer}_snapshot_path") or ""))
        expected_sha = str(payload.get(f"{layer}_snapshot_sha256") or "")
        if not snapshot_path.is_absolute():
            errors.append(f"{layer}_snapshot_path_not_absolute")
        elif not path_is_within(snapshot_path, ACCEPTANCE_SNAPSHOT_DIR):
            errors.append(f"{layer}_snapshot_path_outside_authority_dir")
        elif not snapshot_path.is_file():
            errors.append(f"{layer}_snapshot_missing")
        elif valid_sha256(expected_sha) and sha256_file(snapshot_path) != expected_sha:
            errors.append(f"{layer}_snapshot_sha256_mismatch")
    expected_signature = expected_acceptance_signature(payload)
    if expected_signature is None:
        errors.append("acceptance_signing_key_missing")
    elif valid_sha256(payload.get("signature")) and not hmac.compare_digest(
        str(payload["signature"]), expected_signature
    ):
        errors.append("signature_mismatch")
    assessment_path = str(payload.get("engineering_value_assessment_path") or "")
    assessment_sha = str(payload.get("engineering_value_assessment_sha256") or "")
    if bool(assessment_path) != bool(assessment_sha):
        errors.append("engineering_value_assessment_contract_incomplete")
    elif assessment_sha and not valid_sha256(assessment_sha):
        errors.append("engineering_value_assessment_sha256_invalid")
    return sorted(set(errors))


def v9_r2_review_control_errors(
    payload: dict[str, Any], manifest_payload: dict[str, Any], identity: dict[str, Any]
) -> list[str]:
    """Validate V9-R2's frozen-criteria contract without claiming V10 trust."""
    import deterministic_delegation_review as forward
    if forward.selected(manifest_payload):
        return forward.acceptance_errors(ROOT,payload,manifest_payload,identity)
    if manifest_payload.get("frozen_review_criteria_required") is not True:
        return []
    errors: list[str] = []
    contract = read_json(V9_R2_COMPATIBILITY_CONTRACT)
    policy = contract.get("acceptance_review") or {}
    if contract.get("active_root", {}).get("sha256") != identity.get("active_root_sha256"):
        errors.append("v9_r2_contract_root_mismatch")
    if policy.get("frozen_criteria_required") is not True:
        errors.append("v9_r2_frozen_criteria_policy_missing")
    criteria = Path(str(payload.get("criteria_path") or ""))
    criteria_sha = str(payload.get("criteria_sha256") or "")
    if not criteria.is_absolute() or not path_is_within(criteria, REPORTS) or not criteria.is_file():
        errors.append("v9_r2_criteria_missing")
    elif not valid_sha256(criteria_sha) or sha256_file(criteria) != criteria_sha:
        errors.append("v9_r2_criteria_sha256_mismatch")
    else:
        criteria_payload = read_json(criteria)
        if criteria_sha != str(policy.get("criteria_sha256") or ""):
            errors.append("v9_r2_criteria_not_preregistered")
        if criteria_payload.get("criteria_id") != policy.get("criteria_id"):
            errors.append("v9_r2_criteria_id_mismatch")
        if criteria_payload.get("active_root_sha256") != identity.get("active_root_sha256"):
            errors.append("v9_r2_criteria_root_mismatch")
    attestation = Path(str(payload.get("judge_runtime_attestation_path") or ""))
    attestation_sha = str(payload.get("judge_runtime_attestation_sha256") or "")
    if not attestation.is_absolute() or not path_is_within(attestation, REPORTS) or not attestation.is_file():
        errors.append("v9_r2_judge_runtime_attestation_missing")
    elif not valid_sha256(attestation_sha) or sha256_file(attestation) != attestation_sha:
        errors.append("v9_r2_judge_runtime_attestation_sha256_mismatch")
    else:
        attestation_payload = read_json(attestation)
        if attestation_payload.get("active_root_sha256") != identity.get("active_root_sha256"):
            errors.append("v9_r2_judge_runtime_attestation_root_mismatch")
        if (
            attestation_payload.get("judge_runtime_mutated_after_criteria_freeze")
            is not payload.get("judge_runtime_mutated_after_criteria_freeze")
        ):
            errors.append("v9_r2_judge_runtime_mutation_visibility_mismatch")
    if not str(payload.get("review_independence_state") or "").startswith("V9_"):
        errors.append("v9_r2_review_independence_state_missing")
    return errors


def semantic_snapshot_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: semantic_snapshot_value(item)
            for key, item in sorted(value.items())
            if key not in MUTABLE_SNAPSHOT_VOLATILE_FIELDS
        }
    if isinstance(value, list):
        return [semantic_snapshot_value(item) for item in value]
    return value


def mutable_snapshot_semantic_hash(payload: dict[str, Any]) -> str:
    return stable_hash(semantic_snapshot_value(payload))


def append_event(event: dict[str, Any], *, known_ids: set[str], commit_check=None) -> bool:
    event = {
        "schema_version": SCHEMA_VERSION,
        "recorded_at": now_iso(),
        **event,
    }
    identity_keys = (
        "event_type", "delivery_identity", "acceptance_evidence_sha256",
        "semantic_hash", "source", "status",
    )
    if event.get("event_type") == "MUTABLE_SNAPSHOT_REFRESH":
        # A mutable snapshot is re-observed on every refresh. Its delivery_identity is
        # derived from the file bytes, so a routine rewrite changes the identity and
        # would append a no-op row on every refresh (unbounded ledger growth: 86% of
        # the ledger was such rows). Dedupe on the volatile-stripped semantic value
        # plus the manifest path instead, so the row is written once per real change.
        identity_keys = (
            "event_type", "semantic_hash", "source", "status", "manifest_path",
        )
    event["event_id"] = stable_hash({
        key: event.get(key) for key in identity_keys
    })
    if event["event_id"] in known_ids:
        return False
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n"
    with LEDGER.open("a", encoding="utf-8") as handle:
        if commit_check is not None:
            commit_check()
        handle.write(serialized)
        handle.flush()
        os.fsync(handle.fileno())
    known_ids.add(event["event_id"])
    return True


def initialize(known_ids: set[str]) -> int:
    changed = 0
    for path in manifest_paths():
        payload = read_json(path)
        identity = manifest_identity(path)
        mutable = mutable_snapshot_manifest(path, payload)
        changed += int(append_event({
            **identity,
            "event_type": (
                "MUTABLE_SNAPSHOT_BASELINE"
                if mutable else "DISCOVERED_AT_MIGRATION_BASELINE"
            ),
            "status": (
                "MUTABLE_SNAPSHOT_NOT_A_DELIVERY"
                if mutable else "BASELINE_EXISTING_UNREVIEWED"
            ),
            "canonical_accepted": False,
            "suppress_duplicate": True,
            "canonical_revalidation_required": not mutable,
            "semantic_hash": (
                mutable_snapshot_semantic_hash(payload) if mutable else None
            ),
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
    rows_by_identity: dict[str, dict[str, Any]] = {}
    for row in rows:
        identity = str(row.get("delivery_identity") or "")
        if identity not in {"", "registry"} and row.get("event_type") != "DELIVERY_NOTIFICATION_ACK":
            rows_by_identity[identity] = row
    for row in rows:
        key = delivery_key(row)
        if key:
            latest_by_key[key] = row
    for path in manifest_paths():
        payload = read_json(path)
        identity = manifest_identity(path, rows=rows)
        role = manifest_role(path, payload)
        policy = role_policy(role)
        previous = latest_by_key.get(delivery_key(identity))
        mutable = mutable_snapshot_manifest(path, payload)
        semantic_hash = (
            mutable_snapshot_semantic_hash(payload) if mutable else None
        )
        if role != "CURRENT_FROZEN_DELIVERY":
            if previous is None:
                changed += int(append_event({
                    **identity,
                    "event_type": "HISTORICAL_MANIFEST_DISCOVERED",
                    "status": policy["status"],
                    "registry_role": role,
                    "canonical_accepted": False,
                    "suppress_duplicate": policy["suppress_duplicate"],
                    "canonical_revalidation_required": policy[
                        "canonical_revalidation_required"
                    ],
                    "semantic_hash": semantic_hash,
                    "source": "filesystem_discovery_role_classifier",
                }, known_ids=known_ids))
            elif (
                previous.get("status") != policy["status"]
                or previous.get("registry_role") != role
                or previous.get("suppress_duplicate")
                != policy["suppress_duplicate"]
            ):
                changed += int(append_event({
                    **identity,
                    "event_type": "DELIVERY_ROLE_RECLASSIFIED",
                    "status": policy["status"],
                    "registry_role": role,
                    "canonical_accepted": False,
                    "suppress_duplicate": policy["suppress_duplicate"],
                    "canonical_revalidation_required": policy[
                        "canonical_revalidation_required"
                    ],
                    "semantic_hash": semantic_hash,
                    "supersedes_delivery_identity": previous.get(
                        "delivery_identity"
                    ),
                    "role_reclassification": {
                        "from_status": previous.get("status"),
                        "from_role": previous.get("registry_role"),
                        "reason": "manifest role is not a current frozen delivery",
                    },
                    "source": "filesystem_discovery_role_classifier",
                }, known_ids=known_ids))
            continue
        if previous and (
            previous.get("status") in {
                "HISTORICAL_FROZEN_DELIVERY",
                "HISTORICAL_ATTACHMENT",
                "PACKAGE_MANIFEST_DEPENDENCY",
            }
            or (
                previous.get("registry_role") not in {None, ""}
                and previous.get("registry_role") != role
            )
        ):
            changed += int(append_event({
                **identity,
                "event_type": "DELIVERY_ROLE_RECLASSIFIED",
                "status": "NEW_UNREVIEWED",
                "registry_role": role,
                "canonical_accepted": False,
                "suppress_duplicate": False,
                "canonical_revalidation_required": True,
                "semantic_hash": semantic_hash,
                "supersedes_delivery_identity": previous.get(
                    "delivery_identity"
                ),
                "role_reclassification": {
                    "from_status": previous.get("status"),
                    "from_role": previous.get("registry_role"),
                    "reason": "manifest moved into current frozen delivery surface",
                },
                "source": "filesystem_discovery_role_classifier",
            }, known_ids=known_ids))
            continue
        declared_supersedes = str(payload.get("supersedes_delivery_identity") or "")
        same_content_history = [
            row
            for row in rows
            if delivery_key(row) == delivery_key(identity)
            and str(row.get("manifest_sha256") or "")
            == identity["manifest_sha256"]
            and row.get("event_type") != "DELIVERY_NOTIFICATION_ACK"
        ]
        accepted_history = [
            row
            for row in same_content_history
            if row.get("delivery_identity") == identity["delivery_identity"]
            and row.get("canonical_accepted") is True
            and valid_sha256(row.get("acceptance_evidence_sha256"))
        ]
        if (
            accepted_history
            and previous
            and previous.get("canonical_accepted") is not True
            and str(previous.get("source") or "").startswith("filesystem_")
        ):
            accepted = accepted_history[-1]
            accepted_fields = acceptance_projection_fields(accepted)
            changed += int(append_event({
                **identity,
                **accepted_fields,
                "event_type": "CANONICAL_ACCEPTANCE_PROJECTION_CORRECTION",
                "status": "CANONICAL_ACCEPTED",
                "registry_role": role,
                "canonical_accepted": True,
                "suppress_duplicate": True,
                "canonical_revalidation_required": False,
                "supersedes_delivery_identity": declared_supersedes or None,
                "projection_correction": {
                    "reason": "filesystem discovery cannot demote a valid signed acceptance",
                    "retracted_event_id": previous.get("event_id"),
                    "restored_acceptance_event_id": accepted.get("event_id"),
                },
                "source": "append_only_acceptance_projection_correction",
            }, known_ids=known_ids))
            continue
        if (
            accepted_history
            and previous
            and previous.get("canonical_accepted") is True
            and not previous.get("acceptance_evidence_sha256")
            and str(previous.get("source") or "").startswith("filesystem_")
        ):
            accepted = accepted_history[-1]
            changed += int(append_event({
                **identity,
                **acceptance_projection_fields(accepted),
                "event_type": "CANONICAL_ACCEPTANCE_METADATA_CORRECTION",
                "status": "CANONICAL_ACCEPTED",
                "registry_role": role,
                "canonical_accepted": True,
                "suppress_duplicate": True,
                "canonical_revalidation_required": False,
                "supersedes_delivery_identity": declared_supersedes or None,
                "projection_correction": {
                    "reason": "accepted projection must retain its signed evidence binding",
                    "retracted_event_id": previous.get("event_id"),
                    "restored_acceptance_event_id": accepted.get("event_id"),
                },
                "source": "append_only_acceptance_metadata_correction",
            }, known_ids=known_ids))
            continue
        correction_history = [
            row
            for row in same_content_history
            if row.get("delivery_identity") == identity["delivery_identity"]
            and row.get("event_type") == "ACTIVE_ROOT_REBIND_ARTIFACT_CORRECTION"
        ]
        observed_roots = {
            str(row.get("active_root_sha256") or "")
            for row in same_content_history
            if valid_sha256(row.get("active_root_sha256"))
        }
        restored = (
            (accepted_history[-1] if accepted_history else {})
            or (correction_history[-1] if correction_history else {})
            or (
                same_content_history[0]
                if len(observed_roots) > 1 and same_content_history
                else {}
            )
            or rows_by_identity.get(identity["delivery_identity"], {})
        )
        if (
            previous
            and restored
            and str(previous.get("manifest_sha256") or "")
            == identity["manifest_sha256"]
            and (
                str(previous.get("delivery_identity") or "")
                != identity["delivery_identity"]
                or str(previous.get("active_root_sha256") or "")
                != identity["active_root_sha256"]
                or (
                    previous.get("event_type") == "DELIVERY_MANIFEST_MUTATION"
                    and previous.get("status") != restored.get("status")
                    and len(observed_roots) > 1
                )
            )
        ):
            correction_fingerprint = stable_hash({
                "retracted_event_id": previous.get("event_id"),
                "retracted_identity": previous.get("delivery_identity"),
                "restored_identity": identity["delivery_identity"],
            })
            restored_fields = {
                key: restored[key]
                for key in (
                    "acceptance_evidence_path",
                    "acceptance_evidence_sha256",
                    "engineering_value_assessment_path",
                    "engineering_value_assessment_sha256",
                    "canonical_decision",
                    "reviewed_at",
                    "reviewed_by",
                    "p0_snapshot_sha256",
                    "p1_snapshot_sha256",
                    "p2_snapshot_sha256",
                    "aliases",
                    "legacy_accepted_at",
                    "restore_contract",
                )
                if key in restored
            }
            changed += int(append_event({
                **identity,
                **restored_fields,
                "event_type": "ACTIVE_ROOT_REBIND_ARTIFACT_CORRECTION",
                "status": restored.get("status") or "NEW_UNREVIEWED",
                "canonical_accepted": restored.get("canonical_accepted") is True,
                "suppress_duplicate": bool(restored.get("suppress_duplicate")),
                "canonical_revalidation_required": bool(
                    restored.get("canonical_revalidation_required")
                ),
                "semantic_hash": correction_fingerprint,
                "supersedes_delivery_identity": previous.get("delivery_identity"),
                "root_binding_correction": {
                    "reason": "active root changed without manifest content change",
                    "retracted_identity": previous.get("delivery_identity"),
                    "retracted_root_sha256": previous.get("active_root_sha256"),
                    "restored_root_sha256": identity["active_root_sha256"],
                },
                "source": "append_only_root_binding_correction",
            }, known_ids=known_ids))
            continue
        if (
            mutable
            and previous
            and previous.get("semantic_hash") == semantic_hash
        ):
            continue
        stale_rejection = stale_acceptance_rejection(identity, rows)
        if (
            previous
            and previous.get("status") == "IDENTITY_MISMATCH"
            and stale_rejection
        ):
            changed += int(append_event({
                **identity,
                "event_type": "STALE_ACCEPTANCE_PROJECTION_CORRECTION",
                "status": "NEW_UNREVIEWED",
                "registry_role": role,
                "canonical_accepted": False,
                "suppress_duplicate": False,
                "canonical_revalidation_required": True,
                "supersedes_delivery_identity": declared_supersedes or None,
                "projection_correction": {
                    "reason": "a signed acceptance for a prior delivery revision cannot reject its successor",
                    "retracted_event_id": previous.get("event_id"),
                    "stale_acceptance_rejection_event_id": stale_rejection.get("event_id"),
                },
                "source": "append_only_stale_acceptance_projection_correction",
            }, known_ids=known_ids))
            continue
        if identity["delivery_identity"] in known_identities:
            existing = rows_by_identity.get(identity["delivery_identity"], {})
            authoritative = accepted_history[-1] if accepted_history else existing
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
                    **acceptance_projection_fields(authoritative),
                    "event_type": "DELIVERY_SUPERSEDE_LINK_CORRECTION",
                    "status": authoritative.get("status") or "NEW_UNREVIEWED",
                    "registry_role": role,
                    "canonical_accepted": authoritative.get("canonical_accepted") is True,
                    "suppress_duplicate": bool(authoritative.get("suppress_duplicate")),
                    "canonical_revalidation_required": bool(
                        authoritative.get("canonical_revalidation_required")
                    ),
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
                    "semantic_hash": semantic_hash,
                    "supersedes_delivery_identity": previous.get(
                        "delivery_identity"
                    ),
                    "source": "filesystem_discovery",
                }, known_ids=known_ids))
            continue
        event_type = "DISCOVERED_NEW_DELIVERY"
        status = "NEW_UNREVIEWED"
        suppress_duplicate = False
        if mutable:
            event_type = (
                "MUTABLE_SNAPSHOT_REFRESH"
                if previous else "MUTABLE_SNAPSHOT_DISCOVERED"
            )
            status = "MUTABLE_SNAPSHOT_NOT_A_DELIVERY"
            suppress_duplicate = True
        elif previous:
            event_type = "DELIVERY_MANIFEST_MUTATION"
        changed += int(append_event({
            **identity,
            "event_type": event_type,
            "status": status,
            "registry_role": role,
            "canonical_accepted": False,
            "suppress_duplicate": suppress_duplicate,
            "canonical_revalidation_required": not mutable,
            "semantic_hash": semantic_hash,
            "supersedes_delivery_identity": (
                previous.get("delivery_identity")
                if previous
                else declared_supersedes or None
            ),
            "source": "filesystem_discovery",
        }, known_ids=known_ids))
        known_identities.add(identity["delivery_identity"])
    return changed


def consume_acceptances(known_ids: set[str], *, only_paths=None, commit_check=None) -> int:
    changed = 0
    rows = read_jsonl(LEDGER)
    paths = acceptance_paths() if only_paths is None else tuple(only_paths)
    for path in paths:
        if only_paths is not None and (path.resolve() != path or not path.is_file() or not path_is_within(path, HUB_ACCEPTANCE_DIR)):
            raise ValueError('targeted_acceptance_authority_path')
        payload = read_json(path)
        acceptance_sha = sha256_file(path)
        if acceptance_already_consumed(payload, acceptance_sha, rows):
            continue
        contract_errors = acceptance_contract_errors(payload)
        manifest = Path(str(payload.get("manifest_path") or ""))
        manifest_valid = (
            manifest.is_absolute()
            and path_is_within(manifest, REPORTS)
            and manifest.is_file()
        )
        if manifest_valid:
            manifest = manifest.resolve()
            identity = manifest_identity(
                manifest,
                root_binding=str(payload.get("active_root_sha256") or ""),
            )
            manifest_payload = read_json(manifest)
        else:
            if not manifest.is_file():
                contract_errors.append("manifest_missing")
            identity = {
                "delivery_id": str(payload.get("delivery_id") or path.stem),
                "manifest_path": str(payload.get("manifest_path") or ""),
                "manifest_sha256": str(payload.get("manifest_sha256") or ""),
                "active_root_sha256": str(payload.get("active_root_sha256") or ""),
                "delivery_identity": str(
                    payload.get("delivery_identity")
                    or stable_hash({
                        "acceptance_evidence_path": str(path),
                        "acceptance_evidence_sha256": sha256_file(path),
                    })
                ),
            }
            manifest_payload = {}
        for key in (
            "delivery_id",
            "delivery_identity",
            "manifest_sha256",
            "active_root_sha256",
        ):
            if str(payload.get(key) or "") != str(identity.get(key) or ""):
                contract_errors.append(f"{key}_mismatch")
        if manifest_valid and manifest_payload.get("engineering_value_gate_required"):
            assessment_path = Path(str(payload.get("engineering_value_assessment_path") or ""))
            if (
                not assessment_path.is_absolute()
                or not path_is_within(assessment_path, REPORTS)
                or not assessment_path.is_file()
            ):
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
        if manifest_valid:
            contract_errors.extend(
                v9_r2_review_control_errors(payload, manifest_payload, identity)
            )
        contract_errors = sorted(set(contract_errors))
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
                "source": "signed_hub_acceptance_v3",
            }, known_ids=known_ids, commit_check=commit_check))
            continue
        import deterministic_delegation_review as forward
        new_delegation = forward.selected(manifest_payload)
        def final_acceptance_commit():
            if commit_check is not None:
                commit_check()
            if new_delegation:
                if (not callable(commit_check) or payload['decision'] != 'ACCEPTED' or sha256_file(path) != acceptance_sha or
                    sha256_file(manifest) != identity['manifest_sha256'] or
                    acceptance_contract_errors(read_json(path)) or
                    v9_r2_review_control_errors(payload,read_json(manifest),identity)):
                    raise ValueError('delegation_review:final_registry_controls_or_native_intake')
            if new_delegation:
                forward.native_intake(ROOT,manifest,identity['manifest_sha256'],review_hashes={
                    **{n:payload[n+'_snapshot_sha256'] for n in ('p0','p1','p2')},
                    'criteria':payload['criteria_sha256'],
                    'judge_runtime_attestation':payload['judge_runtime_attestation_sha256']},
                    control_paths={n:payload[n+'_path'] for n in ('criteria','judge_runtime_attestation')})
        changed += int(append_event({
            **identity,
            "event_type": "CANONICAL_ACCEPTED",
            "status": "CANONICAL_ACCEPTED",
            "registry_role": manifest_role(manifest, manifest_payload),
            "canonical_accepted": True,
            "suppress_duplicate": True,
            "canonical_revalidation_required": False,
            "supersedes_delivery_identity": str(
                manifest_payload.get("supersedes_delivery_identity") or ""
            ) or None,
            "acceptance_evidence_path": str(path),
            "acceptance_evidence_sha256": acceptance_sha,
            "engineering_value_assessment_path": payload.get("engineering_value_assessment_path", ""),
            "engineering_value_assessment_sha256": payload.get("engineering_value_assessment_sha256", ""),
            "canonical_decision": payload["decision"],
            "reviewed_at": payload["reviewed_at"],
            "reviewed_by": payload["reviewed_by"],
            "p0_snapshot_sha256": payload["p0_snapshot_sha256"],
            "p1_snapshot_sha256": payload["p1_snapshot_sha256"],
            "p2_snapshot_sha256": payload["p2_snapshot_sha256"],
            "source": "signed_hub_acceptance_v3",
        }, known_ids=known_ids, commit_check=final_acceptance_commit))
    return changed


def acknowledge_notification(delivery_identity: str) -> bool:
    if not delivery_identity or delivery_identity == "registry":
        raise ValueError("delivery_identity_required")
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        rows = read_jsonl(LEDGER)
        known_ids = {str(row.get("event_id") or "") for row in rows}
        # Historical, baseline and reclassified deliveries can also be pending.
        # ACK records transport only; require a registered identity, not a
        # particular discovery event. An ACK alone cannot establish identity.
        known_delivery_ids = {
            str(row.get("delivery_identity") or "")
            for row in rows
            if row.get("event_type") != "DELIVERY_NOTIFICATION_ACK"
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
    role_counts: dict[str, int] = {}
    for row in latest.values():
        role = str(row.get("registry_role") or "UNCLASSIFIED")
        role_counts[role] = role_counts.get(role, 0) + 1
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
        "role_counts": role_counts,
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
