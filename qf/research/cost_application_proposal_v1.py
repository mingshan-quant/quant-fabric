"""Pure benchmark fee-equivalent proposal; no clock, I/O, queue or application.

Original writer must verify authentic sources, complete closed inventory, target
originals and durable freeze BEFORE the sampling window. This module checks the
declared bytes/identity/timing only, never authenticates or signs that evidence.
"""
from copy import deepcopy
from datetime import datetime
from decimal import Context, Decimal, ROUND_CEILING, localcontext
import re
import cost_feedback_v1 as F
import cost_quote_window_v2 as Q
import consume_cost_quote_v2 as Receiver

KIND = "BENCHMARK_DERIVED_FEE_EQUIVALENT_SENSITIVITY"
QUANTUM = Decimal("0.000001")
MAX_REFERENCES = 32
HASH = re.compile(r"[0-9a-f]{64}\Z")
POLICY_KEYS = {"schema_version", "kind", "policy_id", "frozen_at", "source_window",
    "target_sha256", "source_scope", "max_fee_per_leg",
    "stress_multiplier", "minimum_closed_references", "required_sides", "aggregation", "rounding", "funding_basis"}
BASE_KEYS = set(F.BASE_KEYS) | {"config_sha256", "target_scope", "reserved_oos_timerange", "research_status"}
MEMBER_KEYS = {"cost_sample_key", "reference_id", "selection_sha256", "economic_sha256", "root_source_sha256"}

def need(ok, reason):
    if not ok:
        raise ValueError("cost_application_" + reason)

def _hash(value):
    return type(value) is str and HASH.fullmatch(value) is not None

def _range(value):
    need(type(value) is str and re.fullmatch(r"[0-9]{8}-[0-9]{8}", value), "range")
    left, right = (datetime.strptime(v, "%Y%m%d") for v in value.split("-"))
    need(left < right, "range")
    return left, right

def _baseline(value):
    need(type(value) is dict and set(value) in (BASE_KEYS, BASE_KEYS|{"development_scope"}), "baseline_shape")
    historical = value.get("stage") == "HISTORICAL_IS"
    scope = value.get("development_scope")
    if historical:
        need(type(scope) is dict and set(scope) == {"kind","history_protocol","historical_version",
            "historical_manifest_sha256","source_item","source_result_sha256","native_cost_handling","target_artifact"}
            and scope["kind"] == "AUTHORIZED_HISTORICAL_DEVELOPMENT_ONLY"
            and scope["history_protocol"] == "R41-history-v1"
            and _hash(scope["historical_version"]) and _hash(scope["historical_manifest_sha256"])
            and type(scope["source_item"]) is str and scope["source_item"].isdigit()
            and scope["source_result_sha256"] == value["original_result_sha256"]
            and scope["native_cost_handling"] == "PRESERVE_EXISTING_EXECUTOR_BEHAVIOR_UNKNOWN"
            and scope["target_artifact"] == "IMMUTABLE_RESEARCH_RESULT_NOT_TRADING_PACKAGE",
            "historical_development_scope")
    else:
        need(scope is None, "unexpected_development_scope")
    for k in ("candidate_hash", "package_sha256", "strategy_sha256", "strategy_semantic_sha256",
              "parameters_sha256", "input_sha256", "config_sha256", "evaluation_rules_sha256", "original_result_sha256"):
        need(_hash(value[k]) or historical and k=="package_sha256" and value[k]=="NOT_APPLICABLE", "baseline_identity")
    need(value["stage"] in ("IS","HISTORICAL_IS") and value["research_status"] == "COMPLETE"
         and value["engine"] == "2026.9" and value["pair"] in Q.PAIRS
         and type(value["timeframe"]) is str
         and value["timeframe"] in ("1m", "3m", "5m", "15m", "30m", "1h", "4h", "1d"),
         "locked_complete_IS_required")
    left, right = _range(value["timerange"]); a, b = _range(value["reserved_oos_timerange"])
    need(right <= a or b <= left, "reserved_oos_not_excluded")
    scope = F.checked_scope(value["target_scope"], "TARGET")
    need(scope["engine"] == value["engine"], "target_engine")
    profiles = value["evaluated_cost_profiles"]
    need(type(profiles) is list and len(profiles) <= 64 and all(_hash(v) for v in profiles)
         and len(set(profiles)) == len(profiles), "evaluated_profiles")
    costs = value["baseline_costs"]
    need(type(costs) is dict and set(costs) == {"fee_rate_per_leg", "slippage_assumption_bps", "funding_basis"}
         and costs["funding_basis"] == "PRESERVE_FROZEN_NATIVE_DATA"
         and type(costs["slippage_assumption_bps"]) is dict
         and set(costs["slippage_assumption_bps"]) == {"open", "close"}, "baseline_costs")
    with localcontext(Context(prec=80)):
        fee = F.number(costs["fee_rate_per_leg"])
        need(fee == fee.quantize(QUANTUM), "baseline_fee_precision")
        slip = costs["slippage_assumption_bps"]
        need(all(type(v) is str for v in slip.values()),"unsupported_baseline_slippage")
        need((historical and set(slip.values()) == {"UNKNOWN"}) or
             all(type(v) is str and v!="UNKNOWN" and F.number(v, maximum=Decimal(10000)) == 0
                 for v in slip.values()), "unsupported_baseline_slippage")
    return fee

