"""R41: durable result reception precedes independent, idempotent disposition.

The published sequence remains trade_id; it is not a transport sequence.  Every
poll rescans the bounded projection. Legacy per-run cursors are preserved, never
used to skip events or to assert completeness. No economic benefit is inferred
from receipt, parent linkage or successor reservation.
"""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import time
import re
import supply_core as S

ROOT = Path(r"D:\qf_thin")
MAX_SOURCE = 50000
MAX_SOURCES = 64
MAX_SOURCE_BYTES = 4 * 1024 * 1024
IDENTITY_FIELDS = ("event_id", "run_id", "result_type", "sequence", "trade_id",
                   "package_sha256", "strategy_class", "entry_order_id", "exit_order_id", "closed_at",
                   "entry_order_ids", "exit_order_ids", "pair", "mode")


def advance_cursor(state, run):
    """Compatibility accessor only: trade IDs do not establish a contiguous stream."""
    cursor = state.setdefault("cursor_by_run", {}).setdefault(run, 0)
    if type(cursor) is not int or cursor < 0:
        raise ValueError("historical_cursor_invalid")
    return cursor


def result_error(row):
    if type(row) is not dict:
        return "result_not_object"
    if row.get("result_type") != "ROUND_CLOSED":
        return "result_type"
    if row.get("reconcile") != "PASS":
        return "result_reconcile"
    for name in ("run_id", "package_sha256", "strategy_class", "entry_order_id", "exit_order_id", "closed_at"):
        if type(row.get(name)) is not str or not row[name]:
            return "result_missing_or_invalid_" + name
    if any(type(row.get(k)) is not int or not 0 < row[k] <= 2**53-1 for k in ("sequence", "trade_id")):
        return "result_sequence_type_or_range"
    if row["sequence"] != row["trade_id"]:
        return "result_sequence_trade_id_mismatch"
    if type(row.get("event_id")) is not str or not 0 < len(row["event_id"]) <= 256:
        return "result_event_identity"
    if not re.fullmatch(r"[0-9a-f]{64}", row["package_sha256"]):
        return "result_package_hash"
    try:
        closed = datetime.fromisoformat(row["closed_at"].replace("Z", "+00:00"))
        if closed.tzinfo is None:
            return "result_closed_at_timezone"
    except ValueError:
        return "result_closed_at"

    return None


def current_result_error(row):
    """The CURRENT_GET path verifies the existing Hub v1 shape, not legacy hints."""
    error = result_error(row)
    if error:
        return error
    if row.get("event_type") != "ROUND_CLOSED" or row.get("mode") != "DRYRUN":
        return "result_event_type_or_mode"
    if row.get("pair") not in ("ETH/USDT:USDT", "BNB/USDT:USDT", "BTC/USDT:USDT"):
        return "result_pair"
    for field in ("entry_order_ids", "exit_order_ids"):
        values = row.get(field)
        if (type(values) is not list or not 1 <= len(values) <= 128
                or any(type(x) is not str or not x.startswith("dry_run_") or len(x) > 256 for x in values)
                or len(set(values)) != len(values)):
            return "result_order_list"
    if (row["entry_order_id"] != row["entry_order_ids"][0]
            or row["exit_order_id"] != row["exit_order_ids"][-1]
            or set(row["entry_order_ids"]) & set(row["exit_order_ids"])):
        return "result_order_binding"
    expected = "round-" + S.digest({"run_id": row["run_id"], "event_type": "ROUND_CLOSED", "sequence": row["trade_id"]})
    if row["event_id"] != expected:
        return "result_canonical_event_identity"
    if (type(row.get("snapshot_sha256")) is not str
            or not re.fullmatch(r"[0-9a-f]{64}", row["snapshot_sha256"])):
        return "result_snapshot_hash"
    try:
        at = datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
        closed = datetime.fromisoformat(row["closed_at"].replace("Z", "+00:00"))
        if at.tzinfo is None or closed > at:
            return "result_observation_time"
    except (ValueError, TypeError, KeyError, AttributeError):
        return "result_observation_time"
    if row.get("qualification") != "NOT_EVALUATED":
        return "result_qualification_v1"
    return None


def valid_result(row):
    return result_error(row) is None


def result_key(row):
    return S.digest([row["run_id"], "ROUND_CLOSED", row["trade_id"]])


