"""Independent synthetic probes. No real outcomes, engine runs, auth or dispatch."""
import ast
import copy
import hashlib
import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal as D, localcontext
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
SNAP = HERE / "snapshot"
os.environ["QF_ROOT"] = str(HERE / "sandbox")
sys.dont_write_bytecode = True
sys.path[:0] = [str(SNAP / "worker-candidate"), str(SNAP / "candidate"), str(SNAP / "source"), str(HERE.parent / "source")]

def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    sys.modules[name] = obj
    spec.loader.exec_module(obj)
    return obj

cash = module("qf_research_cashflow", SNAP / "worker-candidate/qf_research_cashflow.py")
consumer = module("development_economic_interpretation", SNAP / "candidate/development_economic_interpretation.py")
worker = module("challenged_worker", SNAP / "worker-transport/local_worker_client.py")
controller = module("challenged_controller", SNAP / "candidate/research_program_controller.py")
absorber = module("challenged_absorber", SNAP / "candidate/evidence_index_bnb_min_backtest_absorber.py")
w = worker.LocalWorker.__new__(worker.LocalWorker)

# Run the official method bodies with a Decimal-backed FtPrecise stand-in.
# Only small exact synthetic linear-futures values are used, not full FT runtime.
tree = ast.parse((HERE / "official/trade_model.py").read_text())
native = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "LocalTrade")
methods = [n for n in native.body if isinstance(n, ast.FunctionDef) and n.name in {
    "_calc_open_trade_value", "_calc_base_close", "calc_close_trade_value", "calculate_profit"}]
native_class = ast.ClassDef(name="NativeTrade", bases=[], keywords=[], body=methods, decorator_list=[])
namespace = {"FtPrecise": lambda x: D(str(x)), "TradingMode": SimpleNamespace(SPOT="spot", MARGIN="margin", FUTURES="futures"), "ProfitStruct": lambda **kw: SimpleNamespace(**kw)}
code = ast.fix_missing_locations(ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), native_class], type_ignores=[]))
exec(compile(code, str(HERE / "official/trade_model.py"), "exec"), namespace)

PARAMS = {"require_trade_cashflows": True, "research_only": True, "candidate_stage": "development",
    "strategy_class": "SyntheticAccounting", "fee": "0.001", "slippage_assumption": "0.001", "stake_amount": 50,
    "market_type": "futures", "leverage": 4,
    "cashflow_evidence_contract": {"schema": "cashflow_evidence_v1", "evidence_class": "development", "freqtrade_version": "2026.8",
      "amount_semantics": "freqtrade_base_currency", "position_model": "single_entry_single_exit", "market_type": "futures", "stake_currency": "USDT", "max_trades": 10000,
      "fee_rate_per_leg": "0.001", "slippage": {"open_rate": "0.001", "close_rate": "0.001"},
      "preregistered_stress": {"registration_id": "independent-synthetic-preregistered", "open_slippage_rate": "0.002", "close_slippage_rate": "0.002", "additional_fee_rate": "0.0005", "adverse_funding_rate_once": "0.0001"}}}

def trade(short=False, amount=2., opening=100., closing=None, leverage=4., funding=None, tick=0):
    closing = (90. if short else 110.) if closing is None else closing
    funding = (.2 if short else -.2) if funding is None else funding
    n = namespace["NativeTrade"]()
    n.amount, n.open_rate, n.close_rate, n.leverage = amount, opening, closing, leverage
    n.is_short, n.fee_open, n.fee_close, n.funding_fees = short, .001, .001, funding
    n.trading_mode, n.realized_profit, n.max_stake_amount = "futures", 0., amount * opening / leverage
    n.open_trade_value = n._calc_open_trade_value(amount, opening)
    pnl = n.calculate_profit(closing).profit_abs
    start, stop = 1000 + tick * 10000, 5000 + tick * 10000
    return {"pair": "BNB/USDT:USDT", "is_open": False, "is_short": short, "amount": round(amount, 8),
        "open_rate": opening, "close_rate": closing, "leverage": leverage, "stake_amount": round(n.max_stake_amount, 8),
        "fee_open": .001, "fee_close": .001, "funding_fees": funding, "profit_abs": pnl,
        "open_timestamp": start, "close_timestamp": stop, "exit_reason": "roi",
        "orders": [{"amount": amount, "safe_price": price, "ft_order_side": side, "ft_is_entry": entry, "order_filled_timestamp": stamp}
          for price, side, entry, stamp in [(opening, "sell" if short else "buy", True, start), (closing, "buy" if short else "sell", False, stop)]]}

