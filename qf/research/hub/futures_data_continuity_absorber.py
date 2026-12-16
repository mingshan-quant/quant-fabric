#!/usr/bin/env python3
"""Absorb exact-window futures data proof before candidate retry.

This organ never changes strategy profitability or trading gates.  It verifies
the worker evidence blob by SHA256, records OHLCV/mark/funding continuity in a
dedicated append-only ledger, and exposes one canonical state document to the
candidate engine.
"""
# LEDGER_READER_MODE: bounded_tail

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonl_safe_reader import read_jsonl_tail


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGERS = ROOT / "14_ledgers"
INBOX = ROOT / "03_evidence" / "inbox"
REPORTS = ROOT / "04_reports"
RESULTS = LEDGERS / "results.jsonl"
EVIDENCE_INDEX = LEDGERS / "evidence_index.jsonl"
CONTINUITY_LEDGER = LEDGERS / "futures_data_continuity_ledger.jsonl"
CONTINUITY_STATE = LEDGERS / "futures_data_continuity_state.json"
EQ = LEDGERS / "execution_quality_ledger.jsonl"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURES = LEDGERS / "failure_patterns.jsonl"
RESEARCH_ARTIFACT_PUBLICATION_STATE = LEDGERS / "research_artifact_publication_state.json"
REPORT = REPORTS / "futures_data_continuity_absorber_latest.json"
SOURCE = "futures_data_continuity_absorber_v1"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def recent(path: Path, *, max_bytes: int = 64 * 1024 * 1024) -> list[dict[str, Any]]:
    result = read_jsonl_tail(
        path, limit=16000, max_bytes=max_bytes, include_recovered=True
    )
    return [row for row in result.get("records") or [] if isinstance(row, dict)]


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(row, ensure_ascii=False, sort_keys=True)
    json.loads(line)
    with path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def atomic_json(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(row, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def research_artifact_revision_key(artifact: dict[str, Any]) -> str:
    """Return the immutable revision identity used by candidate projection."""
    if not isinstance(artifact, dict):
        return ""
    identity = {
        "artifact_id": artifact.get("artifact_id"),
        "artifact_version": artifact.get("artifact_version"),
        "manifest_sha256": artifact.get("manifest_sha256"),
        "bundle_sha256": artifact.get("bundle_sha256"),
        "material_signature_sha256": artifact.get("material_signature_sha256"),
        "research_identity_sha256": artifact.get("research_identity_sha256"),
        "publication_id": artifact.get("publication_id"),
    }
    return hashlib.sha256(
        json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def formally_published_artifact(result_artifact: dict[str, Any]) -> dict[str, Any]:
    """Resolve a worker artifact summary to the Hub's published identity."""
    if not isinstance(result_artifact, dict):
        return {}
    try:
        with RESEARCH_ARTIFACT_PUBLICATION_STATE.open("r", encoding="utf-8") as handle:
            state = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    bindings = state.get("bindings") if isinstance(state, dict) else {}
    binding_rows = list(bindings.values()) if isinstance(bindings, dict) else bindings
    if not isinstance(binding_rows, list):
        return {}
    for binding in binding_rows:
        if not isinstance(binding, dict) or binding.get("enabled") is False:
            continue
        latest = binding.get("latest")
        if binding.get("published") is not True or not isinstance(latest, dict):
            continue
        if str(latest.get("artifact_id") or "") != str(result_artifact.get("artifact_id") or ""):
            continue
        if str(latest.get("artifact_version") or "") != str(result_artifact.get("artifact_version") or ""):
            continue
        for key in ("manifest_sha256", "bundle_sha256"):
            claimed = str(result_artifact.get(key) or "")
            published = str(latest.get(key) or "")
            if claimed and published and claimed != published:
                break
        else:
            return latest
    return {}


def evidence_path(row: dict[str, Any]) -> Path:
    raw = str(row.get("path") or row.get("stored_as") or "")
    candidate = Path(raw)
    return candidate if candidate.is_absolute() else INBOX / candidate


def main() -> int:
    result_rows = []
    for row in recent(RESULTS):
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        if (
            details.get("task_family") == "futures_data_continuity_repair_v1"
            or row.get("task_type") == "freqtrade_futures_data_continuity"
            or row.get("task_type") == "hub_frozen_oos_data_continuity"
        ):
            result_rows.append(row)
    if not result_rows:
        print(json.dumps({"status": "no_continuity_result", "absorbed_count": 0}))
        return 0

    result = result_rows[-1]
    task_id = str(result.get("task_id") or "")
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    indexed = [
        row for row in recent(EVIDENCE_INDEX, max_bytes=32 * 1024 * 1024)
        if str(row.get("task_id") or "") == task_id
        and row.get("evidence_type") == "freqtrade_futures_data_continuity"
    ]
    evidence = indexed[-1] if indexed else {}
    stored = evidence_path(evidence) if evidence else Path()
    evidence_verified = bool(
        evidence
        and stored.is_file()
        and sha256_file(stored) == str(evidence.get("content_sha256") or "")
    )
    proof = details.get("continuity_proof")
    proof = proof if isinstance(proof, dict) else {}
    identity = proof.get("identity") if isinstance(proof.get("identity"), dict) else {}
    components = proof.get("components") if isinstance(proof.get("components"), dict) else {}
    result_artifact = details.get("research_input_artifact")
    result_artifact = result_artifact if isinstance(result_artifact, dict) else {}
    research_artifact = formally_published_artifact(result_artifact)
    artifact_revision = research_artifact_revision_key(research_artifact)
    component_pass = {
        name: bool((components.get(name) or {}).get("passed"))
        for name in ("ohlcv", "mark", "funding")
    }
    gate_passed = bool(
        evidence_verified
        and proof.get("passed") is True
        and all(component_pass.values())
        and identity.get("candidate_id")
        and identity.get("strategy_artifact_sha256")
        and identity.get("timerange")
    )
    absorption_key = hashlib.sha256(
        (
            task_id + "|" + str(evidence.get("content_sha256") or "") + "|"
            + str(proof.get("continuity_fingerprint") or "") + "|"
            + artifact_revision
        ).encode("utf-8")
    ).hexdigest()
    existing = {
        str(row.get("continuity_absorption_key") or "")
        for row in recent(CONTINUITY_LEDGER, max_bytes=16 * 1024 * 1024)
    }
    timestamp = now_iso()
    state = {
        "event": "futures_data_continuity_state",
        "schema_version": "futures_exact_window_continuity_v1",
        "timestamp": timestamp,
        "source": SOURCE,
        "task_id": task_id,
        "node_id": result.get("node_id") or evidence.get("node_id"),
        "candidate_id": identity.get("candidate_id"),
        "candidate_stage": identity.get("candidate_stage"),
        "strategy_artifact_sha256": identity.get("strategy_artifact_sha256"),
        "strategy_contract_sha256": identity.get("strategy_contract_sha256"),
        "pair": identity.get("pair"),
        "timeframe": identity.get("timeframe"),
        "timerange": identity.get("timerange"),
        "research_input_artifact_revision": artifact_revision,
        "research_input_artifact_id": research_artifact.get("artifact_id"),
        "research_input_artifact_version": research_artifact.get("artifact_version"),
        "startup_candle_count": identity.get("startup_candle_count"),
        "continuity_fingerprint": proof.get("continuity_fingerprint"),
        "components": components,
        "component_pass": component_pass,
        "continuity_gate_passed": gate_passed,
        "result_status": result.get("status") or details.get("result_status"),
        "failure_reason": details.get("failure_reason") or "",
        "evidence_ref": str(evidence.get("stored_as") or evidence.get("path") or ""),
        "evidence_sha256": evidence.get("content_sha256"),
        "evidence_file_verified": evidence_verified,
        "continuity_absorption_key": absorption_key,
        "post_absorption_action": (
            "rerun_same_hash_pinned_discovery_once"
            if gate_passed else "retry_only_failed_continuity_components"
        ),
        "positive": False,
        "near_positive": False,
        "promotion_decision": "not_applicable_data_quality",
        "verified_positive": 0,
        "forward_candidate": 0,
        "live_small_readiness": "NOT_READY",
        "live_forbidden": True,
    }
    is_new = absorption_key not in existing
    if is_new:
        append_jsonl(CONTINUITY_LEDGER, state)
        append_jsonl(
            EQ,
            {
                **state,
                "event": "execution_quality",
                "quality_dimension": "futures_exact_window_data_continuity",
                "absorbed_by": SOURCE,
                "strategy": "FUTURES_DATA_CONTINUITY_REPAIR",
                "verdict": (
                    "EXACT_WINDOW_CONTINUITY_PASSED"
                    if gate_passed else "EXACT_WINDOW_CONTINUITY_PARTIAL"
                ),
            },
        )
        append_jsonl(
            SELF_AUDIT,
            {
                "event": "self_audit_action",
                "timestamp": timestamp,
                "source": SOURCE,
                "action": "absorb_exact_window_futures_data_continuity",
                "status": "completed" if gate_passed else "partial",
                "task_id": task_id,
                "candidate_id": identity.get("candidate_id"),
                "continuity_fingerprint": proof.get("continuity_fingerprint"),
                "evidence_ref": state["evidence_ref"],
            },
        )
        if not gate_passed:
            append_jsonl(
                FAILURES,
                {
                    "event": "failure_pattern",
                    "timestamp": timestamp,
                    "source": SOURCE,
                    "pattern": "FUTURES_EXACT_WINDOW_CONTINUITY_INCOMPLETE",
                    "task_id": task_id,
                    "candidate_id": identity.get("candidate_id"),
                    "failed_components": [
                        name for name, passed in component_pass.items() if not passed
                    ],
                    "failure_reason": state["failure_reason"],
                    "immunity_rule": "No discovery retry or OOS transition without SHA-verified OHLCV, mark and funding continuity proof.",
                },
            )
    atomic_json(CONTINUITY_STATE, state)
    atomic_json(REPORT, state)
    print(json.dumps({
        "status": "absorbed",
        "absorbed_count": 1 if is_new else 0,
        "continuity_gate_passed": gate_passed,
        "task_id": task_id,
        "state_path": str(CONTINUITY_STATE),
        "report_path": str(REPORT),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