def target_identity(baseline):
    """Freeze target originals, excluding the subsequently updated seen-profile list."""
    fee = _baseline(baseline)
    core = {k:deepcopy(v) for k,v in baseline.items() if k != "evaluated_cost_profiles"}
    core["baseline_costs"] = {"fee_rate_per_leg":F.text(fee),
        "slippage_assumption_bps":deepcopy(baseline["baseline_costs"]["slippage_assumption_bps"])
            if baseline.get("stage")=="HISTORICAL_IS" else {"open":"0","close":"0"},
        "funding_basis":"PRESERVE_FROZEN_NATIVE_DATA"}
    return F.digest(core)

def _source_ref(value, raw, representation):
    need(type(value) is dict and set(value) == {"ref", "bytes", "sha256", "representation"}
         and type(value["ref"]) is str and 1 <= len(value["ref"]) <= 512
         and re.fullmatch(r"(?:native:|freeze/|items/)[A-Za-z0-9_./:-]+", value["ref"])
         and ".." not in value["ref"] and "://" not in value["ref"]
         and type(value["bytes"]) is int and value["bytes"] == len(raw) <= 50000
         and value["sha256"] == Q.raw_hash(raw)
         and value["representation"] == representation, "source_ref")

def _policy(policy, freeze, baseline):
    need(type(policy) is dict and set(policy) == {"body", "policy_sha256"}
         and type(policy["body"]) is dict and set(policy["body"]) in (POLICY_KEYS,POLICY_KEYS|{"source_rule_sha256"}), "policy_shape")
    p = policy["body"]
    need(type(p["schema_version"]) is int and p["schema_version"] == 1 and p["kind"] == KIND
         and type(p["policy_id"]) is str and re.fullmatch(r"[A-Za-z0-9_.:-]{1,96}", p["policy_id"])
         and policy["policy_sha256"] == F.digest(p), "policy_identity")
    w = Q._window(p["source_window"])
    need(p["target_sha256"] == target_identity(baseline), "target_changed_after_freeze")
    need(type(p["stress_multiplier"]) is int and p["stress_multiplier"] == 2
         and type(p["minimum_closed_references"]) is int and 2 <= p["minimum_closed_references"] <= 32
         and p["required_sides"] == ["buy","sell"]
         and p["aggregation"] == "MAX_NONNEGATIVE_ALL_PRICE_ONLY"
         and p["rounding"] == "CEILING_1E-6_PER_LEG"
         and p["funding_basis"] == "PRESERVE_FROZEN_NATIVE_DATA", "fixed_rule")
    scope = p["source_scope"]; target = baseline["target_scope"]
    need(type(scope) is dict and set(scope) == {"exchange", "market", "engine", "pair", "order_types"}
         and scope == {"exchange":target["exchange"], "market":target["market"],
             "engine":baseline["engine"], "pair":baseline["pair"], "order_types":target["order_types"]}
         and scope["pair"] == w["pair"], "scope")
    need(type(freeze) is dict and set(freeze) in ({"policy_sha256", "committed_at", "source_ref"},
            {"policy_sha256", "committed_at", "source_ref","source_rule"})
         and freeze["policy_sha256"] == policy["policy_sha256"], "freeze_reference")
    if "source_rule" in freeze:
        import cost_application_runtime_v1 as Cost
        Cost.validate_frozen_rule(p, freeze["source_rule"], baseline)
        raw=Q.canonical(freeze["source_rule"])+b"\n"
        need(p.get("source_rule_sha256")==Q.raw_hash(raw),"source_rule_hash")
        _source_ref(freeze["source_ref"],raw,"ORIGINAL_WRITER_CANONICAL_DECISION_RULE_BYTES")
    else:
        need("source_rule_sha256" not in p,"source_rule_required")
        raw = Q.canonical(policy) + b"\n"
        _source_ref(freeze["source_ref"], raw, "ORIGINAL_WRITER_CANONICAL_POLICY_BYTES")
    need(Q.stamp(p["frozen_at"]) <= Q.stamp(freeze["committed_at"]) < Q.stamp(w["starts_at"]),
         "freeze_not_before_window")
    return p, w

