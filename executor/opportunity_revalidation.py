"""Offline lifecycle prototype; no exchange, clock, file, database or order I/O.

The caller is a trusted adapter for the original worker/Root journals and an
already-frozen rule evaluator. Source hashes bind evidence; this helper does not
authenticate caller-supplied facts. Every NEW_ATTEMPT_CANDIDATE still requires an
atomic successor claim and the existing production entry checks. It is not a
drop-in replacement for AccountGate, WorkerPermit or the strategy evaluator.

Targets and exposure accounting use fixed BASE-ASSET quantities at one frozen
target_revision, not changing mark-price notionals. Position and confirmed
inflight quantities are signed (long +, short -). Opportunity filled/inflight
consumption is unsigned and cumulative; it does not disappear when a position
is later closed. There is no automatic price conversion or target enlargement.
The current native plan must already respect that target and venue filters.

evaluate_rule(opportunity, current, remaining_quantity) must return a dict with:
  state: VALID | INVALID | CONTRACT_REQUIRED; reason; contract_sha256;
  snapshot_sha256 = digest(current); valid_until (required for VALID).
It is selected/verified by the existing registry, not supplied as executable
text. Validity/cost logic belongs to that contract; no universal return forecast
or edge threshold is added here. The evaluator receives private copies.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def _time(value):
    if not isinstance(value, str):
        raise ValueError("timestamp_string_required")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timezone_required")
    return result.astimezone(timezone.utc)


def _stamp(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError("exact_decimal_required")
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("finite_decimal_required")
    return result


def _hash(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _positive_integer(value):
    return type(value) is int and value > 0


def _fresh(at, now, seconds):
    return 0 <= (now - _time(at)).total_seconds() <= seconds


def revalidate_entry(opportunity, previous_attempt, current, limits, evaluate_rule, *, attempt_at):
    """Propose one successor of a proven no-create attempt, without mutations.

    attempt_at is supplied once by the existing writer. A repeat of the exact
    inputs has the same identity/body. Different observations may propose
    different IDs, so atomic compare-and-swap is mandatory: persist at most one
    successor for (opportunity_id, predecessor_attempt_id) and the matching
    expected_ledger_revision. A stale/conflicting claim is recomputed from the
    original ledger; it is never interpreted as permission to send again.
    """
    def result(state, reason, **extra):
        return {"state": state, "reason": reason, "executable": False, **extra}

    try:
        now = _time(attempt_at)
        if any(not isinstance(x, dict) for x in (opportunity, previous_attempt, current, limits)):
            return result("INVALID_INPUT", "OBJECT_INPUT_REQUIRED")
        needed_limits = ("request_ttl_seconds", "account_max_age_seconds", "market_max_age_seconds",
                         "costs_max_age_seconds", "evaluation_max_age_seconds")
        if any(not _positive_integer(limits[name]) for name in needed_limits):
            return result("INVALID_INPUT", "EXPLICIT_POSITIVE_TIME_LIMITS_REQUIRED")
        identity = ("opportunity_id", "scope", "run_id", "package_sha256", "execution_version",
                    "rule_contract_sha256", "pair")
        if any(not isinstance(opportunity[k], str) or not opportunity[k] for k in identity):
            return result("INVALID_INPUT", "OPPORTUNITY_IDENTITY_REQUIRED")
        if any(current[k] != opportunity[k] for k in identity):
            return result("NO_CHANGE", "CURRENT_OPPORTUNITY_BINDING_CHANGED")
        if not all(_hash(opportunity[k]) for k in ("package_sha256", "rule_contract_sha256")):
            return result("INVALID_INPUT", "SOURCE_HASH_REQUIRED")
        side = opportunity["side"]
        if side not in ("long", "short"):
            return result("INVALID_INPUT", "DIRECTION_REQUIRED")
        origin = _time(opportunity["origin_signal_at"])
        evaluated = _time(current["evaluated_at"])
        if not origin <= evaluated <= now:
            return result("NO_CHANGE", "CAUSAL_EVALUATION_TIME_REQUIRED")
        deadlines = [_time(opportunity["opportunity_valid_until"]),
                     _time(opportunity["package_valid_until"]),
                     _time(current["evaluation_valid_until"])]
        if now >= min(deadlines):
            return result("NO_CHANGE", "ORIGINAL_OPPORTUNITY_OR_PACKAGE_EXPIRED")
        if not _fresh(current["evaluated_at"], now, limits["evaluation_max_age_seconds"]):
            return result("NO_CHANGE", "CURRENT_EVALUATION_STALE")

        old = previous_attempt["body"]
        old_id = old["intent_id"]
        if (previous_attempt["opportunity_id"] != opportunity["opportunity_id"]
                or old_id != old["client_order_id"]
                or any(old[k] != opportunity[k] for k in ("run_id", "package_sha256", "pair"))
                or previous_attempt["target_revision"] != opportunity["target_revision"]
                or _time(old["origin_signal_at"] if "origin_signal_at" in old else old["signal_at"]) != origin):
            return result("WAIT_RECONCILIATION", "PREDECESSOR_IDENTITY_UNPROVEN")
        if (previous_attempt["worker_phase"] != "ABORTED_BEFORE_CREATE"
                or previous_attempt["gate_state"] not in ("ABSENT", "EXPIRED", "REJECTED", "NO_CREATE")
                or previous_attempt["order_id"] is not None):
            return result("WAIT_RECONCILIATION", "ORIGINAL_ATTEMPT_NOT_PROVEN_CLOSED_WITHOUT_CREATE")
        proof = previous_attempt.get("no_create_proof")
        if not isinstance(proof, dict):
            return result("WAIT_RECONCILIATION", "ORIGINAL_NO_CREATE_PROOF_REQUIRED")
        proof_time = _time(proof["observed_at"])
        if (proof.get("source") != "ORIGINAL_NATIVE_CONFIRMED_NO_CREATE"
                or not _hash(proof.get("source_sha256"))
                or proof.get("scope") != opportunity["scope"]
                or any(proof.get(k) != old[k] for k in
                       ("intent_id", "client_order_id", "run_id", "package_sha256"))
                or proof.get("worker_phase") != "ABORTED_BEFORE_CREATE"
                or proof.get("native_dispatch_state") not in ("ABSENT", "NO_CREATE")
                or type(proof.get("native_matching_orders")) is not int
                or proof["native_matching_orders"] != 0
                or not origin <= proof_time <= now):
            return result("WAIT_RECONCILIATION", "ORIGINAL_NO_CREATE_PROOF_INVALID_OR_STALE")
        # A verified original Gate NO_CREATE row is an immutable terminal fact.
        # Its persisted receipt does not age out, and source_at is never refreshed.
        # Other normalized states still rely on a current no-create observation.
        if previous_attempt["gate_state"] != "NO_CREATE":
            age = limits.get("no_create_max_age_seconds")
            if not _positive_integer(age) or not _fresh(proof["observed_at"], now, age):
                return result("WAIT_RECONCILIATION", "DYNAMIC_NO_CREATE_OBSERVATION_STALE")

        account = current["account"]
        if (account["reconciled"] is not True or type(account["unknown_orders"]) is not int
                or account["unknown_orders"] != 0):
            return result("WAIT_RECONCILIATION", "CURRENT_ACCOUNT_UNRECONCILED")
        if account["new_entries_allowed"] is not True:
            return result("NO_CHANGE", "CURRENT_ENTRY_CONTROL_CLOSED")
        revision = account["ledger_revision"]
        if type(revision) is not int or revision < 0:
            return result("INVALID_INPUT", "LEDGER_REVISION_REQUIRED")
        target_revision = opportunity["target_revision"]
        if (type(target_revision) is not int or target_revision < 0
                or type(account["target_revision"]) is not int
                or account["target_revision"] != target_revision):
            return result("NO_CHANGE", "FROZEN_TARGET_REVISION_CHANGED")
        for source in ("account", "market", "costs"):
            evidence = current[source]
            if (not _hash(evidence["source_sha256"])
                    or not _fresh(evidence["observed_at"], now, limits[source + "_max_age_seconds"])):
                return result("NO_CHANGE", "CURRENT_" + source.upper() + "_STALE_OR_UNBOUND")

        target = _number(opportunity["original_target_quantity"])
        position = _number(account["position_signed_quantity"])
        inflight = _number(account["confirmed_inflight_signed_quantity"])
        filled = _number(account["opportunity_filled_quantity"])
        committed = _number(account["opportunity_inflight_quantity"])
        if target <= 0 or min(filled, committed) < 0:
            return result("INVALID_INPUT", "ORIGINAL_TARGET_ACCOUNTING_REQUIRED")
        direction = Decimal(1) if side == "long" else Decimal(-1)
        delta = target - direction * (position + inflight)
        unused = target - filled - committed
        remaining = min(delta, unused)
        accounting = {"target_delta_quantity": str(delta), "unconsumed_quantity": str(unused),
                      "remaining_quantity": str(max(Decimal(0), remaining)),
                      "expected_ledger_revision": revision}
        if remaining <= 0:
            return result("NO_CHANGE", "ORIGINAL_TARGET_SATISFIED_OR_CONSUMED", **accounting)

        snapshot = digest(current)
        # A missing extension/evaluator contract is an explicit research gap;
        # it does not make a new generic economic qualification rule.
        if not callable(evaluate_rule):
            return result("CONTRACT_REQUIRED", "FROZEN_RULE_EVALUATOR_REQUIRED", **accounting)
        verdict = evaluate_rule(deepcopy(opportunity), deepcopy(current), str(remaining))
        if (not isinstance(verdict, dict)
                or verdict.get("contract_sha256") != opportunity["rule_contract_sha256"]
                or verdict.get("snapshot_sha256") != snapshot):
            return result("NO_CHANGE", "RULE_VERDICT_NOT_BOUND_TO_CURRENT_INPUT", **accounting)
        if verdict.get("state") == "CONTRACT_REQUIRED":
            return result("CONTRACT_REQUIRED", str(verdict.get("reason", "RULE_EXTENSION_CONTRACT_REQUIRED")),
                          **accounting)
        if verdict.get("state") != "VALID":
            return result("NO_CHANGE", str(verdict.get("reason", "CURRENT_RULE_NOT_VALID")), **accounting)
        deadlines.append(_time(verdict["valid_until"]))
        if now >= min(deadlines):
            return result("NO_CHANGE", "CURRENT_RULE_VALIDITY_EXPIRED", **accounting)

        if position != 0 or inflight != 0:
            return result("ADAPTER_REQUIRED", "CURRENT_GATE_REQUIRES_TARGET_ADJUSTMENT_ADAPTER", **accounting)
        plan = current["order_plan"]
        amount = _number(plan["amount"])
        if amount <= 0:
            return result("INVALID_INPUT", "POSITIVE_NATIVE_ORDER_PLAN_REQUIRED", **accounting)
        if amount > remaining:
            return result("ADAPTER_REQUIRED", "NATIVE_PLAN_MUST_USE_REMAINING_TARGET", **accounting)
        deadline = min(*deadlines, now + timedelta(seconds=limits["request_ttl_seconds"]))
        candidate = {
            "schema_version": 1, "kind": "R55_NON_EXECUTABLE_REVALIDATION_CANDIDATE",
            **{k: opportunity[k] for k in identity}, "side": side,
            "origin_signal_at": opportunity["origin_signal_at"],
            "evaluated_at": current["evaluated_at"], "attempt_at": _stamp(now),
            "request_expires_at": _stamp(deadline),
            "predecessor_attempt_id": old_id, "predecessor_body_sha256": digest(old),
            "original_no_create_source_sha256": proof["source_sha256"],
            "evaluation_sha256": snapshot, "rule_verdict_sha256": digest(verdict),
            "target_unit": "BASE_QUANTITY", "target_revision": target_revision,
            "original_target_quantity": str(target), **accounting,
            "order_plan": deepcopy(plan), "position_plan": deepcopy(current["position_plan"]),
            "requires_original_writer_atomic_claim": True,
        }
        candidate["attempt_id"] = "qf-" + digest(candidate)[:28]
        if candidate["attempt_id"] == old_id:
            return result("INVALID_INPUT", "SUCCESSOR_ID_MUST_DIFFER")
        return result("NEW_ATTEMPT_CANDIDATE", "CURRENT_FROZEN_RULE_ACCEPTS_NEW_ATTEMPT",
                      candidate=candidate, **accounting)
    except (KeyError, TypeError, ValueError, InvalidOperation, ArithmeticError) as error:
        return result("INVALID_INPUT", "MISSING_OR_INVALID_BOUND_FACT", error_kind=type(error).__name__)
