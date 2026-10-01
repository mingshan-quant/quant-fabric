#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Activate the accepted V9 root through the V8 canonical transaction core."""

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
SCRIPTS = ROOT / "10_scripts"
POINTER = ROOT_SEED / "current_root_package.json"
POINTER_TEXT = ROOT_SEED / "current_root_package.txt"
ROOT_EVENT_LEDGER = ROOT / "14_ledgers" / "root_package_events.jsonl"
CANDIDATE = (
    ROOT_SEED
    / "candidates"
    / "distributed_quant_self_operating_root_v9_candidate_r1_20260824.txt"
)
ACTIVE_ROOT = ROOT_SEED / "distributed_quant_self_operating_root_v9.txt"
ROLLBACK = (
    ROOT
    / "08_backups"
    / "CODEX-V9-VALUE-GATE-20260824T144719Z"
    / "rollback_v9_root_to_v81.py"
)
EXPECTED_PARENT_VERSION = "V8.1"
EXPECTED_PARENT_ROOT_SHA256 = (
    "5a039dba68c5d71498289aac20068f20b64acc8c2dff515ccb684fd9dcd273f1"
)
EXPECTED_CANDIDATE_SHA256 = (
    "30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619"
)


sys.path.insert(0, str(SCRIPTS))
from active_root_contract import load_active_root  # noqa: E402
from canonical_delivery_registry import acceptance_contract_errors, sha256_file  # noqa: E402
from v8_canonical_kernel import CORE_LEDGER_NAMES, status as kernel_status, submit_command  # noqa: E402


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError(f"json_object_required:{path}")
    return value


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


def preflight() -> dict:
    ledger_root = (ROOT / "14_ledgers").resolve()
    ledger = ROOT_EVENT_LEDGER.resolve()
    if ledger.parent != ledger_root or ledger.name not in CORE_LEDGER_NAMES:
        raise RuntimeError(f"root_event_ledger_not_allowed:{ledger}")
    state = kernel_status(ROOT)
    if not state.get("initialized") or state.get("integrity") != "ok":
        raise RuntimeError("canonical_kernel_integrity_not_ok")
    if int(state.get("counts", {}).get("pending_outbox", -1)) != 0:
        raise RuntimeError("canonical_kernel_pending_outbox_nonzero")
    return {
        "kernel_integrity": state["integrity"],
        "pending_outbox": state["counts"]["pending_outbox"],
        "root_event_ledger": str(ledger),
        "kernel_sha256": sha256_file(SCRIPTS / "v8_canonical_kernel.py"),
    }


