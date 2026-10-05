#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Write one independently authorized, immutable Hub acceptance record."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import stat
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from active_root_contract import load_active_root


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
AUTHORITY = ROOT / "15_hub_acceptance"
SNAPSHOTS = AUTHORITY / "review_snapshots"
KEY_FILE = ROOT / "09_configs/canonical_delivery_acceptance.key"
V9_R2_COMPATIBILITY_CONTRACT = ROOT / "09_configs/v9_r2_compatibility_contract.json"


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


def within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except (OSError, ValueError):
        return False
    return True


def read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def parse_time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def review_controls(
    manifest_payload: dict[str, Any],
    args: argparse.Namespace,
    active_root_sha256: str,
) -> dict[str, Any]:
    """Require pre-registered review criteria for V9-R2 without claiming V10 trust."""
    if manifest_payload.get("frozen_review_criteria_required") is not True:
        return {
            "required": False,
            "criteria_path": "",
            "criteria_sha256": "",
            "judge_runtime_attestation_path": "",
            "judge_runtime_attestation_sha256": "",
            "review_independence_state": "LEGACY_ACCEPTANCE_CONTRACT",
        }
    errors: list[str] = []
    try:
        contract = read_object(V9_R2_COMPATIBILITY_CONTRACT)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"V9-R2 compatibility contract unavailable: {exc}")
    policy = contract.get("acceptance_review") or {}
    if contract.get("active_root", {}).get("sha256") != active_root_sha256:
        errors.append("compatibility_contract_root_mismatch")
    if policy.get("frozen_criteria_required") is not True:
        errors.append("frozen_criteria_policy_missing")
    criteria = Path(str(args.criteria or "")).resolve()
    if not criteria.is_file() or not within(criteria, REPORTS):
        errors.append("criteria_missing_or_outside_reports")
        criteria_payload = {}
    else:
        criteria_payload = read_object(criteria)
        if sha256_file(criteria) != str(policy.get("criteria_sha256") or ""):
            errors.append("criteria_sha256_not_preregistered")
        if criteria_payload.get("criteria_id") != policy.get("criteria_id"):
            errors.append("criteria_id_mismatch")
        if criteria_payload.get("active_root_sha256") != active_root_sha256:
            errors.append("criteria_root_mismatch")
        frozen_at = parse_time(criteria_payload.get("frozen_at"))
        started_at = parse_time(manifest_payload.get("construction_started_at"))
        if not frozen_at or not started_at or frozen_at >= started_at:
            errors.append("criteria_not_frozen_before_construction")
    attestation = Path(str(args.judge_runtime_attestation or "")).resolve()
    if not attestation.is_file() or not within(attestation, REPORTS):
        errors.append("judge_runtime_attestation_missing_or_outside_reports")
        attestation_payload = {}
    else:
        attestation_payload = read_object(attestation)
        if attestation_payload.get("active_root_sha256") != active_root_sha256:
            errors.append("judge_runtime_attestation_root_mismatch")
        if "judge_runtime_mutated_after_criteria_freeze" not in attestation_payload:
            errors.append("judge_runtime_mutation_visibility_missing")
    if errors:
        raise SystemExit("review controls rejected: " + ",".join(sorted(set(errors))))
    return {
        "required": True,
        "criteria_path": str(criteria),
        "criteria_sha256": sha256_file(criteria),
        "judge_runtime_attestation_path": str(attestation),
        "judge_runtime_attestation_sha256": sha256_file(attestation),
        "judge_runtime_mutated_after_criteria_freeze": attestation_payload.get(
            "judge_runtime_mutated_after_criteria_freeze"
        ),
        "review_independence_state": (
            "V9_REVIEW_UNDER_MUTATED_JUDGE_RUNTIME_"
            "FROZEN_CRITERIA_VISIBLE_NO_HETEROGENEOUS_TRUST"
            if attestation_payload.get("judge_runtime_mutated_after_criteria_freeze") is True
            else "V9_FROZEN_CRITERIA_AND_JUDGE_RUNTIME_VISIBILITY_ONLY_"
            "NO_HETEROGENEOUS_TRUST"
        ),
    }


