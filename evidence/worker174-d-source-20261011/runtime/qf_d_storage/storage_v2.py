"""Pure project storage admission on D for the existing Worker/lease consumer.

Consumes supplied observations only: no sampling, persistence, deletion or queue.
An ALLOW is advisory, not a reservation or an execution/production grant. The
existing owner must serialize admission with its claim and pending allocations.
"""

from datetime import datetime, timedelta
from pathlib import PureWindowsPath
import re
from .shanghai_zone import load_shanghai


SCHEMA = "qf_research_storage_budget_v2"
DAILY_CAP_BYTES = 2_000_000_000
MAX_BYTES = 2**63 - 1
MAX_INPUTS = 256
MAX_PROJECT_ROOTS = 16
SHANGHAI = load_shanghai()
PERSISTENT_SCOPE = "project_controlled_roots_excluding_temp"
COUNTER_BASES = {
    "generated_bytes": "measured_generated_bytes",
    "write_bytes": "measured_io_write_bytes",
    "cleanup_bytes": "measured_released_bytes",
    "temp_peak_bytes": "measured_allocated_temp_peak_bytes",
}


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _text(value):
    _need(type(value) is str and 0 < len(value) <= 256
          and all(ord(c) >= 32 for c in value), "invalid_evidence_text")
    return value


def _bytes(value, *, unknown=True):
    if value is None and unknown:
        return None
    _need(type(value) is int and 0 <= value <= MAX_BYTES, "invalid_byte_measurement")
    return value


def _time(value):
    _need(type(value) is str and 0 < len(value) <= 64, "aware_timestamp_required")
    parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    _need(parsed.tzinfo is not None and parsed.utcoffset() is not None,
          "aware_timestamp_required")
    return parsed.astimezone(SHANGHAI)


def _project_binding(value):
    """Bound metadata only; the original consumer supplies resolved controlled roots."""
    project, roots = value.get("project_id"), value.get("persistent_roots")
    if project is not None:
        _text(project)
    if roots is None:
        return None
    _need(type(roots) is list and 1 <= len(roots) <= MAX_PROJECT_ROOTS, "invalid_project_roots")
    paths = []
    for root in roots:
        _text(root)
        path = PureWindowsPath(root)
        _need(path.is_absolute() and path.drive.upper() == "D:" and len(path.parts) > 1
              and ".." not in path.parts
              and not any(char in str(path)[3:] for char in '<>:"|?*'), "invalid_project_root")
        paths.append(PureWindowsPath(str(path).casefold()))
    _need(all(a != b and a not in b.parents and b not in a.parents
              for i, a in enumerate(paths) for b in paths[i + 1:]), "overlapping_project_roots")
    return (project, tuple(sorted(str(path) for path in paths))) if project is not None else None


def _project_scope(value):
    if value is None:
        return None
    _need(type(value) is dict and len(value) <= 4, "invalid_project_scope")
    source = value.get("source")
    if source is not None:
        _text(source)
    binding = _project_binding(value)
    return binding if source and binding is not None else None


def business_window(at, adopted_at=None):
    """Half-open local day; first full day starts strictly after actual adoption."""
    now = _time(at)
    start = now.replace(hour=6, minute=0, second=0, microsecond=0)
    if now < start:
        start -= timedelta(days=1)
    end = start + timedelta(days=1)
    first = None
    status = "NOT_ADOPTED"
    if adopted_at is not None:
        adopted = _time(adopted_at)
        first = adopted.replace(hour=6, minute=0, second=0, microsecond=0)
        if first <= adopted:
            first += timedelta(days=1)
        status = "ACTIVE_FULL_WINDOW" if now >= first else "BEFORE_FIRST_FULL_WINDOW"
        if now < adopted:
            status = "ADOPTION_IN_FUTURE"
    return {"timezone": "Asia/Shanghai", "start": start.isoformat(), "end": end.isoformat(),
            "adopted_at": adopted_at, "first_full_window_start": first.isoformat() if first else None,
            "first_full_window_end": (first + timedelta(days=1)).isoformat() if first else None,
            "status": status, "original_at": at}