def export(trades, name="SyntheticAccounting"):
    return {"strategy": {name: {"trades": trades, "total_trades": len(trades), "profit_total_abs": round(sum(t["profit_abs"] for t in trades), 8),
        "profit_total": .0123 if trades else 0., "profit_total_pct": 1.23 if trades else 0., "trading_mode": "futures", "stake_currency": "USDT"}}}

def build(trades):
    return cash.build_cashflow_evidence(export(trades), "SyntheticAccounting", PARAMS)

def structured(report):
    return {"trade_cashflow_evidence": report, "total_trades": report["count"]["declared"], "profit_total_abs": report["native_profit_total_abs"]}

def resign(report):
    report["canonical_sha256"] = consumer.digest({k: v for k, v in report.items() if k != "canonical_sha256"})
    return report

RESULTS = []
def probe(name, fn):
    try:
        value = fn()
        RESULTS.append({"name": name, "result": value})
    except Exception as exc:
        RESULTS.append({"name": name, "exception": type(exc).__name__, "message": str(exc)})

long, short, zero = build([trade()]), build([trade(True)]), build([])
(HERE / "synthetic_inputs.json").write_text(json.dumps({"params": PARAMS, "long": export([trade()]), "short": export([trade(True)]), "zero": export([])}, indent=2))

def exact_controls():
    expected = [(long, {"fees": ".42", "funding_pnl": "-.2", "native_profit_abs": "19.38", "slippage_cost": ".42", "net_after_slippage": "18.96", "stress_net": "18.31"}),
                (short, {"fees": ".38", "funding_pnl": ".2", "native_profit_abs": "19.82", "slippage_cost": ".38", "net_after_slippage": "19.44", "stress_net": "18.85"})]
    for report, wanted in expected:
        assert report["valid"], report["errors"]
        assert all(D(report["totals"][k]) == D(v) for k, v in wanted.items())
        assert sum(D(t["cashflow"]) for t in report["transactions"]) == D(report["totals"]["native_profit_abs"])
        consumer.validated_cashflow(structured(report), PARAMS)
    return {"status": "verified", "long_totals": long["totals"], "funded_short_totals": short["totals"]}
probe("native_methods_and_hand_calculated_long_short", exact_controls)

def serialize_native(trades, label):
    path = HERE / ("backtest-result-" + label + ".json")
    path.write_text(json.dumps(export(trades)))
    loaded = w._load_backtest_export_json(path, require_trade_cashflows=True)
    result = w._extract_backtest_metrics(loaded, "SyntheticAccounting", "BNB/USDT:USDT", "5m", "synthetic", path, {}, PARAMS)
    detail = {"cashflow_status": result["trade_cashflow_evidence"]["status"], "native_field_types": {k: type(v).__name__ for k,v in result["native_profit_fields"].items()}}
    try:
        w._safe_write_json(HERE / (label + "-evidence.json"), {"structured_backtest_result": result})
        detail["serialization"] = "success"
    except Exception as exc:
        detail["serialization"] = type(exc).__name__ + ": " + str(exc)
    return detail
probe("native_numeric_export_worker_serialization_one_trade", lambda: serialize_native([trade()], "one"))
probe("native_numeric_export_worker_serialization_zero_trade", lambda: serialize_native([], "zero"))