def snapshot_destinations(sources: dict[str, Path], delivery_identity: str) -> dict[str, Path]:
    """Content-version each layer while retaining the original signed field ABI."""
    return {
        layer: SNAPSHOTS / f"{delivery_identity}.{layer}.{sha256_file(source)}.json"
        for layer, source in sources.items()
    }


def copy_snapshot(source: Path, destination: Path, expected_sha256: str) -> None:
    """Publish validated bytes atomically, never replacing a prior snapshot.

    A concurrent identical publication is idempotent. Unexpected bytes or a
    symlink at the destination fail closed. An interrupted publication can leave
    an unreferenced immutable snapshot; it cannot alter an earlier signed one.
    """
    data = source.read_bytes()
    if not isinstance(json.loads(data), dict):
        raise ValueError(f"JSON object required: {source}")
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError("snapshot source changed after version binding")
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            os.fchmod(handle.fileno(), 0o640)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, destination)  # atomic creation; EEXIST never overwrites
        except FileExistsError:
            pass
        descriptor = os.open(destination, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode) or handle.read() != data:
                raise ValueError("immutable snapshot destination conflict")
        directory = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def signing_payload(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        {key: value for key, value in payload.items() if key != "signature"},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")



def worker_release_preflight(manifest_payload: dict):
    """Fail-closed packaging preflight for worker release deliveries.

    Lesson from V1.1.23.119 (2026-09-16): a package whose manifest version and
    code VERSION constant disagreed could never prove runtime identity, so its
    activation stalled after the worker had already restarted onto it.  Every
    acceptance of a worker_release_acceptance_manifest_v1 delivery now runs the
    independent preflight tool over the subject staged zip/manifest pair.
    """
    if manifest_payload.get("schema") != "worker_release_acceptance_manifest_v1":
        return None
    subject = manifest_payload.get("subject") or {}
    zip_path = subject.get("staged_zip") or ""
    manifest_path = subject.get("staged_manifest") or ""
    if not zip_path or not manifest_path:
        return None
    try:
        import worker_release_preflight_check as preflight_tool
        result = preflight_tool.check(
            Path(zip_path), Path(manifest_path), "", str(subject.get("worker_version") or "")
        )
        result["status"] = "PASS" if not result.get("failures") else "FAIL"
        return result
    except Exception as exc:  # fail closed: an unverifiable package is not acceptable
        return {"status": "FAIL", "failures": [{"id": "preflight_tool_error", "detail": str(exc)}]}

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--p0", required=True)
    parser.add_argument("--p1", required=True)
    parser.add_argument("--p2", required=True)
    parser.add_argument(
        "--decision", choices=("ACCEPTED", "ACCEPTED_WITH_NOTES"), required=True
    )
    parser.add_argument("--engineering-value-assessment")
    parser.add_argument("--criteria")
    parser.add_argument("--judge-runtime-attestation")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--notes", action="append", default=[])
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("root authority required")

    manifest = Path(args.manifest).resolve()
    if not manifest.is_file() or not within(manifest, REPORTS):
        raise SystemExit("manifest must be an existing file under 04_reports")
    manifest_payload = read_object(manifest)
    preflight = worker_release_preflight(manifest_payload)
    if preflight is not None and preflight.get("status") == "FAIL":
        raise SystemExit(
            "worker release preflight failed: "
            + json.dumps(preflight.get("failures"), ensure_ascii=False)
        )
    delivery_id = str(
        manifest_payload.get("manifest_id")
        or manifest_payload.get("delivery_id")
        or manifest.stem
    )
    manifest_sha = sha256_file(manifest)
    root_sha = load_active_root(ROOT)["sha256"]
    delivery_identity = stable_hash({
        "manifest_id": delivery_id,
        "manifest_sha256": manifest_sha,
        "active_root_sha256": root_sha,
    })
    controls = review_controls(manifest_payload, args, root_sha)

    sources = {layer: Path(getattr(args, layer)).resolve() for layer in ("p0", "p1", "p2")}
    for layer, source in sources.items():
        if not source.is_file():
            raise SystemExit(f"{layer} snapshot missing: {source}")
    destinations = snapshot_destinations(sources, delivery_identity)

    assessment_path = ""
    assessment_sha = ""
    if args.engineering_value_assessment:
        assessment = Path(args.engineering_value_assessment).resolve()
        if not assessment.is_file() or not within(assessment, REPORTS):
            raise SystemExit("engineering value assessment must exist under 04_reports")
        assessment_payload = read_object(assessment)
        if assessment_payload.get("status") != "VALUE_PROVEN":
            raise SystemExit("engineering value assessment is not VALUE_PROVEN")
        if assessment_payload.get("delivery_identity") != delivery_identity:
            raise SystemExit("engineering value assessment identity mismatch")
        assessment_path = str(assessment)
        assessment_sha = sha256_file(assessment)
    elif manifest_payload.get("engineering_value_gate_required") is True:
        raise SystemExit("manifest requires a VALUE_PROVEN engineering assessment")

    if args.validate_only:
        print(json.dumps({
            "status": "ACCEPTANCE_VALIDATION_PASSED",
            "delivery_identity": delivery_identity,
            "review_controls": controls,
            "canonical_acceptance_granted": False,
        }, ensure_ascii=False, sort_keys=True))
        return 0

    for layer, source in sources.items():
        copy_snapshot(source, destinations[layer], destinations[layer].name.rsplit(".", 2)[1])

    try:
        key = KEY_FILE.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise SystemExit(f"Hub acceptance signing key unavailable: {exc}")
    if len(key) < 64 or KEY_FILE.stat().st_mode & 0o077:
        raise SystemExit("Hub acceptance signing key contract invalid")

    payload: dict[str, Any] = {
        "schema_version": "canonical_delivery_acceptance_v3",
        "decision": args.decision,
        "delivery_id": delivery_id,
        "delivery_identity": delivery_identity,
        "manifest_path": str(manifest),
        "manifest_sha256": manifest_sha,
        "active_root_sha256": root_sha,
        "p0_snapshot_path": str(destinations["p0"]),
        "p0_snapshot_sha256": sha256_file(destinations["p0"]),
        "p1_snapshot_path": str(destinations["p1"]),
        "p1_snapshot_sha256": sha256_file(destinations["p1"]),
        "p2_snapshot_path": str(destinations["p2"]),
        "p2_snapshot_sha256": sha256_file(destinations["p2"]),
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "reviewed_by": "cloud-hub-01 / Hermes",
        "signature_algorithm": "HMAC-SHA256",
        "engineering_value_assessment_path": assessment_path,
        "engineering_value_assessment_sha256": assessment_sha,
        "criteria_path": controls["criteria_path"],
        "criteria_sha256": controls["criteria_sha256"],
        "judge_runtime_attestation_path": controls["judge_runtime_attestation_path"],
        "judge_runtime_attestation_sha256": controls["judge_runtime_attestation_sha256"],
        "judge_runtime_mutated_after_criteria_freeze": controls.get(
            "judge_runtime_mutated_after_criteria_freeze"
        ),
        "review_independence_state": controls["review_independence_state"],
        "notes": args.notes,
        "review_id": uuid.uuid4().hex,
        "signature": "",
    }
    if controls["required"] is False and payload[
        "judge_runtime_mutated_after_criteria_freeze"
    ] is None:
        del payload["judge_runtime_mutated_after_criteria_freeze"]
    payload["signature"] = hmac.new(
        key.encode("utf-8"), signing_payload(payload), hashlib.sha256
    ).hexdigest()
    destination = AUTHORITY / f"{delivery_identity}.{payload['review_id']}.json"
    AUTHORITY.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    print(json.dumps({
        "status": "HUB_ACCEPTANCE_RECORDED",
        "acceptance_path": str(destination),
        "delivery_identity": delivery_identity,
        "acceptance_sha256": sha256_file(destination),
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