def inventory_member(item):
    """Identity only; original writer must use a complete protected inventory."""
    Receiver.validate(item)
    r = item["reference"]
    return {"cost_sample_key":r["cost_sample_key"], "reference_id":r["reference_id"],
        "selection_sha256":r["selection_sha256"], "economic_sha256":r["economic_sha256"],
        "root_source_sha256":item["root_source"]["sha256"]}

def _references(policy, p, w, items, inventory, expected_inventory_sha256, as_of):
    need(type(items) is list and 2 <= len(items) <= MAX_REFERENCES, "reference_count")
    need(type(inventory) is dict and set(inventory) == {"body", "source_ref"}
         and type(inventory["body"]) is dict, "inventory_shape")
    b = inventory["body"]
    need(set(b) == {"schema_version", "kind", "window_policy_sha256", "sealed_at", "coverage", "conflict_count", "members"}
         and type(b["schema_version"]) is int and b["schema_version"] == 1
         and b["kind"] == "ORIGINAL_WRITER_CLOSED_COST_REFERENCE_INVENTORY"
         and b["window_policy_sha256"] == p["source_window"]["policy_sha256"]
         and b["coverage"] == "COMPLETE_CLOSED_WINDOW_NOT_STATUS_SUBSET"
         and type(b["conflict_count"]) is int and b["conflict_count"] == 0
         and _hash(expected_inventory_sha256) and F.digest(b) == expected_inventory_sha256, "closed_inventory_required")
    source_ref=inventory["source_ref"]
    if type(source_ref) is dict and source_ref.get("representation")=="ROOT_PROTECTED_SEAL_RAW_POINTER_NOT_INVENTORY_BYTES":
        # Pure integrity checks only. The stateful entry must obtain this view
        # exclusively through the fixed authenticated-status preparer.
        need(set(source_ref)=={"ref","bytes","sha256","representation"}
             and source_ref["ref"]=="native:cost_quote_v2/"+p["source_window"]["policy_sha256"]+"/seal.json"
             and type(source_ref["bytes"]) is int and 0<source_ref["bytes"]<=65536
             and _hash(source_ref["sha256"]),"root_seal_pointer")
    else:
        _source_ref(source_ref, Q.canonical(b)+b"\n", "ORIGINAL_WRITER_CANONICAL_CLOSED_INVENTORY")
    need(Q.stamp(w["ends_at"]) <= Q.stamp(b["sealed_at"]) <= Q.stamp(as_of), "window_not_closed")
    members, native, sides, types, deviations = [], set(), set(), set(), []
    for item in items:
        member = inventory_member(item);r = item["reference"]
        need(item["window"] == p["source_window"] and r["pair"] == p["source_scope"]["pair"], "foreign_window_or_pair")
        ready = r["readiness"]
        need(ready["closed_sample"] is True and ready["level"] == "PRICE_ONLY"
             and ready["price_comparable"] is True and ready["amount_comparable"] is False
             and ready["profile_use"] == "FROZEN_COMPLETION_BENCHMARK_RULES_ONLY"
             and ready["per_fill_causality_proven"] is False
             and r["units"] == {"amount_unit":"UNKNOWN","price_unit":"QUOTE_PER_BASE","quote_currency":"USDT"}
             and "unit_evidence" in r["evidence"], "price_only_closed_required")
        key = r["cost_sample_key"].removeprefix("cost-order-")
        need(item["root_source"]["ref"] == "native:cost_quote_v2/" + r["policy_sha256"] + "/events/" + key + ".json",
             "conflict_reference")
        identity = tuple(r[k] for k in ("run_id","package_sha256","strategy_class","trade_id","pair","order_id"))
        need(identity not in native, "duplicate_native_order");native.add(identity)
        need(Q.stamp(r["evidence"]["snapshot_at"]) <= Q.stamp(b["sealed_at"]), "inventory_before_reference")
        members.append(member);types.add(r["order_type"])
        sides.add(r["side"])
        # Original receiver already re-derived this signed 80-digit value.
        value = r["signed_adverse_deviation_bps"]
        need(type(value) is str and 0 < len(value) <= 192 and value != "UNKNOWN", "adverse_number")
        deviation = Decimal(value)
        need(deviation.is_finite() and len(deviation.as_tuple().digits) <= 96, "adverse_number")
        deviations.append(deviation)
    members.sort(key=lambda x:x["cost_sample_key"])
    declared = b["members"]
    need(type(declared) is list and len(declared) == len(members)
         and all(type(v) is dict and set(v) == MEMBER_KEYS for v in declared)
         and declared == members and len({v["cost_sample_key"] for v in members}) == len(members),
         "incomplete_or_duplicate_set")
    need(len(members) >= p["minimum_closed_references"] and sides==set(p["required_sides"]),
         "complete_order_side_coverage")
    need(types == set(p["source_scope"]["order_types"]), "order_type_scope")
    return members, max([Decimal(0)] + deviations), len(members)

