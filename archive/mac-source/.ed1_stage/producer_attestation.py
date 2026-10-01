#!/usr/bin/env python3
"""V10 ED_1 producer attestation projection.

This module does not create a second evidence store or mint a credential.  It
binds an existing authenticated result/evidence write to the Hub's current
authoritative worker identity and to the immutable artifact/lineage hashes.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


SCHEMA_VERSION = "v10_ed1_producer_attestation_v1"
IDENTITY_KEYS = (
    "worker_version",
    "package_hash",
    "source_hash",
    "runtime_source_hash",
    "manifest_identity_hash",
    "runtime_instance_id",
    "worker_generation",
    "startup_owner",
)


def _json_hash(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _text(value: Any) -> str:
    return str(value or "").strip()


def _identity_from(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    result: dict[str, str] = {}
    for key in IDENTITY_KEYS:
        text = _text(value.get(key))
        if text:
            result[key] = text
    if not result and isinstance(value.get("runtime_identity"), dict):
        return _identity_from(value["runtime_identity"])
    return result


def declared_identity(payload: dict[str, Any]) -> dict[str, str]:
    """Extract identity claims without treating them as verified."""
    for key in ("runtime_identity", "runtime_identity_observed", "worker_identity", "identity"):
        candidate = _identity_from(payload.get(key))
        if candidate:
            return candidate
    return _identity_from(payload)


def _claim(value: Any, *, default_source: str = "") -> dict[str, str]:
    if isinstance(value, dict):
        identifier = _text(value.get("id") or value.get("name") or value.get("provider") or value.get("model"))
        source = _text(value.get("source") or default_source)
        strength = _text(value.get("strength") or value.get("status"))
    else:
        identifier = _text(value)
        source = default_source
        strength = ""
    if not identifier:
        return {"id": "", "strength": "UNKNOWN", "source": source}
    if strength.upper() not in {"OBSERVED", "DECLARED", "VERIFIED"}:
        strength = "DECLARED" if source in {"prompt", "config", "self_report", "payload"} else "OBSERVED"
    return {"id": identifier, "strength": strength.upper(), "source": source or "payload"}


def _artifact(payload: dict[str, Any]) -> dict[str, str]:
    artifact_id = _text(payload.get("artifact_id") or payload.get("artifact_instance_id") or payload.get("output_artifact_id"))
    artifact_sha = _text(payload.get("artifact_sha256") or payload.get("artifact_hash") or payload.get("content_sha256"))
    return {"artifact_id": artifact_id, "artifact_sha256": artifact_sha}


def build_producer_attestation(
    *,
    node_id: str,
    auth: dict[str, Any] | None,
    canonical_node: dict[str, Any] | None,
    payload: dict[str, Any] | None,
    lineage: dict[str, Any],
    artifact: dict[str, Any] | None = None,
    expected_artifact: dict[str, Any] | None = None,
    legacy: bool = False,
) -> dict[str, Any]:
    """Build a deterministic, fail-closed attestation projection.

    The authenticated node-bound request plus the current authoritative Hub
    snapshot is the machine observation.  Payload identity is only a claim and
    is checked for conflict; provider/model are never promoted above their
    source strength.
    """
    payload = payload if isinstance(payload, dict) else {}
    canonical = _identity_from(canonical_node or {})
    declared = declared_identity(payload)
    conflicts: list[str] = []
    auth = auth if isinstance(auth, dict) else {}
    authenticated_node = _text(auth.get("node_id"))
    if authenticated_node and authenticated_node != node_id:
        conflicts.append("authenticated_node_mismatch")
    if not canonical:
        conflicts.append("canonical_runtime_identity_missing")
    for key, value in declared.items():
        if key in canonical and canonical[key] != value:
            conflicts.append(f"runtime_identity_mismatch:{key}")

    artifact_data = _artifact(payload)
    if isinstance(artifact, dict):
        artifact_data.update({k: _text(v) for k, v in artifact.items() if k in {"artifact_id", "artifact_sha256"} and _text(v)})
    expected = _artifact(expected_artifact or {})
    if expected.get("artifact_sha256") and artifact_data.get("artifact_sha256") != expected["artifact_sha256"]:
        conflicts.append("artifact_hash_mismatch")
    if expected.get("artifact_id") and artifact_data.get("artifact_id") != expected["artifact_id"]:
        conflicts.append("artifact_id_mismatch")
    lineage_out = {key: _text(value) for key, value in lineage.items() if _text(value)}
    declared_lineage = payload.get("lineage") if isinstance(payload.get("lineage"), dict) else {}
    for key, value in lineage_out.items():
        claimed = _text(declared_lineage.get(key))
        if claimed and claimed != value:
            conflicts.append(f"lineage_mismatch:{key}")
    artifact_bound = bool(artifact_data.get("artifact_sha256") or artifact_data.get("artifact_id"))
    if not artifact_bound:
        conflicts.append("artifact_binding_missing")
    has_machine_identity = bool(canonical and authenticated_node in {"", node_id})
    if conflicts and any(
        item.startswith("runtime_identity_mismatch")
        or item in {"authenticated_node_mismatch", "artifact_hash_mismatch", "artifact_id_mismatch"}
        or item.startswith("lineage_mismatch")
        for item in conflicts
    ):
        status = "IDENTITY_CONFLICT"
    elif legacy:
        status = "LEGACY_UNATTESTED"
    elif has_machine_identity and artifact_bound:
        status = "VERIFIED"
    elif declared or artifact_bound:
        status = "OBSERVED"
    else:
        status = "UNKNOWN"

    provider = _claim(payload.get("provider"), default_source="payload")
    model = _claim(payload.get("model"), default_source="payload")
    if not provider["id"]:
        provider = {"id": "", "strength": "UNKNOWN", "source": "missing"}
    if not model["id"]:
        model = {"id": "", "strength": "UNKNOWN", "source": "missing"}
    attestation: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "attestation_status": status,
        "producer_role": "worker_responder",
        "node_id": node_id,
        "authenticated_scope": _text(auth.get("scope")) or "unknown",
        "runtime_identity": canonical,
        "runtime_identity_claim": declared,
        "runtime_identity_match": bool(has_machine_identity and not any(item.startswith("runtime_identity_mismatch") for item in conflicts)),
        "artifact_binding": {
            **artifact_data,
            "bound": artifact_bound,
        },
        "lineage": lineage_out,
        "provider": provider,
        "model": model,
        "conflicts": sorted(set(conflicts)),
        "verification_basis": [
            "authenticated_node_bound_request",
            "hub_authoritative_latest_node_state",
            "append_only_result_or_evidence_projection",
        ],
    }
    attestation["attestation_hash"] = _json_hash(attestation)
    return attestation


def legacy_unattested_record(*, record_type: str, record_id: str, timestamp: str) -> dict[str, Any]:
    """Classify an old row without mutating the historical source row."""
    payload = {
        "schema_version": SCHEMA_VERSION,
        "attestation_status": "LEGACY_UNATTESTED",
        "record_type": record_type,
        "record_id": record_id,
        "timestamp": timestamp,
        "reason": "historical_record_precedes_ed1_attestation_projection",
    }
    payload["attestation_hash"] = _json_hash(payload)
    return payload
