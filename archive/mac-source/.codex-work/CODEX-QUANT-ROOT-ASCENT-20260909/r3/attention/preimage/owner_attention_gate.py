#!/usr/bin/env python3
"""State-change gate for the existing Owner-facing QQ cron projections."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(os.environ.get("QF_ROOT", "/opt/quant-fabric"))
LEDGER = ROOT / "14_ledgers" / "owner_attention_delivery.jsonl"
STATE = ROOT / "14_ledgers" / "owner_attention_delivery_state.json"
LOCK = ROOT / "14_ledgers" / ".owner_attention_delivery.lock"
ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?")
HEX_RE = re.compile(r"\b[0-9a-f]{12,64}\b", re.IGNORECASE)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalized(text: str) -> str:
    value = ISO_RE.sub("<timestamp>", text or "")
    value = re.sub(r"(?:generated_at|next_check|writer_time|timestamp)=\S+", lambda m: m.group(0).split("=", 1)[0] + "=<volatile>", value)
    value = HEX_RE.sub("<hex>", value)
    return re.sub(r"\s+", " ", value).strip()


def severity(text: str, category: str = "") -> str:
    upper = (text or "").upper()
    if any(token in upper for token in ("CRITICAL", "ERROR", "FAILED", "FAILURE", "断链", "异常", "OWNER_ACTION_REQUIRED")):
        return "ERROR"
    if any(token in upper for token in ("RECOVER", "RECOVERY", "恢复", "VERIFIED_POSITIVE", "NEW_EVIDENCE", "PROMOT")):
        return "RECOVERY_OR_POSITIVE"
    # Research-supply health is emitted by the existing autonomy projection.
    # Only an explicit detector escalation may override an otherwise routine
    # LOW_COST_WAIT; eligible and healthy states remain internal.
    if "RESEARCH_SUPPLY_ATTENTION=TRUE" in upper:
        return "ATTENTION"
    if any(token in upper for token in (
        "RESEARCH_SUPPLY_STATE=HEALTHY_WAIT",
        "RESEARCH_SUPPLY_STATE=HEALTHY_EVIDENCE_WAIT",
        "RESEARCH_SUPPLY_STATE=HISTORICAL_DEPTH_WAIT",
        "RESEARCH_SUPPLY_STATE=TRIAL_ELIGIBLE",
        "RESEARCH_SUPPLY_STATE=ACTIVE_RESEARCH",
    )):
        return "NORMAL_WAIT"
    # Routine wait and read-only projections may change counters or timestamps
    # without becoming actionable Owner attention.
    if "ORTHOGONAL_SAMPLE_WAIT" in upper or "NO_UNOBSERVED_EXECUTABLE_TYPED_OPPORTUNITY" in upper:
        return "NORMAL_WAIT"
    if category == "dual_machine_flow" and upper.startswith("WROTE /TMP/DUAL_MACHINE_FLOW.TXT LINES "):
        return "NORMAL_INTERNAL"
    if category == "cfb025_evidence_absorption" and upper.startswith("=== CFB-025 4H ABSORPTION @ ") and "WARN" not in upper and "ERROR" not in upper:
        return "NORMAL_INTERNAL"
    if "AUTONOMY_READ_ONLY_ALERT" in upper and "LOW_COST_WAIT" in upper and "RUNTIME_HEALTHY" in upper:
        return "NORMAL_WAIT"
    if "COLD_SILENT" in upper or not (text or "").strip():
        return "NORMAL_INTERNAL"
    return "ATTENTION"


def _load_state() -> dict:
    try:
        payload = json.loads(STATE.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _atomic_state(payload: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=STATE.parent, delete=False) as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
        temporary = Path(handle.name)
    os.replace(temporary, STATE)


def _append(row: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def should_deliver(job_id: str, text: str, category: str = "owner_cron") -> bool:
    """Return whether stdout should be exposed to the existing QQ delivery.

    The first observation and every stable-state transition are delivered.
    Identical repeated normal/attention output is retained locally but not
    sent again.  On audit/state failure this fails open to delivery.
    """
    content = text or ""
    fingerprint = hashlib.sha256(normalized(content).encode("utf-8")).hexdigest()
    level = severity(content, category)
    key = f"{category}:{job_id}"
    try:
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        with LOCK.open("a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            state = _load_state()
            observations = state.setdefault("observations", {})
            previous = observations.get(key) or {}
            same = previous.get("fingerprint") == fingerprint
            previous_level = previous.get("severity")
            normal_level = level in {"NORMAL_WAIT", "NORMAL_INTERNAL"}
            recovering = normal_level and previous_level in {"ERROR", "ATTENTION", "RECOVERY_OR_POSITIVE"}
            deliver = recovering or (not normal_level and not same)
            if recovering:
                reason = "recovery_to_normal"
            elif normal_level:
                reason = "normal_projection_suppressed"
            else:
                reason = "first_attention" if not previous else ("state_changed" if deliver else "unchanged_state")
            row = {
                "schema_version": "v10_ed1_owner_attention_delivery_v1",
                "event": "owner_attention_delivery_decision",
                "timestamp": now_iso(),
                "job_id": job_id,
                "category": category,
                "severity": level,
                "content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                "normalized_fingerprint": fingerprint,
                "action": "DELIVER" if deliver else "SUPPRESS",
                "reason": reason,
                "monitoring_preserved": True,
            }
            _append(row)
            observations[key] = {
                "fingerprint": fingerprint,
                "severity": level,
                "last_decision": row["action"],
                "observed_at": row["timestamp"],
            }
            state["schema_version"] = "v10_ed1_owner_attention_state_v1"
            state["updated_at"] = row["timestamp"]
            _atomic_state(state)
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            return deliver
    except Exception:
        # Never hide an error because the notification audit projection is
        # unavailable.  Delivery is the fail-open side of this projection.
        return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--category", default="owner_cron")
    parser.add_argument("--text", default="")
    args = parser.parse_args()
    return 0 if should_deliver(args.job_id, args.text, args.category) else 10


if __name__ == "__main__":
    raise SystemExit(main())