def _source(root, hub):
    path = root / "inbox/hub_status.json"
    raw = None
    if path.exists():
        if path.is_symlink() or path.stat().st_size > MAX_SOURCE:
            raise ValueError("feedback_source_boundary")
        raw = path.read_bytes()
        import json
        document = json.loads(raw)
        if hub is None:
            hub = document
        elif document != hub:
            raise ValueError("feedback_source_changed_retry_full_get")
    hub = {} if hub is None else hub
    if type(hub) is not dict or type(hub.get("simulation", {})) is not dict:
        raise ValueError("feedback_source_schema")
    representation = "HTTP_BODY_AS_RECEIVED" if raw is not None else "CANONICAL_CALLER_INPUT_NOT_WIRE"
    raw = S.canonical(hub) if raw is None else raw
    if len(raw) > MAX_SOURCE:
        raise ValueError("feedback_source_boundary")
    return hub, raw, representation


def _save_source(root, raw, representation):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_SOURCE:
        raise ValueError("feedback_source_boundary")
    folder = root / "state/feedback_sources"
    folder.mkdir(parents=True, exist_ok=True)
    if folder.is_symlink():
        raise ValueError("feedback_source_directory")
    digest = S.digest(raw)
    path = folder / (digest + ".json")
    if not path.exists():
        files = list(folder.iterdir())
        if any(p.is_symlink() or not p.is_file() for p in files):
            raise ValueError("feedback_source_directory")
        if len(files) >= MAX_SOURCES or sum(p.stat().st_size for p in files) + len(raw) > MAX_SOURCE_BYTES:
            raise ValueError("feedback_source_budget")
    S.exclusive(path, raw)
    return {"path": "state/feedback_sources/" + path.name, "sha256": digest,
            "bytes": len(raw), "representation": representation}


def _diagnostic_policy(root, row):
    """Only a fixed Main-issued exact binding permits diagnostic no-action."""
    policy = S.load(root / "freeze/feedback_policy.json", {})
    if not policy:
        return None
    if (type(policy) is not dict or policy.get("schema_version") != 1
            or type(policy.get("diagnostic_packages")) is not list):
        raise ValueError("feedback_policy_schema")
    for binding in policy["diagnostic_packages"]:
        if (type(binding) is not dict or set(binding) != {
                "package_sha256", "strategy_class", "reason", "evidence_ref"}
                or any(type(v) is not str or not v for v in binding.values())):
            raise ValueError("feedback_policy_binding")
        if (binding["package_sha256"] == row["package_sha256"]
                and binding["strategy_class"] == row["strategy_class"]):
            return binding
    return None


