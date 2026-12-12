"""Shared fail-closed contract for metadata-preflight observability retries.

This is deliberately a small syntax and identity contract, not a second
control plane.  Candidate projection, task admission, and observer emission
all consume the same marker grammar so a new Worker diagnostic capability
cannot be accepted by one layer and rejected by another.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any


METADATA_PREFLIGHT_OBSERVABILITY_V88 = (
    "freqtrade_offline_market_metadata_failure_observability_v1123_88"
)
METADATA_PREFLIGHT_STAGE_OBSERVABILITY_V90 = (
    "freqtrade_offline_market_metadata_failure_stage_observability_v1123_90"
)

# Newer diagnostics take precedence only after the canonical Worker heartbeat
# proves that exact immutable release is running.
CAPABILITY_PREFERENCE = (
    METADATA_PREFLIGHT_STAGE_OBSERVABILITY_V90,
    METADATA_PREFLIGHT_OBSERVABILITY_V88,
)

FAILURE_OBSERVATION_SCHEMA_BY_CAPABILITY = {
    METADATA_PREFLIGHT_OBSERVABILITY_V88: (
        "deterministic_validator_metadata_failure_observation_v1"
    ),
    METADATA_PREFLIGHT_STAGE_OBSERVABILITY_V90: (
        "deterministic_validator_metadata_failure_observation_v2"
    ),
}

STAGE_OBSERVATION_EVIDENCE = (
    "deterministic_validator_metadata_failure_stage_observation"
)
SAFE_MATERIALIZATION_STAGES = frozenset({
    "contract_validation",
    "bundle_download",
    "bundle_hash",
    "bundle_parse",
    "bundle_semantic_validation",
    "offline_support_files",
    "prepared",
})

RETRY_COHORT_SCHEMA = "metadata_preflight_observability_cohort_v1"


def is_sha256(value: Any) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{64}", str(value or "").lower()))


def marker_errors(marker: Any) -> list[str]:
    if not isinstance(marker, dict):
        return ["metadata_preflight_observability_marker_not_object"]
    capability = str(marker.get("capability") or "")
    if capability not in FAILURE_OBSERVATION_SCHEMA_BY_CAPABILITY:
        return ["metadata_preflight_observability_capability_invalid"]
    errors: list[str] = []
    if not re.fullmatch(r"V\d+(?:\.\d+){2,}", str(marker.get("worker_version") or "")):
        errors.append("metadata_preflight_observability_worker_version_invalid")
    for key in ("package_hash", "source_hash", "manifest_identity_hash"):
        if not is_sha256(marker.get(key)):
            errors.append(f"metadata_preflight_observability_{key}_invalid")
    return errors


def normalize_marker(marker: Any) -> dict[str, str]:
    if marker_errors(marker):
        return {}
    assert isinstance(marker, dict)
    return {
        "capability": str(marker["capability"]),
        "worker_version": str(marker["worker_version"]),
        "package_hash": str(marker["package_hash"]).lower(),
        "source_hash": str(marker["source_hash"]).lower(),
        "manifest_identity_hash": str(marker["manifest_identity_hash"]).lower(),
    }


def retry_cohort_id(marker: Any) -> str:
    """Return the stable, release-pinned observation cohort for ``marker``.

    A retry generation records history, but it must never create a new
    observation entitlement. The cohort therefore binds exactly the verified
    Worker release identity that supplies the diagnostic surface and excludes
    mutable task, timestamp, and process-instance fields.
    """
    normalized = normalize_marker(marker)
    if not normalized:
        return ""
    digest = hashlib.sha256(
        json.dumps(
            normalized,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    return f"{RETRY_COHORT_SCHEMA}:{digest}"


def retry_cohort_errors(value: Any, marker: Any) -> list[str]:
    """Fail closed unless an emitted task carries its derived cohort exactly."""
    expected = retry_cohort_id(marker)
    if not expected:
        return ["metadata_preflight_observability_retry_cohort_unavailable"]
    actual = str(value or "")
    if not actual:
        return ["metadata_preflight_observability_retry_cohort_missing"]
    if actual != expected:
        return ["metadata_preflight_observability_retry_cohort_mismatch"]
    return []


def admitted_capability(capabilities: Any) -> str:
    values = {str(value) for value in (capabilities or [])}
    return next(
        (capability for capability in CAPABILITY_PREFERENCE if capability in values),
        "",
    )


def requires_stage_evidence(capability: str) -> bool:
    return capability == METADATA_PREFLIGHT_STAGE_OBSERVABILITY_V90


def expected_failure_observation_schema(capability: str) -> str:
    return FAILURE_OBSERVATION_SCHEMA_BY_CAPABILITY.get(str(capability or ""), "")


def is_safe_materialization_stage(value: Any) -> bool:
    return str(value or "") in SAFE_MATERIALIZATION_STAGES