def rounding():
    rows = []
    for lev in (3., 7., 30., 31., 37., 75., 97., 99., 100.):
        t = trade(amount=.123, opening=67890.1, closing=67891., leverage=lev, funding=0.)
        r = build([t])
        rows.append({"leverage": lev, "stake_export": t["stake_amount"], "stake_times_leverage_delta": str(D(str(t["stake_amount"])) * D(str(lev)) - D(str(t["amount"])) * D(str(t["open_rate"]))), "status": r["status"], "errors": r["errors"]})
    return rows
probe("native_eight_decimal_stake_export_rounding", rounding)

def changed(name, mutate, rehash=False):
    r = copy.deepcopy(short)
    mutate(r)
    if rehash:
        resign(r)
    return consumer.validated_cashflow(structured(r), PARAMS)
probe("tamper_without_rehash_rejected", lambda: changed("fee", lambda r: r["totals"].update(fees="0")))
probe("rehashed_contradictory_trade_and_transaction_accepted", lambda: changed("rows", lambda r: (r["trades"][0].update(amount_base="999", open_notional="999999", funding_cashflow="-.2"), r["transactions"][0].update(cashflow="999999")), True))
probe("rehashed_missing_input_identity_accepted", lambda: changed("input", lambda r: r.update(input_sha256=None, strategy="OtherStrategy"), True))
probe("task_other_strategy_consumer_accepted", lambda: consumer.validated_cashflow(structured(short), dict(PARAMS, strategy_class="OtherStrategy")))

for name, mutate in [
    ("wrong_signed_short_funding", lambda t: t.update(funding_fees=-.2)),
    ("double_funding_profit", lambda t: t.update(profit_abs=20.02)),
    ("leverage_multiplied_amount", lambda t: t.update(amount=8.)),
    ("missing_funding_unknown", lambda t: t.pop("funding_fees")),
    ("partial_order_rejected", lambda t: t["orders"][1].update(filled=1.)),
    ("liquidation_unknown", lambda t: t.update(exit_reason="liquidation")),
    ("inverse_pair_unknown", lambda t: t.update(pair="BNB/USDT:BNB")),
]:
    def run(mutate=mutate):
        t = trade(True)
        mutate(t)
        r = build([t])
        return {k: r[k] for k in ("status", "valid", "complete", "errors")}
    probe(name, run)

def aggregated():
    rows = [trade(True, tick=i, closing=90. if i % 2 else 100.) for i in range(2)]
    rows[0]["profit_abs"] += .01
    rows[1]["profit_abs"] -= .01
    r = build(rows)
    return {k:r[k] for k in ("status", "valid", "errors")}
probe("offsetting_native_profit_errors_rejected", aggregated)
probe("duplicate_trade_rejected", lambda: {k:v for k,v in build([trade(), trade()]).items() if k in {"status", "errors"}})

def replay():
    original = cash.canonical_bytes(short)
    with localcontext() as ctx:
        ctx.prec = 6
        second = build([trade(True)])
    # The synthetic oracle must be run outside low precision: replay input is fixed.
    with localcontext() as ctx:
        ctx.prec = 6
        third = cash.build_cashflow_evidence(export([trade(True)]), "SyntheticAccounting", PARAMS)
    return {"same_report_after_low_context": original == cash.canonical_bytes(second), "third_hash": third["canonical_sha256"], "original_hash": short["canonical_sha256"]}
probe("producer_replay", replay)

def classifications():
    answers = []
    for report in (zero, long, short):
        s = structured(report)
        s.update(profit_factor=2.)
        status, reason = absorber.verdict(s)
        inter = consumer.interpretation(s, PARAMS, status, None, {"passed": True}, {}, {})
        outcome = controller.evidence_outcome({"status_ok": True, "structured_backtest_result": s}, PARAMS)
        answers.append({"trades": s["total_trades"], "verdict": status, "classification": inter["classification"], "controller_observation": outcome is not None})
    return answers
probe("zero_and_thin_are_observations", classifications)

