#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Deterministic, non-accepting engineering value gate.

The gate can prove eligibility for independent Hub review.  It cannot write a
canonical acceptance event or alter L/F axes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
ACTIVE_ROOT = ROOT / "00_root_seed" / "distributed_quant_self_operating_root_v7.txt"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def manifest_identity(path: Path) -> dict[str, str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    delivery_id = str(payload.get("manifest_id") or payload.get("delivery_id") or path.stem)
    manifest_sha = sha256_file(path)
    root_sha = sha256_file(ACTIVE_ROOT)
    return {
        "delivery_id": delivery_id,
        "manifest_sha256": manifest_sha,
        "active_root_sha256": root_sha,
        "delivery_identity": stable_hash({
            "manifest_id": delivery_id,
            "manifest_sha256": manifest_sha,
            "active_root_sha256": root_sha,
        }),
    }


def metric_pass(metric: dict[str, Any]) -> tuple[bool, float]:
    before = float(metric.get("before"))
    after = float(metric.get("after"))
    minimum = float(metric.get("minimum_delta") or 0)
    direction = str(metric.get("direction") or "increase")
    delta = after - before
    if direction == "increase":
        return delta >= minimum, delta
    if direction == "decrease":
        return -delta >= minimum, delta
    if direction == "unchanged":
        tolerance = float(metric.get("tolerance") or 0)
        return abs(delta) <= tolerance, delta
    raise ValueError(f"unknown metric direction: {direction}")


def evaluate(contract_path: Path, manifest_path: Path) -> dict[str, Any]:
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    identity = manifest_identity(manifest_path)
    errors: list[str] = []
    deferred: list[str] = []
    proof_results = []
    for proof in contract.get("proofs") or []:
        path = Path(str(proof.get("path") or ""))
        expected = str(proof.get("sha256") or "")
        exists = path.is_file()
        actual = sha256_file(path) if exists else ""
        ok = exists and bool(expected) and actual == expected
        proof_results.append({
            "name": proof.get("name") or path.name,
            "path": str(path),
            "exists": exists,
            "expected_sha256": expected,
            "actual_sha256": actual,
            "ok": ok,
        })
        if proof.get("required", True) and not ok:
            errors.append(f"proof_failed:{proof.get('name') or path}")

    required_gates = (
        "compile_pass",
        "schema_pass",
        "rollback_restore_pass",
        "append_only_pass",
        "hard_gate_invariant_pass",
        "natural_runtime_canary_pass",
        "canonical_chain_pass",
    )
    gates = dict(contract.get("gates") or {})
    for name in required_gates:
        if gates.get(name) is True:
            continue
        if name in {"natural_runtime_canary_pass", "canonical_chain_pass"} and gates.get(name) is None:
            deferred.append(name)
        else:
            errors.append(f"gate_failed:{name}")

    metric_results = []
    for metric in contract.get("value_metrics") or []:
        try:
            ok, delta = metric_pass(metric)
        except Exception as exc:
            ok, delta = False, 0.0
            errors.append(f"metric_invalid:{metric.get('name')}:{exc}")
        metric_results.append({**metric, "delta": delta, "pass": ok})
    value_metric_pass = any(row.get("pass") and row.get("direction") != "unchanged" for row in metric_results)
    if not value_metric_pass:
        errors.append("no_material_value_metric_passed")

    open_blockers = [str(item) for item in contract.get("open_blockers") or [] if str(item)]
    if open_blockers:
        deferred.extend(f"open_blocker:{item}" for item in open_blockers)

    if errors:
        status = "VALUE_NOT_PROVEN"
    elif deferred:
        status = "DEFERRED_RUNTIME_PROOF"
    else:
        status = "VALUE_PROVEN"
    payload = {
        "schema_version": "engineering_value_assessment_v1",
        "event": "engineering_value_gate_assessment",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        **identity,
        "contract_path": str(contract_path),
        "contract_sha256": sha256_file(contract_path),
        "status": status,
        "canonical_acceptance_granted": False,
        "canonical_review_required": True,
        "errors": errors,
        "deferred": deferred,
        "proof_results": proof_results,
        "gate_results": gates,
        "metric_results": metric_results,
        "value_metric_pass": value_metric_pass,
        "trading_axis_changed": False,
    }
    payload["assessment_fingerprint"] = stable_hash(payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = evaluate(Path(args.contract), Path(args.manifest))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(f".{output.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, output)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "VALUE_PROVEN" else 3


if __name__ == "__main__":
    raise SystemExit(main())
