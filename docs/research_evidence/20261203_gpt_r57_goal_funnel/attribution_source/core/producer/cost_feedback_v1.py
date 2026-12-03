"""Pure cost-reception/model/reevaluation proposals for the ORIGINAL writer.

No file/clock/network/queue/engine calls. A proposal is not durable reception,
execution, Hub acceptance, changed ranking, live qualification or G2 evidence.
"""
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Context, Decimal, InvalidOperation, localcontext
import hashlib
import re
import contract_v1 as C

MAX_EVENT_BYTES = 4096
_HEX = re.compile(r"[0-9a-f]{64}\Z")
CORE_KEYS = frozenset({"schema_version", "kind", "producer_id", "round_event_id", "run_id",
    "package_sha256", "strategy_class", "trade_id", "pair", "mode", "order_ids_sha256", "costs"})
POLICY_KEYS = frozenset({"schema_version", "policy_id", "frozen_at", "fee_floor_per_leg",
    "max_fee_per_leg", "stress_multiplier", "assumed_slippage_bps", "funding_basis"})
BASE_KEYS = frozenset({"candidate_hash", "package_sha256", "strategy_sha256", "strategy_semantic_sha256",
    "parameters_sha256", "input_sha256", "evaluation_rules_sha256", "original_result_sha256",
    "pair", "timeframe", "timerange", "stage", "engine", "evaluated_cost_profiles", "baseline_costs"})
SCOPE_FIELDS = frozenset({"exchange", "market", "engine", "order_types", "fee_source"})
SCOPE_KEYS = SCOPE_FIELDS | {"schema_version", "evidence_sha256", "verification"}
APPLICABILITY_KEYS = SCOPE_FIELDS | {"schema_version", "source_scope_evidence_sha256"}


def checked_scope(scope, role):
    need(type(scope) is dict and set(scope) == SCOPE_KEYS
         and type(scope.get("schema_version")) is int and scope["schema_version"] == 1
         and scope.get("exchange") == "binance" and scope.get("market") == "futures"
         and type(scope.get("engine")) is str and re.fullmatch(r"202[6-9]\.[1-9][0-9]?(?:\.[0-9]+)?", scope["engine"])
         and type(scope.get("order_types")) is list and 1 <= len(scope["order_types"]) <= 2
         and all(type(t) is str and t in ("limit", "market") for t in scope["order_types"])
         and scope["order_types"] == sorted(set(scope["order_types"]))
         and scope.get("fee_source") == "NATIVE_TRADE_CONFIG_RATE"
         and type(scope.get("evidence_sha256")) is str and _HEX.fullmatch(scope["evidence_sha256"])
         and scope.get("verification") == "CALLER_VERIFIED_" + role + "_CONFIGURATION", "cost_feedback_scope")
    return scope


def applicability_status(event, policy, baseline):
    """Only typed, already verified caller scopes can authorize a proposal.

    Hash strings are not verified here. The original writer must resolve the
    source/target proofs and durably freeze this exact policy before reserve.
    Missing or mismatching scope pauses this optional branch, never research.
    """
    try:
        source = checked_scope(event.get("source_scope"), "SOURCE")
        target = checked_scope(baseline.get("target_scope"), "TARGET")
        scope = policy.get("applicability_scope")
        need(type(scope) is dict and set(scope) == APPLICABILITY_KEYS
             and type(scope.get("schema_version")) is int and scope["schema_version"] == 1
             and scope.get("source_scope_evidence_sha256") == source["evidence_sha256"], "cost_feedback_scope")
        need(all(scope.get(k) == source[k] for k in SCOPE_FIELDS), "cost_feedback_scope")
        need(all(target[k] == scope[k] for k in SCOPE_FIELDS - {"order_types"})
             and set(target["order_types"]) <= set(scope["order_types"])
             and baseline["engine"] == target["engine"] and baseline["pair"] == event["pair"], "cost_feedback_scope")
        observed_types = set()
        for leg in ("entry", "exit"):
            values = event["costs"][leg].get("order_types")
            need(type(values) is list and values and all(type(v) is str and v in ("limit", "market") for v in values), "cost_feedback_scope")
            observed_types.update(values)
        need(observed_types <= set(scope["order_types"])
             and set(target["order_types"]) <= observed_types, "cost_feedback_scope")
        return {"state": "MATCHED_CALLER_VERIFIED_SCOPE_NOT_DURABLE_AUTHORIZATION",
            "frozen_scope_sha256": digest(scope), "source_evidence_sha256": source["evidence_sha256"],
            "target_evidence_sha256": target["evidence_sha256"]}
    except (ValueError, TypeError, KeyError):
        return {"state": "WAITING_VERIFIED_COST_APPLICABILITY_SCOPE", "research_continues": True}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(value):
    return hashlib.sha256(C.canonical_bytes(value)).hexdigest()


