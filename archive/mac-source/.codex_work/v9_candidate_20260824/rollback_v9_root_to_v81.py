#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Restore the exact V8.1 pointer while preserving V9 append-only history."""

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
BACKUP = ROOT / "08_backups" / "CODEX-V9-VALUE-GATE-20260824T144719Z"
POINTER = ROOT_SEED / "current_root_package.json"
POINTER_TEXT = ROOT_SEED / "current_root_package.txt"
ROOT_EVENT_LEDGER = ROOT / "14_ledgers" / "root_package_events.jsonl"
PREIMAGE_POINTER = BACKUP / "current_root_package.json"
PREIMAGE_POINTER_TEXT = BACKUP / "current_root_package.txt"
EXPECTED_V81_POINTER_SHA256 = (
    "243629cdd3890784cb5755b43be517af77f0a9ddd9ed889be30dbd70fc542d80"
)
EXPECTED_V81_POINTER_TEXT_SHA256 = (
    "3ec4d9ecb99da740be1c61aca9149ccb16a73c8b43789fd9028b3bb3248b53e4"
)
EXPECTED_V9_ROOT_SHA256 = (
    "30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619"
)


sys.path.insert(0, str(SCRIPTS))
from active_root_contract import load_active_root  # noqa: E402
from canonical_delivery_registry import sha256_file  # noqa: E402
from v8_canonical_kernel import CORE_LEDGER_NAMES, status as kernel_status, submit_command  # noqa: E402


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
    }


def main() -> int:
    active = load_active_root(ROOT)
    if active.get("version") != "V9" or active.get("sha256") != EXPECTED_V9_ROOT_SHA256:
        raise RuntimeError("rollback_refused_active_root_is_not_expected_v9")
    if sha256_file(PREIMAGE_POINTER) != EXPECTED_V81_POINTER_SHA256:
        raise RuntimeError("v81_pointer_preimage_integrity_failure")
    if sha256_file(PREIMAGE_POINTER_TEXT) != EXPECTED_V81_POINTER_TEXT_SHA256:
        raise RuntimeError("v81_pointer_text_preimage_integrity_failure")
    transition_preflight = preflight()
    rolled_back_at = datetime.now(timezone.utc).isoformat()
    current_pointer = POINTER.read_bytes()
    current_pointer_text = POINTER_TEXT.read_bytes() if POINTER_TEXT.is_file() else None
    try:
        atomic_bytes(POINTER, PREIMAGE_POINTER.read_bytes())
        atomic_bytes(POINTER_TEXT, PREIMAGE_POINTER_TEXT.read_bytes())
        restored = load_active_root(ROOT)
        if restored.get("version") != "V8.1":
            raise RuntimeError("v81_pointer_restore_verification_failed")
        event = {
            "event": "root_package_rollback",
            "timestamp": rolled_back_at,
            "from_version": "V9",
            "from_root_sha256": EXPECTED_V9_ROOT_SHA256,
            "to_version": restored["version"],
            "to_root_sha256": restored["sha256"],
            "append_only_history_preserved": True,
            "runtime_patch_rollback_available": str(
                BACKUP / "rollback_v9_runtime_patch_to_v81.sh"
            ),
            "root_transition_preflight": transition_preflight,
            "trading_gates_changed": False,
        }
        command_id = "root_rollback:" + hashlib.sha256(
            json.dumps(event, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        receipt = submit_command(
            command_id,
            "root_rollback",
            [(ROOT_EVENT_LEDGER, event)],
            root=ROOT,
            metadata={"from": "V9", "to": "V8.1"},
        )
    except Exception:
        atomic_bytes(POINTER, current_pointer)
        if current_pointer_text is not None:
            atomic_bytes(POINTER_TEXT, current_pointer_text)
        raise
    print(json.dumps({
        "status": "V81_POINTER_RESTORED",
        "active_root": restored,
        "commit_seq": receipt["commit_seq"],
        "commit_sha256": receipt["commit_sha256"],
        "root_transition_preflight": transition_preflight,
        "append_only_history_preserved": True,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
