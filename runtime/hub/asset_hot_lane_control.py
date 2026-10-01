#!/usr/bin/env python3
"""Asset HOT lane control for cloud-hub task scheduling.

Hub-only engineering guard.  It does not operate worker hosts and does not
authorize live trading.  It writes an auditable HOT lane state and can decorate
an existing validation payload with protected priority/lease fields.
"""

import argparse
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path("/opt/quant-fabric")
LEDGERS = ROOT / "14_ledgers"
REPORTS = ROOT / "04_reports"
STATE = LEDGERS / "asset_hot_lane_state.json"
SELF_AUDIT = LEDGERS / "self_audit_actions.jsonl"
FAILURE_PATTERNS = LEDGERS / "failure_patterns.jsonl"
RULE_AUDIT = LEDGERS / "rule_self_audit.jsonl"


def now():
    return datetime.now(timezone.utc)


def now_iso():
    return now().isoformat()


def sha(path):
    p = Path(path)
    if not p.exists():
        return ""
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def append_jsonl(path, rec):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")


def normalize_asset(asset):
    text = str(asset or "").strip().upper().replace(" ", "")
    if ":" in text:
        text = text.split(":", 1)[0]
    return text


def decorate_payload(payload_path, asset, expires_at, campaign_id, output_path=None):
    payload_path = Path(payload_path)
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    tasks = payload.get("tasks") or []
    decorated = []
    for item in tasks:
        task = dict(item)
        params = dict(task.get("params") or {})
        pair = params.get("pair") or item.get("pair") or asset
        if normalize_asset(pair) != normalize_asset(asset):
            # REJECT non-HOT asset: log and skip, do NOT pass through
            append_jsonl(SELF_AUDIT, {"event": "self_audit_action", "action_id": f"hot-lane-reject-{now().strftime('%Y%m%d%H%M%S')}", "timestamp": now_iso(), "dimension": "stability", "status": "rejected_non_hot_asset", "pair": pair, "hot_lane_asset": asset, "reason": "V5.0 BNB-only HOT lane: non-BNB asset rejected"})
            continue
        params.update({
            "protected": True,
            "hot_lane": True,
            "hot_lane_asset": asset,
            "protected_lease_until": expires_at,
            "campaign_id": campaign_id,
            "task_source": "hot_lane_validation",
            "priority": 100,
        })
        task.update({
            "priority": 100,
            "protected": True,
            "hot_lane": True,
            "hot_lane_asset": asset,
            "protected_lease_until": expires_at,
            "campaign_id": campaign_id,
            "params": params,
        })
        decorated.append(task)
    out = {
        "generated_at": now_iso(),
        "generated_by": "asset_hot_lane_control_v1",
        "source_payload": str(payload_path),
        "source_payload_sha256": sha(payload_path),
        "asset": asset,
        "campaign_id": campaign_id,
        "protected_lease_until": expires_at,
        "tasks": decorated,
        "scope": "payload only; Hub must append through safe task ingestion",
        "live_forbidden": True,
    }
    if output_path is None:
        slug = normalize_asset(asset).replace("/", "_").lower()
        output_path = REPORTS / f"ENG-BNB-P2-{slug}-protected-validation-tasks-{now().strftime('%Y%m%dT%H%M%SZ')}.json"
    output_path = Path(output_path)
    atomic_json(output_path, out)
    return output_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["enable", "release", "status"])
    parser.add_argument("--asset", default="BNB/USDT:USDT")
    parser.add_argument("--minutes", type=int, default=30)
    parser.add_argument("--campaign-id", default="")
    parser.add_argument("--reason", default="")
    parser.add_argument("--payload", default="")
    args = parser.parse_args()

    campaign_id = args.campaign_id or f"hot_lane_{normalize_asset(args.asset).replace('/', '_').lower()}_{now().strftime('%Y%m%dT%H%M%SZ')}"
    if args.action == "status":
        state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
        print(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))
        return

    if args.action == "release":
        state = {
            "active": False,
            "asset": args.asset,
            "released_at": now_iso(),
            "released_by": "asset_hot_lane_control_v1",
            "reason": args.reason or "manual_release",
        }
        atomic_json(STATE, state)
        append_jsonl(SELF_AUDIT, {"event": "self_audit_action", "action_id": f"asset-hot-lane-release-{now().strftime('%Y%m%d%H%M%S')}", "timestamp": now_iso(), "dimension": "efficiency", "status": "released", "hot_lane": state})
        print(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))
        return

    expires_at = (now() + timedelta(minutes=max(1, args.minutes))).isoformat()
    protected_payload = ""
    if args.payload:
        protected_payload = str(decorate_payload(args.payload, args.asset, expires_at, campaign_id))
    state = {
        "active": True,
        "asset": args.asset,
        "asset_normalized": normalize_asset(args.asset),
        "started_at": now_iso(),
        "expires_at": expires_at,
        "duration_minutes": args.minutes,
        "campaign_id": campaign_id,
        "reason": args.reason or "protected_validation_window",
        "observer_throttle": "pause_task_generation",
        "daemon_task_generation_throttle": "pause_routine_waterline_tasks",
        "claim_policy": "protected_hot_priority_first_then_priority_then_fifo",
        "pool_health_policy": "do_not_clean_protected_hot_tasks_before_lease_expiry",
        "protected_validation_payload": protected_payload,
        "live_forbidden": True,
        "deploy_forbidden": True,
    }
    atomic_json(STATE, state)
    append_jsonl(SELF_AUDIT, {"event": "self_audit_action", "action_id": f"asset-hot-lane-enable-{now().strftime('%Y%m%d%H%M%S')}", "timestamp": now_iso(), "dimension": "efficiency", "status": "enabled", "hot_lane": state})
    append_jsonl(FAILURE_PATTERNS, {"event": "failure_pattern_observed", "pattern_id": "task_starvation_by_observer", "created_at": now_iso(), "severity": "high", "detected_by": "asset_hot_lane_control_v1", "root_cause": "Observer/daemon routine tasks and FIFO/cleanup semantics can starve protected single-asset validation tasks.", "immunity_rule": "When asset_hot_lane_state.active=true, observer/daemon routine task generation pauses, claim sorts protected HOT tasks first, and pool_health protects HOT tasks until lease expiry."})
    append_jsonl(RULE_AUDIT, {"event": "rule_self_audit", "timestamp": now_iso(), "rule_id": "ASSET_HOT_LANE_PRIORITY_PROTECTION_V1", "status": "active", "asset": args.asset, "rule": "Protected HOT lane tasks must outrank observer/daemon COLD/WARM tasks; same priority falls back to FIFO; live remains forbidden."})
    print(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