def at(value):
    need(type(value) is str and len(value) <= 40, "cost_feedback_time")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        need(result.tzinfo is not None and result.utcoffset().total_seconds() == 0, "cost_feedback_time")
        return result.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ValueError("cost_feedback_time") from None


def number(value, *, maximum=Decimal(1)):
    need(type(value) is str and 0 < len(value) <= 96, "cost_feedback_rate")
    try:
        result = Decimal(value)
    except InvalidOperation:
        raise ValueError("cost_feedback_rate") from None
    need(result.is_finite() and 0 <= result <= maximum and len(result.as_tuple().digits) <= 64
         and (not result or -24 <= result.adjusted() <= 24),
         "cost_feedback_rate")
    return result


def text(value):
    if value == 0:
        return "0"
    raw = format(value, "f")
    return raw.rstrip("0").rstrip(".") if "." in raw else raw


def validate_event(event):
    basic = CORE_KEYS | {"event_id", "semantic_sha256", "evidence"}
    need(type(event) is dict and set(event) in (basic, basic | {"source_scope"})
         and len(C.canonical_bytes(event)) <= MAX_EVENT_BYTES, "cost_feedback_event_shape")
    need(type(event.get("schema_version")) is int and event["schema_version"] == 1
         and event.get("kind") == "NATIVE_COST_OBSERVATION" and event.get("mode") == "DRYRUN"
         and event.get("producer_id") == "local-01-qfthin", "cost_feedback_event_identity")
    need(type(event.get("trade_id")) is int and 0 < event["trade_id"] <= 2**53-1
         and event.get("pair") in ("ETH/USDT:USDT", "BNB/USDT:USDT", "BTC/USDT:USDT"),
         "cost_feedback_event_identity")
    for field in ("run_id", "strategy_class"):
        need(type(event[field]) is str and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", event[field]),
             "cost_feedback_event_identity")
    for field in ("package_sha256", "order_ids_sha256"):
        need(type(event[field]) is str and _HEX.fullmatch(event[field]), "cost_feedback_event_identity")
    need(event["round_event_id"] == "round-" + digest({"run_id": event["run_id"],
        "event_type": "ROUND_CLOSED", "sequence": event["trade_id"]}), "cost_feedback_event_identity")
    need(type(event.get("costs")) is dict and set(event["costs"]) == {"direction", "units", "fee_configuration",
        "funding", "entry", "exit", "market_reference", "fill_time_range"}, "cost_feedback_cost_shape")
    core = {k: event[k] for k in CORE_KEYS}
    if "source_scope" in event:
        checked_scope(event["source_scope"], "SOURCE")
        core["source_scope"] = event["source_scope"]
    key = digest(core)
    need(event.get("semantic_sha256") == key and event.get("event_id") == "cost-" + key,
         "cost_feedback_event_identity")
    evidence = event["evidence"]
    need(type(evidence) is dict and set(evidence) == {"native_snapshot_sha256", "observer_body_sha256",
        "source_at", "collected_at", "source", "original_round_unchanged"}
        and evidence["source"] == "CALLER_VERIFIED_NATIVE_SNAPSHOT"
        and evidence["original_round_unchanged"] is True, "cost_feedback_evidence")
    for field in ("native_snapshot_sha256", "observer_body_sha256"):
        need(type(evidence[field]) is str and _HEX.fullmatch(evidence[field]), "cost_feedback_evidence")
    need(at(evidence["source_at"]) <= at(evidence["collected_at"]), "cost_feedback_evidence")
    return key


