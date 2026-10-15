"""Exact original three pure functions; no controller top level/app imports."""
from datetime import datetime, timezone
import hashlib
import json
SCHEMA = "governed_research_program_v1"
KINDS = {"MECHANISM", "MECHANISM_IMPROVEMENT", "EVALUATOR_CALIBRATION", "REPLICATION", "BASELINE"}
ORIGINAL_FULL_SOURCE_SHA256 = "27e37539edaac37de3dbe31771021bd4054786234d0b4d40fcf010cdef1ba298"

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()

def timestamp(value):
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timezone_required")
    return result.astimezone(timezone.utc)

def validate_program_contract(program):
    if program.get("schema_version") != SCHEMA:
        raise ValueError("program_schema")
    if not program.get("program_id") or not program.get("owner_contract"):
        raise ValueError("program_identity_authority_missing")
    timestamp(program["expires_at"])
    for key in ("research_only", "no_real_funds", "no_automatic_promotion"):
        if program.get(key) is not True:
            raise ValueError("program_boundary:" + key)
    if program.get("sample_class") != "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS":
        raise ValueError("development_sample_class_required")
    budget = program.get("budget") or {}
    trials = program.get("trials") or []
    if not 1 <= int(budget.get("max_executions", 0)) <= 8:
        raise ValueError("execution_budget")
    if not 60 <= int(budget.get("max_task_seconds", 0)) <= 3600:
        raise ValueError("task_time_budget")
    if not 1 <= len(trials) <= 12:
        raise ValueError("trial_count")
    retry = program.get("transport_retry_policy")
    if retry is not None and (not isinstance(retry, dict) or
            retry.get("schema_version") != "pre_execution_transport_retry_v1" or
            type(retry.get("max_retries_per_trial")) is not int or
            not 1 <= retry["max_retries_per_trial"] <= 2 or
            not 60 <= retry.get("cooldown_seconds", 0) <= 3600):
        raise ValueError("transport_retry_policy_invalid")
    predecessors = program.get("engineering_predecessors", [])
    if not isinstance(predecessors, list) or len(predecessors) > 4:
        raise ValueError("engineering_predecessor_limit")
    identities = set()
    names = set()
    for trial in trials:
        if trial["trial_id"] in names:
            raise ValueError("duplicate_trial_id")
        names.add(trial["trial_id"])
        if trial.get("experiment_kind") not in KINDS:
            raise ValueError("experiment_kind")
        identity = trial.get("research_identity") or {}
        required = ("mechanism", "information_source", "intervention", "window", "cost_model")
        if program.get("execution_task_type") == "research_paired_calibration":
            # Paired costs are sealed separately in cost_spec and checked against
            # task/program rates by build_task and the core input validator.
            # Adding a cost_model key here would mutate the sealed semantic SHA.
            required = ("mechanism", "information_source", "intervention", "window")
            cost_model = program.get("cost_model")
            if not isinstance(cost_model, dict):
                raise ValueError("paired_program_cost_model_required")
            for key in ("fee_per_side", "slippage_per_side"):
                value = cost_model.get(key)
                if (type(value) not in (int, float) or value < 0
                        or value != value or value in (float("inf"), -float("inf"))):
                    raise ValueError("paired_program_cost_model_invalid:" + key)
        if any(not identity.get(key) for key in required):
            raise ValueError("semantic_identity_incomplete")
        marker = digest(identity)
        if marker in identities:
            raise ValueError("duplicate_semantic_trial")
        identities.add(marker)
        if trial["experiment_kind"] in {"REPLICATION", "MECHANISM_IMPROVEMENT"}:
            if not trial.get("parent_lineage") or not trial.get("fresh_reason"):
                raise ValueError("reopen_or_replication_provenance_required")
        if trial.get("independent_mechanism_increment") is not False:
            raise ValueError("development_program_cannot_self_claim_independence")
        if any(dep not in names - {trial["trial_id"]} for dep in trial.get("depends_on", [])):
            raise ValueError("dependency_not_earlier_trial")
        when = trial.get("when")
        if when and (when.get("trial_id") not in trial.get("depends_on", []) or
                     when.get("class") not in {"PRICE_RISK_DOMINATES", "COST_OR_CARRY_DOMINATES"}):
            raise ValueError("branch_contract_invalid")
    return program
