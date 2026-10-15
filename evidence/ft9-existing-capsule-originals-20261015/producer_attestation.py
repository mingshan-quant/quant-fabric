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
    """Project an untrusted producer claim without allowing self-promotion.

    A producer can describe a provider or model, but it cannot decide whether
    that description is observed or verified.  The verifier may add a
    separately sourced observation in a future extension; payload claims are
    deliberately capped at DECLARED here.
    """
    if isinstance(value, dict):
        identifier = _text(value.get("id") or value.get("name") or value.get("provider") or value.get("model"))
        claimed_source = _text(value.get("source") or default_source)
        claimed_strength = _text(value.get("strength") or value.get("status"))
    else:
        identifier = _text(value)
        claimed_source = default_source
        claimed_strength = ""
    if not identifier:
        return {"id": "", "strength": "UNKNOWN", "source": "missing"}
    return {
        "id": identifier,
        "strength": "DECLARED",
        "source": "producer_payload",
        "claimed_source": claimed_source or "payload",
        "claimed_strength": claimed_strength.upper() or "UNSPECIFIED",
    }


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
    projection: str = "",
    legacy: bool = False,
) -> dict[str, Any]:
    """Build a deterministic, fail-closed attestation projection.

    The authenticated node-bound request plus the current authoritative Hub
    snapshot is the machine observation.  Payload identity and artifact
    fields are claims only.  A trusted artifact must be supplied by the
    receiving Hub (for example, a hash of the received result envelope or
    evidence bytes); a producer-supplied hash alone never creates a binding.
    """
    payload = payload if isinstance(payload, dict) else {}
    canonical = _identity_from(canonical_node or {})
    declared = declared_identity(payload)
    conflicts: list[str] = []
    auth = auth if isinstance(auth, dict) else {}
    authenticated = auth.get("authenticated") is True
    scope = _text(auth.get("scope"))
    authenticated_node = _text(auth.get("node_id"))
    node_bound_auth = authenticated and scope in {"node_bound", "node_bound_legacy"} and authenticated_node == node_id
    if authenticated and authenticated_node and authenticated_node != node_id:
        conflicts.append("authenticated_node_mismatch")
    elif not authenticated:
        conflicts.append("authentication_context_missing")
    elif scope not in {"node_bound", "node_bound_legacy"}:
        conflicts.append("authentication_scope_not_node_bound")
    if not canonical:
        conflicts.append("canonical_runtime_identity_missing")
    for key, value in declared.items():
        if key in canonical and canonical[key] != value:
            conflicts.append(f"runtime_identity_mismatch:{key}")

    producer_artifact_claim = _artifact(payload)
    trusted_artifact = _artifact(artifact or {})
    expected = _artifact(expected_artifact or {})
    trusted_artifact_bound = bool(trusted_artifact.get("artifact_sha256") or trusted_artifact.get("artifact_id"))
    producer_artifact_claim_present = bool(producer_artifact_claim.get("artifact_sha256") or producer_artifact_claim.get("artifact_id"))
    expected_artifact_bound = bool(expected.get("artifact_sha256") or expected.get("artifact_id"))
    binding_source = _text((artifact or {}).get("binding_source")) if isinstance(artifact, dict) else ""
    comparison_target = expected if expected_artifact_bound else trusted_artifact
    if producer_artifact_claim_present:
        if not (expected_artifact_bound or trusted_artifact_bound):
            conflicts.append("artifact_claim_unverified")
        else:
            if producer_artifact_claim.get("artifact_sha256") and comparison_target.get("artifact_sha256") and producer_artifact_claim["artifact_sha256"] != comparison_target["artifact_sha256"]:
                conflicts.append("artifact_hash_mismatch")
            if producer_artifact_claim.get("artifact_id") and comparison_target.get("artifact_id") and producer_artifact_claim["artifact_id"] != comparison_target["artifact_id"]:
                conflicts.append("artifact_id_mismatch")
    lineage_out = {key: _text(value) for key, value in lineage.items() if _text(value)}
    declared_lineage = payload.get("lineage") if isinstance(payload.get("lineage"), dict) else {}
    for key, value in lineage_out.items():
        claimed = _text(declared_lineage.get(key))
        if claimed and claimed != value:
            conflicts.append(f"lineage_mismatch:{key}")
    if not trusted_artifact_bound:
        conflicts.append("artifact_binding_missing")
    has_machine_identity = bool(canonical and node_bound_auth)
    if conflicts and any(
        item.startswith("runtime_identity_mismatch")
        or item in {
            "authenticated_node_mismatch",
            "authentication_scope_not_node_bound",
            "artifact_claim_unverified",
            "artifact_hash_mismatch",
            "artifact_id_mismatch",
        }
        or item.startswith("lineage_mismatch")
        for item in conflicts
    ):
        status = "IDENTITY_CONFLICT"
    elif legacy:
        status = "LEGACY_UNATTESTED"
    elif has_machine_identity and trusted_artifact_bound:
        status = "VERIFIED"
    elif declared or trusted_artifact_bound:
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
            **trusted_artifact,
            "bound": trusted_artifact_bound,
            "hub_computed": trusted_artifact_bound,
            "source": binding_source or ("hub_trusted_artifact" if trusted_artifact_bound else "none"),
            "producer_claim": producer_artifact_claim,
            "expected_registration": expected,
        },
        "lineage": lineage_out,
        "provider": provider,
        "model": model,
        "conflicts": sorted(set(conflicts)),
        "verification_basis": [],
    }
    basis = attestation["verification_basis"]
    if authenticated:
        basis.append("authenticated_request_context")
    if node_bound_auth:
        basis.append("authenticated_node_bound_request")
    if canonical:
        basis.append("hub_authoritative_latest_node_state")
    if trusted_artifact_bound:
        basis.append(binding_source or "hub_computed_artifact")
    if projection in {"result", "evidence"}:
        basis.append("append_only_{}_projection".format(projection))
    if not basis:
        basis.append("no_verified_basis")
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