def reception_proposal(event, source_ref=None, previous=None):
    """Original writer must retain source and atomically commit this proposal.

    First event/source stay immutable. The latest witness is a current view,
    explicitly not an archive of every intervening identical observation.
    No original ROUND_CLOSED, NO_ACTION or successor record is accepted/written.
    """
    validate_event(event)
    if source_ref is not None:
        need(type(source_ref) is dict and set(source_ref) == {"path", "sha256", "bytes", "representation"}
             and type(source_ref["path"]) is str
             and re.fullmatch(r"state/(?:feedback_sources/(?:[0-9a-f]{64}\.json|pack-[0-9a-f]{64}\.zip)|cost_feedback_sources/[0-9a-f]{64}\.json)", source_ref["path"])
             and type(source_ref["sha256"]) is str and _HEX.fullmatch(source_ref["sha256"])
             and type(source_ref["bytes"]) is int and 0 < source_ref["bytes"] <= 50000
             and source_ref["representation"] == "STATUS_COST_EVENT_CANONICAL_V1", "cost_feedback_source_ref")
    witness = {"evidence": deepcopy(event["evidence"]), "source_ref": deepcopy(source_ref),
               "retained_form": "IMMUTABLE_TYPED_COST_WITNESS" if source_ref is not None else "LATEST_METADATA_ONLY_NOT_RAW_GET"}
    if previous is None:
        need(source_ref is not None, "cost_feedback_first_source_required")
        return {"status": "PROPOSED_NOT_DURABLY_ACKED", "event_id": event["event_id"],
            "first_event": deepcopy(event), "first_source_ref": deepcopy(source_ref),
            "latest_witness": witness, "witness_retention": "FIRST_IMMUTABLE_PLUS_LATEST_VIEW_NOT_FULL_HISTORY"}
    need(type(previous) is dict and previous.get("event_id") == event["event_id"],
         "cost_feedback_distinct_revision_requires_separate_record")
    validate_event(previous["first_event"])
    keys = CORE_KEYS | ({"source_scope"} if "source_scope" in event else set())
    need({k: previous["first_event"].get(k) for k in keys} == {k: event.get(k) for k in keys},
         "cost_feedback_identity_conflict")
    return {**deepcopy(previous), "latest_witness": witness}


