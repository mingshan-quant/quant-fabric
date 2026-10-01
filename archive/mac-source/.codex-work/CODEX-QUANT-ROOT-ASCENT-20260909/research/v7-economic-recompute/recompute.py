"""Pinned local v7 development arithmetic audit. No producer imports or writes."""
import ast
import hashlib
import io
import json
import stat
import zipfile
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from pathlib import Path, PurePosixPath


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESEARCH = ROOT / "research"
PROGRAM = ROOT / (
    "storage/initial-balance-audit/prospective-program/builder-v1/activation/"
    "followup-v4/inputs/11_packages/research_programs/"
    "carry-cashflow-development-20260909-v7"
)
INPUT_ARCHIVE = ROOT / (
    "storage/initial-balance-audit/prospective-program/builder-v1/fixture_root/"
    "11_packages/research_artifacts/"
    "qf_research_artifact_carry-cashflow-development-20260909-v6-baseline_v1.zip"
)
PINS = {
    "capsule": "0f11f202340f5022befa78f4da88c77ed3b5a0264425c26bde71cb3170157001",
    "summary": "1d5ea8291c3248107a34900bc40219abf8b9b89435f468a6e8e03f7106a83b0c",
    "task": "d6670a384783c8f3cb16235f354325818285d76b22700104cacbccbb0586cda0",
    "strategy_contract": "a9a0f646c9318876384b235365384a153fc9c5c36f3ebb011b826e8ee97712a5",
    "input_container": "c2fce46adf8d0248d03c291fb1b07c89c77759880c55b9886b7d5da345aa95a6",
}
STRATEGY = "QFCarryDevelopmentBaseline"
PAIR = "BNB/USDT:USDT"
TASK = "root-ascent-20260909-v7-baseline-001"
MEMBERS = {"source.json", "stats.json", "export_metadata.json", "runtime_audit.json", "strategy.py"}
D = Decimal
EPS = D("0.000000005")