def legacy_cost_consumer():
    s = w._extract_backtest_metrics(export([trade(True)]), "SyntheticAccounting", "BNB/USDT:USDT", "5m", "synthetic", None, {}, PARAMS)
    p = dict(PARAMS, candidate_id="synthetic", task_family="asset_strategy_family_artifact_v1", success_gates={"minimum_trades": 1, "minimum_slippage_stress_net": 19.5})
    # Isolate accounting from continuity/identity; these mocks do not assert custody.
    absorber.data_continuity_evaluation = lambda doc, params: {"passed": True}
    absorber.research_identity = lambda task: {}
    a, b = absorber.build_records({"task_id": "synthetic", "stored_as": "synthetic.json", "content_sha256": "a"*64}, {}, s, "synthetic", {"params": p})
    return {"actual_fees": s["trade_cashflow_evidence"]["totals"]["fees"], "worker_fee_estimate": s["fee_estimate"],
        "actual_baseline_net": s["trade_cashflow_evidence"]["totals"]["net_after_slippage"], "actual_preregistered_stress_net": s["trade_cashflow_evidence"]["totals"]["stress_net"],
        "absorber_slippage_stress_net": b["slippage_stress_net"], "verdict": b["verdict"],
        "gate": b.get("candidate_gate_evaluation"), "criteria": b["development_economic_interpretation"]["criteria_checks_unchanged"]}
probe("consumer_stake_cost_gate_vs_actual_notional", legacy_cost_consumer)

def load_wrong_custody():
    inbox = HERE / "sandbox/03_evidence/inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    s = structured(short)
    s.update(pair="BNB/USDT:USDT", timeframe="5m", strategy="SyntheticAccounting", export_file_hash="x", result_file="backtest-result-old.zip")
    doc = {"task_id": "other-task", "node_id": "other-node", "status_ok": True, "backtest_command": {"returncode": 0}, "structured_backtest_result": s}
    path = inbox / "wrong-custody.json"
    path.write_text(json.dumps(doc))
    row = {"task_id": "expected-task", "node_id": "local-01", "stored_as": path.name, "content_sha256": "0"*64}
    result = absorber.load_evidence(row, {"params": PARAMS})
    return {"accepted_by_load_evidence": result is not None and result[2] is not None, "expected_sha": row["content_sha256"], "actual_sha": hashlib.sha256(path.read_bytes()).hexdigest(), "expected_task": row["task_id"], "actual_task": doc["task_id"]}
probe("absorber_wrong_body_hash_and_task_custody", load_wrong_custody)

def controller_custody(mutation=None):
    root = HERE / "controller-sandbox"
    inbox = root / "03_evidence/inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    runtime = {"version": "1.1.23.104", "package_hash": "a"*64, "source_hash": "b"*64, "manifest_identity_hash": "c"*64}
    artifact = {"artifact_id": "synthetic", "artifact_version": "v1", "bundle_sha256": "d"*64, "manifest_sha256": "e"*64, "research_identity": {"synthetic": True}}
    params = dict(PARAMS, require_cashflow_worker_identity=runtime, research_input_artifact=artifact,
        execution_contract_sha256="f"*64, timerange="synthetic", research_program_id="synthetic", research_program_trial_id="t1")
    task = {"task_id": "synthetic-task", "params": params, "claim_id": "synthetic-claim", "_v8_commit_seq": 10}
    doc = {"task_id": "synthetic-task", "node_id": "local-01", "status_ok": True,
        "structured_backtest_result": structured(copy.deepcopy(short)), "research_input_artifact": dict(artifact, ok=True),
        "deterministic_validator_metadata": {"runtime_audit_valid": True, "execution_contract_sha256": "f"*64},
        "timerange": "synthetic", "external_fetch_allowed": False}
    row = {"task_id": "synthetic-task", "evidence_type": "freqtrade_min_backtest", "stored_as": "synthetic.json", "kernel_commit_seq": 11,
        "producer_attestation": {"attestation_status": "VERIFIED", "runtime_identity_match": True, "authenticated_scope": "node_bound",
            "lineage": {"task_id": "synthetic-task", "claim_id": "synthetic-claim"}, "runtime_identity": dict(runtime, worker_version=runtime["version"])}}
    if mutation:
        mutation(doc, row)
    path = inbox / "synthetic.json"
    path.write_text(json.dumps(doc))
    row.setdefault("content_sha256", hashlib.sha256(path.read_bytes()).hexdigest())
    old_rows, old_select = controller.canonical_program_rows, controller.select_trial
    controller.canonical_program_rows = lambda program, root: ([task], [row])
    controller.select_trial = lambda program, tasks, outcomes, now, failures: {"status": "SYNTHETIC_CUSTODY_PROBE", "outcome_count": len(outcomes)}
    try:
        result, refs = controller.program_runtime({"program_id": "synthetic"}, root)
        return result
    finally:
        controller.canonical_program_rows, controller.select_trial = old_rows, old_select