def model_versions(event, policy):
    """Freeze monotone fee floors + fixed stress; never fit profit or ranking.

    Config rates from DRYRUN can only raise the caller-declared assumption floor.
    They are not measured exchange fees. Missing fill-time quotes remain
    UNKNOWN; slippage is a policy assumption, never open/close price movement.
    Native funding data is preserved, not inferred/reapplied from an aggregate.
    """
    validate_event(event)
    need(type(policy) is dict and set(policy) in (POLICY_KEYS, POLICY_KEYS | {"applicability_scope"})
         and type(policy.get("schema_version")) is int and policy["schema_version"] == 1
         and type(policy.get("policy_id")) is str and re.fullmatch(r"[A-Za-z0-9_.:-]{1,96}", policy["policy_id"])
         and type(policy.get("stress_multiplier")) is int and policy["stress_multiplier"] == 2
         and policy.get("funding_basis") == "PRESERVE_FROZEN_NATIVE_DATA", "cost_feedback_policy")
    declared_at = at(policy["frozen_at"])
    before_source = declared_at <= at(event["evidence"]["source_at"])
    costs = event["costs"]
    need(type(costs) is dict and type(costs.get("fee_configuration")) is dict, "cost_feedback_cost_shape")
    fee = costs["fee_configuration"]
    need(set(fee) == {"source", "open_rate", "close_rate"} and fee["source"] == "NATIVE_TRADE_CONFIG_RATE",
         "cost_feedback_cost_shape")
    slip = policy["assumed_slippage_bps"]
    need(type(slip) is dict and set(slip) == {"open", "close"}, "cost_feedback_policy")
    with localcontext(Context(prec=80)):
        floor, guard = number(policy["fee_floor_per_leg"]), number(policy["max_fee_per_leg"])
        observed = [number(fee[k]) for k in ("open_rate", "close_rate") if fee[k] != "UNKNOWN"]
        rate = max([floor] + observed)
        need(rate <= guard and rate * 2 <= guard, "cost_feedback_fee_guard")
        need(rate == rate.quantize(Decimal("0.000001")), "cost_feedback_fee_precision_unsupported")
        assumed = {k: number(slip[k], maximum=Decimal(10000)) for k in ("open", "close")}
        need(all(v * 2 <= 10000 for v in assumed.values()), "cost_feedback_slippage_guard")
        profiles = {}
        for label, multiplier in (("conservative", 1), ("stress", 2)):
            profile = {"schema_version": 1, "kind": "FROZEN_REEVALUATION_COST_V1",
                "fee_rate_per_leg": text(rate * multiplier),
                "fee_application": "MAX_OF_FROZEN_FLOOR_AND_BOTH_CONFIG_LEGS_APPLIED_EACH_LEG",
                "slippage_assumption_bps": {k: text(assumed[k] * multiplier) for k in assumed},
                "slippage_basis": "FROZEN_ASSUMPTION_NOT_MEASURED_SLIPPAGE",
                "funding_basis": policy["funding_basis"], "live_cost_estimate": False}
            profiles[label] = {"profile": profile, "profile_sha256": digest(profile)}
    return {"schema_version": 1, "cost_event_id": event["event_id"], "policy_sha256": digest(policy),
        "frozen_policy": deepcopy(policy),
        "policy_frozen_at": policy["frozen_at"], "profiles": profiles,
        "declaration_timing": "BEFORE_SOURCE" if before_source else "AFTER_SOURCE_NOT_BLIND_PREREGISTRATION",
        "durable_freeze_evidence": "UNKNOWN_REQUIRES_ORIGINAL_WRITER_BEFORE_NEW_RESERVATION",
        "observed_fee_state": "CONFIG_RATES_ONLY_NOT_LIVE_CASH_COST" if observed else "UNKNOWN_USING_FROZEN_FLOOR",
        "market_reference_state": costs.get("market_reference", {}).get("state", "UNKNOWN"),
        "qualification": "RESEARCH_ASSUMPTION_ONLY_NOT_ECONOMIC_OR_LIVE_QUALIFICATION"}