def consume(root=ROOT, hub=None, replenish=S.replenish):
    root = Path(root)
    hub, raw, representation = _source(root, hub)
    sim = hub.get("simulation") or {}
    rows = sim.get("result_events") or []
    if type(rows) is not list:
        raise ValueError("feedback_results_schema")
    path = root / "state/feedback_consumed.json"
    report = {"checked_at": S.now(), "result_events": len(rows), "new_results": 0,
              "durably_received": 0, "received_from_current_get": 0, "received_from_legacy_pending": 0,
              "invalid_results": 0, "resumed_results": 0, "source_bound_unresolved": [],
              "applied_results": 0, "diagnostic_no_action": 0, "successors": [],
              "source_identity_conflicts": [], "prepared_runs_are_observations": True}
    with S.lock(root / "state/.core-feedback.lock"):
        state = S.load(path, {"consumed": []})
        state.setdefault("result_events", {})
        state.setdefault("cursor_by_run", {})
        if any(type(c) is not int or c < 0 for c in state["cursor_by_run"].values()):
            raise ValueError("historical_cursor_invalid")
        receptions = state.setdefault("receptions", {})
        rejected = state.setdefault("rejected_results", {})
        followups = state.setdefault("successor_followups", {})
        state["cursor_semantics"] = "LEGACY_PRESERVED_NOT_A_TRANSPORT_WATERMARK"
        pending = state.get("pending_result")
        legacy_rows = [pending["event"]] if pending and type(pending.get("event")) is dict else []
        snapshot_ref = None
        legacy_refs = {}
        def source_ref():
            nonlocal snapshot_ref
            if snapshot_ref is None:
                snapshot_ref = _save_source(root, raw, representation)
            return snapshot_ref
        def row_ref(row, origin):
            return (source_ref() if origin == "CURRENT_GET" else
                    legacy_refs[S.digest(row)])
        if "first_full_get" not in state:
            state["first_full_get"] = source_ref()
            S.atomic(path, state)
        # Phase 1 is durable reception of ALL rows, independent of available work.
        for row, origin in [(r, "LEGACY_PENDING") for r in legacy_rows] + [(r, "CURRENT_GET") for r in rows]:
            if origin == "LEGACY_PENDING":
                legacy_raw = S.canonical(row)
                legacy_hash = S.digest(legacy_raw)
                try:
                    legacy_refs[legacy_hash] = _save_source(
                        root, legacy_raw, "CANONICAL_LEGACY_PENDING_EVENT_NOT_HTTP")
                except ValueError as exc:
                    if str(exc) not in ("feedback_source_boundary", "feedback_source_budget"):
                        raise
                    # Keep the existing pending field intact. It remains the
                    # recoverable original, but is NOT an immutable source copy
                    # or a received event. This one row cannot starve new GETs.
                    old = rejected.setdefault(legacy_hash, {
                        "reason": "SOURCE_BOUND_UNRESOLVED", "origin": origin,
                        "first_seen_at": S.now(), "attempts": 0,
                        "raw_sha256": legacy_hash,
                        "source_ref": {"path": "state/feedback_consumed.json",
                            "state_field": "pending_result.event", "event_sha256": legacy_hash,
                            "bytes": len(legacy_raw),
                            "representation": "PRESERVED_PENDING_FIELD_NOT_IMMUTABLE_SOURCE_COPY"}})
                    old.update(attempts=old.get("attempts", 0)+1, last_seen_at=S.now(),
                               source_error=str(exc), acknowledged=False)
                    report["source_bound_unresolved"].append({
                        "raw_sha256": legacy_hash, "origin": origin,
                        "reason": "SOURCE_BOUND_UNRESOLVED", "source_error": str(exc)})
                    S.atomic(path, state)
                    continue
            reason = current_result_error(row) if origin == "CURRENT_GET" else result_error(row)
            if reason:
                key = S.digest(row)
                report["invalid_results"] += 1
                old = rejected.get(key)
                if old is None:
                    rejected[key] = {"reason": reason, "first_seen_at": S.now(), "attempts": 1,
                        "raw_sha256": key, "origin": origin,
                        "source_ref": row_ref(row, origin)}
                else:
                    old["attempts"] += 1
                    old["last_seen_at"] = S.now()
                S.atomic(path, state)
                continue
            key = result_key(row)
            stable = {k: row.get(k) for k in IDENTITY_FIELDS}
            original = receptions.get(key)
            if original:
                conflicts = [k for k in IDENTITY_FIELDS if original["identity"].get(k) != stable[k]]
                if conflicts:
                    conflict_key = S.digest(stable)
                    old = rejected.get(conflict_key)
                    if old is None:
                        rejected[conflict_key] = {"reason": "source_identity_conflict", "fields": conflicts,
                            "result_key": key, "first_seen_at": S.now(), "raw_sha256": S.digest(row),
                            "source_ref": row_ref(row, origin), "attempts": 1}
                    else:
                        old.update(attempts=old.get("attempts", 1)+1, last_seen_at=S.now())
                    report["source_identity_conflicts"].append({"result_key": key, "fields": conflicts})
                    S.atomic(path, state)
                continue
            legacy_parent = (pending.get("parent", {}) if pending and valid_result(pending.get("event"))
                             and result_key(pending["event"]) == key else {})
            known = [state["result_events"].get(key, {}), followups.get(key, {}).get("parent", {}), legacy_parent]
            conflicts = sorted({field for old in known for field in IDENTITY_FIELDS
                                if field in old and old[field] != stable[field]})
            if conflicts:
                conflict_key = S.digest(stable)
                old = rejected.get(conflict_key)
                if old is None:
                    rejected[conflict_key] = {"reason": "historical_identity_conflict", "fields": conflicts,
                        "result_key": key, "first_seen_at": S.now(), "raw_sha256": S.digest(row),
                        "source_ref": row_ref(row, origin), "attempts": 1}
                else:
                    old.update(attempts=old.get("attempts", 1)+1, last_seen_at=S.now())
                report["source_identity_conflicts"].append({"result_key": key, "fields": conflicts})
                S.atomic(path, state)
                continue
            receptions[key] = {"identity": stable, "event": row, "received_at": S.now(),
                "origin": origin, "first_event_sha256": S.digest(row),
                "source_ref": row_ref(row, origin),
                "status": "DURABLY_RECEIVED", "application": "NOT_APPLIED"}
            S.atomic(path, state)
            report["durably_received"] += 1
            report["received_from_current_get" if origin == "CURRENT_GET" else "received_from_legacy_pending"] += 1
        # Existing status v1 bounds both runs and results without a full-stream
        # coverage proof/pagination. This records only VISIBLE projection receipt;
        # it is never a no-loss transport watermark or a per-run trade cursor.
        sources = sim.get("result_sources")
        complete = (sim.get("consumer_source") == "AVAILABLE"
                    and sim.get("result_truncated") is False and type(sources) is list
                    and all(type(s) is dict and s.get("state") == "OBSERVED" for s in sources)
                    and {r["run_id"] for r in rows if valid_result(r)} <= {s.get("run_id") for s in sources}
                    and type(hub.get("generated_at")) is str
                    and not report["invalid_results"] and not report["source_identity_conflicts"]
                    and not report["source_bound_unresolved"])
        transport = state.setdefault("transport", {})
        transport.update(mode="FULL_PROJECTION_RESCAN_NO_SEQUENCE_SKIP",
                         last_checked_at=S.now(), last_snapshot_sha256=S.digest(raw),
                         needs_rescan=True, global_coverage="UNKNOWN_NO_FULL_STREAM_PAGINATION_V1",
                         visible_snapshot_complete=complete)
        report["reception_status"] = ("SOURCE_BOUND_UNRESOLVED" if report["source_bound_unresolved"]
                                      else "VISIBLE_ROWS_DURABLY_CLASSIFIED")
        if complete:
            try:
                at = datetime.fromisoformat(hub["generated_at"].replace("Z", "+00:00"))
                if at.tzinfo is None:
                    raise ValueError("source_time_timezone")
                old_at = transport.get("last_visible_snapshot", {}).get("generated_at")
                newer = old_at is None or at >= datetime.fromisoformat(old_at.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                newer = False
            if newer:
                transport["last_visible_snapshot"] = {"generated_at": hub["generated_at"],
                    "sha256": S.digest(raw), "event_ids": sorted({S.event_identity(r) for r in rows})}
            else:
                transport["visible_snapshot_complete"] = False
        S.atomic(path, state)
        # Phase 2: retry durable per-event intents; no wait breaks this traversal.
        for key, received in receptions.items():
            row = received["event"]
            advance_cursor(state, row["run_id"])
            original = state["result_events"].get(key)
            historical_wait = bool(original and original.get("result") == "NO_UNTRIED_FROZEN_IS_CANDIDATE")
            if original and not historical_wait:
                received["status"] = ("SUCCESSOR_RESERVED" if followups.get(key, {}).get("status") == "SUCCESSOR_RESERVED"
                                      else "HISTORICAL_DISPOSITION_PRESERVED")
                received["historical_result_key"] = key
                received["application"] = original.get("application", "HISTORICAL_APPLICATION_UNKNOWN")
                continue
            if followups.get(key, {}).get("status") in ("SUCCESSOR_RESERVED", "NO_ACTION_DIAGNOSTIC"):
                continue
            binding = _diagnostic_policy(root, row)
            parent = {"event_id": S.event_identity(row), "result_key": key, "run_id": row["run_id"],
                      "package_sha256": row["package_sha256"], "trade_id": row["trade_id"],
                      "result_type": "ROUND_CLOSED", "sequence": row["sequence"]}
            # A legacy reservation owns its exact parent; never repair it by substitution.
            legacy_parent = (pending.get("parent") if pending and valid_result(pending.get("event"))
                             and result_key(pending["event"]) == key else None)
            parent = followups.get(key, {}).get("parent", legacy_parent or parent)
            previous = followups.get(key, {})
            if historical_wait:
                missing = [field for field in ("event_id", "run_id", "sequence")
                           if original.get(field) in (None, "")]
                if missing:
                    followups[key] = {**previous, "status": "WAITING_IDENTITY_EVIDENCE", "parent": parent,
                        "reason": "historical_identity_missing", "fields": missing, "checked_at": S.now(),
                        "responsible_program": "Main original evidence reconciliation / producer.loop.SideWork rescan",
                        "next_check_utc": datetime.fromtimestamp(time.time()+30, timezone.utc).isoformat().replace("+00:00", "Z"),
                        "release_condition": "Original evidence corroborates missing legacy identity; no source substitution."}
                    report["source_identity_conflicts"].append({"result_key": key,
                        "reason": "historical_identity_missing", "fields": missing})
                    S.atomic(path, state)
                    continue
            if binding:
                followups[key] = {**previous, "status": "NO_ACTION_DIAGNOSTIC", "parent": parent,
                    "reason": binding["reason"], "evidence_ref": binding["evidence_ref"],
                    "disposed_at": S.now(), "application": "NO_RESEARCH_ACTION", "G2_improvement": False}
                received["status"] = "DISPOSED_NO_ACTION"
                report["diagnostic_no_action"] += 1
                S.atomic(path, state)
                continue
            intent = {**previous, "status": "RESERVATION_INTENT", "parent": parent,
                      "intent_at": previous.get("intent_at", S.now()),
                      "historical_consumption_preserved": historical_wait}
            followups[key] = intent
            S.atomic(path, state)  # intent before the separately idempotent supply transaction
            try:
                created = replenish(root, parent_feedback=parent, limit=1)
                wait = "WAITING_LEGAL_CANDIDATE" if not created else None
            except BlockingIOError:
                created, wait = [], "WAITING_READY_CAPACITY"
            if wait:
                followups[key] = {**intent, "status": wait,
                    "waiting_since": previous.get("waiting_since", S.now()), "checked_at": S.now(),
                    "next_check_utc": datetime.fromtimestamp(time.time()+30, timezone.utc).isoformat().replace("+00:00", "Z"),
                    "responsible_program": "producer.loop.SideWork",
                    "release_condition": "Original finite replenish returns an untried authorized candidate; no replay or OOS tuning."}
                report["waiting"] = "NO_UNTRIED_FROZEN_IS_CANDIDATE" if wait == "WAITING_LEGAL_CANDIDATE" else "bounded_ready_queue_full"
                S.atomic(path, state)
                continue
            entry = {"event_id": S.event_identity(row), "run_id": row["run_id"], "sequence": row["sequence"],
                     "trade_id": row["trade_id"], "package_sha256": row["package_sha256"],
                     "consumed_at": S.now(), "successor_batches": sorted({j["batch_id"] for j in created}),
                     "successor_candidates": [j["candidate_hash"] for j in created],
                     "result": "SUCCESSOR_RESERVED", "application": "RESERVED_NOT_YET_APPLIED",
                     "successor_completion": "NOT_YET_OBSERVED", "G2_improvement": False}
            followups[key] = {**intent, **entry, "status": "SUCCESSOR_RESERVED", "parent": parent}
            if not historical_wait:
                state["result_events"][key] = entry
            received["status"] = "SUCCESSOR_RESERVED"
            if pending and valid_result(pending.get("event")) and result_key(pending["event"]) == key:
                state.pop("pending_result", None)
            S.atomic(path, state)
            report["resumed_results" if historical_wait else "new_results"] += 1
            report["successors"].extend(entry["successor_batches"])
        report["truncated_source"] = bool(sim.get("result_truncated"))
        report["unverified_observations"] = len(sim.get("prepared_runs") or [])
        report["unresolved_historical_results"] = sum(
            e.get("result") == "NO_UNTRIED_FROZEN_IS_CANDIDATE"
            and followups.get(k, {}).get("status") not in ("SUCCESSOR_RESERVED", "NO_ACTION_DIAGNOSTIC")
            for k, e in state["result_events"].items())
        report["durable_total"] = len(receptions)
        report["rejected_total"] = len(rejected)
        report["diagnostic_no_action_total"] = sum(f.get("status") == "NO_ACTION_DIAGNOSTIC" for f in followups.values())
        report["waiting_legal_total"] = sum(f.get("status") == "WAITING_LEGAL_CANDIDATE" for f in followups.values())
        report["waiting_capacity_total"] = sum(f.get("status") == "WAITING_READY_CAPACITY" for f in followups.values())
        report["reserved_total"] = sum(f.get("status") == "SUCCESSOR_RESERVED" for f in followups.values())
        report["application_state"] = "RESERVATION_OR_NO_ACTION_ONLY_NOT_G2_EVIDENCE"
        report["cursor_semantics"] = state["cursor_semantics"]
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
