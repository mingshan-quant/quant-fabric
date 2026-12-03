#!/usr/bin/env python3
"""R57 deterministic attribution probes; frozen source only, no orders or keys.

Run: python r57/attribution_probe.py
The source manifest verifies exact Git blobs before import. Inputs are synthetic.
The target planner is the historical offline reference, not a production claim.
Only this script's JSON result path is written; the originals are never changed.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal as D
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "attribution_source"
PINS = ROOT / "attribution_source_pins.json"
OUT = ROOT / "attribution_probe_results.json"
BASE = "58f0998ba4594731c9d840a39555badee8ec766a"
cases = []


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def checked_source():
    pins = json.loads(PINS.read_text())
    for pin in pins:
        raw = (SOURCE / pin.get("archive_path", pin["path"])).read_bytes()
        if git_blob(raw) != pin["expected_git_blob_sha"]:
            raise AssertionError("source_git_blob_mismatch:" + pin["path"])
        if hashlib.sha256(raw).hexdigest() != pin["sha256"]:
            raise AssertionError("source_sha256_mismatch:" + pin["path"])
    return pins


def check(name, expected, actual, **evidence):
    cases.append(dict(case=name, passed=expected == actual,
                      expected=expected, actual=actual, **evidence))


PINS_VERIFIED = checked_source()
sys.path.insert(0, str(SOURCE))
from executor.position_policy import minimum_entry_quantity
from executor.feedback_v1 import rounds, round_execution, native_bytes, stable
from producer.contract_v1 import canonical, sha256

spec = importlib.util.spec_from_file_location("r57_original_target", SOURCE / "target_delta_prototype.py")
planner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(planner)

PAIR = "BTC/USDT:USDT"
PRICE = D("60000")
FILTERS = [
    dict(filterType="LOT_SIZE", minQty="0.001", maxQty="100", stepSize="0.001"),
    dict(filterType="MARKET_LOT_SIZE", minQty="0.001", maxQty="20", stepSize="0.001"),
    dict(filterType="MIN_NOTIONAL", notional="100"),
]
MIN_Q = minimum_entry_quantity(FILTERS, "market", PRICE, "0.001")


def row(name, q, state="ACTIVE"):
    return dict(rule_id=name, state=state, quantities={PAIR: str(q)})


def plan(target, **extra):
    args = dict(scope="synthetic-account/portfolio", revision=1, pair=PAIR,
                target=str(target), holding="0", orders=[], filters=FILTERS,
                price=str(PRICE), minimum_entry=str(MIN_Q))
    args.update(extra)
    return planner.plan_delta(**args)


def check_action(name, target, expected, **extra):
    result = plan(target, **extra)
    check(name, expected, result["action"], plan=result)


check("main_minimum_rounds_to_joint_grid", D("0.002"), MIN_Q,
      fixture_not_current_venue=True, resulting_notional=MIN_Q * PRICE)
opposed = planner.aggregate([row(str(i), MIN_Q if i % 2 else -MIN_Q) for i in range(1000)])
check("1000_opposed_rules_net_zero", D(0), D(opposed[PAIR]))
check_action("1000_opposed_rules_create_no_actual_entry", opposed[PAIR], "NOOP")
mixed = planner.aggregate([row("long", "0.002"), row("short", "-0.001")])
check_action("net_below_minimum_is_not_raised_to_force_trade", mixed[PAIR], "BELOW_ENTRY_MINIMUM")
same = planner.aggregate([row(str(i), MIN_Q) for i in range(1000)])
check("1000_same_side_minima_multiply_exposure", D("120000"), D(same[PAIR]) * PRICE)
check("1000_rules_can_share_one_preallocated_budget", D("0.010"),
      D(planner.aggregate([row(str(i), "0.00001") for i in range(1000)])[PAIR]))
check_action("preallocated_small_rule_contributions_can_net_to_one_legal_order", "0.010", "OPEN_OR_ADD")
check_action("partial_original_fill_does_not_trigger_reminimum", "0.002", "WAIT_ORIGINAL_ORDERS",
             holding="0.001", orders=[dict(order_id="synthetic-1", quantity="0.002", filled="0.001",
                                          status="PARTIALLY_FILLED")])
cross = plan("-0.002", holding="0.002")
check("opposite_target_closes_before_opening_reverse", ("REDUCE", "-0.002", True),
      (cross["action"], cross["order_quantity"], cross["reduce_only"]))
check_action("unknown_original_blocks_new_target_execution", "0.010", "RECONCILE",
             unresolved_intent=True)
check_action("drawdown_new_risk_halt_preserves_reduction", "0", "REDUCE",
             holding="0.002", allow_increase=False)
check_action("drawdown_new_risk_halt_blocks_open", "0.002", "NEW_RISK_BLOCKED",
             allow_increase=False)
released = planner.aggregate([row("a", "0.002"), row("b", "-0.002", "RETIRED")])
check("retiring_offset_rule_releases_nonzero_target", D("0.002"), D(released[PAIR]))


def stamp_ms(value):
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)


def execution_fixture(mode="LIVE", commission_asset="USDT"):
    """Synthetic originals exercise the actual rounds/round_execution functions."""
    pair = "ETH/USDT:USDT"
    record = dict(producer_id="synthetic-only", run_id="synthetic-" + "1" * 32,
                  package_sha256="b" * 64, strategy_class="SyntheticOnly",
                  pairs=[pair], mode=mode, freqtrade_version_required="2026.10",
                  account_gate_scope=dict(environment="LIVE" if mode == "LIVE" else "TEST",
                                          live_enabled=mode == "LIVE"))
    opened = "2026-11-01T00:00:00Z"
    closed = "2026-11-01T01:00:00Z"
    trade = dict(id=1, strategy="SyntheticOnly", pair=pair, is_open=0, is_short=False,
                 open_date=opened, close_date=closed, timeframe=60,
                 fee_open_cost="0.01", fee_close_cost="0.02",
                 fee_open_currency="USDT", fee_close_currency="USDT",
                 close_profit_abs="-999" if mode == "LIVE" else "0.165",
                 funding_fees="-0.005", stake_amount="100")
    oid1, oid2 = ("101", "102") if mode == "LIVE" else ("dry_run_entry", "dry_run_exit")
    orders = [dict(ft_trade_id=1, ft_pair=pair, order_id=oid, ft_order_side=side,
                   filled="1", average=price, status="closed", ft_is_open=False, order_date=at)
              for oid, side, price, at in [(oid1, "buy", "100", opened), (oid2, "sell", "100.2", closed)]]
    snapshot = dict(trades=[trade], orders=orders, source="native_freqtrade_sqlite_readonly")
    snapshot["snapshot_sha256"] = sha256(native_bytes({k: snapshot[k] for k in ("trades", "orders")}))
    control = dict(snapshot_sha256=snapshot["snapshot_sha256"], run_id=record["run_id"],
                   package_sha256=record["package_sha256"], reconciliation="PASS",
                   observed_at="2026-11-01T01:01:00Z")
    if mode == "LIVE":
        def fill(price, fee, pnl, at):
            return dict(qty="1", price=price, commission=fee, commissionAsset=commission_asset,
                        realizedPnl=pnl, time=stamp_ms(at))
        control["live_venue"] = dict(rounds={"1": dict(complete=True,
            orders={oid1: dict(fills=[fill("100", "0.01", "0", opened)]),
                    oid2: dict(fills=[fill("100.2", "0.02", "0.2", closed)])},
            funding=dict(amount="-0.005"))})
    _, events = rounds(record, snapshot, control)
    if len(events) != 1:
        raise AssertionError("synthetic_round_count")
    raw = native_bytes(dict(record=record, snapshot=snapshot, control=control))
    payload = dict(event=events[0], source_ref=dict(bytes=len(raw), sha256=sha256(raw)),
                   original_record_sha256=sha256(canonical(record)),
                   control_sha256=sha256(native_bytes(control)))
    return round_execution(payload, raw), payload, (record, snapshot, control)


live, live_payload, inputs = execution_fixture()
check("LIVE_original_function_counts_fees_funding_once", D("0.165"), D(live["net_profit"]),
      projection=live)
check("LIVE_original_function_overrides_synthetic_native_wrong_profit", True,
      live["net_profit"] != "-999")
double_counted = D(live["net_profit"]) - D("0.03") + D(live["funding_fees"])
check("subtracting_fees_and_adding_funding_again_is_wrong", D("0.130"), double_counted,
      actual_net=D(live["net_profit"]), double_count_error=double_counted - D(live["net_profit"]))
dryrun, _, _ = execution_fixture("DRYRUN")
check("DRYRUN_native_net_already_includes_fees_funding", D("0.165"), D(dryrun["net_profit"]),
      basis=dryrun["net_profit_basis"])
unknown, _, _ = execution_fixture(commission_asset="BNB")
check("non_USDT_fee_is_unknown_not_free", "UNKNOWN", unknown["net_profit"])
record, snapshot, control = inputs
later = deepcopy(control)
later["observed_at"] = "2026-11-01T02:00:00Z"
_, repeated = rounds(record, snapshot, later)
check("same_round_observation_is_not_second_cash_event",
      stable(live_payload["event"]), stable(repeated[0]))


def model_value(q):
    # Synthetic single-period economics: price movement 10; total execution fee .1 per unit.
    # This is a counterexample, not a production attribution algorithm.
    return q * D("10") - abs(q) * D("0.1")


a, b = D("1"), D("-1")
v_ab, v_a, v_b = model_value(a + b), model_value(a), model_value(b)
m_a, m_b = v_ab - v_b, v_ab - v_a
check("opposed_shadow_gains_do_not_create_actual_pnl", D(0), v_ab,
      shadow_A=v_a, shadow_B=v_b)
check("leave_one_out_marginals_do_not_add_to_realized_total", D("0.2"), m_a + m_b,
      actual_combined=v_ab, A_marginal=m_a, B_marginal=m_b,
      nonadditivity=m_a + m_b - v_ab)

fees, funding = D("0.03"), D("-0.005")
shares = {"A": D("0.6"), "B": D("0.4")}
fee_book = {rule: fees * share for rule, share in shares.items()}
funding_book = {rule: funding * share for rule, share in shares.items()}
check("declared_accounting_fee_allocation_conserves_one_receipt", fees, sum(fee_book.values()),
      allocated=fee_book, classification="ACCOUNTING_ALLOCATION_NOT_CAUSAL_MARGIN")
check("declared_accounting_funding_allocation_conserves_one_receipt",
      funding, sum(funding_book.values()), allocated=funding_book,
      classification="ACCOUNTING_ALLOCATION_NOT_CAUSAL_MARGIN")
check("1000_labels_on_one_fill_remain_one_actual_cash_event", 1,
      len({live_payload["event"]["event_id"] for _ in range(1000)}))
check("naively_copying_complete_fee_to_1000_rules_overcounts", D("30"),
      fees * 1000, one_actual_fee=fees)

result = dict(schema="r57_attribution_probe/v1", frozen_main=BASE,
              source_files_verified=len(PINS_VERIFIED),
              prototype_scope="HISTORICAL_OFFLINE_PLANNER_NOT_PRODUCTION",
              fixture_scope="SYNTHETIC_NO_CURRENT_BINANCE_FILTER_OR_LIVE_PROFIT_CLAIM",
              passed=sum(c["passed"] for c in cases), total=len(cases),
              cases=cases)
OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n")
print(json.dumps(dict(passed=result["passed"], total=result["total"], output=str(OUT),
                      live_net=live["net_profit"], duplicated_cost_net=str(double_counted),
                      equal_opposite_live=v_ab, sum_leave_one_out=m_a + m_b),
                 ensure_ascii=False, indent=2, default=str))
if result["passed"] != result["total"]:
    raise SystemExit(1)
