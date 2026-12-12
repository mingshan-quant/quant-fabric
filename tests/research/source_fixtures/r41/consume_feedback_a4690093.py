"""Consume confirmed native ROUND_CLOSED results, preserving legacy observations."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import time
import supply_core as S

ROOT = Path(r"D:\qf_thin")


def advance_cursor(state, run):
    sequences = {e["sequence"] for e in state["result_events"].values() if e["run_id"] == run}
    cursor = state["cursor_by_run"].get(run, 0)
    if type(cursor) is not int or cursor < 0:
        raise ValueError("historical_cursor_invalid")
    while cursor + 1 in sequences:
        cursor += 1
    state["cursor_by_run"][run] = cursor


def valid_result(row):
    required = ("run_id", "package_sha256", "strategy_class", "entry_order_id", "exit_order_id", "closed_at")
    return (isinstance(row, dict) and row.get("result_type") == "ROUND_CLOSED"
            and row.get("reconcile") == "PASS" and all(row.get(k) for k in required)
            and type(row.get("sequence")) is int and type(row.get("trade_id")) is int
            and row["sequence"] == row["trade_id"] and S.event_identity(row))


def consume(root=ROOT, hub=None, replenish=S.replenish):
    root = Path(root)
    hub = S.load(root / "inbox/hub_status.json", {}) if hub is None else hub
    sim = hub.get("simulation") or {}
    rows = sim.get("result_events") or []
    path = root / "state/feedback_consumed.json"
    report = {"checked_at": S.now(), "result_events": len(rows), "new_results": 0,
              "resumed_results": 0, "successors": [], "source_identity_conflicts": [],
              "prepared_runs_are_observations": True}
    with S.lock(root / "state/.core-feedback.lock"):
        state = S.load(path, {"consumed": []})
        state.setdefault("result_events", {})
        state.setdefault("cursor_by_run", {})
        if any(type(c) is not int or c < 0 for c in state["cursor_by_run"].values()):
            raise ValueError("historical_cursor_invalid")
        # Forward corrections live in the same state; historical entries and
        # historical cursors are not erased or rewritten to manufacture success.
        followups = state.setdefault("successor_followups", {})
        pending = state.get("pending_result")
        candidates = ([pending["event"]] if pending else []) + list(rows)
        for row in candidates:
            if not valid_result(row):
                continue
            key = S.digest([row["run_id"], "ROUND_CLOSED", row["trade_id"]])
            original = state["result_events"].get(key)
            historical_wait = original and original.get("result") == "NO_UNTRIED_FROZEN_IS_CANDIDATE"
            if original and not historical_wait:
                continue
            if followups.get(key, {}).get("status") == "SUCCESSOR_RESERVED":
                continue
            if historical_wait:
                missing = [field for field in ("event_id", "run_id", "sequence")
                           if field not in original or original[field] in (None, "")]
                if missing:
                    report["source_identity_conflicts"].append({"result_key": key,
                        "reason": "historical_identity_missing", "fields": missing})
                    continue
            # Match every identity field the old record actually retained.
            # Missing legacy fields stay missing; conflicting new rows cannot
            # repair history by silently substituting a different source event.
            known = [original or {}, followups.get(key, {}).get("parent", {})]
            fields = ("event_id", "run_id", "sequence", "trade_id", "package_sha256")
            conflicts = sorted({field for old in known for field in fields
                                if field in old and old[field] != row.get(field)})
            if conflicts:
                report["source_identity_conflicts"].append({"result_key": key,
                    "reason": "source_identity_conflict", "fields": conflicts})
                continue
            event_id = S.event_identity(row)
            parent = {"event_id": event_id, "result_key": key, "run_id": row["run_id"],
                      "package_sha256": row["package_sha256"], "trade_id": row["trade_id"],
                      "result_type": "ROUND_CLOSED", "sequence": row["sequence"]}
            parent = followups.get(key, {}).get("parent", parent)
            state["pending_result"] = {"event": row, "parent": parent}
            S.atomic(path, state)
            try:
                created = replenish(root, parent_feedback=parent, limit=1)
            except BlockingIOError:
                report["waiting"] = "bounded_ready_queue_full"
                break
            if not created:
                previous = followups.get(key, {})
                followups[key] = {"status": "WAITING_LEGAL_CANDIDATE", "parent": parent,
                    "historical_consumption_preserved": bool(historical_wait),
                    "waiting_since": previous.get("waiting_since", S.now()),
                    "checked_at": S.now(),
                    "next_check_utc": datetime.fromtimestamp(time.time()+30, timezone.utc).isoformat().replace("+00:00", "Z"),
                    "responsible_program": "producer.loop.SideWork",
                    "release_condition": "Existing replenish returns a genuinely untried authorized candidate; no replay, range extension or OOS tuning implied."}
                S.atomic(path, state)
                report.update(waiting="NO_UNTRIED_FROZEN_IS_CANDIDATE", pending_result_key=key,
                              successor_created=False)
                break  # Preserve the complete event for the next original poll.
            entry = {"event_id": event_id, "run_id": row["run_id"], "sequence": row["sequence"],
                     "consumed_at": S.now(), "successor_batches": sorted({j["batch_id"] for j in created}),
                     "successor_candidates": [j["candidate_hash"] for j in created],
                     "result": "SUCCESSOR_RESERVED"}
            if historical_wait or key in followups:
                followups[key] = {**followups.get(key, {}), "status": "SUCCESSOR_RESERVED",
                    "parent": parent, "historical_consumption_preserved": bool(historical_wait),
                    "resolved_at": S.now(), "successor_batches": entry["successor_batches"],
                    "successor_candidates": entry["successor_candidates"]}
            if not historical_wait:
                state["result_events"][key] = entry
            state.pop("pending_result", None)
            S.atomic(path, state)
            advance_cursor(state, row["run_id"])
            S.atomic(path, state)
            report["resumed_results" if historical_wait else "new_results"] += 1
            report["successors"].extend(entry["successor_batches"])
        report["truncated_source"] = bool(sim.get("result_truncated"))
        report["unverified_observations"] = len(sim.get("prepared_runs") or [])
        report["unresolved_historical_results"] = sum(
            e.get("result") == "NO_UNTRIED_FROZEN_IS_CANDIDATE"
            and followups.get(k, {}).get("status") != "SUCCESSOR_RESERVED"
            for k, e in state["result_events"].items())
        # A crash after durable consumption may leave only the derived cursor behind.
        for entry in state["result_events"].values():
            run = entry["run_id"]
            advance_cursor(state, run)
        S.atomic(path, state)
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args()
    try:
        print(S.canonical(consume(args.root)).decode())
        return 0
    except (ValueError, OSError, KeyError) as exc:
        print("feedback_error", type(exc).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
