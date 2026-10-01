#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Write one independently authorized, immutable Hub acceptance record."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
AUTHORITY = ROOT / "15_hub_acceptance"
SNAPSHOTS = AUTHORITY / "review_snapshots"
KEY_FILE = ROOT / "09_configs/canonical_delivery_acceptance.key"
ACTIVE_ROOT = ROOT / "00_root_seed/distributed_quant_self_operating_root_v7.txt"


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


def copy_snapshot(source: Path, destination: Path) -> None:
    read_object(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    shutil.copyfile(source, temporary)
    os.chmod(temporary, 0o640)
    os.replace(temporary, destination)


def signing_payload(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        {key: value for key, value in payload.items() if key != "signature"},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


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
    parser.add_argument("--notes", action="append", default=[])
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("root authority required")

    manifest = Path(args.manifest).resolve()
    if not manifest.is_file() or not within(manifest, REPORTS):
        raise SystemExit("manifest must be an existing file under 04_reports")
    manifest_payload = read_object(manifest)
    delivery_id = str(
        manifest_payload.get("manifest_id")
        or manifest_payload.get("delivery_id")
        or manifest.stem
    )
    manifest_sha = sha256_file(manifest)
    root_sha = sha256_file(ACTIVE_ROOT)
    delivery_identity = stable_hash({
        "manifest_id": delivery_id,
        "manifest_sha256": manifest_sha,
        "active_root_sha256": root_sha,
    })

    sources = {layer: Path(getattr(args, layer)).resolve() for layer in ("p0", "p1", "p2")}
    for layer, source in sources.items():
        if not source.is_file():
            raise SystemExit(f"{layer} snapshot missing: {source}")
    destinations = {
        layer: SNAPSHOTS / f"{delivery_identity}.{layer}.json"
        for layer in sources
    }
    for layer, source in sources.items():
        copy_snapshot(source, destinations[layer])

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
        "notes": args.notes,
        "review_id": uuid.uuid4().hex,
        "signature": "",
    }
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
