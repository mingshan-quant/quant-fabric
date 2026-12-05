"""Direct read of frozen Mini feedback_records_v1/key-*.json; CURRENT_GET subset only."""
import argparse
import json
import statistics
from collections import Counter
import math
from pathlib import Path

from operating_counts import HEX, digest, read_pinned, report_unknown, require, stamp, strict


def native(value):
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode())


def outcome(doc, name, start, end):
    require(doc["schema_version"] == 1, "schema_version")
    key = doc["result_key"]
    require(name == "key-" + digest(key.encode()) + ".json", "native_key_filename")
    rec = doc.get("receptions") or {}
    if not rec and (doc.get("rejected_results") or key == "__metadata_first_full_get__") and not doc.get("successor_followups"):
        return "non_reception_record", None
    if rec.get("origin") in {"SIGNED_CURSOR_TRANSPORT_V1", "LEGACY_PENDING"}:
        return "outside_current_get", None
    require(rec.get("origin") == "CURRENT_GET", "reception_origin_unproven")
    row = rec["event"]
    require(row["result_type"] == "ROUND_CLOSED" and row["event_id"] == "round-" + native(
                {"run_id": row["run_id"], "event_type": "ROUND_CLOSED", "sequence": row["trade_id"]})
            and key == native([row["run_id"], "ROUND_CLOSED", row["trade_id"]])
            and rec["first_event_sha256"] == native(row) and HEX.fullmatch(row["package_sha256"])
            and isinstance(rec["source_ref"], dict) and HEX.fullmatch(rec["source_ref"]["sha256"]),
            "native_reception_identity")
    fields = ("event_id", "run_id", "package_sha256", "trade_id", "sequence", "result_type")
    require(all(rec["identity"][f] == row[f] for f in fields), "reception_identity_fields")
    first = stamp(rec["received_at"])
    if not start < first <= end:
        return "outside_cohort", None
    f = doc.get("successor_followups") or {}
    status = f.get("status")
    known_wait = {"RESERVATION_INTENT", "WAITING_IDENTITY_EVIDENCE", "WAITING_LEGAL_CANDIDATE",
                  "WAITING_READY_CAPACITY"}
    if status in known_wait or not f:
        require(not doc.get("result_events") and not rec.get("historical_result_key")
                and rec.get("status") == "DURABLY_RECEIVED", "prior_or_missing_disposition")
        return "pending", (end - first).total_seconds()
    require(status in {"SUCCESSOR_RESERVED", "NO_ACTION_DIAGNOSTIC"}, "unknown_disposition")
    parent = f["parent"]
    require(parent["result_key"] == key and all(parent[field] == row[field] for field in fields),
            "native_followup_parent")
    if status == "SUCCESSOR_RESERVED":
        require(f["result"] == status and f["successor_batches"] and f["successor_candidates"],
                "successor_reservation")
        data_fields = ("event_id","run_id","package_sha256","trade_id","sequence")
        require(all(f.get(field) == row[field] for field in data_fields), "reservation_event_identity")
        saved = doc.get("result_events")
        if saved is not None:
            require(saved.get("result") == status and all(saved.get(field) == f[field] for field in
                    (*data_fields, "consumed_at","successor_batches","successor_candidates")), "result_event_conflict")
        require(rec.get("status") == "SUCCESSOR_RESERVED", "reception_state_conflict")
        at = stamp(f["consumed_at"])
    else:
        require(f["reason"] and f["evidence_ref"] and f["application"] == "NO_RESEARCH_ACTION",
                "diagnostic_disposition")
        require(rec.get("status") == "DISPOSED_NO_ACTION" and not doc.get("result_events"),
                "diagnostic_state_conflict")
        at = stamp(f["disposed_at"])
    require(at >= first, "negative_or_disordered_clock")
    if at > end:
        return "pending", (end - first).total_seconds()
    return "finished_" + status, (at - first).total_seconds()


def audit(path, expected):
    cfg = strict(read_pinned(path.parent, path.name, expected))
    require(cfg["schema"] == "qf_native_feedback_latency_v1" and isinstance(cfg["records"], list),
            "index_contract")
    start, end = stamp(cfg["start_exclusive"]), stamp(cfg["as_of"])
    require(start < end <= stamp(cfg["captured_at"]), "cutoff_outside_export")
    counts, gaps, durations, ages, seen = Counter(), Counter(), [], [], {}
    for item in cfg["records"]:
        filename, sha = item["file"], item["sha256"]
        doc = strict(read_pinned(path.parent,filename,sha))
        key = doc["result_key"]
        if key in seen:
            require(seen[key] == sha,"conflicting_native_record")
            continue
        seen[key] = sha
        try:
            state, elapsed = outcome(doc,Path(filename).name,start,end)
        except (KeyError, ValueError, TypeError) as exc:
            gaps[str(exc)] += 1
            continue
        counts[state] += 1
        if state.startswith("finished_"):
            durations.append(elapsed)
        if state == "pending":
            ages.append(elapsed)
    return dict(status="SUPPLIED_NATIVE_KEYS_ONLY", index_sha256=expected,start_exclusive=cfg["start_exclusive"],
                as_of=cfg["as_of"], distinct_records=len(seen), categories=dict(counts), unresolved=dict(gaps),
                supplied_cohort_status="PARTIAL_UNRESOLVED" if gaps else "CLASSIFIED_SUPPLIED_KEYS",
                verified_completed=len(durations), completed_p50_seconds=statistics.median(durations) if durations else None,
                completed_p90_nearest_rank_seconds=sorted(durations)[math.ceil(.9*len(durations))-1] if durations else None,
                verified_pending=len(ages), oldest_verified_pending_seconds=max(ages,default=None), global_coverage="UNKNOWN")


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("index",type=Path,nargs="?")
    p.add_argument("--sha256")
    args=p.parse_args()
    try:
        require(args.index is not None,"original_snapshot_not_supplied")
        result=audit(args.index,args.sha256)
    except (IndexError, AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
        result=report_unknown(exc)
    print(json.dumps(result,indent=2,sort_keys=True))
