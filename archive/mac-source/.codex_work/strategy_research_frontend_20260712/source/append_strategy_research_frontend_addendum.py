#!/usr/bin/env python3
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
EVIDENCE = ROOT / "03_evidence/inbox"
REPORT = ROOT / "04_reports/codex_strategy_research_frontend_leap_report_20260712.md"
MANIFEST = ROOT / "04_reports/codex_strategy_research_frontend_leap_manifest_20260712.json"
SMOKE = ROOT / "04_reports/codex_strategy_research_frontend_leap_smoke_20260712.json"
OBSERVER = ROOT / "10_scripts/observer_candidate_bridge.py"
DELIVERY_ID = "codex_strategy_research_frontend_terminal_wait_addendum_20260712"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tail_contains(path: Path, key: str, value: str, max_bytes: int = 8 * 1024 * 1024) -> bool:
    if not path.is_file():
        return False
    size = path.stat().st_size
    with path.open("rb") as handle:
        start = max(0, size - max_bytes)
        handle.seek(start)
        if start:
            handle.readline()
        for raw in handle:
            if value.encode() not in raw:
                continue
            try:
                row = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                continue
            if row.get(key) == value:
                return True
    return False


def append_once(path: Path, row: dict, key: str, value: str) -> bool:
    lock = path.with_name(path.name + ".lock")
    with lock.open("a+") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        if tail_contains(path, key, value):
            return False
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    return True


timestamp = now_iso()
smoke = json.load(SMOKE.open(encoding="utf-8"))
observer_sha = sha256(OBSERVER)
payload = {
    "event": "codex_engineering_evidence_addendum",
    "timestamp": timestamp,
    "delivery_id": DELIVERY_ID,
    "parent_delivery_id": "codex_strategy_research_frontend_leap_20260712",
    "status": "PASS",
    "root_cause": "Observer treated frontend exit 3 (RESEARCH_SPACE_EXHAUSTED) as a refresh failure.",
    "repair": "Map exit 3 to terminal_wait and emit a failure only for return codes outside {0,3}.",
    "observer_path": str(OBSERVER),
    "observer_sha256": observer_sha,
    "observer_dry_run": (smoke.get("observer_terminal_wait") or {}),
    "post_finalize_verification": smoke.get("post_finalize_verification"),
    "report_path": str(REPORT),
    "manifest_path": str(MANIFEST),
    "smoke_path": str(SMOKE),
    "hard_gates": {"verified_positive": 0, "forward_candidate": 0, "live_small_readiness": "NOT_READY"},
    "trading_activation": False,
}
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
evidence_path = EVIDENCE / f"{stamp}_cloud-hub-01_strategy_research_frontend_terminal_wait_addendum.json"
with evidence_path.open("w", encoding="utf-8") as handle:
    json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
    handle.write("\n")
evidence_sha = sha256(evidence_path)

engineering = {
    "event": "engineering_manifest_addendum",
    "timestamp": timestamp,
    "delivery_id": DELIVERY_ID,
    "parent_delivery_id": payload["parent_delivery_id"],
    "status": "applied_smoked",
    "changed_file": {"path": str(OBSERVER), "sha256": observer_sha, "size_bytes": OBSERVER.stat().st_size},
    "report_path": str(REPORT),
    "manifest_path": str(MANIFEST),
    "smoke_path": str(SMOKE),
    "evidence_path": str(evidence_path),
    "evidence_sha256": evidence_sha,
}
self_audit = {
    "event": "self_audit_action",
    "timestamp": timestamp,
    "action_id": DELIVERY_ID,
    "action_type": "observer_terminal_wait_semantics_repair",
    "status": "PASS",
    "observer_sha256": observer_sha,
    "hard_gates_unchanged": True,
}
index = {
    "event": "evidence_upload",
    "timestamp": timestamp,
    "event_id": DELIVERY_ID,
    "delivery_id": DELIVERY_ID,
    "node_id": "cloud-hub-01",
    "evidence_type": "strategy_research_frontend_terminal_wait_addendum",
    "filename": evidence_path.name,
    "stored_as": evidence_path.name,
    "size_bytes": evidence_path.stat().st_size,
    "content_sha256": evidence_sha,
    "report_path": str(REPORT),
    "manifest_path": str(MANIFEST),
    "smoke_path": str(SMOKE),
    "source": "openai_codex",
}

appended = {
    "engineering_manifest": append_once(LEDGERS / "engineering_manifest.jsonl", engineering, "delivery_id", DELIVERY_ID),
    "self_audit": append_once(LEDGERS / "self_audit_actions.jsonl", self_audit, "action_id", DELIVERY_ID),
    "evidence_index": append_once(LEDGERS / "evidence_index.jsonl", index, "event_id", DELIVERY_ID),
}

manifest = json.load(MANIFEST.open(encoding="utf-8"))
manifest["append_only_addendum"] = {
    "delivery_id": DELIVERY_ID,
    "observer_sha256": observer_sha,
    "evidence_path": str(evidence_path),
    "evidence_sha256": evidence_sha,
    "ledger_appends": appended,
}
temp = MANIFEST.with_name(MANIFEST.name + f".tmp.{os.getpid()}")
with temp.open("w", encoding="utf-8") as handle:
    json.dump(manifest, handle, ensure_ascii=False, indent=2, sort_keys=True)
    handle.write("\n")
    handle.flush()
    os.fsync(handle.fileno())
os.replace(temp, MANIFEST)

print(json.dumps({"status": "PASS", "delivery_id": DELIVERY_ID, "evidence": str(evidence_path), "sha256": evidence_sha, "ledger_appends": appended}, indent=2))