def _sample(value):
    """Reuse Win32_Volume capacity/free fields; logical size is not durable allocation."""
    if value is None:
        value = {}
    _need(type(value) is dict and len(value) <= 32, "invalid_sample")
    row = {key: value.get(key) for key in
           ("sample_id", "source", "observed_at", "drive", "volume_id", "capacity_bytes",
            "free_bytes", "persistent_bytes", "persistent_basis", "persistent_scope", "project_id")}
    for key in ("sample_id", "source", "drive", "volume_id", "persistent_basis", "persistent_scope"):
        if row[key] is not None:
            _text(row[key])
    if row["observed_at"] is not None:
        _time(row["observed_at"])
    for key in ("capacity_bytes", "free_bytes", "persistent_bytes"):
        _bytes(row[key])
    row["project_binding"] = _project_binding(value)
    total, free, persistent = (row[k] for k in ("capacity_bytes", "free_bytes", "persistent_bytes"))
    if total is not None:
        _need(total > 0 and (free is None or free <= total)
              and (persistent is None or persistent <= total), "inconsistent_sample")
        if free is not None and persistent is not None:
            _need(persistent <= total - free, "persistent_allocation_exceeds_volume_used")
    row["identity_known"] = all(row[k] is not None for k in
                                ("sample_id", "source", "observed_at", "drive", "volume_id"))
    row["persistent_known"] = (row["identity_known"] and persistent is not None
                               and row["persistent_basis"] == "measured_allocated_persistent_bytes"
                               and row["persistent_scope"] == PERSISTENT_SCOPE
                               and row["project_binding"] is not None)
    return row


def measure_interval(before, after, counters=None):
    """Project one measured interval without mutating or apportioning source facts.

    Project persistent allocation excludes temporary storage and must cover the
    same explicit controlled root set in both samples. Unrelated D allocations
    belong only to the separate volume delta, never the project net or counters.
    Neither logical size nor write-minus-cleanup measures I/O or project net.
    """
    left, right = _sample(before), _sample(after)
    comparable = (left["identity_known"] and right["identity_known"]
                  and left["drive"] == right["drive"] == "D:"
                  and left["volume_id"] == right["volume_id"]
                  and left["capacity_bytes"] is not None
                  and left["capacity_bytes"] == right["capacity_bytes"])
    if comparable:
        _need(_time(left["observed_at"]) < _time(right["observed_at"]), "nonincreasing_interval")
        _need(left["sample_id"] != right["sample_id"], "replayed_sample_identity")
    net = None
    same_project = (left["project_binding"] is not None
                    and left["project_binding"] == right["project_binding"])
    if comparable and same_project and left["persistent_known"] and right["persistent_known"]:
        net = right["persistent_bytes"] - left["persistent_bytes"]
    volume_net = None
    if comparable and left["free_bytes"] is not None and right["free_bytes"] is not None:
        volume_net = left["free_bytes"] - right["free_bytes"]
    counters = {} if counters is None else counters
    _need(type(counters) is dict and len(counters) <= len(COUNTER_BASES), "invalid_counters")
    _need(set(counters) <= set(COUNTER_BASES), "unknown_counter")
    values, sources = {}, {}
    for key, basis in COUNTER_BASES.items():
        counter = counters.get(key)
        values[key] = None
        sources[key] = None
        if counter is None:
            continue
        _need(type(counter) is dict and len(counter) <= 8, "invalid_counter")
        amount = _bytes(counter.get("bytes"))
        for name in ("source", "basis", "volume_id"):
            if counter.get(name) is not None:
                _text(counter[name])
        for name in ("start", "end"):
            if counter.get(name) is not None:
                _time(counter[name])
        counter_binding = _project_binding(counter)
        if (comparable and amount is not None and counter.get("source")
                and same_project and counter_binding == right["project_binding"]
                and counter.get("volume_id") == right["volume_id"]
                and counter.get("basis") == basis and counter.get("start") and counter.get("end")
                and _time(counter["start"]) == _time(left["observed_at"])
                and _time(counter["end"]) == _time(right["observed_at"])):
            values[key], sources[key] = amount, counter["source"]
    return {"schema": SCHEMA, "start": left["observed_at"], "end": right["observed_at"],
            "sample_ids": [left["sample_id"], right["sample_id"]],
            "sample_sources": [left["source"], right["source"]], "volume_id": right["volume_id"],
            "persistent_scope": PERSISTENT_SCOPE,
            "project_id": right["project_binding"][0] if same_project else None,
            "persistent_roots": list(right["project_binding"][1]) if same_project else None,
            "net_bytes": net, "volume_net_bytes": volume_net, **values, "counter_sources": sources,
            "status": "MEASURED" if net is not None else "UNKNOWN",
            "daily_apportionment": "NOT_PERFORMED", "automatic_deletion_authorized": False}