def require(condition, label):
    if not condition:
        raise ValueError(label)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def duplicate_free(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate_json_key")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("nonfinite_json_number")


def parse(data, decimals=True):
    return json.loads(data, parse_float=D if decimals else float,
                      object_pairs_hook=duplicate_free, parse_constant=reject_constant)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def checked_file(path, expected):
    require(not path.is_symlink() and path.is_file(), "input_not_regular")
    require(path.stat().st_size <= 2000000, "input_size")
    raw = path.read_bytes()
    require(sha(raw) == expected, "input_hash")
    return raw


def read_members(raw, selected, exact=False):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        infos = archive.infolist()
        names = [x.filename for x in infos]
        require(len(names) == len(set(names)), "duplicate_zip_member")
        require(set(names) == selected if exact else selected <= set(names), "zip_members")
        require(len(infos) <= 20 and sum(x.file_size for x in infos) <= 2000000, "zip_size")
        for info in infos:
            path = PurePosixPath(info.filename)
            require(not path.is_absolute() and ".." not in path.parts
                    and "\\" not in info.filename and ":" not in info.filename, "unsafe_zip_path")
            require(not stat.S_ISLNK(info.external_attr >> 16) and not info.flag_bits & 1,
                    "zip_link_or_encryption")
        return {name: archive.read(name) for name in sorted(selected)}


def validate_capsule(raw):
    members = read_members(raw, MEMBERS, exact=True)
    source = parse(members["source.json"])
    require(source["schema_version"] == "native_execution_source_capsule_v1", "source_schema")
    require(set(source["files"]) == MEMBERS - {"source.json"}, "source_members")
    for name, pin in source["files"].items():
        require(sha(members[name]) == pin["sha256"] and len(members[name]) == pin["bytes"],
                "source_member_hash")
    require(source["native_zip_hash_scope"] == "worker_observed_not_recomputed_from_filtered_capsule",
            "native_hash_scope")
    return members, source


def validate_rows(rows, component):
    cadence = component["expected_cadence_ms"]
    require(len(rows) == component["row_count"], "row_count")
    previous = None
    for row in rows:
        require(len(row) == 6 and type(row[0]) is int, "row_shape")
        require(all(isinstance(x, (int, D)) and not isinstance(x, bool)
                    and D(x).is_finite() for x in row), "row_number")
        require(previous is None or row[0] - previous == cadence, "row_cadence")
        previous = row[0]
    require(rows[0][0] == component["first_timestamp_ms"]
            and rows[-1][0] == component["last_timestamp_ms"], "row_bounds")


def funding_events(trade, funding, mark):
    # No v7 fill is at a settlement boundary, so boundary inclusion is unambiguous.
    require(all(x[0] not in (trade["open_timestamp"], trade["close_timestamp"])
                for x in funding), "unresolved_settlement_boundary")
    result = []
    for row in funding:
        if trade["open_timestamp"] < row[0] < trade["close_timestamp"]:
            require(row[0] in mark, "missing_event_mark")
            value = trade["amount"] * row[1] * mark[row[0]][1]
            result.append({"timestamp_ms": row[0], "funding_rate": row[1],
                           "mark_open": mark[row[0]][1], "cashflow_short": value})
    return result


def ledger(trade, events, contract):
    require(trade["is_short"] is True and trade["leverage"] == 1
            and trade["is_open"] is False and trade["pair"] == PAIR, "trade_dimensions")
    require(trade["fee_open"] == trade["fee_close"] == D(contract["fee_rate_per_leg"]), "fee_rate")
    require(trade["amount"] > 0 and trade["open_rate"] > 0 and trade["close_rate"] > 0, "positive_legs")
    require(trade["close_timestamp"] > trade["open_timestamp"], "trade_time")
    opened = trade["amount"] * trade["open_rate"]
    closed = trade["amount"] * trade["close_rate"]
    require(abs(opened - trade["stake_amount"]) <= EPS, "stake_notional")
    fees_open = opened * trade["fee_open"]
    fees_close = closed * trade["fee_close"]
    require(len(trade["orders"]) == 2, "single_entry_exit")
    for index, (notional, fee, side, entry, key) in enumerate([
            (opened, fees_open, "sell", True, "open"),
            (closed, fees_close, "buy", False, "close")]):
        order = trade["orders"][index]
        require(order["ft_is_entry"] is entry and order["ft_order_side"] == side
                and order["amount"] == trade["amount"]
                and order["safe_price"] == trade[key + "_rate"]
                and order["order_filled_timestamp"] == trade[key + "_timestamp"], "order_identity")
        require(abs(order["cost"] - notional - fee) < D("1e-10"), "order_cost")
    funding = sum((x["cashflow_short"] for x in events), D(0))
    require(abs(funding - trade["funding_fees"]) < D("1e-15"), "funding_reconciliation")
    price = opened - closed
    reconstructed = price - fees_open - fees_close + funding
    native = trade["profit_abs"]
    require(abs(reconstructed - native) <= EPS, "native_profit_reconciliation")
    require(reconstructed.quantize(D("0.00000001"), rounding=ROUND_HALF_EVEN) == native,
            "native_profit_round8")
    slippage = contract["slippage"]
    slip = opened * D(slippage["open_rate"]) + closed * D(slippage["close_rate"])
    stress = contract["preregistered_stress"]
    stress_slip = opened * D(stress["open_slippage_rate"]) + closed * D(stress["close_slippage_rate"])
    extra_fee = (opened + closed) * D(stress["additional_fee_rate"])
    adverse_funding = opened * D(stress["adverse_funding_rate_once"])
    return {
        "open_timestamp_ms": trade["open_timestamp"], "close_timestamp_ms": trade["close_timestamp"],
        "open_utc": trade["open_date"], "close_utc": trade["close_date"],
        "amount": trade["amount"], "open_rate": trade["open_rate"], "close_rate": trade["close_rate"],
        "hold_hours": D(trade["close_timestamp"] - trade["open_timestamp"]) / 3600000,
        "exit_reason": trade["exit_reason"], "open_notional": opened, "close_notional": closed,
        "short_open_economic_price_leg": opened, "short_close_economic_price_leg": -closed,
        "price_pnl": price, "fee_open": fees_open, "fee_close": fees_close,
        "fees": fees_open + fees_close, "funding_pnl": funding, "native_funding_pnl": trade["funding_fees"],
        "funding_delta": funding - trade["funding_fees"], "funding_event_count": len(events),
        "funding_zero_events": sum(x["funding_rate"] == 0 for x in events),
        "reconstructed_net": reconstructed, "native_net": native, "net_delta": reconstructed - native,
        "slippage_cost": slip, "net_after_slippage_native_anchor": native - slip,
        "net_after_slippage_unrounded": reconstructed - slip,
        "stress_slippage_cost": stress_slip, "stress_additional_fee": extra_fee,
        "stress_adverse_funding": adverse_funding,
        "stress_net_native_anchor": native - stress_slip - extra_fee - adverse_funding,
        "stress_net_unrounded": reconstructed - stress_slip - extra_fee - adverse_funding,
    }


def metrics(rows, balance):
    require(balance == 1000, "native1000")
    nets = [x["native_net"] for x in rows]
    total = sum(nets, D(0))
    peak = current = balance
    drawdown = dd_ratio = D(0)
    balances = []
    for value in nets:
        current += value
        peak = max(peak, current)
        drawdown = max(drawdown, peak - current)
        dd_ratio = max(dd_ratio, (peak - current) / peak)
        balances.append(current)
    gains = sum((x for x in nets if x > 0), D(0))
    losses = -sum((x for x in nets if x < 0), D(0))
    return {"starting_balance": balance, "final_balance": current, "net": total,
            "return_pct": total / balance * 100, "wins": sum(x > 0 for x in nets),
            "losses": sum(x < 0 for x in nets), "draws": sum(x == 0 for x in nets),
            "winrate_pct": D(sum(x > 0 for x in nets)) / len(nets) * 100,
            "profit_factor": gains / losses, "expectancy_usdt": total / len(nets),
            "max_closed_trade_drawdown": drawdown, "max_closed_trade_drawdown_pct": dd_ratio * 100,
            "closed_trade_balances": balances, "largest_trade_share_of_net_pct": max(nets) / total * 100,
            "net_excluding_largest_trade_attribution_only": total - max(nets)}


def audit():
    paths = {"capsule": RESEARCH / "v7-native.zip", "summary": RESEARCH / "v7-result.json",
             "task": PROGRAM / "baseline.task.json",
             "strategy_contract": PROGRAM / "carry-cashflow-development-20260909-v7-baseline.contract.json",
             "input_container": INPUT_ARCHIVE}
    raw = {key: checked_file(path, PINS[key]) for key, path in paths.items()}
    original_hashes = {key: sha(value) for key, value in raw.items()}
    members, source = validate_capsule(raw["capsule"])
    native_full = parse(members["stats.json"])
    require(set(native_full["strategy"]) == {STRATEGY}, "native_strategy_set")
    native = native_full["strategy"][STRATEGY]
    summary = parse(raw["summary"])
    summary_float = parse(raw["summary"], decimals=False)
    task = parse(raw["task"])
    params = task["params"]
    structured = summary["structured_backtest_result"]
    cashflow = structured["trade_cashflow_evidence"]
    cashflow_for_hash = dict(summary_float["structured_backtest_result"]["trade_cashflow_evidence"])
    cashflow_hash = cashflow_for_hash.pop("canonical_sha256")
    require(sha(canonical(cashflow_for_hash)) == cashflow_hash, "cashflow_canonical_hash")
    contract = params["cashflow_evidence_contract"]
    require(contract == cashflow["contract"], "cashflow_contract_binding")
    require(sha(canonical(contract)) == cashflow["contract_sha256"], "cashflow_contract_hash")
    require(params["initial_balance"] == native["starting_balance"] == native["dry_run_wallet"] == 1000,
            "native1000")
    require(params["stake_amount"] == native["stake_amount"] == 100
            and params["max_open_trades"] == native["max_open_trades_setting"] == native["max_open_trades"] == 1,
            "native_settings")
    require(params["timerange"] == native["timerange"] == structured["timerange"] == "20260401-20260701"
            and params["timeframe"] == native["timeframe"] == structured["timeframe"] == "1h", "window_identity")
    require(native["trading_mode"] == "futures" and native["margin_mode"] == "isolated", "market_identity")
    require(task["task_id"] == summary["task_id"] == TASK and summary["node_id"] == "local-01", "task_identity")
    strategy_sha = sha(members["strategy.py"])
    require(strategy_sha == params["strategy_artifact_sha256"]
            == sha(params["strategy_file_content"].encode()), "strategy_identity")
    require(sha(raw["strategy_contract"]) == params["strategy_contract_sha256"], "strategy_contract_identity")
    tree = ast.parse(members["strategy.py"])
    cls = next(x for x in tree.body if isinstance(x, ast.ClassDef) and x.name == STRATEGY)
    settings = {x.targets[0].id: ast.literal_eval(x.value) for x in cls.body
                if isinstance(x, ast.Assign) and isinstance(x.targets[0], ast.Name)}
    require(settings["MODE"] == "baseline" and settings["HOLD_HOURS"] == 168, "baseline_mode")
    metadata = parse(members["export_metadata.json"])
    require(set(metadata) == {STRATEGY}, "metadata_strategy")
    metadata = metadata[STRATEGY]
    require(metadata["timeframe"] == "1h"
            and metadata["backtest_start_ts"] * 1000 == native["backtest_start_ts"] == 1775001600000
            and metadata["backtest_end_ts"] * 1000 == native["backtest_end_ts"] == 1782860400000,
            "native_time_unit_binding")
    run_window = source["execution_window_seconds"]
    require(run_window[0] <= native["backtest_run_start_ts"] <= native["backtest_run_end_ts"] <= run_window[1],
            "execution_window")
    runtime = parse(members["runtime_audit.json"])
    validator = params["deterministic_validator_metadata"]
    require(runtime["freqtrade_version"] == validator["freqtrade_version_expected"] == "2026.8"
            and runtime["ccxt_version"] == validator["ccxt_version_expected"] == "4.5.76"
            and runtime["contract_sha256"] == validator["execution_contract_sha256"]
            and runtime["bundle_sha256"] == validator["bundle_sha256"]
            and runtime["historical_truth"] is False and runtime["required_symbols"] == [PAIR], "runtime_metadata")
    conformance = structured["native_execution_conformance"]["report"]
    require(conformance["source"] == source and conformance["capsule_sha256"] == PINS["capsule"], "capsule_summary_binding")
    require(source["worker_observed_native_zip_sha256"] == structured["export_file_hash"], "observed_export_hash_binding")
    manifest_float = summary_float["research_input_artifact"]["manifest"]
    manifest_bytes = (json.dumps(manifest_float, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
    manifest = summary["research_input_artifact"]["manifest"]
    require(sha(manifest_bytes) == params["research_input_artifact"]["manifest_sha256"]
            == summary["research_input_artifact"]["manifest_sha256"], "reencoded_manifest_hash")
    require(manifest["research_identity"] == params["research_input_artifact"]["research_identity"], "input_identity")
    data_members = read_members(raw["input_container"], {x["artifact_path"] for x in manifest["components"]})
    data = {}
    input_receipts = []
    for component in manifest["components"]:
        name = component["artifact_path"]
        contents = data_members[name]
        require(sha(contents) == component["sha256"] and len(contents) == component["byte_size"], "v7_input_member_pin")
        rows = parse(contents)
        validate_rows(rows, component)
        data[component["component"]] = rows
        input_receipts.append({"member": name, "sha256": sha(contents), "bytes": len(contents),
                               "rows": len(rows), "first_timestamp_ms": rows[0][0], "last_timestamp_ms": rows[-1][0]})
    mark = {row[0]: row for row in data["mark"]}
    ohlcv = {row[0]: row for row in data["ohlcv"]}
    trades = native["trades"]
    require(len(trades) == native["total_trades"] == structured["total_trades"] == 7, "trade_count")
    require(len(cashflow["trades"]) == 7 and len(cashflow["transactions"]) == 35, "cashflow_count")
    rows = []
    events_all = []
    previous_close = 0
    for index, trade in enumerate(trades):
        require(trade["open_timestamp"] > previous_close, "overlap_or_sort")
        previous_close = trade["close_timestamp"]
        require(trade["open_rate"] == ohlcv[trade["open_timestamp"]][1]
                and trade["close_rate"] == ohlcv[trade["close_timestamp"]][1], "fill_candle_open")
        require(trade["enter_tag"] == "unconditional_weekly_short_control", "entry_tag")
        require(trade["exit_reason"] == ("force_exit" if index == 6 else "pre_registered_holding_budget"), "exit_reason")
        events = funding_events(trade, data["funding"], mark)
        row = ledger(trade, events, contract)
        row["trade_number"] = index + 1
        row["funding_events"] = events
        events_all += events
        require(row["hold_hours"] == (37 if index == 6 else 168), "holding_budget")
        reported = cashflow["trades"][index]
        for field, key in {"native_net": "native_profit_abs", "open_notional": "open_notional",
                           "close_notional": "close_notional", "price_pnl": "gross_price_pnl",
                           "fee_open": "fee_open", "fee_close": "fee_close",
                           "net_after_slippage_native_anchor": "net_after_slippage",
                           "stress_net_native_anchor": "stress_net"}.items():
            require(row[field] == D(reported[key]), "summary_trade_" + key)
        require(abs(row["reconstructed_net"] - D(reported["reconstructed_net_profit"])) < D("1e-15"),
                "summary_reconstructed_net")
        tx = cashflow["transactions"][index * 5:(index + 1) * 5]
        require([x["kind"] for x in tx] == ["open_price", "open_fee", "close_price", "close_fee", "funding_aggregate"],
                "transaction_kinds")
        expected = [row["open_notional"], -row["fee_open"], -row["close_notional"], -row["fee_close"], row["native_funding_pnl"]]
        require(all(x["trade_index"] == index and x["currency"] == "USDT" and D(x["cashflow"]) == value
                    for x, value in zip(tx, expected)), "transaction_values")
        require([x["timestamp"] for x in tx] == [trade["open_timestamp"], trade["open_timestamp"],
                trade["close_timestamp"], trade["close_timestamp"], None], "transaction_timestamps")
        rows.append(row)
    totals = {key: sum((row[key] for row in rows), D(0)) for key in (
        "open_notional", "close_notional", "price_pnl", "fee_open", "fee_close", "fees", "funding_pnl",
        "native_funding_pnl", "reconstructed_net", "native_net", "net_delta", "slippage_cost",
        "net_after_slippage_native_anchor", "net_after_slippage_unrounded", "stress_slippage_cost",
        "stress_additional_fee", "stress_adverse_funding", "stress_net_native_anchor", "stress_net_unrounded")}
    for key, reported_key in {
            "open_notional": "open_notional", "close_notional": "close_notional",
            "price_pnl": "price_pnl", "fee_open": "fee_open", "fee_close": "fee_close",
            "fees": "fees", "native_funding_pnl": "funding_pnl", "native_net": "native_profit_abs",
            "slippage_cost": "slippage_cost", "net_after_slippage_native_anchor": "net_after_slippage",
            "stress_net_native_anchor": "stress_net"}.items():
        require(totals[key] == D(cashflow["totals"][reported_key]), "summary_total_" + reported_key)
    require(abs(totals["reconstructed_net"] - D(cashflow["totals"]["reconstructed_net_profit"])) < D("1e-15"),
            "summary_reconstructed_total")
    m = metrics(rows, native["starting_balance"])
    require(m["net"] == native["profit_total_abs"] == structured["profit_total_abs"], "net_aggregate")
    require(m["final_balance"] == native["final_balance"], "final_balance")
    require(m["return_pct"] == structured["profit_total_pct"]
            and m["return_pct"] / 100 == native["profit_total"], "return_normalization")
    for key in ("wins", "losses", "draws"):
        require(m[key] == native[key] == structured[key], "win_loss")
    require(abs(m["profit_factor"] - native["profit_factor"]) < D("1e-14"), "profit_factor")
    require(m["max_closed_trade_drawdown"] == native["max_drawdown_abs"]
            and abs(m["max_closed_trade_drawdown_pct"] / 100 - native["max_drawdown_account"]) < D("1e-15"), "drawdown")
    require(sum((x[1] for x in native["daily_profit"]), D(0)) == m["net"], "daily_net")
    wallet_gap = native["final_balance"] - native["wallet_stats"]["end_balance"]
    require(wallet_gap == rows[-1]["native_net"], "wallet_force_exit_gap")
    require(native["left_open_trades"][-1]["trades"] == 1
            and native["left_open_trades"][-1]["profit_total_abs"] == wallet_gap, "force_exit_summary")
    market_change = ohlcv[native["backtest_end_ts"]][4] / ohlcv[native["backtest_start_ts"]][4] - 1
    require(abs(market_change - native["market_change"]) < D("1e-15"), "market_comparator")
    for key, path in paths.items():
        require(sha(path.read_bytes()) == original_hashes[key], "input_changed_during_audit")
    return {
        "schema": "independent_local_v7_development_recompute_v1",
        "observed_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "READ_ONLY_APPROVED_V7_DEVELOPMENT_NON_OOS_COMPONENT_ARITHMETIC",
        "formal_hermes_acceptance": False, "promotion_authorized": False,
        "new_experiment_or_dispatch": False, "production_mutation": False,
        "budget_owner_report_only": {"consumed": 4, "limit": 6, "unallocated": 2, "refund": 0},
        "inputs": {key: {"path": str(path), "sha256": original_hashes[key], "bytes": len(raw[key])}
                   for key, path in paths.items()},
        "source_members": {name: {"sha256": sha(value), "bytes": len(value)} for name, value in members.items()},
        "source_scope": source["native_zip_hash_scope"],
        "original_full_native_zip": {"hash_reported_only": source["worker_observed_native_zip_sha256"],
                                    "locally_recomputed": False},
        "input_material": {"status": "ALL_THREE_MEMBERS_EXACT_V7_APPROVED_HASH_MATCH",
                           "container_scope": "retained_v6_named_container_only; no_v6_results_read; not_v7_bundle_custody",
                           "v7_bundle_sha256_claimed_not_locally_verified": params["data_fingerprint"],
                           "v7_manifest_reencoded_sha256": sha(manifest_bytes), "members": input_receipts},
        "native_identity": {"strategy": STRATEGY, "strategy_sha256": strategy_sha, "task_id": TASK,
                            "run_id": metadata["run_id"], "run_seconds": [native["backtest_run_start_ts"], native["backtest_run_end_ts"]],
                            "market_window_ms": [native["backtest_start_ts"], native["backtest_end_ts"]],
                            "timeframe": "1h", "pair": PAIR, "all_short_leverage": 1,
                            "cashflow_contract_sha256": cashflow["contract_sha256"],
                            "runtime_versions_self_reported": [runtime["freqtrade_version"], runtime["ccxt_version"]]},
        "funding": {"formula": "sum(amount_base * signed_rate_at_settlement * same_time_mark_open); short_positive_income",
                    "in_position_events": len(events_all), "in_position_zero_events": sum(x["funding_rate"] == 0 for x in events_all),
                    "full_approved_input_rows": len(data["funding"]), "full_approved_input_zero_rows": sum(x[1] == 0 for x in data["funding"]),
                    "historical_exchange_truth": "NOT_REVERIFIED; exact approved retained input only; no network or fill",
                    "event_boundary_policy": "strict interior; no trade starts or ends at an event; not generalized"},
        "trades": rows, "totals": totals, "metrics": m,
        "controls_attribution_not_new_backtests": {
            "no_trade_cash_return_usdt": "0; excludes cash yield and custody costs",
            "price_only_after_fees": totals["price_pnl"] - totals["fees"],
            "price_only_after_fees_and_5bp_slippage": totals["price_pnl"] - totals["fees"] - totals["slippage_cost"],
            "funding_only_after_fees": totals["funding_pnl"] - totals["fees"],
            "funding_only_after_fees_and_5bp_slippage": totals["funding_pnl"] - totals["fees"] - totals["slippage_cost"],
            "underlying_close_to_close_change_pct": market_change * 100,
            "comparator_limit": "Underlying return is not equal exposure, timing, fee or funding matched; no long/short strategy claim",
        },
        "summary_scope_differences": {
            "legacy_fee_estimate": structured["fee_estimate"], "actual_double_leg_fees": totals["fees"],
            "legacy_slippage_estimate": structured["slippage_cost_estimate"], "actual_notional_assumed_slippage": totals["slippage_cost"],
            "legacy_funding_cost_estimate": structured["funding_cost_estimate"], "signed_native_funding_income": totals["funding_pnl"],
            "wallet_end_balance": native["wallet_stats"]["end_balance"], "final_balance_after_forced_exit": m["final_balance"],
            "wallet_gap_equals_last_forced_exit": wallet_gap,
            "sharpe_native_trade_stat_not_recomputed": native["sharpe"],
            "sharpe_native_wallet_stat_not_recomputed": native["wallet_stats"]["sharpe"],
            "drawdown_scope": "closed-trade balance; not intratrade mark-to-market or liquidation risk",
        },
        "slippage_stress_scope": {"baseline_rate_per_leg": contract["slippage"]["open_rate"],
                                  "stress_rate_per_leg": contract["preregistered_stress"]["open_slippage_rate"],
                                  "stress_alternative_not_additive_to_baseline": True,
                                  "fees_or_funding_stress_increase": "0",
                                  "measured_execution_slippage": False,
                                  "preregistration_scope": "local v7 task and pinned contract agreement; external historical registry not reauthenticated"},
        "checks": "PASS: pinned inputs/member identity, native1000, native orders, OHLCV fill opens, funding events, seven net cashflows, 35 transactions, totals, drawdown, summary",
        "limitations": ["Not runtime authentication, canonical Hub custody, OOS, independent mechanism, or formal Acceptance",
                        "Original full native zip and v7 input zip are not present; filtered capsule and exact approved input members verified",
                        "Baseline entry is unconditional weekly short, not conditional carry selection",
                        "Seven trades in exposed development; positive aggregate is not statistical or live-trading proof",
                        "Zero rates preserved; no exchange/fee history or execution-liquidity reality verified",
                        "No new Worker patch, task, claim, Root, Hub write, restart, parameter change or followup"],
    }


if __name__ == "__main__":
    with localcontext() as context:
        context.prec = 40
        print(json.dumps(audit(), indent=2, ensure_ascii=True, default=str))
