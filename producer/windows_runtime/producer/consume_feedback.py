"""Consume confirmed native ROUND_CLOSED results, preserving legacy observations."""
import argparse
from pathlib import Path
import supply_core as S

ROOT = Path(r"D:\qf_thin")


def advance_cursor(state, run):
    sequences = {e["sequence"] for e in state["result_events"].values() if e["run_id"] == run}
    cursor = 0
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
              "successors": [], "prepared_runs_are_observations": True}
    with S.lock(root / "state/.core-feedback.lock"):
        state = S.load(path, {"consumed": []})
        state.setdefault("result_events", {})
        state.setdefault("cursor_by_run", {})
        pending = state.get("pending_result")
        candidates = ([pending["event"]] if pending else []) + list(rows)
        for row in candidates:
            if not valid_result(row):
                continue
            key = S.digest([row["run_id"], "ROUND_CLOSED", row["trade_id"]])
            if key in state["result_events"]:
                continue
            event_id = S.event_identity(row)
            parent = {"event_id": event_id, "result_key": key, "run_id": row["run_id"],
                      "package_sha256": row["package_sha256"], "trade_id": row["trade_id"],
                      "result_type": "ROUND_CLOSED", "sequence": row["sequence"]}
            state["pending_result"] = {"event": row, "parent": parent}
            S.atomic(path, state)
            try:
                created = replenish(root, parent_feedback=parent, limit=1)
            except BlockingIOError:
                report["waiting"] = "bounded_ready_queue_full"
                break
            entry = {"event_id": event_id, "run_id": row["run_id"], "sequence": row["sequence"],
                     "consumed_at": S.now(), "successor_batches": sorted({j["batch_id"] for j in created}),
                     "successor_candidates": [j["candidate_hash"] for j in created],
                     "result": "SUCCESSOR_RESERVED" if created else "NO_UNTRIED_FROZEN_IS_CANDIDATE"}
            state["result_events"][key] = entry
            state.pop("pending_result", None)
            S.atomic(path, state)
            advance_cursor(state, row["run_id"])
            S.atomic(path, state)
            report["new_results"] += 1
            report["successors"].extend(entry["successor_batches"])
        report["truncated_source"] = bool(sim.get("result_truncated"))
        report["unverified_observations"] = len(sim.get("prepared_runs") or [])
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