def reevaluation_proposal(event, versions, baseline, *, scenario):
    """Same frozen candidate/input/thresholds; original supply owns reservation.

    Original candidate_hash includes cost identity. Keep it as lineage; a
    distinct reevaluation_id does not count as a new strategy candidate.
    Native engine/result transport integration is deliberately NOT performed.
    """
    validate_event(event)
    need(type(versions) is dict and type(versions.get("frozen_policy")) is dict
         and versions == model_versions(event, versions["frozen_policy"]), "cost_feedback_model_changed_after_freeze")
    need(type(baseline) is dict and set(baseline) in (BASE_KEYS, BASE_KEYS | {"target_scope"}), "cost_feedback_baseline")
    for key in ("candidate_hash", "package_sha256", "strategy_sha256", "strategy_semantic_sha256",
                "parameters_sha256", "input_sha256", "evaluation_rules_sha256", "original_result_sha256"):
        need(type(baseline[key]) is str and _HEX.fullmatch(baseline[key]), "cost_feedback_baseline")
    need(scenario in ("conservative", "stress") and versions.get("cost_event_id") == event["event_id"],
         "cost_feedback_baseline_binding")
    for key in ("timeframe", "timerange", "engine"):
        need(type(baseline[key]) is str and 0 < len(baseline[key]) <= 80, "cost_feedback_baseline")
    need(baseline["stage"] in ("IS", "OOS"), "cost_feedback_baseline")
    applicability = applicability_status(event, versions["frozen_policy"], baseline)
    need(type(baseline["evaluated_cost_profiles"]) is list and len(baseline["evaluated_cost_profiles"]) <= 64
         and all(type(h) is str and _HEX.fullmatch(h) for h in baseline["evaluated_cost_profiles"]),
         "cost_feedback_baseline")
    chosen = versions["profiles"][scenario]
    need(chosen["profile_sha256"] == digest(chosen["profile"]), "cost_feedback_profile_hash")
    original_costs = baseline["baseline_costs"]
    need(type(original_costs) is dict and set(original_costs) == {"fee_rate_per_leg", "slippage_assumption_bps", "funding_basis"}
         and type(original_costs["slippage_assumption_bps"]) is dict
         and set(original_costs["slippage_assumption_bps"]) == {"open", "close"}, "cost_feedback_baseline_costs")
    unknown_costs = (original_costs["fee_rate_per_leg"] == "UNKNOWN"
        or original_costs["funding_basis"] == "UNKNOWN"
        or any(v == "UNKNOWN" for v in original_costs["slippage_assumption_bps"].values()))
    same_costs = False
    if not unknown_costs:
        same_costs = (number(original_costs["fee_rate_per_leg"]) == number(chosen["profile"]["fee_rate_per_leg"])
            and original_costs["funding_basis"] == chosen["profile"]["funding_basis"]
            and all(number(original_costs["slippage_assumption_bps"][k], maximum=Decimal(10000))
                    == number(chosen["profile"]["slippage_assumption_bps"][k], maximum=Decimal(10000)) for k in ("open", "close")))
    locked = {k: deepcopy(baseline[k]) for k in ("pair", "timeframe", "timerange", "stage", "engine",
        "strategy_sha256", "strategy_semantic_sha256", "parameters_sha256", "input_sha256", "evaluation_rules_sha256")}
    identity = {"kind": "COST_ONLY_REEVALUATION_V1", "locked": locked, "cost_profile_sha256": chosen["profile_sha256"]}
    already = same_costs or chosen["profile_sha256"] in baseline["evaluated_cost_profiles"]
    unsupported_slippage = any(number(v, maximum=Decimal(10000)) != 0
                               for v in chosen["profile"]["slippage_assumption_bps"].values())
    return {"schema_version": 1, "reevaluation_id": "cost-reeval-" + digest(identity),
        "status": "WAITING_VERIFIED_COST_APPLICABILITY_SCOPE" if applicability["state"].startswith("WAITING") else
                  "ALREADY_EVALUATED_NO_NEW_JOB" if already else
                  "WAITING_BASELINE_COST_EVIDENCE" if unknown_costs else
                  "WAITING_FIXED_SLIPPAGE_EXECUTOR" if unsupported_slippage else "PROPOSED_NOT_RESERVED",
        "material_cost_parameter_difference": False if already else "UNKNOWN" if unknown_costs else True,
        "same_candidate_identity_sha256": digest({"pair": baseline["pair"], "strategy_semantic_sha256": baseline["strategy_semantic_sha256"]}),
        "original_candidate_hash": baseline["candidate_hash"], "baseline_result_sha256": baseline["original_result_sha256"],
        "source_package_sha256": event["package_sha256"], "target_package_sha256": baseline["package_sha256"],
        "source_run_id": event["run_id"], "cost_applicability": applicability,
        "parent_cost_event_id": event["event_id"], "locked": locked, "cost_profile": deepcopy(chosen),
        "proposed_evaluation_relation_sha256": digest({"original_rules_sha256": baseline["evaluation_rules_sha256"],
            "cost_profile_sha256": chosen["profile_sha256"]}),
        "actual_new_rules_sha256": "UNKNOWN_UNTIL_ORIGINAL_WRITER_MATERIALIZES_FROZEN_RULES",
        "old_round_and_NO_ACTION_unchanged": True, "ranking_or_improvement": "NOT_EVALUATED",
        "purpose": "COST_SENSITIVITY_ONLY_NOT_NEW_OOS_PARAMETER_SELECTION",
        "completion_requires": ["POLICY_BYTES_HASH_DURABLE_BEFORE_NEW_RESERVATION", "SOURCE_AND_TARGET_SCOPE_PROOFS_VERIFIED",
            "ORIGINAL_WRITER_DURABLE_RESERVATION",
            "EXACT_FROZEN_INPUT_BACKTEST_AND_COST_EXECUTION",
            "MATERIAL_BASELINE_VS_SUCCESSOR_DELTA", "ORIGINAL_HUB_RESULT_UNIQUE_VERIFIED_RECEIPT"],
        "executor_note": "Original runner supports fee/2x fee; nonzero slippage assumptions require explicit fixed accounting support before reservation, never silently ignored."}
