"""Candidate input adapter; no dispatch, signing, volume probe or global gate."""
from datetime import datetime
import hashlib
import json
import ntpath
from pathlib import Path, PureWindowsPath

from . import storage_v2 as v2
from . import managed_sampling as managed

_LEGACY_FENCE = object()

V2_SHA256 = "c36e0c33a1f9c4f5aae2517a8210ad04089773e83ff5151fff18da355ae5d789"
_v2_path = Path(v2.__file__)
if (_v2_path != Path(__file__).with_name("storage_v2.py") or
        hashlib.sha256(_v2_path.read_bytes()).hexdigest() != V2_SHA256):
    raise ValueError("fixed_v2_dependency_changed")


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def instant(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(result.utcoffset() is not None, "aware_timestamp_required")
    return result


def scope_identity(scope):
    # Reuse v2's metadata-only validation; it does not resolve a filesystem.
    binding = v2._project_scope(scope)
    require(binding is not None, "original_consumer_scope_required")
    for root in scope["persistent_roots"]:
        path = PureWindowsPath(root)
        reserved = getattr(ntpath, "isreserved", lambda p: PureWindowsPath(p).is_reserved())
        require(all(not reserved(p) and not p.endswith((".", " "))
                for p in path.parts[1:]), "ambiguous_windows_root")
    return digest({"project_id": binding[0], "roots": list(binding[1])})


def fence_covers(fence, scope, start, end):
    """Verify binding only. The original consumer authenticates the witness."""
    if not isinstance(fence, dict):
        return False
    try:
        return (fence.get("schema") == "original_project_write_fence_v1"
                and fence.get("scope_sha256") == scope_identity(scope)
                and fence.get("all_project_writers_fenced") is True
                and bool(fence.get("source")) and isinstance(fence.get("receipt_sha256"), str)
                and len(fence["receipt_sha256"]) == 64
                and instant(fence["start"]) <= instant(start) <= instant(end)
                <= instant(fence["end"]))
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def measurement_input(original, scope, fence=None, *, managed_context=_LEGACY_FENCE):
    """Unknowns stay null. Never promote a bounded subset to a full allocation."""
    require(original["scope_sha256"] == scope_identity(scope), "scope_changed")
    complete = original.get("status") == "COMPLETE"
    if managed_context is _LEGACY_FENCE:
        coherent = complete and fence_covers(fence, scope, original["started_at"],
                                             original["observed_at"])
    else:
        # An invalid/missing private context never falls back to a task's fence.
        coherent = complete and managed.coherent_context(managed_context, original,
                                                          scope_identity(scope))
    volume = original.get("volume") or {}
    return {
        "sample_id": original["sample_id"], "source": "original:" + digest(original),
        "observed_at": original["observed_at"], "drive": "D:",
        "volume_id": volume.get("volume_id"),
        "capacity_bytes": volume.get("capacity_bytes"), "free_bytes": volume.get("free_bytes"),
        "persistent_bytes": original.get("allocated_bytes") if coherent else None,
        "persistent_basis": "measured_allocated_persistent_bytes" if coherent else None,
        "persistent_scope": v2.PERSISTENT_SCOPE,
        "project_id": scope["project_id"], "persistent_roots": scope["persistent_roots"],
    }


def boundary_witness(original, scope, fence, boundary_at):
    """Return a separate derivation, NOT a resampled or backdated observation."""
    instant(boundary_at)
    require(original.get("status") == "COMPLETE", "incomplete_boundary_sample")
    require(fence_covers(fence, scope, min((boundary_at, original["started_at"]),
            key=instant), max((boundary_at, original["observed_at"]), key=instant)),
            "boundary_not_covered_by_original_writer_fence")
    return {"schema": "fenced_boundary_allocation_candidate_v1",
            "boundary_at": boundary_at, "sample_sha256": digest(original),
            "scope_sha256": scope_identity(scope), "fence": fence,
            "allocation_bytes": original["allocated_bytes"],
            "derivation": "constant_allocation_under_original_all_writer_fence",
            "sample_observed_at": original["observed_at"]}


def evaluate(*, baseline_original, current_original, scope, baseline_fence=None,
             current_fence=None, boundary=None, allow_total_upper_bound=True,
             managed_context=_LEGACY_FENCE, **arguments):
    """Strict v2 first; optional, separately labelled exact-boundary derivation.

    This function authenticates no caller-provided fence, lease or receipt. Main
    must bind them to its existing consumer's real all-writer ownership proof.
    """
    latest = measurement_input(current_original, scope, current_fence,
                               managed_context=managed_context)
    baseline = measurement_input(baseline_original, scope, baseline_fence) if baseline_original else None
    result = v2.evaluate_admission(day_start=baseline, current=latest,
                                  project_scope=scope, **arguments)
    result["schema"] = "storage_consumer_admission_candidate_v1"
    result["v2_original_result"] = json.loads(encoded(result))
    result["original_sample_sha256"] = digest(current_original)
    result["baseline_observed_at"] = baseline.get("observed_at") if baseline else None
    result["current_observed_at"] = latest["observed_at"]
    result["boundary_derivation"] = None
    result["window_coverage"] = "PARTIAL_OR_UNKNOWN"
    result["full_day_compliance_proven"] = False
    result["unrelated_work_stop_authorized"] = False
    result["daily_net_growth_upper_bound_bytes"] = None
    result["admission_proof"] = "STRICT_V2"
    if boundary is not None:
        require(baseline_original is not None, "boundary_original_missing")
        expected = boundary_witness(baseline_original, scope, baseline_fence,
                                    result["window"]["start"])
        require(boundary == expected, "boundary_witness_mismatch")
        # Keep the actual observed_at. Replace only the exact-boundary inference,
        # never timestamps, freshness, volume, reserve, pending or replay checks.
        removable = {"day_start_persistent_measurement_unknown", "persistent_net_growth_unknown"}
        remaining = [x for x in result["blockers"] if x not in removable]
        known = (latest["persistent_bytes"] is not None and
                 "current_volume_measurement_unknown_or_stale" not in remaining and
                 "volume_identity_or_capacity_mismatch" not in remaining and
                 instant(latest["observed_at"]) >= instant(boundary["boundary_at"]))
        if known:
            net = latest["persistent_bytes"] - boundary["allocation_bytes"]
            result["net_bytes"] = net
            result["daily_headroom_bytes"] = v2.DAILY_CAP_BYTES - max(0, net)
            if net > v2.DAILY_CAP_BYTES:
                remaining.append("daily_persistent_cap_exceeded")
            if not {"request_allocated_bounds_unknown", "request_peak_bound_below_growth_and_temp",
                    "pending_capacity_unknown"}.intersection(remaining):
                projected = (max(0, net) + arguments["pending"]["persistent_growth_bytes"]
                             + arguments["request"]["persistent_growth_bound_bytes"])
                result["projected_persistent_growth_bytes"] = projected
                if projected > v2.DAILY_CAP_BYTES:
                    remaining.append("daily_persistent_cap_would_exceed")
            result["blockers"] = list(dict.fromkeys(remaining))
            result["boundary_derivation"] = boundary
            result["admission_proof"] = "ORIGINAL_FENCED_BOUNDARY_DERIVATION"
    if result["net_bytes"] is None and allow_total_upper_bound:
        # B_06 >= 0 is a mathematical bound, NOT an observed baseline of zero.
        # Thus N_now = A_now - B_06 <= A_now, even on an uncovered first day.
        # Counts include the FULL original controlled-root union, never a subset.
        known = (latest["persistent_bytes"] is not None
                 and "current_volume_measurement_unknown_or_stale" not in result["blockers"])
        missing_boundary = {"day_start_persistent_measurement_unknown", "persistent_net_growth_unknown",
                            "before_first_full_window", "not_adopted"}
        if baseline is None:
            missing_boundary |= {"project_measurement_scope_mismatch", "volume_identity_or_capacity_mismatch"}
        other = [x for x in result["blockers"] if x not in missing_boundary]
        required = {"request_allocated_bounds_unknown", "request_peak_bound_below_growth_and_temp",
                    "pending_capacity_unknown", "project_scope_unknown"}
        if known and not required.intersection(other):
            upper = latest["persistent_bytes"]
            projected = (upper + arguments["pending"]["persistent_growth_bytes"]
                         + arguments["request"]["persistent_growth_bound_bytes"])
            result["daily_net_growth_upper_bound_bytes"] = upper
            result["projected_persistent_growth_bytes"] = projected
            result["admission_proof"] = "CURRENT_TOTAL_PLUS_PENDING_AND_REQUEST_NONNEGATIVE_BASELINE_BOUND"
            result["window_coverage"] = "PARTIAL_WINDOW_UPPER_BOUND_NOT_OBSERVED_NET"
            if projected <= v2.DAILY_CAP_BYTES:
                result["blockers"] = other
            else:
                result["blockers"].append("project_total_upper_bound_insufficient")
    if result["net_bytes"] is not None:
        result["window_coverage"] = "BOUNDARY_TO_CURRENT_ONLY_NOT_COMPLETED_DAY"
    result["admission_allowed"] = not result["blockers"]
    result["status"] = "ALLOW_ADVISORY" if result["admission_allowed"] else "TASK_BACKPRESSURE"
    # Unknown day usage is NOT zero. A non-growing existing action may continue
    # only on its original owner authority, not on a new allowance from here.
    result["non_growing_existing_action_unaffected"] = (
        arguments["request"].get("persistent_growth_bound_bytes") == 0
        and arguments["request"].get("bounds_basis") == "allocated_bytes_upper_bound")
    return result


def owner_inputs(state, scope, *, at, volume_id, excluding_task,
                 external_pending, external_index):
    """Merge this checkpoint into ORIGINAL complete owner facts, not a new ledger.

    external_pending must exclude this checkpoint's reservations AND the evaluated
    request. Shared-D peaks include other projects, project growth does not.
    The original caller must prove that disjoint coverage while holding its guard.
    Unknown external state cannot be replaced with an empty pending/index.
    """
    require(state["scope_sha256"] == scope_identity(scope), "checkpoint_scope_changed")
    pending = {"source": "checkpoint:" + digest(state), "observed_at": at,
               "volume_id": volume_id, "project_id": scope["project_id"],
               "persistent_roots": scope["persistent_roots"],
               "persistent_growth_bytes": None, "peak_bytes": None}
    entries = []
    growth, peak, known = 0, 0, True
    for task, record in state["reservations"].items():
        request = record["request"]
        entries.append({"task_id": task, "input_sha256": request["input_sha256"]})
        if task != excluding_task and record["status"] != "TERMINAL":
            g, p = request.get("persistent_growth_bound_bytes"), request.get("peak_bound_bytes")
            if type(g) is not int or type(p) is not int or g < 0 or p < g:
                known = False
            else:
                growth += g
                peak += p
    if isinstance(external_pending, dict) and external_pending.get("source") and known:
        scope_ok = (v2._project_binding(external_pending) == v2._project_binding(scope)
                    and external_pending.get("volume_id") == volume_id)
        values = v2._evidence(external_pending, ("persistent_growth_bytes", "peak_bytes"),
                              v2._time(at), 300, volume_id)
        if scope_ok and values is not None:
            require(values[1] >= values[0], "external_peak_understated")
            pending.update(persistent_growth_bytes=growth + values[0], peak_bytes=peak + values[1])
    index = {"source": "checkpoint:" + digest(state), "observed_at": at,
             "complete": False, "entries": entries}
    if isinstance(external_index, dict):
        require(isinstance(external_index.get("entries"), list), "external_index_shape")
        entries = external_index["entries"] + entries
        require(len(entries) <= v2.MAX_INPUTS, "combined_index_bound")
        index["entries"] = entries
        index["complete"] = (external_index.get("complete") is True
            and v2._evidence(external_index, (), v2._time(at), 300) is not None)
    return {"pending": pending, "input_index": index, "state_sha256": digest(state)}
