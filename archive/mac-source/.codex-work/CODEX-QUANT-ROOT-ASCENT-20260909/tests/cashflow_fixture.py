"""Synthetic native exports processed by the unchanged actual Worker producer."""
from decimal import Decimal
import importlib.util
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "fixture_worker_cashflow", BASE / "worker-candidate/qf_research_cashflow.py")
producer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(producer)


def cashflow_params():
    params = json.loads((BASE / "worker-candidate/cashflow_task_params.example.json").read_text())
    params.update(research_only=True, candidate_stage="discovery",
                  evidence_authority_class="DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS")
    params["cashflow_evidence_contract"]["preregistered_stress"]["registration_id"] = "SYNTHETIC_TEST_ONLY"
    return params


def cashflow_structured(price=10, funding=1, count=2, strategy="Strategy"):
    params = cashflow_params()
    trades, total = [], Decimal(0)
    for n in range(count):
        entry, exit_time = 1700000000000 + n * 4000000, 1700003600000 + n * 4000000
        close = Decimal(100) + Decimal(str(price)) / count
        carry = Decimal(str(funding)) / count
        native = close - 100 + carry - (100 + close) * Decimal("0.0005")
        total += native
        trades.append({"is_open": False, "is_short": False, "pair": "BNB/USDT:USDT",
            "amount": "1", "open_rate": "100", "close_rate": str(close), "leverage": "1",
            "stake_amount": "100", "open_timestamp": entry, "close_timestamp": exit_time,
            "fee_open": "0.0005", "fee_close": "0.0005", "funding_fees": str(carry),
            "profit_abs": str(native), "exit_reason": "exit_signal",
            "orders": [
                {"ft_is_entry": True, "ft_order_side": "buy", "amount": "1",
                 "safe_price": "100", "order_filled_timestamp": entry},
                {"ft_is_entry": False, "ft_order_side": "sell", "amount": "1",
                 "safe_price": str(close), "order_filled_timestamp": exit_time}]})
    export = {"strategy": {strategy: {"trading_mode": "futures", "stake_currency": "USDT",
        "total_trades": count, "profit_total_abs": str(total), "trades": trades}}}
    report = producer.build_cashflow_evidence(export, strategy, params)
    assert report["status"] == "VALID", report["errors"]
    return {"strategy": strategy, "total_trades": count, "profit_total_abs": str(total),
            "trade_cashflow_evidence": report}


def cash(price=10, funding=1, count=2):
    return cashflow_structured(price, funding, count)["trade_cashflow_evidence"]
