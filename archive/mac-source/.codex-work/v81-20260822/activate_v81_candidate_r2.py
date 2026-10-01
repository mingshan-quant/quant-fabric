#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Activate V8.1 R2 only after a valid Hermes canonical acceptance."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
ROOT_SEED = ROOT / "00_root_seed"
REPORTS = ROOT / "04_reports"
ACCEPTANCE_DIR = ROOT / "15_hub_acceptance"
SCRIPTS = ROOT / "10_scripts"
BACKUP = ROOT / "08_backups" / "CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT"
CANDIDATE = ROOT_SEED / "candidates" / "distributed_quant_self_operating_root_v8_1_candidate_r2_20260823.txt"
FINAL_ROOT = ROOT_SEED / "distributed_quant_self_operating_root_v8_1.txt"
POINTER = ROOT_SEED / "current_root_package.json"
POINTER_TEXT = ROOT_SEED / "current_root_package.txt"
ROOT_EVENT_LEDGER = ROOT / "14_ledgers" / "root_package_events.jsonl"
PREIMAGE_POINTER = BACKUP / "preimage_v81_root" / "current_root_package.json"
PREIMAGE_POINTER_TEXT = BACKUP / "preimage_v81_root" / "current_root_package.txt"
EXPECTED_V8_ROOT_SHA256 = "a1bffa1fea653ce1e3d3339a179e2b40fca81ee1b40ef87253e4dc4417797280"
EXPECTED_V8_POINTER_SHA256 = "10fd2425e5fbcf2b37f8bb434300cc8a43b2e9c97149fac46aa93af4bce0bef3"
EXPECTED_CANDIDATE_SHA256 = "5a039dba68c5d71498289aac20068f20b64acc8c2dff515ccb684fd9dcd273f1"
EXPECTED_KERNEL_SHA256 = "6aec8e4d8321b8cdfe12491ccdb984ae2c2369e1793a8163a243b76835e7a75d"
DELIVERY_ID = "v81_outcome_blind_information_gain_r2_20260823"
REVISION = "V8.1-R2-20260823"