def validate_acceptance(acceptance_path: Path, manifest_path: Path) -> dict:
    acceptance = read_json(acceptance_path)
    errors = acceptance_contract_errors(acceptance)
    if errors:
        raise RuntimeError(f"acceptance_contract_invalid:{','.join(errors)}")
    if acceptance.get("decision") not in {"ACCEPTED", "ACCEPTED_WITH_NOTES"}:
        raise RuntimeError("acceptance_decision_not_accepted")
    if Path(str(acceptance.get("manifest_path"))).resolve() != manifest_path.resolve():
        raise RuntimeError("acceptance_manifest_path_mismatch")
    if acceptance.get("manifest_sha256") != sha256_file(manifest_path):
        raise RuntimeError("acceptance_manifest_sha256_mismatch")
    if acceptance.get("active_root_sha256") != EXPECTED_PARENT_ROOT_SHA256:
        raise RuntimeError("acceptance_parent_root_binding_mismatch")
    return acceptance


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--acceptance", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()
    acceptance_path = Path(args.acceptance).resolve()
    manifest_path = Path(args.manifest).resolve()

    active = load_active_root(ROOT)
    if (
        active.get("version") != EXPECTED_PARENT_VERSION
        or active.get("sha256") != EXPECTED_PARENT_ROOT_SHA256
    ):
        raise RuntimeError("activation_refused_parent_root_identity_mismatch")
    if sha256_file(CANDIDATE) != EXPECTED_CANDIDATE_SHA256:
        raise RuntimeError("candidate_root_integrity_failure")
    acceptance = validate_acceptance(acceptance_path, manifest_path)
    transition_preflight = preflight()
    activated_at = datetime.now(timezone.utc).isoformat()
    old_pointer = POINTER.read_bytes()
    old_pointer_text = POINTER_TEXT.read_bytes() if POINTER_TEXT.is_file() else None
    current = read_json(POINTER)
    candidate_bytes = CANDIDATE.read_bytes()
    atomic_bytes(ACTIVE_ROOT, candidate_bytes, 0o444)
    if sha256_file(ACTIVE_ROOT) != EXPECTED_CANDIDATE_SHA256:
        raise RuntimeError("active_root_copy_integrity_failure")

    pointer = {
        "schema_version": "quant-fabric-active-root-pointer-v9",
        "status": "active_root_package",
        "version": "V9",
        "current_root_package_version": "V9",
        "revision": "V9-R1-20260824",
        "current_root_package_title": "分布式量化协作组 V9 价值准入与可恢复数据源根包",
        "path": str(ACTIVE_ROOT),
        "sha256": EXPECTED_CANDIDATE_SHA256,
        "activated_at": activated_at,
        "canonical_owner": "cloud-hub-01 / Hermes",
        "canonical_finalization_status": "HERMES_SIGNED_ACCEPTED",
        "active_topology": current.get("active_topology") or ["cloud-hub-01", "local-01"],
        "retired_worker_nodes": current.get("retired_worker_nodes") or ["local-02"],
        "candidate_source_path": str(CANDIDATE),
        "source_manifest": str(manifest_path),
        "root_transition": "V8.1_OUTCOME_BLIND_INFORMATION_GAIN -> V9_VALUE_ADMISSION_AND_SOURCE_RESILIENCE",
        "previous_root": {
            "version": active["version"],
            "revision": current.get("revision"),
            "path": active["path"],
            "sha256": active["sha256"],
            "pointer_sha256": hashlib.sha256(old_pointer).hexdigest(),
        },
        "rollback": str(ROLLBACK),
        "runtime_worker_identity_source": current.get("runtime_worker_identity_source"),
        "canonical_transaction_core": current.get("canonical_transaction_core"),
        "engineering_autonomy": current.get("engineering_autonomy"),
        "operating_state": current.get("operating_state"),
        "trading_evidence": current.get("trading_evidence"),
        "boundary": current.get("boundary"),
        "canonical_acceptance": {
            "decision": acceptance["decision"],
            "delivery_id": acceptance["delivery_id"],
            "delivery_identity": acceptance["delivery_identity"],
            "manifest_sha256": acceptance["manifest_sha256"],
            "acceptance_path": str(acceptance_path),
            "acceptance_sha256": sha256_file(acceptance_path),
            "reviewed_at": acceptance["reviewed_at"],
            "reviewed_by": acceptance["reviewed_by"],
        },
    }
    pointer_bytes = (
        json.dumps(pointer, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    pointer_text = (
        "V9\n"
        "分布式量化协作组 V9 价值准入与可恢复数据源根包\n"
        f"{ACTIVE_ROOT}\n"
        f"{EXPECTED_CANDIDATE_SHA256}\n"
        "GENERATED_NON_CANONICAL_COMPATIBILITY_VIEW\n"
    ).encode("utf-8")
    try:
        atomic_bytes(POINTER, pointer_bytes)
        atomic_bytes(POINTER_TEXT, pointer_text)
        activated = load_active_root(ROOT)
        if activated.get("version") != "V9" or activated.get("sha256") != EXPECTED_CANDIDATE_SHA256:
            raise RuntimeError("post_switch_active_root_verification_failed")
        event = {
            "event": "root_package_activation",
            "timestamp": activated_at,
            "from_version": EXPECTED_PARENT_VERSION,
            "from_root_sha256": EXPECTED_PARENT_ROOT_SHA256,
            "to_version": "V9",
            "to_root_sha256": EXPECTED_CANDIDATE_SHA256,
            "delivery_identity": acceptance["delivery_identity"],
            "acceptance_sha256": sha256_file(acceptance_path),
            "root_transition_preflight": transition_preflight,
            "trading_gates_changed": False,
            "append_only_history_preserved": True,
        }
        command_id = "root_activation:" + hashlib.sha256(
            json.dumps(event, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        receipt = submit_command(
            command_id,
            "root_activation",
            [(ROOT_EVENT_LEDGER, event)],
            root=ROOT,
            metadata={"from": EXPECTED_PARENT_VERSION, "to": "V9"},
        )
    except Exception:
        atomic_bytes(POINTER, old_pointer)
        if old_pointer_text is not None:
            atomic_bytes(POINTER_TEXT, old_pointer_text)
        raise
    print(json.dumps({
        "status": "V9_ROOT_ACTIVATED",
        "active_root": activated,
        "commit_seq": receipt["commit_seq"],
        "commit_sha256": receipt["commit_sha256"],
        "pointer_sha256": sha256_file(POINTER),
        "root_transition_preflight": transition_preflight,
        "trading_gates_changed": False,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
