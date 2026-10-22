"""Bounded, read-only status projection; no business imports, IO writes or hooks.

PIPELINE.md alone defines station metadata. Adapters supply original evidence,
never an inferred success from a file/commit. Events require event_id, station_id,
source_id, source_at (UTC/Z), ref, type, outcome, ids. Outcomes are success,
fault, recovery (resolves_event_id required), reject, waiting, disabled, enabled,
started (expires_at required), completed, cancelled, code_changed. IDs are
existing task_id/package_hash/receipt_id/run_id/order_id/command_id plus optional
strategy_class/producer_id/parent_task_id. Cross-end links use immutable object
IDs, never proximity in time, station name, strategy name alone or row order.

Optional dispatch_state is sent/ack/executing/completed/cancelled/revoked;
recipient and command_id identify delivery. Optional floor_item is the original
integer 1..5 and requires a receipt; floor 3 also requires upstream
acceptance_complete=true for the full loaded-strategy/two-cycle acceptance.
UNKNOWN source/ref is no evidence. Engineering never credits business/floor.
project_status is strict. try_project_status returns (None, error) on observation
failure so a collector may retain its last snapshot; it never gates business.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

MAX_EVENTS = 5000
MAX_INPUT_BYTES = 4 * 1024 * 1024
MAX_SOURCES = 128
UTC_Z = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z\Z")
ID_KEYS = frozenset(("task_id", "package_hash", "receipt_id", "run_id", "order_id",
    "command_id", "strategy_class", "producer_id", "parent_task_id"))
OBJECT_KEYS = ID_KEYS - {"strategy_class", "producer_id", "parent_task_id"}
OUTCOMES = frozenset(("success", "fault", "recovery", "reject", "waiting", "disabled",
    "enabled", "started", "completed", "cancelled", "code_changed"))


class StatusError(ValueError):
    pass


def utc(value):
    if type(value) is not str or not UTC_Z.fullmatch(value):
        raise StatusError("utc_z_required")
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise StatusError("invalid_time") from exc


def parse_pipeline(path, pipeline_commit="UNKNOWN"):
    """Parse the six table columns; five metadata fields have no shadow registry."""
    if not (pipeline_commit == "UNKNOWN" or isinstance(pipeline_commit, str)
            and re.fullmatch(r"[0-9a-f]{40,64}", pipeline_commit)):
        raise StatusError("pipeline_commit")
    raw = Path(path).read_bytes()
    if len(raw) > 3000:
        raise StatusError("pipeline_over_3000_bytes")
    line, stations = None, []
    for row in raw.decode("utf-8").splitlines():
        if row in ("## 生产", "## 管理"):
            line = row[3:]
        if not row.startswith("| `"):
            continue
        cols = [x.strip() for x in row.strip("|").split("|")]
        if line is None or len(cols) != 6:
            raise StatusError("pipeline_row")
        match = re.fullmatch(r"`([a-z][a-z0-9_]*)` (.+)", cols[0])
        if not match or any(not x for x in cols[1:]):
            raise StatusError("pipeline_fields")
        stations.append(dict(zip(("station_id", "station_name", "line", "owner", "input",
            "output", "done", "source"), (match[1], match[2], line, *cols[1:]))))
    if (len({x["station_id"] for x in stations}) != len(stations)
            or [sum(x["line"] == line for x in stations) for line in ("生产", "管理")] != [6, 7]):
        raise StatusError("pipeline_station_count_or_identity")
    floor = {i: [x["station_id"] for x in stations if f"一楼{i}" in x["source"]]
             for i in range(1, 6)}
    if any(len(value) != 1 for value in floor.values()):
        raise StatusError("pipeline_floor_mapping")
    return {"commit": pipeline_commit, "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw), "stations": stations, "floor_mapping": floor}


def _text(value, name, *, empty=False):
    if type(value) is not str or len(value) > 2048 or (not empty and not value):
        raise StatusError("invalid_" + name)
    return value


def _bounded(values, maximum):
    result, size = [], 0
    for value in values:
        if len(result) >= maximum:
            raise StatusError("input_count_bound")
        try:
            size += len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        except (TypeError, ValueError) as exc:
            raise StatusError("input_not_json") from exc
        if size > MAX_INPUT_BYTES:
            raise StatusError("input_byte_bound")
        result.append(value)
    return result


def _events(values, station_ids, now):
    unique = {}
    for raw in _bounded(values, MAX_EVENTS):
        if type(raw) is not dict:
            raise StatusError("event_object")
        event = dict(raw)
        for name in ("event_id", "station_id", "source_id", "source_at", "ref", "type", "outcome"):
            _text(event.get(name), name)
        if event["station_id"] not in station_ids or event["outcome"] not in OUTCOMES:
            raise StatusError("unknown_station_or_outcome")
        if event["outcome"] == "reject" and event["type"] != "research_result":
            raise StatusError("reject_requires_economic_research_result")
        if utc(event["source_at"]) > now:
            raise StatusError("future_evidence")
        ids = event.get("ids")
        if type(ids) is not dict or not set(ids) <= ID_KEYS or not set(ids) & OBJECT_KEYS:
            raise StatusError("original_object_id_required")
        for name, value in ids.items():
            _text(value, name)
        event["ids"] = dict(ids)
        if "package_hash" in ids and not re.fullmatch(r"[0-9a-f]{64}", ids["package_hash"]):
            raise StatusError("package_hash")
        if event["outcome"] == "recovery":
            _text(event.get("resolves_event_id"), "resolves_event_id")
        if event["outcome"] == "started":
            if utc(event.get("expires_at")) < utc(event["source_at"]):
                raise StatusError("start_expiry")
        for name in ("blocker", "next_action", "current_action"):
            if name in event:
                _text(event[name], name, empty=True)
        for name in ("queue_wait_seconds", "processing_seconds", "pass_count", "total_count"):
            value = event.get(name)
            if value is not None and (type(value) is not int or value < 0):
                raise StatusError("invalid_metric")
        if (event.get("pass_count") is not None and event.get("total_count") is not None
                and event["pass_count"] > event["total_count"]):
            raise StatusError("invalid_denominator")
        prior = unique.get(event["event_id"])
        # Transport/source wrappers can repeat an original event; its body cannot change.
        body = lambda item: {k: v for k, v in item.items() if k not in ("source_id", "ref")}
        if prior and body(prior) != body(event):
            raise StatusError("conflicting_event_id")
        if prior is None:
            unique[event["event_id"]] = event
    events = sorted((item for item in unique.values() if all(
        item[key].strip().upper() not in ("", "UNKNOWN", "待核") for key in ("source_id", "ref"))),
        key=lambda item: (utc(item["source_at"]), item["event_id"]))
    return _associate(events)


def _associate(events):
    """Resolve only directional immutable links; one task may own many packages."""
    links = {"package_hash": ("task_id", "strategy_class", "producer_id"),
        "receipt_id": ("package_hash",),
        "run_id": ("receipt_id", "package_hash", "strategy_class"),
        "order_id": ("run_id", "package_hash", "strategy_class")}
    index = {}
    # Fixed-point linking supports a receipt arriving before its package index.
    for _ in range(5):
        changed = False
        for event in events:
            ids = event["ids"]
            for key, fields in links.items():
                if key not in ids:
                    continue
                binding = index.setdefault((key, ids[key]), {})
                for field in fields:
                    if field in binding and field in ids and binding[field] != ids[field]:
                        raise StatusError("conflicting_object_association")
                    if field in ids and field not in binding:
                        binding[field] = ids[field]; changed = True
                    if field in binding and field not in ids:
                        ids[field] = binding[field]; changed = True
        if not changed:
            break
    return events


def _same_object(a, b):
    common = set(a) & set(b) & OBJECT_KEYS
    return bool(common) and all(a[key] == b[key] for key in common)


def _station(meta, events, now, generated_at, stale_minutes):
    latest = events[-1] if events else None
    unresolved, active = {}, {}
    disabled = False
    for event in events:
        outcome = event["outcome"]
        if outcome == "fault":
            unresolved[event["event_id"]] = event
        if outcome == "recovery":
            fault = unresolved.get(event["resolves_event_id"])
            if fault is None or not _same_object(fault["ids"], event["ids"]):
                raise StatusError("unlinked_recovery")
            del unresolved[event["resolves_event_id"]]
        if outcome in ("disabled", "enabled"):
            disabled = outcome == "disabled"
        task = event["ids"].get("task_id")
        if outcome == "started" and task:
            active[task] = event
        if outcome in ("completed", "cancelled", "fault") and task:
            active.pop(task, None)
    fault = max(unresolved.values(), key=lambda item: (utc(item["source_at"]), item["event_id"]), default=None)
    # A newer success remains visible but cannot erase the unresolved fault's time/ref.
    basis = fault or latest
    stale = basis is None or (now - utc(basis["source_at"])).total_seconds() > stale_minutes * 60
    good = latest is not None and latest["outcome"] in ("success", "recovery", "reject", "waiting", "completed")
    if latest and latest["type"] == "engineering_change" and latest["outcome"] == "code_changed":
        good = False
    running = [e for e in active.values() if utc(e["expires_at"]) > now
               and (now - utc(e["source_at"])).total_seconds() <= stale_minutes * 60]
    pending = bool(latest and latest.get("blocker"))
    color = "red" if fault else "gray" if disabled else "yellow" if stale or not good or pending else "green"
    if running and not fault and not disabled and not pending:
        color = "green"
    success = [e for e in events if e["outcome"] in ("success", "recovery", "reject", "completed")]
    business = [e for e in events if e["type"] == "research_result" and e["outcome"] in ("success", "reject")]
    economics = business
    metrics = basis or {}
    return {**meta, "color": color, "color_kind": "tech", "activity": "running" if running
            and not disabled and not fault else "idle" if latest else "unknown",
        "last_evidence_at": basis["source_at"] if basis else None,
        "evidence_ref": basis["ref"] if basis else None,
        "blocker": (fault.get("blocker") or "未恢复故障") if fault else
            (latest.get("blocker", "") if latest else "UNKNOWN"),
        "next_action": basis.get("next_action", "UNKNOWN") if basis else "UNKNOWN",
        "stale_after_minutes": stale_minutes, "is_stale": stale,
        "as_of": basis["source_at"] if basis else None, "observed_at": generated_at,
        "current_action": latest.get("current_action", "UNKNOWN") if latest else "UNKNOWN",
        "latest_event_at": latest["source_at"] if latest else None,
        "last_success_at": success[-1]["source_at"] if success else None,
        "ids": dict(basis["ids"]) if basis else {},
        "event_ids": [e["event_id"] for e in events],
        "unresolved_fault_ids": list(unresolved),
        "queue_wait_seconds": metrics.get("queue_wait_seconds"),
        "processing_seconds": metrics.get("processing_seconds"),
        "pass_count": metrics.get("pass_count"), "total_count": metrics.get("total_count"),
        "research_count": len(business) if business else None,
        "economic": {"verdict": ("REJECT" if economics[-1]["outcome"] == "reject" else "KEEP")
            if economics else "UNKNOWN", "keep_count": sum(e["outcome"] == "success" for e in economics)
            if economics else None, "total_count": len(economics) if economics else None}}


def _dispatch(events):
    rows = {}
    for event in events:
        if event["type"] != "dispatch":
            continue
        command = event["ids"].get("command_id")
        recipient = _text(event.get("recipient"), "recipient")
        if not command:
            raise StatusError("dispatch_original_command_required")
        row = rows.setdefault((command, recipient), {"command_id": command,
            "recipient": recipient, "sent": False, "ack": False, "execution": "UNKNOWN",
            "state": "未接收", "source_at": None, "ref": None, "event_id": None})
        state = event.get("dispatch_state")
        if state not in ("sent", "ack", "executing", "completed", "cancelled", "revoked", "unreceived"):
            raise StatusError("dispatch_state")
        if row["state"] == "撤销":
            continue
        row.update(source_at=event["source_at"], ref=event["ref"], event_id=event["event_id"])
        if state == "revoked":
            row.update(sent=False, ack=False, execution="UNKNOWN", state="撤销")
        elif state == "unreceived":
            row.update(sent=False, ack=False, execution="UNKNOWN", state="未接收")
        elif state == "sent":
            row.update(sent=True, state="已发送")
        elif state == "ack":
            row.update(sent=True, ack=True, state="已接收")
        else:
            row.update(sent=True, ack=True, execution={"executing": "running",
                "completed": "completed", "cancelled": "cancelled"}[state],
                state={"executing": "执行中", "completed": "已完成", "cancelled": "已撤销执行"}[state])
    return list(rows.values())


def _floor(events, mapping):
    rows = {i: {"item": i, "passed": 0, "station_id": mapping[i][0], "receipt": None,
                "source_at": None, "ref": None, "event_id": None} for i in range(1, 6)}
    for event in events:
        if "floor_item" not in event:
            continue
        item = event["floor_item"]
        if (type(item) is not int or item not in rows or event["type"] != "floor_receipt"
                or event["station_id"] != rows[item]["station_id"] or not event["ids"].get("receipt_id")):
            raise StatusError("floor_original_receipt_and_station_required")
        if item in (2, 3) and not event["ids"].get("package_hash"):
            raise StatusError("floor_package_association_required")
        if item == 3 and not all(event["ids"].get(key) for key in ("run_id", "order_id", "strategy_class")):
            raise StatusError("floor_simulation_association_required")
        complete = item != 3 or event.get("acceptance_complete") is True
        rows[item].update(passed=int(event["outcome"] in ("success", "recovery") and complete),
            receipt=event["ids"]["receipt_id"], source_at=event["source_at"],
            ref=event["ref"], event_id=event["event_id"])
    return {"passed": sum(row["passed"] for row in rows.values()), "total": 5,
            "items": list(rows.values())}


def project_status(events, *, generated_at, pipeline_path=None, pipeline_commit="UNKNOWN",
                   source_list=(), dispatch_events=(), floor_events=(), stale_after_minutes=60):
    """Only caller-supplied bounded observations are read; nothing is dispatched."""
    now = utc(generated_at)
    if type(stale_after_minutes) is not int or not 1 <= stale_after_minutes <= 10080:
        raise StatusError("stale_window")
    registry = parse_pipeline(pipeline_path or Path(__file__).resolve().parents[1] / "PIPELINE.md",
                              pipeline_commit)
    station_ids = {row["station_id"] for row in registry["stations"]}
    from itertools import chain
    evidence = _events(chain(events, dispatch_events, floor_events), station_ids, now)
    sources = {}
    for raw in _bounded(source_list, MAX_SOURCES):
        if type(raw) is not dict or set(raw) != {"source_id", "source_at", "ref"}:
            raise StatusError("source_fields")
        for key in ("source_id", "ref"):
            _text(raw[key], key)
        if raw["source_at"] is not None and utc(raw["source_at"]) > now:
            raise StatusError("future_source")
        if raw["source_id"] in sources and sources[raw["source_id"]] != raw:
            raise StatusError("conflicting_source_id")
        sources[raw["source_id"]] = dict(raw)
    declared = set(sources)
    for event in evidence:
        source = sources.get(event["source_id"])
        if source is None:
            sources[event["source_id"]] = {"source_id": event["source_id"],
                "source_at": event["source_at"], "ref": event["ref"]}
        elif source["source_at"] is None or utc(source["source_at"]) < utc(event["source_at"]):
            if event["source_id"] in declared:
                raise StatusError("source_precedes_its_evidence")
            source.update(source_at=event["source_at"], ref=event["ref"])
    if len(sources) > MAX_SOURCES:
        raise StatusError("source_count_bound")
    stations = [_station(meta, [e for e in evidence if e["station_id"] == meta["station_id"]],
                         now, generated_at, stale_after_minutes) for meta in registry["stations"]]
    return {"schema_version": 1, "generated_at": generated_at,
        "source_list": sorted(sources.values(), key=lambda source: source["source_id"]),
        "stations": stations, "dispatch": _dispatch(evidence),
        "floor": _floor(evidence, registry["floor_mapping"]),
        "pipeline": {key: registry[key] for key in ("commit", "sha256", "bytes")}}


def try_project_status(*args, **kwargs):
    """Observation-only failure result; caller can keep its last known snapshot."""
    try:
        return project_status(*args, **kwargs), None
    except (StatusError, OSError, UnicodeError, TypeError, ValueError) as exc:
        return None, f"{type(exc).__name__}: {exc}"