sys.path.insert(0, str(SCRIPTS))
from active_root_contract import load_active_root  # noqa: E402
from canonical_delivery_registry import acceptance_contract_errors, read_json, sha256_file  # noqa: E402
from v8_canonical_kernel import CORE_LEDGER_NAMES, status as kernel_status, submit_command  # noqa: E402


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def atomic_bytes(path: Path, content: bytes, mode: int = 0o644) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("wb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, mode)
    os.replace(temporary, path)
    directory_fd = os.open(str(path.parent), os.O_DIRECTORY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def canonical_bytes(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def root_transition_preflight() -> dict:
    ledger_root = (ROOT / "14_ledgers").resolve()
    ledger = ROOT_EVENT_LEDGER.resolve()
    if ledger.parent != ledger_root or ledger.name not in CORE_LEDGER_NAMES:
        raise RuntimeError(f"root_event_ledger_not_allowed:{ledger}")
    if sha256_file(SCRIPTS / "v8_canonical_kernel.py") != EXPECTED_KERNEL_SHA256:
        raise RuntimeError("canonical_kernel_identity_mismatch")
    if not os.access(ledger_root, os.W_OK):
        raise RuntimeError("root_event_ledger_parent_not_writable")
    state = kernel_status(ROOT)
    if not state.get("initialized") or state.get("integrity") != "ok":
        raise RuntimeError("canonical_kernel_integrity_not_ok")
    if int(state.get("counts", {}).get("pending_outbox", -1)) != 0:
        raise RuntimeError("canonical_kernel_pending_outbox_nonzero")
    return {
        "kernel_sha256": EXPECTED_KERNEL_SHA256,
        "kernel_integrity": state["integrity"],
        "pending_outbox": state["counts"]["pending_outbox"],
        "root_event_ledger": str(ledger),
    }


def valid_acceptance(path: Path, active: dict) -> tuple[dict, Path, dict]:
    if not path.is_absolute() or path.parent.resolve() != ACCEPTANCE_DIR.resolve():
        raise RuntimeError("acceptance_path_outside_authority_dir")
    acceptance = read_json(path)
    errors = acceptance_contract_errors(acceptance)
    if errors:
        raise RuntimeError("acceptance_contract_invalid:" + ",".join(errors))
    if acceptance.get("decision") not in {"ACCEPTED", "ACCEPTED_WITH_NOTES"}:
        raise RuntimeError("acceptance_decision_not_accepted")
    if acceptance.get("reviewed_by") not in {"cloud-hub-01 / Hermes", "cloud-hub-01/Hermes"}:
        raise RuntimeError("acceptance_reviewer_not_hermes")
    if acceptance.get("delivery_id") != DELIVERY_ID:
        raise RuntimeError("delivery_id_mismatch")
    if acceptance.get("active_root_sha256") != active["sha256"]:
        raise RuntimeError("acceptance_not_bound_to_current_active_root")
    manifest_path = Path(str(acceptance.get("manifest_path") or "")).resolve()
    if manifest_path.parent != REPORTS.resolve() or not manifest_path.is_file():
        raise RuntimeError("manifest_not_in_reports")
    manifest = read_json(manifest_path)
    if manifest.get("delivery_id") != DELIVERY_ID:
        raise RuntimeError("manifest_delivery_id_mismatch")
    if manifest.get("immutable_delivery_manifest") is not True:
        raise RuntimeError("manifest_not_immutable_delivery")
    if manifest.get("candidate_root_sha256") != EXPECTED_CANDIDATE_SHA256:
        raise RuntimeError("manifest_candidate_root_mismatch")
    if manifest.get("candidate_status") != "CANDIDATE_NOT_ACTIVE":
        raise RuntimeError("manifest_candidate_status_invalid")
    return acceptance, manifest_path, manifest


def activate(acceptance_path: Path) -> dict:
    active = load_active_root(ROOT)
    if active["version"] != "V8.0" or active["sha256"] != EXPECTED_V8_ROOT_SHA256:
        raise RuntimeError("preactivation_active_root_changed_re_review_required")
    if active["pointer_sha256"] != EXPECTED_V8_POINTER_SHA256:
        raise RuntimeError("preactivation_pointer_changed_re_review_required")
    if sha256_file(PREIMAGE_POINTER) != EXPECTED_V8_POINTER_SHA256:
        raise RuntimeError("pointer_preimage_integrity_failure")
    if sha256_file(CANDIDATE) != EXPECTED_CANDIDATE_SHA256:
        raise RuntimeError("candidate_root_integrity_failure")
    acceptance, manifest_path, manifest = valid_acceptance(acceptance_path, active)
    preflight = root_transition_preflight()
    activated_at = now_iso()
    final_root_preimage = FINAL_ROOT.read_bytes() if FINAL_ROOT.is_file() else None
    atomic_bytes(FINAL_ROOT, CANDIDATE.read_bytes())
    if sha256_file(FINAL_ROOT) != EXPECTED_CANDIDATE_SHA256:
        raise RuntimeError("installed_root_integrity_failure")

    old_pointer = active["pointer"]
    pointer = {
        "schema_version": "quant-fabric-active-root-pointer-v8",
        "status": "active_root_package",
        "canonical_finalization_status": "HERMES_SIGNED_ACCEPTED",
        "current_root_package_title": "分布式量化协作组 V8.1 双生产节点独立信息增益根包",
        "current_root_package_version": "V8.1",
        "version": "V8.1",
        "revision": REVISION,
        "activated_at": activated_at,
        "path": str(FINAL_ROOT),
        "sha256": EXPECTED_CANDIDATE_SHA256,
        "active_topology": ["cloud-hub-01", "local-01"],
        "retired_worker_nodes": ["local-02"],
        "canonical_owner": "cloud-hub-01 / Hermes",
        "root_transition": "V8_EMBEDDED_TRANSACTION_CORE_AND_ECONOMIC_EVIDENCE_FIRST -> V8.1_OUTCOME_BLIND_INFORMATION_GAIN",
        "source_manifest": str(manifest_path),
        "candidate_source_path": str(CANDIDATE),
        "rollback": str(BACKUP / "rollback_v81_root_r2_to_v8.py"),
        "boundary": "Root activation does not create verified_positive, forward_candidate, live_small, fund, credential, or trading authorization.",
        "canonical_transaction_core": old_pointer.get("canonical_transaction_core") or {},
        "engineering_autonomy": old_pointer.get("engineering_autonomy") or {},
        "trading_evidence": old_pointer.get("trading_evidence") or {},
        "operating_state": {
            "mode": "LOW_COST_WAIT",
            "reason": "ORTHOGONAL_SAMPLE_WAIT",
            "reopen_condition": "changed data identity and one untested operator reaches 60 events"
        },
        "runtime_worker_identity_source": "/opt/quant-fabric/14_ledgers/latest_node_state.json",
        "previous_root": {
            "version": active["version"],
            "revision": active["revision"],
            "path": active["path"],
            "sha256": active["sha256"],
            "pointer_sha256": active["pointer_sha256"]
        },
        "canonical_acceptance": {
            "delivery_id": DELIVERY_ID,
            "delivery_identity": acceptance["delivery_identity"],
            "acceptance_path": str(acceptance_path),
            "acceptance_sha256": sha256_file(acceptance_path),
            "reviewed_at": acceptance["reviewed_at"],
            "reviewed_by": acceptance["reviewed_by"],
            "decision": acceptance["decision"],
            "manifest_sha256": acceptance["manifest_sha256"]
        }
    }
    pointer_text = (
        "V8.1\n"
        "分布式量化协作组 V8.1 双生产节点独立信息增益根包\n"
        f"{FINAL_ROOT}\n"
        f"{EXPECTED_CANDIDATE_SHA256}\n"
        "GENERATED_NON_CANONICAL_COMPATIBILITY_VIEW\n"
    ).encode("utf-8")
    try:
        atomic_bytes(POINTER, canonical_bytes(pointer))
        atomic_bytes(POINTER_TEXT, pointer_text)
        verified = load_active_root(ROOT)
        if verified["version"] != "V8.1" or verified["sha256"] != EXPECTED_CANDIDATE_SHA256:
            raise RuntimeError("postactivation_root_verification_failed")
        event = {
            "event": "root_package_activated",
            "timestamp": activated_at,
            "version": "V8.1",
            "revision": REVISION,
            "root_path": str(FINAL_ROOT),
            "root_sha256": EXPECTED_CANDIDATE_SHA256,
            "previous_root_sha256": active["sha256"],
            "delivery_id": DELIVERY_ID,
            "delivery_identity": acceptance["delivery_identity"],
            "manifest_sha256": acceptance["manifest_sha256"],
            "acceptance_sha256": sha256_file(acceptance_path),
            "reviewed_by": acceptance["reviewed_by"],
            "root_transition_preflight": preflight,
            "trading_gates_changed": False
        }
        command_id = "root_activation:" + hashlib.sha256(
            json.dumps(event, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        receipt = submit_command(
            command_id,
            "root_activation",
            [(ROOT_EVENT_LEDGER, event)],
            root=ROOT,
            metadata={"delivery_id": DELIVERY_ID, "root_sha256": EXPECTED_CANDIDATE_SHA256}
        )
    except Exception:
        atomic_bytes(POINTER, PREIMAGE_POINTER.read_bytes())
        if PREIMAGE_POINTER_TEXT.is_file():
            atomic_bytes(POINTER_TEXT, PREIMAGE_POINTER_TEXT.read_bytes())
        if final_root_preimage is None:
            FINAL_ROOT.unlink(missing_ok=True)
        else:
            atomic_bytes(FINAL_ROOT, final_root_preimage)
        raise
    return {
        "status": "V8_1_ACTIVE_AFTER_HERMES_ACCEPTANCE",
        "active_root": verified,
        "delivery_identity": acceptance["delivery_identity"],
        "root_activation_commit_seq": receipt["commit_seq"],
        "root_activation_commit_sha256": receipt["commit_sha256"],
        "root_transition_preflight": preflight,
        "trading_gates_changed": False
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--acceptance", required=True)
    args = parser.parse_args()
    result = activate(Path(args.acceptance).resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
