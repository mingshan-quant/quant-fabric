#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Restore the exact V8 pointer from V8.1 R2 and preserve append-only history."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
ROOT_SEED = ROOT / "00_root_seed"
SCRIPTS = ROOT / "10_scripts"
BACKUP = ROOT / "08_backups" / "CODEX-V81-BLIND-HYPOTHESIS-20260822T134500BJT"
POINTER = ROOT_SEED / "current_root_package.json"
POINTER_TEXT = ROOT_SEED / "current_root_package.txt"
ROOT_EVENT_LEDGER = ROOT / "14_ledgers" / "root_package_events.jsonl"
PREIMAGE_POINTER = BACKUP / "preimage_v81_root" / "current_root_package.json"
PREIMAGE_POINTER_TEXT = BACKUP / "preimage_v81_root" / "current_root_package.txt"
EXPECTED_V8_POINTER_SHA256 = "10fd2425e5fbcf2b37f8bb434300cc8a43b2e9c97149fac46aa93af4bce0bef3"
EXPECTED_V81_ROOT_SHA256 = "5a039dba68c5d71498289aac20068f20b64acc8c2dff515ccb684fd9dcd273f1"
EXPECTED_KERNEL_SHA256 = "6aec8e4d8321b8cdfe12491ccdb984ae2c2369e1793a8163a243b76835e7a75d"


sys.path.insert(0, str(SCRIPTS))
from active_root_contract import load_active_root  # noqa: E402
from v8_canonical_kernel import CORE_LEDGER_NAMES, status as kernel_status, submit_command  # noqa: E402


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_bytes(path: Path, content: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("wb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, 0o644)
    os.replace(temporary, path)
    directory_fd = os.open(str(path.parent), os.O_DIRECTORY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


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


def main() -> int:
    active = load_active_root(ROOT)
    if active["version"] != "V8.1" or active["sha256"] != EXPECTED_V81_ROOT_SHA256:
        raise RuntimeError("rollback_refused_active_root_is_not_expected_v81")
    if sha256_file(PREIMAGE_POINTER) != EXPECTED_V8_POINTER_SHA256:
        raise RuntimeError("v8_pointer_preimage_integrity_failure")
    preflight = root_transition_preflight()
    rolled_back_at = datetime.now(timezone.utc).isoformat()
    current_pointer = POINTER.read_bytes()
    current_pointer_text = POINTER_TEXT.read_bytes() if POINTER_TEXT.is_file() else None
    try:
        atomic_bytes(POINTER, PREIMAGE_POINTER.read_bytes())
        if PREIMAGE_POINTER_TEXT.is_file():
            atomic_bytes(POINTER_TEXT, PREIMAGE_POINTER_TEXT.read_bytes())
        restored = load_active_root(ROOT)
        if restored["version"] != "V8.0":
            raise RuntimeError("v8_pointer_restore_verification_failed")
        event = {
            "event": "root_package_rollback",
            "timestamp": rolled_back_at,
            "from_version": "V8.1",
            "from_root_sha256": EXPECTED_V81_ROOT_SHA256,
            "to_version": restored["version"],
            "to_root_sha256": restored["sha256"],
            "append_only_history_preserved": True,
            "controller_rollback_available": str(BACKUP / "rollback_v81_controller_v7_to_v6.sh"),
            "worker_rollback_available": str(BACKUP / "rollback_v81_to_v80.sh"),
            "root_transition_preflight": preflight,
            "trading_gates_changed": False
        }
        command_id = "root_rollback:" + hashlib.sha256(
            json.dumps(event, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        receipt = submit_command(
            command_id,
            "root_rollback",
            [(ROOT_EVENT_LEDGER, event)],
            root=ROOT,
            metadata={"from": "V8.1", "to": restored["version"]}
        )
    except Exception:
        atomic_bytes(POINTER, current_pointer)
        if current_pointer_text is not None:
            atomic_bytes(POINTER_TEXT, current_pointer_text)
        raise
    print(json.dumps({
        "status": "V8_POINTER_RESTORED",
        "active_root": restored,
        "commit_seq": receipt["commit_seq"],
        "commit_sha256": receipt["commit_sha256"],
        "root_transition_preflight": preflight,
        "append_only_history_preserved": True
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
