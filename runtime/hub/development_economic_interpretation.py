"""Development-only interpretation; no I/O, task dispatch, or acceptance authority."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
import re

VERSION = "development_economic_interpretation_v1"
PERCENT_VERSION = "native_pct_or_ratio_times_100_v1"
NATIVE_TOLERANCE = Decimal("0.0000001")  # Existing cashflow_evidence_v1 contract.
SAMPLE_CLASS = "DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS"
COST_PROJECTION_VERSION = "actual_notional_task_slippage_gate_v1"
CUSTODY_VERSION = "indexed_received_bytes_lineage_v1"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def number(value, *, decimal_string=False):
    if isinstance(value, bool) or value is None or (decimal_string and not isinstance(value, str)):
        raise ValueError("finite_decimal_required")
    text = str(value)
    if len(text) > 128:
        raise ValueError("decimal_too_long")
    try:
        result = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("finite_decimal_required") from exc
    if not result.is_finite() or (result and (result.adjusted() > 96 or result.adjusted() < -96)):
        raise ValueError("finite_bounded_decimal_required")
    return result


def decimal_text(value):
    text = format(value, "f")
    return "0" if value == 0 else text.rstrip("0").rstrip(".") if "." in text else text


def development_scope(params):
    return bool(
        isinstance(params, dict) and params.get("research_only") is True
        and params.get("candidate_stage") in {"discovery", "development", "developmental"}
        and not params.get("oos_timerange") and not params.get("forward_timerange")
        and params.get("evidence_authority_class", SAMPLE_CLASS) == SAMPLE_CLASS
    )


def received_body_custody(raw, index_row, task_row):
    """Validate the bytes actually parsed; upstream attestation is not reissued."""
    expected_hash = index_row.get("content_sha256")
    if not isinstance(expected_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
        raise ValueError("received_evidence_hash_missing")
    if hashlib.sha256(raw).hexdigest() != expected_hash:
        raise ValueError("received_evidence_hash_mismatch")

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("received_evidence_duplicate_json_key")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError("received_evidence_nonfinite_json")

    outer = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object, parse_constant=invalid_constant)
    if not isinstance(outer, dict):
        raise ValueError("received_evidence_object_required")
    document = outer.get("evidence", outer)
    if not isinstance(document, dict):
        raise ValueError("received_evidence_object_required")
    for key in ("task_id", "node_id"):
        expected = index_row.get(key)
        if not isinstance(expected, str) or not expected or document.get(key) != expected:
            raise ValueError("received_evidence_lineage_mismatch:" + key)
        if outer is not document and key in outer and outer[key] != expected:
            raise ValueError("received_evidence_wrapper_lineage_mismatch:" + key)
    if index_row.get("evidence_type") != "freqtrade_min_backtest":
        raise ValueError("received_evidence_type_mismatch")
    if task_row.get("task_id") and task_row["task_id"] != index_row["task_id"]:
        raise ValueError("received_evidence_task_row_mismatch")
    if task_row.get("target_node") and task_row["target_node"] != index_row["node_id"]:
        raise ValueError("received_evidence_target_node_mismatch")
    params = task_row.get("params") or {}
    attestation = index_row.get("producer_attestation")
    required = bool(params.get("require_trade_cashflows") is True or
                    params.get("require_cashflow_worker_identity") or params.get("research_program_id"))
    receipt = {"version": CUSTODY_VERSION, "content_sha256": expected_hash,
        "task_id": index_row["task_id"], "node_id": index_row["node_id"],
        "evidence_id": index_row.get("evidence_id"), "attestation": "LEGACY_NOT_PRESENT",
        "formal_acceptance": False}
    if required or attestation is not None:
        if not isinstance(attestation, dict):
            raise ValueError("received_evidence_attestation_required")
        lineage = attestation.get("lineage") or {}
        claim_id = lineage.get("claim_id")
        if (attestation.get("attestation_status") != "VERIFIED" or
                attestation.get("runtime_identity_match") is not True or
                attestation.get("authenticated_scope") != "node_bound" or attestation.get("conflicts") or
                lineage.get("task_id") != index_row["task_id"] or not claim_id):
            raise ValueError("received_evidence_attestation_binding")
        # ED1 lineage also carries evidence_id; compare fields, not whole dicts.
        for key in ("evidence_id", "node_id"):
            if key in lineage and lineage[key] != index_row.get(key):
                raise ValueError("received_evidence_attestation_lineage:" + key)
        if document.get("claim_id") is not None and document["claim_id"] != claim_id:
            raise ValueError("received_evidence_document_claim_mismatch")
        claims = task_row.get("_absorber_claims") or {}
        claim = claims.get(claim_id)
        if claim is None and task_row.get("claim_id") == claim_id:
            claim = {"commit_seq": task_row.get("_v8_commit_seq"),
                     "runtime_identity": params.get("require_cashflow_worker_identity")}
        if task_row.get("task_id") != index_row["task_id"] or claim is None:
            raise ValueError("received_evidence_claim_not_in_task_history")
        claimed_at, received_at = claim.get("commit_seq"), index_row.get("kernel_commit_seq")
        if claimed_at is not None and received_at is not None:
            if type(claimed_at) is not int or type(received_at) is not int or not 0 < claimed_at < received_at:
                raise ValueError("received_evidence_precedes_claim")
        expected_runtime = params.get("require_cashflow_worker_identity")
        if expected_runtime:
            runtime = attestation.get("runtime_identity") or {}
            if claim.get("runtime_identity") and claim["runtime_identity"] != expected_runtime:
                raise ValueError("received_evidence_claim_runtime_changed")
            if (runtime.get("worker_version", "").lstrip("Vv") != expected_runtime.get("version") or
                    any(not expected_runtime.get(k) or runtime.get(k) != expected_runtime[k]
                        for k in ("package_hash", "source_hash", "manifest_identity_hash"))):
                raise ValueError("received_evidence_runtime_identity_mismatch")
        receipt.update(attestation="VERIFIED_UPSTREAM_BINDING", claim_id=claim_id,
            commit_order="VERIFIED" if claimed_at is not None and received_at is not None
                         else "NOT_AVAILABLE_IN_JSONL_PROJECTION")
    return document, receipt


def interpreted_percentage(structured):
    # An old derived percent without its native source cannot be safely repaired.
    native = structured.get("native_profit_fields")
    if not isinstance(native, dict):
        return {"status": "UNKNOWN_NATIVE_SOURCE", "value": None}
    try:
        with localcontext() as ctx:
            ctx.prec = 128
            if native.get("profit_total_pct") is not None:
                value, source = number(native["profit_total_pct"]), "native_profit_total_pct"
            elif native.get("profit_total") is not None:
                value, source = number(native["profit_total"]) * 100, "native_profit_total_ratio_times_100"
            else:
                return {"status": "UNKNOWN_NATIVE_SOURCE", "value": None}
        return {"status": "RESOLVED", "value": decimal_text(value), "source": source,
                "semantics_version": PERCENT_VERSION}
    except ValueError:
        return {"status": "INVALID_NATIVE_SOURCE", "value": None}


FT9_NATIVE_PROFILE = {'backtesting_sha256': '1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1', 'cashflow_schema': 'cashflow_evidence_v2', 'exchange_sha256': 'd37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb', 'freqtrade_version': '2026.9', 'freqtradebot_sha256': '74b5acdce9e60e94b00161c17d73813fb38b94b157c0caf4a03fb7cb86ca8294', 'schema': 'qf_native_execution_contract_v3', 'source_commit': '1f394eaebc2f46a83d26971388628707802f8602', 'trade_model_sha256': '0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6'}
FT9_CASH_PROFILE = {'backtesting_sha256': '1b185dfe44e5b0cbab0f2e35fae8c6f545c9aa987d556cd019bea1bd8880bfd1', 'exchange_sha256': 'd37a2ed3eeb1b27ea20d154188f3098489e2f578a8143b54894d9929543dfbfb', 'freqtrade_version': '2026.9', 'source_commit': '1f394eaebc2f46a83d26971388628707802f8602', 'trade_model_sha256': '0967c4702b0b57e8fdabeb915d205a7fcfca43b5a224708660b733b7260931c6'}
FT9_LEGACY_ARITHMETIC_SHA = 'bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b'


def exact_R4_cost_interpretation_view(params):
    """Pure Source projection only; original task/claim remain untouched.

    The controller authenticates bytes and canonical claim before cost replay.
    This helper alone cannot certify custody/execution or grant authority.
    """
    if isinstance(params, dict) and 'typed_R4_execution' in params:
        from qf_ft9_received_cost_r1 import cost
        capsule, _ = cost()
        return capsule.exact_r4.execution_view(params)
    return params


def ft9_cashflow_source_contract(cash, params):
    """Explicit v2 semantics; upstream received-body/claim custody stays required.

    Pure assertions/aggregate checks do not authenticate execution. Never rename
    a v2 report to v1 or use FT9 task values as a missing runtime fallback.
    """
    exact_R4 = isinstance(params, dict) and 'typed_R4_execution' in params
    params = exact_R4_cost_interpretation_view(params)
    if (cash.get('source') != FT9_CASH_PROFILE or
            cash.get('legacy_arithmetic_sha256') != FT9_LEGACY_ARITHMETIC_SHA or
            cash.get('implementation_version') != '2.0.0-candidate' or
            cash.get('export_order_profile') != 'native_bt_data_columns_minified' or
            cash.get('legacy_contract_reinterpreted') is not False or
            cash.get('formal_acceptance') is not False or
            cash.get('qualification') != 'CANDIDATE_ARITHMETIC_ONLY_NOT_ECONOMIC_ADMISSION'):
        raise ValueError('cashflow_v2_source_semantics')
    contract = cash.get('contract')
    expected = {'schema':'cashflow_evidence_v2','evidence_class':'development','freqtrade_version':'2026.9',
        'source_commit':FT9_CASH_PROFILE['source_commit'],'amount_semantics':'freqtrade_base_currency',
        'position_model':'single_entry_single_exit','export_order_profile':'native_bt_data_columns_minified',
        'funding_basis':'native_signed_trade_aggregate_positive_income_added_once'}
    fields = set(expected) | {'market_type','stake_currency','max_trades','fee_rate_per_leg','slippage','preregistered_stress'}
    if (not isinstance(contract,dict) or set(contract) != fields or
            any(contract.get(k) != v for k,v in expected.items()) or
            contract.get('market_type') != 'futures' or contract.get('stake_currency') != 'USDT' or
            type(contract.get('max_trades')) is not int or not 1 <= contract['max_trades'] <= 1000):
        raise ValueError('cashflow_v2_contract_semantics')
    if params is not None and (params.get('freqtrade_version') != '2026.9' or
            params.get('native_execution_contract') != FT9_NATIVE_PROFILE or
            params.get('runtime_profile') != 'freqtrade-2026.9-staged-v1' or
            params.get('D_ft_child_export') not in ('typed-FT9-finite-backtesting-memory-r5','typed-FT9-native-CLI-parent-capture-r19-v1') or
            (params.get('require_native_execution_contract_v1',False) is not False and not exact_R4)):
        raise ValueError('cashflow_v2_task_source_contract')


def validated_cashflow(structured, params=None):
    """Consume the exact producer contract, not a status-string-only assertion.

    This checks custody/aggregate consistency. It is not a second implementation
    of per-trade native arithmetic and does not prove funding history completeness.
    """
    cash = structured.get("trade_cashflow_evidence")
    if not isinstance(cash, dict) or cash.get("schema") not in {"cashflow_evidence_v1", "cashflow_evidence_v2"}:
        raise ValueError("cashflow_missing_or_schema")
    if cash["schema"] == "cashflow_evidence_v2":
        ft9_cashflow_source_contract(cash, params)
        params = exact_R4_cost_interpretation_view(params)
    elif params is not None and params.get("freqtrade_version") == "2026.9":
        raise ValueError("cashflow_v1_not_FT9_contract")
    if cash.get("status") != "VALID" or cash.get("valid") is not True or cash.get("complete") is not True:
        raise ValueError("cashflow_not_valid_complete")
    if cash.get("evidence_class") != "development" or cash.get("independent_acceptance") is not False:
        raise ValueError("cashflow_authority_scope")
    if cash.get("oos_promotion_eligible") is not False or cash.get("live_trading_authorized") is not False:
        raise ValueError("cashflow_authority_scope")
    sha = cash.get("canonical_sha256")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("cashflow_hash_missing")
    if digest({k: v for k, v in cash.items() if k != "canonical_sha256"}) != sha:
        raise ValueError("cashflow_hash_mismatch")
    contract = cash.get("contract")
    if not isinstance(contract, dict) or digest(contract) != cash.get("contract_sha256"):
        raise ValueError("cashflow_contract_hash_mismatch")
    if params is not None:
        if params.get("require_trade_cashflows") is not True:
            raise ValueError("cashflow_not_requested")
        if digest(params.get("cashflow_evidence_contract")) != cash.get("contract_sha256"):
            raise ValueError("cashflow_task_contract_mismatch")
        if number(params.get("fee")) != number(contract.get("fee_rate_per_leg")):
            raise ValueError("cashflow_task_fee_mismatch")
        if any(number(params.get("slippage_assumption")) != number(contract["slippage"][leg])
               for leg in ("open_rate", "close_rate")):
            raise ValueError("cashflow_task_slippage_mismatch")
    count = cash.get("count") or {}
    declared = structured.get("total_trades")
    if type(declared) is not int or not 0 <= declared <= 10000:
        raise ValueError("cashflow_trade_count_invalid")
    if any(type(count.get(k)) is not int or count[k] != declared for k in ("observed", "declared", "emitted")):
        raise ValueError("cashflow_trade_count_mismatch")
    if not isinstance(cash.get("trades"), list) or len(cash["trades"]) != declared:
        raise ValueError("cashflow_trade_table_incomplete")
    if not isinstance(cash.get("transactions"), list) or len(cash["transactions"]) != declared * 5:
        raise ValueError("cashflow_transactions_incomplete")
    if count.get("transactions") != declared * 5:
        raise ValueError("cashflow_transactions_count")
    if cash.get("errors") != [] or (cash.get("reconciliation") or {}).get("all_trades_agree") is not True:
        raise ValueError("cashflow_reconciliation_invalid")
    if (cash.get("reconciliation") or {}).get("aggregate_agrees") is not True:
        raise ValueError("cashflow_reconciliation_invalid")
    totals = cash.get("totals")
    if not isinstance(totals, dict):
        raise ValueError("cashflow_totals_missing")
    keys = ("price_pnl", "funding_pnl", "fees", "slippage_cost", "native_profit_abs",
            "net_after_slippage", "stress_net", "open_notional", "close_notional",
            "stress_slippage_open", "stress_slippage_close", "stress_additional_fee", "stress_adverse_funding")
    with localcontext() as ctx:
        ctx.prec = 128
        values = {k: number(totals.get(k), decimal_string=True) for k in keys}
        for k in keys[2:4] + keys[7:]:
            if values[k] < 0:
                raise ValueError("cashflow_negative_cost_or_notional")
        native = number(structured.get("profit_total_abs"))
        cash_native_total = (totals.get("native_profit_abs") if cash["schema"] == "cashflow_evidence_v2"
                             else cash.get("native_profit_total_abs"))
        if number(cash.get("native_profit_abs_tolerance")) != NATIVE_TOLERANCE:
            raise ValueError("cashflow_tolerance_contract")
        for other in (number(cash_native_total), values["native_profit_abs"],
                      values["price_pnl"] + values["funding_pnl"] - values["fees"]):
            if abs(native - other) > NATIVE_TOLERANCE:
                raise ValueError("cashflow_native_profit_mismatch")
        if not declared and (native != 0 or any(values.values())):
            raise ValueError("cashflow_zero_trade_nonzero_totals")
        if values["net_after_slippage"] != values["native_profit_abs"] - values["slippage_cost"]:
            raise ValueError("cashflow_baseline_net_mismatch")
        stress_cost = sum(values[k] for k in keys[9:])
        if values["stress_net"] != values["native_profit_abs"] - stress_cost:
            raise ValueError("cashflow_stress_net_mismatch")
        expected_fee = (values["open_notional"] + values["close_notional"]) * number(contract["fee_rate_per_leg"])
        expected_slip = sum(values[k] * number(contract["slippage"][leg]) for k, leg in
                            (("open_notional", "open_rate"), ("close_notional", "close_rate")))
        if values["fees"] != expected_fee or values["slippage_cost"] != expected_slip:
            raise ValueError("cashflow_baseline_cost_contract_mismatch")
        stress = contract["preregistered_stress"]
        expected_stress = {
            "stress_slippage_open": values["open_notional"] * number(stress["open_slippage_rate"]),
            "stress_slippage_close": values["close_notional"] * number(stress["close_slippage_rate"]),
            "stress_additional_fee": (values["open_notional"] + values["close_notional"]) * number(stress["additional_fee_rate"]),
            "stress_adverse_funding": values["open_notional"] * number(stress["adverse_funding_rate_once"]),
        }
        if any(values[k] != expected for k, expected in expected_stress.items()):
            raise ValueError("cashflow_stress_contract_mismatch")
    return {"status": "VALID", "canonical_sha256": sha, "contract_sha256": cash["contract_sha256"],
            "count": declared, "totals": deepcopy(totals), "native_profit_total_abs": cash_native_total,
            "validity_scope": cash.get("validity_scope"), "independent_acceptance": False}


def cashflow_branch(cash):
    summary = validated_cashflow({"trade_cashflow_evidence": cash,
        "total_trades": (cash.get("count") or {}).get("declared"),
        "profit_total_abs": ((cash.get("totals") or {}).get("native_profit_abs") if cash.get("schema") == "cashflow_evidence_v2" else cash.get("native_profit_total_abs"))})
    with localcontext() as ctx:
        ctx.prec = 128
        t = summary["totals"]
        price, carry = abs(number(t["price_pnl"])), abs(number(t["funding_pnl"]))
        costs = number(t["fees"]) + number(t["slippage_cost"])
        # Exactly Main's existing branch rule, including its equality case.
        return "PRICE_RISK_DOMINATES" if price > carry + costs else "COST_OR_CARRY_DOMINATES"


def actual_notional_projection(structured, params, legacy_gate):
    """Correct cost operands only, retaining every existing threshold/operator."""
    if not development_scope(params) or params.get("require_trade_cashflows") is not True:
        return None
    result = {"semantics_version": COST_PROJECTION_VERSION, "status": "INVALID",
        "cost_basis": "validated_exported_leg_notional_at_unchanged_task_slippage_assumption",
        "slippage_stress_net": None, "candidate_gate": deepcopy(legacy_gate)}
    try:
        cash = validated_cashflow(structured, params)
    except (ValueError, TypeError, KeyError) as exc:
        result["reason"] = str(exc)
    else:
        totals = cash["totals"]
        result.update(status="VALID", cashflow_sha256=cash["canonical_sha256"],
            fees=totals["fees"], baseline_net_after_slippage=totals["net_after_slippage"],
            slippage_stress_net=totals["net_after_slippage"],
            preregistered_stress_net=totals["stress_net"], totals=deepcopy(totals))
        # The legacy-named gate used task.slippage_assumption, not the separate
        # preregistered stress schedule. Correct notionals without switching it.
        with localcontext() as ctx:
            ctx.prec = 128
            gross = number(totals["native_profit_abs"]) + number(totals["fees"])
            result["gross_before_trading_fees_including_funding"] = decimal_text(gross)
            result["fee_to_gross_ratio"] = decimal_text(number(totals["fees"]) / gross) if gross > 0 else None
    gate = result["candidate_gate"]
    if gate:
        minimum = number(gate["gates"].get("minimum_slippage_stress_net") or 0)
        gate["checks"]["slippage_stress_net"] = (result["status"] == "VALID" and
            number(result["slippage_stress_net"]) > minimum)
        gate["passed"] = all(gate["checks"].values())
        gate["failed_checks"] = sorted(k for k, passed in gate["checks"].items() if not passed)
        gate["cost_projection_semantics_version"] = COST_PROJECTION_VERSION
        gate["cost_evidence_status"] = result["status"]
        if result["status"] != "VALID":
            gate["unavailable_checks"] = ["slippage_stress_net"]
    return result


def interpretation(structured, params, status, gate, continuity, index_row, document):
    if not development_scope(params):
        return {}
    count = structured.get("total_trades")
    minimum = (gate or {}).get("gates", {}).get("minimum_trades")
    if minimum is None:
        minimum = (params.get("success_gates") or {}).get("minimum_trades", 30)
    sample = "MISSING" if count is None else "NO_SAMPLE" if count == 0 else "THIN_SAMPLE" if count < int(minimum) else "SAMPLE_PRESENT"
    cash = {"status": "NOT_REQUESTED"}
    if params.get("require_trade_cashflows") is True:
        try:
            cash = validated_cashflow(structured, params)
        except (ValueError, TypeError, KeyError) as exc:
            cash = {"status": "INVALID", "reason": str(exc)}
    classification = "DEVELOPMENT_OBSERVATION"
    if continuity.get("passed") is False:
        classification = "DEVELOPMENT_DATA_INCONCLUSIVE"
    elif cash["status"] == "INVALID":
        classification = "DEVELOPMENT_CASHFLOW_INCONCLUSIVE"
    elif sample != "SAMPLE_PRESENT":
        classification = "DEVELOPMENT_" + sample
    elif cash["status"] == "VALID":
        classification = "DEVELOPMENT_VALID_CASHFLOW"
    evidence_id = index_row.get("evidence_id") or document.get("evidence_id")
    result = {
        "version": VERSION, "classification": classification, "sample_status": sample,
        "verdict": status, "percentage": interpreted_percentage(structured), "cashflow": cash,
        "criteria_checks_unchanged": deepcopy(gate), "source_evidence_id": evidence_id,
        "source_document_evidence_id": document.get("evidence_id"),
        "source_content_sha256": index_row.get("content_sha256"),
        "source_task_id": index_row.get("task_id") or document.get("task_id"),
        "source_evidence_ref": index_row.get("stored_as"),
        "independent_economic_evidence": False, "formal_acceptance": False,
        "oos_promotion_eligible": False, "live_trading_authorized": False,
    }
    projection = actual_notional_projection(structured, params, gate)
    if projection is not None:
        result["legacy_criteria_checks"] = result.pop("criteria_checks_unchanged")
        result["legacy_criteria_basis"] = "stake_proxy_historical_not_actual_notional"
        result["actual_notional_costs"] = projection
        result["criteria_thresholds_unchanged"] = True
    result["interpretation_id"] = digest(result)
    return result


def needs_successor(previous, proposed, index_row):
    """Same source evidence, changed interpretation, never a new execution."""
    current = proposed.get("development_economic_interpretation")
    if not previous or not current:
        return False
    if previous.get("source_task_id") != index_row.get("task_id") or previous.get("content_sha256") != index_row.get("content_sha256"):
        return False
    projection = current.get("actual_notional_costs")
    if projection and previous.get("cost_projection_semantics_version") != COST_PROJECTION_VERSION:
        return True
    if previous.get("development_interpretation_version") == VERSION:
        return False
    changed_verdict = previous.get("verdict") != proposed.get("verdict")
    pct = current["percentage"]
    changed_pct = pct["status"] == "RESOLVED" and (
        previous.get("profit_total_pct") is None or number(previous["profit_total_pct"]) != number(pct["value"]))
    return bool(changed_verdict or changed_pct or current["cashflow"]["status"] != "NOT_REQUESTED")