def _evidence(value, keys, now, max_age, volume_id=None):
    """Caller-supplied current reserve/pending facts; absent values stay unknown."""
    if value is None:
        return None
    _need(type(value) is dict and len(value) <= 8, "invalid_capacity_evidence")
    amounts = [_bytes(value.get(key)) for key in keys]
    source, at = value.get("source"), value.get("observed_at")
    if source is not None:
        _text(source)
    if value.get("volume_id") is not None:
        _text(value["volume_id"])
    if at is not None:
        age = (now - _time(at)).total_seconds()
    else:
        age = None
    if (not source or age is None or not 0 <= age <= max_age or None in amounts
            or (volume_id is not None and value.get("volume_id") != volume_id)):
        return None
    return amounts


def evaluate_admission(*, at, adopted_at, day_start, current, request,
                       recovery, pending, input_index, project_scope=None, max_sample_age_seconds=300):
    """Fail closed on unknowns; use the original lease/index, never a side ledger.

    Request bounds are conservative allocated-byte ceilings with evidence, not
    logical file lengths. peak_bound_bytes covers all extra simultaneous allocation,
    including replacement overlap, persistent growth and temporary storage.
    project_scope comes from the original consumer, not a task-selected subset.
    Pending persistent growth is for this project only; pending peak covers other
    outstanding D allocations affecting headroom, excluding this request. Zero
    needs explicit evidence. This advisory decision applies only to this request,
    not a global research gate. The original index supplies input replay facts.
    """
    _need(type(max_sample_age_seconds) is int and 0 <= max_sample_age_seconds <= 3600,
          "invalid_sample_age_bound")
    now = _time(at)
    window = business_window(at, adopted_at)
    scope = _project_scope(project_scope)
    baseline, latest = _sample(day_start), _sample(current)
    measurement = measure_interval(day_start, current) if (
        baseline["observed_at"] and latest["observed_at"]
        and _time(baseline["observed_at"]) < _time(latest["observed_at"])) else None
    _need(type(request) is dict and len(request) <= 9, "invalid_request")
    task, fingerprint = request.get("task_id"), request.get("input_sha256")
    _text(task)
    _need(type(fingerprint) is str and re.fullmatch("[0-9a-f]{64}", fingerprint),
          "input_sha256_required")
    growth_bound = _bytes(request.get("persistent_growth_bound_bytes"))
    temp_bound = _bytes(request.get("temp_peak_bound_bytes"))
    peak_bound = _bytes(request.get("peak_bound_bytes"))
    bound_source = request.get("bounds_source")
    if bound_source is not None:
        _text(bound_source)
    blockers = []
    if scope is None:
        blockers.append("project_scope_unknown")
    if window["status"] != "ACTIVE_FULL_WINDOW":
        blockers.append(window["status"].lower())
    project_ok = (scope is not None and baseline["project_binding"] == scope
                  and latest["project_binding"] == scope)
    if scope is not None and not project_ok:
        blockers.append("project_measurement_scope_mismatch")
    baseline_ok = (project_ok and baseline["persistent_known"] and baseline["drive"] == "D:"
                   and _time(baseline["observed_at"]) == _time(window["start"]))
    if not baseline_ok:
        blockers.append("day_start_persistent_measurement_unknown")
    current_ok = (latest["identity_known"] and latest["drive"] == "D:"
                  and latest["capacity_bytes"] is not None and latest["free_bytes"] is not None
                  and 0 <= (now - _time(latest["observed_at"])).total_seconds() <= max_sample_age_seconds
                  and _time(latest["observed_at"]) >= _time(window["start"]))
    if not current_ok:
        blockers.append("current_volume_measurement_unknown_or_stale")
    same_volume = (baseline["volume_id"] is not None
                   and baseline["volume_id"] == latest["volume_id"]
                   and baseline["capacity_bytes"] is not None
                   and baseline["capacity_bytes"] == latest["capacity_bytes"])
    if not same_volume:
        blockers.append("volume_identity_or_capacity_mismatch")
    net = measurement["net_bytes"] if measurement and baseline_ok and current_ok else None
    if baseline_ok and current_ok and same_volume and (
            _time(baseline["observed_at"]) == _time(latest["observed_at"])):
        # An explicit same-snapshot baseline is measured zero, not a missing delta.
        if baseline == latest:
            net = 0
    if net is None:
        blockers.append("persistent_net_growth_unknown")
    bounds_known = (growth_bound is not None and temp_bound is not None and peak_bound is not None
                    and bool(bound_source)
                    and request.get("bounds_basis") == "allocated_bytes_upper_bound")
    if not bounds_known:
        blockers.append("request_allocated_bounds_unknown")
    elif peak_bound < growth_bound + temp_bound:
        blockers.append("request_peak_bound_below_growth_and_temp")
        bounds_known = False
    reserve = _evidence(recovery, ("reserve_bytes",), now, max_sample_age_seconds, latest["volume_id"])
    outstanding = _evidence(pending, ("persistent_growth_bytes", "peak_bytes"), now,
                            max_sample_age_seconds, latest["volume_id"])
    if outstanding is not None and (scope is None or _project_binding(pending) != scope):
        outstanding = None
    if reserve is None:
        blockers.append("recovery_reserve_unknown")
    if outstanding is None:
        blockers.append("pending_capacity_unknown")
    else:
        _need(outstanding[1] >= outstanding[0], "pending_peak_below_persistent_growth")
    projected, headroom, residual = None, None, None
    if net is not None:
        headroom = DAILY_CAP_BYTES - max(0, net)
        if net > DAILY_CAP_BYTES:
            blockers.append("daily_persistent_cap_exceeded")
    if net is not None and bounds_known and outstanding is not None:
        # Negative net never funds churn. Cleanup never discounts writes or peak.
        projected = max(0, net) + outstanding[0] + growth_bound
        if projected > DAILY_CAP_BYTES:
            blockers.append("daily_persistent_cap_would_exceed")
    if current_ok and bounds_known and outstanding is not None:
        residual = latest["free_bytes"] - outstanding[1] - peak_bound
        if residual < 0:
            blockers.append("insufficient_free_space")
        if reserve is not None and residual < reserve[0]:
            blockers.append("recovery_reserve_would_be_breached")

    index_known = False
    if input_index is not None:
        _need(type(input_index) is dict and len(input_index) <= 8, "invalid_input_index")
        entries = input_index.get("entries")
        _need(type(entries) is list and len(entries) <= MAX_INPUTS, "input_index_bound")
        index_known = (_evidence(input_index, (), now, max_sample_age_seconds) is not None
                       and input_index.get("complete") is True)
        for entry in entries:
            _need(type(entry) is dict and len(entry) <= 8, "invalid_input_entry")
            _text(entry.get("task_id"))
            _need(type(entry.get("input_sha256")) is str
                  and re.fullmatch("[0-9a-f]{64}", entry["input_sha256"]), "invalid_index_sha256")
            if entry["task_id"] == task:
                blockers.append("task_replay" if entry["input_sha256"] == fingerprint else "task_input_conflict")
            elif entry["input_sha256"] == fingerprint:
                blockers.append("duplicate_input")
    if not index_known:
        blockers.append("input_deduplication_unknown")
    blockers = list(dict.fromkeys(blockers))
    return {"schema": SCHEMA, "status": "BACKPRESSURE" if blockers else "ALLOW",
            "admission_allowed": not blockers, "blockers": blockers, "window": window,
            "task_id": task, "input_sha256": fingerprint, "daily_cap_bytes": DAILY_CAP_BYTES,
            "persistent_scope": PERSISTENT_SCOPE,
            "project_id": scope[0] if scope else None,
            "persistent_roots": list(scope[1]) if scope else None,
            "net_bytes": net, "measurement": measurement, "daily_headroom_bytes": headroom,
            "projected_persistent_growth_bytes": projected, "residual_free_bytes": residual,
            "automatic_deletion_authorized": False, "reservation_created": False,
            "applies_to": "requested_project_task_only",
            "authority": "existing_owner_claim_and_pending_allocations_required"}