probe("controller_synthetic_positive_custody_control", lambda: controller_custody())
probe("controller_rejects_body_hash", lambda: controller_custody(lambda d,r: r.update(content_sha256="0"*64)))
probe("controller_rejects_other_task", lambda: controller_custody(lambda d,r: d.update(task_id="other")))
probe("controller_rejects_missing_claim", lambda: controller_custody(lambda d,r: r["producer_attestation"]["lineage"].update(claim_id="other")))
probe("controller_rejects_preclaim_replay", lambda: controller_custody(lambda d,r: r.update(kernel_commit_seq=10)))
probe("controller_rejects_runtime_source_hash", lambda: controller_custody(lambda d,r: r["producer_attestation"]["runtime_identity"].update(source_hash="0"*64)))
probe("controller_rejects_artifact_hash", lambda: controller_custody(lambda d,r: d["research_input_artifact"].update(bundle_sha256="0"*64)))
def update_report(doc, **changes):
    report = doc["structured_backtest_result"]["trade_cashflow_evidence"]
    report.update(changes)
    resign(report)

probe("controller_rejects_wrong_strategy", lambda: controller_custody(lambda d,r: update_report(d, strategy="Other")))
probe("controller_missing_input_sha_is_unverified_boundary", lambda: controller_custody(lambda d,r: update_report(d, input_sha256=None)))

def parser_probe(raw):
    path = HERE / "parser-negative.json"
    path.write_text(raw)
    return cash.load_export(path)
probe("duplicate_json_key_rejected", lambda: parser_probe('{"strategy":{},"strategy":{}}'))
probe("nan_json_rejected", lambda: parser_probe('{"value":NaN}'))

def assertion_summary():
    by_name = {r["name"]: r for r in RESULTS}
    checks = {
        "hand_calculated_long_short": by_name["native_methods_and_hand_calculated_long_short"].get("result", {}).get("status") == "verified",
        "worker_serialization_defect": all("TypeError" in by_name[n]["result"]["serialization"] for n in ("native_numeric_export_worker_serialization_one_trade", "native_numeric_export_worker_serialization_zero_trade")),
        "actual_notional_gate_defect": by_name["consumer_stake_cost_gate_vs_actual_notional"]["result"]["criteria"]["checks"]["slippage_stress_net"] is True,
        "absorber_custody_defect": by_name["absorber_wrong_body_hash_and_task_custody"]["result"]["accepted_by_load_evidence"] is True,
        "rounded_stake_defect": any(r["status"] == "MISMATCH" for r in by_name["native_eight_decimal_stake_export_rounding"]["result"]),
        "producer_replay": by_name["producer_replay"]["result"]["same_report_after_low_context"] is True,
    }
    for name in ("controller_rejects_body_hash", "controller_rejects_other_task", "controller_rejects_missing_claim", "controller_rejects_preclaim_replay", "controller_rejects_runtime_source_hash", "controller_rejects_artifact_hash", "duplicate_json_key_rejected", "nan_json_rejected"):
        checks[name] = by_name[name].get("exception") in ("ValueError", "CashflowError")
    assert all(checks.values()), checks
    return checks
probe("independent_assertions", assertion_summary)

(HERE / "results.json").write_text(json.dumps({"created_at": datetime.now(timezone.utc).isoformat(), "python": sys.version, "results": RESULTS}, indent=2, default=str) + "\n")
print(json.dumps(RESULTS, indent=2, default=str))
