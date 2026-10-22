"""Pure, bounded research-activity policy shared by a dashboard and daily report.

All facts and ``now`` are explicit inputs. This module reads no files, clocks,
environment, databases or networks and sends no alerts. It is a Source candidate;
it neither proves production activity nor changes the signed package contract.

``evaluate_research_activity(snapshot, now=UTC_Z, policy=None, previous=None)``
returns ordinary JSON data. Feed its *same* ``first_blocker`` to the existing
daily summary and ``color/activity/blocker`` to the status adapter. Adapters must
retain their existing original object IDs; this module invents no task identity.
``source_at`` remains the supplied evidence time, while ``as_of`` is observation
time. Missing counts and unknown idle duration remain null, never fabricated 0.

The exact accepted fields appear below. A wait needs a known reason, original
reference, start, release condition and future bounded next check. Its optional
expiry further limits that check. A task's fresh real progress (or fresh proven
start) keeps it running even when its last result is old. A heartbeat does not.
``idle_seconds`` measures age since the latest known real research finish/start;
fresh active progress exempts that age from the stoppage rule. Counts/quality
are observations, never a research-production quota or a trading instruction.

Pass the preceding full result as ``previous`` to carry its original unresolved
fault facts until an explicit evidenced recovery. Omission from a newer feed
does not clear a carried fault. This also keeps a repeated alarm's key stable,
but distinguishes a later stop after a proven resume. No storage is created here.
"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
import re

MAX_SAFE_INTEGER = 2**53 - 1
MAX_INPUT_BYTES = 65_536
MAX_FAULTS = 64
MAX_POLICY_SECONDS = 31 * 86_400
UTC_Z = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
UNKNOWN_TEXT = frozenset(("", "unknown", "pending", "n/a", "none", "null",
    "待核", "未知", "原因未知", "待确认", "无", "无限", "forever"))
REAL_PROGRESS = frozenset(("research_step", "research_artifact", "research_result"))
SNAPSHOT_FIELDS = frozenset(("station_id", "owner", "next_action", "source_id",
    "source_at", "ref", "last_research_finished_at", "research_started_at",
    "active_research", "waiting", "faults", "counts"))
ACTIVE_FIELDS = frozenset(("task_id", "started_at", "ref", "progress_at",
    "progress_ref", "progress_kind", "heartbeat_at"))
WAIT_FIELDS = frozenset(("wait_id", "started_at", "ref", "reason",
    "release_condition", "next_check_at", "expires_at"))
FAULT_FIELDS = frozenset(("event_id", "source_at", "ref", "reason", "recovery"))
RECOVERY_FIELDS = frozenset(("event_id", "source_at", "ref"))
COUNT_FIELDS = frozenset(("research_count", "keep_count", "reject_count",
    "effective_bytes", "pass_count", "total_count"))
DEFAULT_POLICY = {"idle_after_seconds": 7_200,
    "source_stale_after_seconds": 900, "progress_stale_after_seconds": 900,
    "max_wait_seconds": 86_400, "quality_threshold_bps": 0,
    "quality_min_samples": 1}


class ActivityError(ValueError):
    """Invalid or unbounded observation input; caller may retain its last view."""


def _json_bound(value):
    nodes = 0

    def visit(item, depth):
        nonlocal nodes
        nodes += 1
        if nodes > 2_048 or depth > 8:
            raise ActivityError("input_structure_bound")
        if item is None or type(item) is bool:
            return
        if type(item) is int:
            if abs(item) > MAX_SAFE_INTEGER:
                raise ActivityError("safe_integer_required")
        elif type(item) is str:
            if len(item) > 4_096:
                raise ActivityError("input_text_bound")
        elif type(item) is dict:
            for key, child in item.items():
                if type(key) is not str or len(key) > 128:
                    raise ActivityError("input_key")
                visit(child, depth + 1)
        elif type(item) is list:
            if len(item) > MAX_FAULTS:
                raise ActivityError("input_list_bound")
            for child in item:
                visit(child, depth + 1)
        else:
            raise ActivityError("json_subset_required")

    visit(value, 0)
    try:
        raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (UnicodeError, ValueError) as exc:
        raise ActivityError("invalid_json_text") from exc
    if len(raw) > MAX_INPUT_BYTES:
        raise ActivityError("input_byte_bound")


def _object(value, fields, name):
    if type(value) is not dict or not set(value) <= fields:
        raise ActivityError("invalid_" + name + "_fields")
    return value


def _text(value, name, *, limit=1_024):
    if value is not None and (type(value) is not str or len(value) > limit):
        raise ActivityError("invalid_" + name)
    return value


def _known(value):
    return type(value) is str and value.strip().casefold() not in UNKNOWN_TEXT


def _time(value, name, now=None, *, future=False):
    if value is None:
        return None
    if type(value) is not str or not UTC_Z.fullmatch(value):
        raise ActivityError(name + "_utc_z_required")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise ActivityError("invalid_" + name) from exc
    if now is not None and parsed > now and not future:
        raise ActivityError("future_" + name)
    return parsed


def _integer(value, name, minimum=0, maximum=MAX_SAFE_INTEGER):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ActivityError("invalid_" + name)
    return value


def _policy(value):
    result = dict(DEFAULT_POLICY)
    if value is not None:
        result.update(_object(value, frozenset(result), "policy"))
    for key in ("idle_after_seconds", "source_stale_after_seconds",
                "progress_stale_after_seconds", "max_wait_seconds"):
        _integer(result[key], key, 1, MAX_POLICY_SECONDS)
    _integer(result["quality_threshold_bps"], "quality_threshold_bps", 0, 10_000)
    _integer(result["quality_min_samples"], "quality_min_samples", 1)
    return result


def _counts(value, policy):
    supplied = _object({} if value is None else value, COUNT_FIELDS, "counts")
    counts = {key: supplied.get(key) for key in sorted(COUNT_FIELDS)}
    for key, number in counts.items():
        if number is not None:
            _integer(number, key)
    research, keep, reject = (counts[k] for k in
        ("research_count", "keep_count", "reject_count"))
    if research is not None and sum(x or 0 for x in (keep, reject)) > research:
        raise ActivityError("research_count_denominator")
    passed, total = counts["pass_count"], counts["total_count"]
    if passed is not None and total is not None and passed > total:
        raise ActivityError("quality_count_denominator")
    sufficient = (passed is not None and total is not None
                  and total >= policy["quality_min_samples"])
    observed = passed * 10_000 // total if sufficient else None
    state = "unknown" if not sufficient else ("pass" if
        passed * 10_000 >= total * policy["quality_threshold_bps"] else "below_threshold")
    return counts, {"pass_count": passed, "total_count": total,
        "observed_bps": observed, "threshold_bps": policy["quality_threshold_bps"],
        "minimum_samples": policy["quality_min_samples"], "state": state}


def _active(value, now, policy):
    if value is None:
        return {}, None, False
    task = _object(value, ACTIVE_FIELDS, "active_research")
    for key in ("task_id", "ref", "progress_ref", "progress_kind"):
        _text(task.get(key), key)
    started = _time(task.get("started_at"), "research_task_start", now)
    progress = _time(task.get("progress_at"), "research_progress", now)
    _time(task.get("heartbeat_at"), "heartbeat", now)  # Deliberately not progress.
    if progress is not None and (started is None or progress < started):
        raise ActivityError("progress_before_start_or_missing_start")
    if task.get("progress_kind") not in (None, "heartbeat", *REAL_PROGRESS):
        raise ActivityError("invalid_progress_kind")
    proven_start = started is not None and all(_known(task.get(k)) for k in ("task_id", "ref"))
    actual = (progress if proven_start and task.get("progress_kind") in REAL_PROGRESS
              and _known(task.get("progress_ref")) else None)
    latest = actual or (started if proven_start else None)
    fresh = (latest is not None
             and (now - latest).total_seconds() <= policy["progress_stale_after_seconds"])
    return dict(task), started if proven_start else None, fresh


def _waiting(value, now, policy):
    if value is None:
        return {}, False, "absent"
    wait = _object(value, WAIT_FIELDS, "waiting")
    for key in ("wait_id", "ref", "reason", "release_condition"):
        _text(wait.get(key), key)
    start = _time(wait.get("started_at"), "wait_start", now)
    check = _time(wait.get("next_check_at"), "wait_next_check", now, future=True)
    expiry = _time(wait.get("expires_at"), "wait_expiry", now, future=True) or check
    if not all(_known(wait.get(k)) for k in ("wait_id", "ref", "reason", "release_condition")):
        issue = "missing_evidence_or_known_reason"
    elif start is None or check is None:
        issue = "missing_time"
    elif check <= now:
        issue = "next_check_overdue"
    elif expiry <= now:
        issue = "expired"
    elif check > expiry or check <= start or expiry <= start:
        issue = "invalid_time_order"
    elif (expiry - start).total_seconds() > policy["max_wait_seconds"]:
        issue = "unbounded_wait"
    else:
        issue = ""
    return dict(wait), not issue, issue


def _faults(values, now):
    if values is None:
        values = []
    if type(values) is not list or len(values) > MAX_FAULTS:
        raise ActivityError("fault_count_bound")
    unresolved, seen, unproven = [], {}, False
    for value in values:
        fault = _object(value, FAULT_FIELDS, "fault")
        for key in ("event_id", "ref", "reason"):
            _text(fault.get(key), key)
        at = _time(fault.get("source_at"), "fault_evidence", now)
        event_id = fault.get("event_id")
        if event_id in seen and seen[event_id] != fault:
            raise ActivityError("conflicting_fault_id")
        seen[event_id] = fault
        proven = at is not None and all(_known(fault.get(k)) for k in ("event_id", "ref", "reason"))
        recovery = fault.get("recovery")
        resolved = False
        if recovery is not None:
            recovery = _object(recovery, RECOVERY_FIELDS, "recovery")
            for key in ("event_id", "ref"):
                _text(recovery.get(key), "recovery_" + key)
            recovered_at = _time(recovery.get("source_at"), "recovery_evidence", now)
            if recovered_at is not None and at is not None and recovered_at < at:
                raise ActivityError("recovery_before_fault")
            resolved = (recovered_at is not None and at is not None
                and all(_known(recovery.get(k)) for k in ("event_id", "ref"))
                and recovery["event_id"] != event_id)
        if proven and not resolved and fault not in unresolved:
            unresolved.append(dict(fault))
        if not proven:
            unproven = True
    return sorted(unresolved, key=lambda f: (_time(f["source_at"], "fault_evidence"), f["event_id"])), unproven


def _carry_faults(values, previous, now):
    """Merge explicit prior original facts, never infer recovery from omission."""
    if values is None:
        values = []
    if type(values) is not list or len(values) > MAX_FAULTS:
        raise ActivityError("fault_count_bound")
    prior_values = previous.get("unresolved_faults", []) if type(previous) is dict else []
    if type(prior_values) is not list:
        raise ActivityError("invalid_previous_fault_facts")
    prior, unproven = _faults(prior_values, now)
    if unproven or len(prior) != len(prior_values):
        raise ActivityError("invalid_previous_fault_facts")
    prior_by_id = {fault["event_id"]: fault for fault in prior}
    merged, covered = [], set()
    for value in values:
        value = _object(value, FAULT_FIELDS, "fault")
        event_id = _text(value.get("event_id"), "event_id")
        original = prior_by_id.get(event_id)
        if original is not None:
            for key in ("source_at", "ref", "reason"):
                if key in value and value[key] != original[key]:
                    raise ActivityError("carried_fault_original_changed")
            merged.append(dict(original, **value))
            covered.add(event_id)
        else:
            merged.append(dict(value))
    merged.extend(fault for fault in prior if fault["event_id"] not in covered)
    return _faults(merged, now)


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8")).hexdigest()


def _transition(result, identity, previous, now):
    fingerprint = _digest(identity)
    if previous is not None:
        if type(previous) is not dict:
            raise ActivityError("invalid_previous")
        for key in ("transition_fingerprint", "transition_key"):
            if type(previous.get(key)) is not str or not HEX64.fullmatch(previous[key]):
                raise ActivityError("invalid_previous_" + key)
        if _time(previous.get("transition_started_at"), "previous_transition", now) is None:
            raise ActivityError("missing_previous_transition_time")
    changed = previous is None or previous["transition_fingerprint"] != fingerprint
    result.update(transition_fingerprint=fingerprint, transition_changed=changed,
        transition_key=(_digest({"fingerprint": fingerprint,
            "previous": previous["transition_key"] if previous else None}) if changed
            else previous["transition_key"]),
        transition_started_at=result["as_of"] if changed else previous["transition_started_at"])


def evaluate_research_activity(snapshot, *, now, policy=None, previous=None):
    """Return one shared observation. Invalid inputs raise ActivityError.

    ``owner`` is required. Other snapshot keys are optional; an absent source or
    unknown research baseline yields yellow/pending, not an invented stoppage.
    The threshold is strict: exactly 7,200 idle seconds does not raise red.
    Evidence timestamps cannot be in the future. Only next-check/expiry targets
    may be future timestamps, and a valid wait bounds their span.
    """
    _json_bound({"snapshot": snapshot, "policy": policy, "previous": previous})
    snapshot = _object(snapshot, SNAPSHOT_FIELDS, "snapshot")
    current = _time(now, "now")
    if current is None:
        raise ActivityError("now_utc_z_required")
    config = _policy(policy)
    for key in ("owner", "station_id", "next_action", "source_id", "ref"):
        _text(snapshot.get(key), key)
    if not _known(snapshot.get("owner")):
        raise ActivityError("known_owner_required")
    owner = snapshot["owner"]
    station_id = snapshot.get("station_id")
    previous_station = previous.get("station_id") if type(previous) is dict else None
    if previous_station is not None:
        _text(previous_station, "previous_station_id")
        if station_id is not None and station_id != previous_station:
            raise ActivityError("previous_station_mismatch")
        station_id = previous_station
    next_action = snapshot.get("next_action")
    if not _known(next_action):
        next_action = "核实实际研究进展并补充有源证据"
    source_at = _time(snapshot.get("source_at"), "source", current)
    finished = _time(snapshot.get("last_research_finished_at"), "research_finish", current)
    started = _time(snapshot.get("research_started_at"), "research_start", current)
    task, task_start, active = _active(snapshot.get("active_research"), current, config)
    wait, valid_wait, wait_issue = _waiting(snapshot.get("waiting"), current, config)
    faults, unproven_fault = _carry_faults(snapshot.get("faults"), previous, current)
    counts, quality = _counts(snapshot.get("counts"), config)
    source_present = source_at is not None and all(_known(snapshot.get(k)) for k in ("source_id", "ref"))
    source_status = ("missing" if not source_present else "stale" if
        (current - source_at).total_seconds() > config["source_stale_after_seconds"] else "fresh")
    anchors = [at for at in (finished, started, task_start) if at is not None]
    anchor = max(anchors) if anchors else None
    idle_seconds = int((current - anchor).total_seconds()) if anchor is not None else None
    idle_since = (anchor.isoformat().replace("+00:00", "Z") if anchor else None)
    result = {"schema_version": 1, "as_of": now, "station_id": station_id,
        "owner": owner, "next_action": next_action, "source_id": snapshot.get("source_id"),
        "source_at": snapshot.get("source_at"), "ref": snapshot.get("ref"),
        "source_status": source_status, "source_stale": source_status == "stale",
        "idle_since": idle_since, "idle_seconds": idle_seconds,
        "waiting_started_at": wait.get("started_at"), "retry_at": wait.get("next_check_at"),
        "waiting_valid": valid_wait, "waiting_issue": wait_issue, "counts": counts,
        "quality": quality, "unresolved_fault_ids": [f["event_id"] for f in faults],
        "unresolved_faults": [{key: f[key] for key in ("event_id", "source_at", "ref", "reason")}
            for f in faults]}
    # An original unresolved fault outlives a stale or missing observation feed.
    if faults:
        state, color, activity = "fault", "red", "unknown"
        reason = "研究故障：" + faults[0]["reason"]
        cause = [f["event_id"] for f in faults]
    elif source_status != "fresh":
        state, color, activity = "pending", "yellow", "unknown"
        reason = "研究状态待核：" + ("来源缺失" if source_status == "missing" else "来源陈旧")
        cause = source_status
    elif unproven_fault:
        state, color, activity = "pending", "yellow", "unknown"
        reason, cause = "研究状态待核：故障缺少原证", "unproven_fault"
    elif active:
        state, color, activity = "running", "green", "running"
        reason, cause = "", [task["task_id"], task["started_at"]]
        if quality["state"] == "below_threshold":
            color = "yellow"
            reason = "研究质量待改进：已证通过比例低于配置阈值"
    elif valid_wait:
        state, color, activity = "waiting", "yellow", "idle"
        reason = "研究等待：" + wait["reason"] + "／解除条件：" + wait["release_condition"]
        cause = [wait["wait_id"], wait["started_at"], wait["next_check_at"]]
    elif idle_seconds is None:
        state, color, activity = "pending", "yellow", "unknown"
        reason, cause = "研究状态待核：上次真实研究完成或开始时刻未知", "unknown_idle"
    elif (current - anchor).total_seconds() > config["idle_after_seconds"]:
        state, color, activity = "stopped", "red", "idle"
        reason, cause = "研究停摆：原因未知", idle_since
    else:
        state, color, activity = "idle", "yellow", "idle"
        reason, cause = "研究暂闲", idle_since
    if reason:
        if activity == "idle" and idle_seconds is not None:
            reason += "／已空闲时长：" + str(idle_seconds) + "秒"
        if state == "waiting":
            reason += "／下次检查：" + wait["next_check_at"]
        reason += "／负责者：" + owner + "／下一动作：" + next_action
    result.update(state=state, color=color, activity=activity, blocker=reason,
        first_blocker=reason, alarm_eligible=color == "red")
    _transition(result, {"schema_version": 1, "station_id": result["station_id"],
        "source_id": result["source_id"] if state != "fault" else None,
        "state": state, "color": color,
        "owner": owner, "cause": cause}, previous, current)
    return result