def propose(policy, freeze, baseline, items, inventory, *, expected_inventory_sha256, as_of):
    """Return proposal/NO_NEW_JOB only. Actual source/freeze/coverage proof is external."""
    with localcontext(Context(prec=256)):
        p, w = _policy(policy, freeze, baseline)
        members, adverse, rounds = _references(policy,p,w,items,inventory,expected_inventory_sha256,as_of)
        original_fee = _baseline(baseline)
        guard = F.number(p["max_fee_per_leg"])
        need(original_fee <= guard, "fee_guard")
        surcharge = adverse / Decimal(10000)
        unrounded = original_fee + surcharge
        rate = unrounded.quantize(QUANTUM, rounding=ROUND_CEILING)
        stress = rate * 2
        need(rate <= guard and stress <= guard, "fee_guard")
        numeric = {"kind":KIND, "engine":"2026.9", "engine_parameter":"fee",
            "conservative_rate_per_leg":F.text(rate), "stress_rate_per_leg":F.text(stress),
            "funding_basis":p["funding_basis"]}
        numeric_sha = F.digest(numeric)
        same = rate == original_fee
        seen = numeric_sha in baseline["evaluated_cost_profiles"]
        target = target_identity(baseline)
        identity = {"kind":"COST_ONLY_FEE_EQUIVALENT_REEVALUATION", "target_sha256":target,
                    "numeric_profile_sha256":numeric_sha}
        return {"schema_version":1, "kind":"COST_ONLY_FEE_EQUIVALENT_PROPOSAL",
            "status":"ALREADY_EVALUATED_NO_NEW_JOB" if same or seen else "PROPOSED_NOT_RESERVED",
            "reevaluation_id":"cost-reeval-"+F.digest(identity), "numeric_profile_sha256":numeric_sha,
            "original_candidate_hash":baseline["candidate_hash"], "target_sha256":target,
            "locked_target":deepcopy({k:v for k,v in baseline.items() if k!="evaluated_cost_profiles"}),
            "policy_sha256":policy["policy_sha256"], "freeze_reference":deepcopy(freeze),
            "source_inventory_sha256":expected_inventory_sha256, "reference_members":members,
            "complete_order_references":rounds, "cost_representation":KIND,
            "configured_fee_rate_per_leg":F.text(original_fee),
            "benchmark_max_nonnegative_adverse_bps":F.text(adverse),
            "benchmark_surcharge_rate_unrounded":F.text(surcharge),
            "ceiling_increment_rate":F.text(rate-unrounded), "engine_profile":numeric,
            "material_cost_parameter_difference":not same,
            "durable_freeze_and_complete_inventory_authentication":"CALLER_MUST_VERIFY_ORIGINAL_WRITER_ORIGINALS",
            "declaration_timing":("ORIGINAL_RULE_TIMING_DECLARED_DETERMINISTIC_VIEW_NOT_A_SECOND_FREEZE"
                if "source_rule" in freeze else "DECLARED_COMMITTED_BEFORE_SOURCE_WINDOW_NOT_INDEPENDENTLY_PROVEN"),
            "actual_decision_delta":"NOT_EXECUTED", "metrics_or_ranking_improvement":"NOT_EVALUATED",
            "old_results_rules_OOS_unchanged":True, "applied":False, "queued":False,
            "execution_qualification":"NOT_GRANTED", "live_cost_estimate":False,
            "fees_and_actual_model_cost":"UNKNOWN"}

