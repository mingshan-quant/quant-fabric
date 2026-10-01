"""Mac/Python stdlib synthetic Builder tests. No production/outcome access."""

import copy
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from decimal import Decimal, Inexact, localcontext
from pathlib import Path
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / "worker-candidate"
sys.path.insert(0, str(CANDIDATE))
import qf_research_cashflow as cf


def module_at(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


worker_module = module_at("cashflow_candidate_worker", CANDIDATE / "local_worker_client.py")
base_module = module_at("cashflow_readonly_base", ROOT / "worker-base" / "local_worker_client.py")


def params(mode="futures"):
    return {
        "require_trade_cashflows": True,
        "pair": "TEST/USDT:USDT" if mode == "futures" else "TEST/USDT",
        "market_type": mode, "timerange": "20260101-20260102", "stake_amount": 40,
        "leverage": 5 if mode == "futures" else 1,
        "fee": 0.0005, "slippage_assumption": 0.0005,
        "cashflow_evidence_contract": {
            "schema": "cashflow_evidence_v1", "evidence_class": "development",
            "freqtrade_version": "2026.8", "market_type": mode, "stake_currency": "USDT",
            "amount_semantics": "freqtrade_base_currency",
            "position_model": "single_entry_single_exit",
            "max_trades": 10000, "fee_rate_per_leg": "0.0005",
            "slippage": {"open_rate": "0.0005", "close_rate": "0.0005"},
            "preregistered_stress": {
                "registration_id": "synthetic-control-only",
                "open_slippage_rate": "0.001", "close_slippage_rate": "0.001",
                "additional_fee_rate": "0.0005", "adverse_funding_rate_once": "0",
            },
        },
    }


def trade(short=False, funding="3", index=0, mode="futures"):
    closing = "90" if short else "110"
    # Independent literal controls: price PnL 20; long fees .21, short .19.
    native = Decimal("19.81" if short else "19.79") + Decimal(funding)
    opening_time = 1767225600000 + index * 100000
    closing_time = opening_time + 60000
    entry, exit_ = ("sell", "buy") if short else ("buy", "sell")
    return {
        "pair": "TEST/USDT:USDT" if mode == "futures" else "TEST/USDT",
        "is_open": False, "has_open_orders": False, "is_short": short,
        "trading_mode": mode, "amount": "2", "open_rate": "100", "close_rate": closing,
        "leverage": "5" if mode == "futures" else "1",
        "stake_amount": "40" if mode == "futures" else "200",
        "contract_size": "0.01" if mode == "futures" else None,
        "open_timestamp": opening_time, "close_timestamp": closing_time,
        "nr_of_successful_entries": 1, "nr_of_successful_exits": 1,
        "fee_open": "0.0005", "fee_close": "0.0005", "funding_fees": funding,
        "profit_abs": str(native), "exit_reason": "roi",
        "orders": [
            {"amount": "2", "safe_price": "100", "ft_order_side": entry,
             "ft_is_entry": True, "order_filled_timestamp": opening_time},
            {"amount": "2", "safe_price": closing, "ft_order_side": exit_,
             "ft_is_entry": False, "order_filled_timestamp": closing_time},
        ],
    }


def exported(trades=None, mode="futures"):
    trades = [trade()] if trades is None else trades
    native = sum((Decimal(row["profit_abs"]) for row in trades), Decimal(0))
    return {"strategy": {"Control": {
        "trades": trades, "total_trades": len(trades), "profit_total_abs": str(native),
        "trading_mode": mode, "stake_currency": "USDT",
    }}}


class CashflowTests(unittest.TestCase):
    def report(self, rows=None, p=None):
        return cf.build_cashflow_evidence(exported(rows), "Control", p or params())

    def valid(self, report):
        self.assertEqual(report["status"], "VALID", report["errors"])
        self.assertTrue(report["valid"])
        self.assertTrue(report["complete"])
        payload = {key: value for key, value in report.items() if key != "canonical_sha256"}
        self.assertEqual(hashlib.sha256(cf.canonical_bytes(payload)).hexdigest(), report["canonical_sha256"])
        return report["trades"]

    def test_long_and_short_both_signed_funding_directions(self):
        for short, funding, expected in (
            (False, "3", "22.79"), (False, "-3", "16.79"),
            (True, "3", "22.81"), (True, "-3", "16.81"),
        ):
            with self.subTest(short=short, funding=funding):
                report = self.report([trade(short, funding)])
                row = self.valid(report)[0]
                self.assertEqual(row["gross_price_pnl"], "20")
                self.assertEqual(row["reconstructed_net_profit"], expected)
                self.assertEqual(row["native_profit_abs"], expected)
                self.assertEqual(row["funding_cashflow"], funding)
                self.assertEqual(len(report["transactions"]), 5)
                self.assertEqual(sum(Decimal(x["cashflow"]) for x in report["transactions"]), Decimal(expected))

    def test_actual_price_notionals_not_stake_or_double_leverage(self):
        report = self.report()
        row = self.valid(report)[0]
        self.assertEqual((row["fee_open"], row["fee_close"]), ("0.1", "0.11"))
        self.assertEqual((row["open_notional"], row["close_notional"]), ("200", "220"))
        self.assertEqual(row["contract_size"], "0.01")
        self.assertEqual(report["totals"]["fees"], "0.21")
        altered = trade()
        altered.update(leverage="10", stake_amount="20", contract_size="100")
        other = self.valid(self.report([altered]))[0]
        for key in ("gross_price_pnl", "fee_open", "fee_close", "native_profit_abs"):
            self.assertEqual(row[key], other[key])

    def test_frozen_main_totals_names_without_duplicate_aliases(self):
        totals = self.report()["totals"]
        self.assertEqual({key: totals[key] for key in ("price_pnl", "funding_pnl", "fees", "slippage_cost")},
                         {"price_pnl": "20", "funding_pnl": "3", "fees": "0.21", "slippage_cost": "0.21"})
        self.assertNotIn("gross_price_pnl", totals)
        self.assertNotIn("funding_cashflow", totals)

    def test_losing_long_and_short_preserve_signed_price_pnl(self):
        for short, close, native in ((False, "80", "-37.18"), (True, "120", "-37.22")):
            row = trade(short=short)
            row["close_rate"], row["profit_abs"] = close, native
            row["orders"][1]["safe_price"] = close
            result = self.valid(self.report([row]))[0]
            self.assertEqual(result["gross_price_pnl"], "-40")
            self.assertEqual(result["native_profit_abs"], native)

    def test_exact_decimal_gross_price_pnl_not_float_rounded(self):
        row = trade(funding="0")
        row.update(amount="1", open_rate="0.1234567890123456789",
                   close_rate="0.234567890123456789", stake_amount="0.02469136",
                   profit_abs="0.11093209")
        for order, rate in zip(row["orders"], (row["open_rate"], row["close_rate"])):
            order.update(amount="1", safe_price=rate)
        result = self.valid(self.report([row]))[0]
        self.assertEqual(result["gross_price_pnl"], "0.1111111011111111101")
        self.assertEqual(result["fee_open"], "0.00006172839450617283945")
        self.assertEqual(result["fee_close"], "0.0001172839450617283945")

    def test_slippage_and_alternative_preregistered_stress(self):
        report = self.report()
        row = self.valid(report)[0]
        self.assertEqual(row["slippage_open"], "0.1")
        self.assertEqual(row["slippage_close"], "0.11")
        self.assertEqual(row["net_after_slippage"], "22.58")
        self.assertEqual(row["stress_slippage_open"], "0.2")
        self.assertEqual(row["stress_slippage_close"], "0.22")
        self.assertEqual(row["stress_additional_fee"], "0.21")
        self.assertEqual(row["stress_net"], "22.16")
        self.assertEqual(report["totals"]["slippage_cost"], "0.21")
        p = params()
        p["cashflow_evidence_contract"]["preregistered_stress"]["adverse_funding_rate_once"] = "0.001"
        row = self.valid(self.report(p=p))[0]
        self.assertEqual(row["stress_net"], "21.96")
        self.assertEqual(row["native_profit_abs"], "22.79")

    def test_zero_trades_all_costs_zero_no_synthetic_trade(self):
        report = self.report([])
        self.assertEqual(self.valid(report), [])
        self.assertEqual(report["transactions"], [])
        self.assertTrue(all(Decimal(v) == 0 for v in report["totals"].values()))
        self.assertEqual(report["count"], {"observed": 0, "declared": 0, "emitted": 0, "transactions": 0})

    def test_zero_native_profit_must_be_exact_zero(self):
        data = exported([])
        data["strategy"]["Control"]["profit_total_abs"] = "0.00000001"
        report = cf.build_cashflow_evidence(data, "Control", params())
        self.assertEqual(report["status"], "MISMATCH")

    def test_spot_and_explicit_zero_fees(self):
        p = params("spot")
        row = trade(funding="0", mode="spot")
        report = cf.build_cashflow_evidence(exported([row], "spot"), "Control", p)
        self.valid(report)
        p["cashflow_evidence_contract"]["fee_rate_per_leg"] = "0"
        row.update(fee_open="0", fee_close="0", profit_abs="20")
        self.valid(cf.build_cashflow_evidence(exported([row], "spot"), "Control", p))

    def test_unknown_fees_funding_price_amount_never_zero(self):
        for key in ("fee_open", "fee_close", "funding_fees", "amount", "open_rate", "close_rate",
                    "profit_abs", "leverage", "stake_amount"):
            for missing in (True, False):
                with self.subTest(key=key, missing=missing):
                    data = exported()
                    if missing:
                        del data["strategy"]["Control"]["trades"][0][key]
                    else:
                        data["strategy"]["Control"]["trades"][0][key] = None
                    report = cf.build_cashflow_evidence(data, "Control", params())
                    self.assertFalse(report["valid"])
                    self.assertFalse(report["complete"])
                    self.assertIsNone(report["totals"])

    def test_actual_native_bt_data_columns_not_full_trade_object(self):
        row = trade()
        for key in ("contract_size", "trading_mode", "nr_of_successful_entries",
                    "nr_of_successful_exits", "has_open_orders"):
            del row[key]
        report = self.report([row])
        result = self.valid(report)[0]
        self.assertIsNone(result["contract_size"])
        self.assertEqual(result["open_notional"], "200")

    def test_numeric_malformed_and_bounds(self):
        bad = [True, "", "NaN", "Infinity", "-Infinity", float("nan"), float("inf"),
               Decimal("sNaN"), "1e100000000", "0.00000000000000000000000000000000001",
               [], {}, " 0.0005", -1, 2]
        for value in bad:
            with self.subTest(value=repr(value)):
                data = exported()
                data["strategy"]["Control"]["trades"][0]["fee_open"] = value
                report = cf.build_cashflow_evidence(data, "Control", params())
                self.assertFalse(report["valid"])
                json.dumps(report, allow_nan=False)

    def test_auxiliary_nonfinite_numbers_rejected(self):
        data = exported()
        data["strategy"]["Control"]["profit_factor"] = float("nan")
        self.assertFalse(cf.build_cashflow_evidence(data, "Control", params())["valid"])

    def test_contract_requires_explicit_boolean_and_complete_assumptions(self):
        for flag in ("true", 1, False, None):
            p = params()
            p["require_trade_cashflows"] = flag
            self.assertFalse(self.report(p=p)["valid"])
        for key in params()["cashflow_evidence_contract"]:
            p = params()
            del p["cashflow_evidence_contract"][key]
            self.assertFalse(self.report(p=p)["valid"])
        for key, value in (("evidence_class", "OOS"), ("freqtrade_version", "2099.1"),
                           ("amount_semantics", "contracts"), ("market_type", "margin")):
            p = params()
            p["cashflow_evidence_contract"][key] = value
            self.assertEqual(self.report(p=p)["status"], "UNKNOWN")

    def test_exact_strategy_no_fallback(self):
        self.assertEqual(cf.build_cashflow_evidence(exported(), "Missing", params())["status"], "UNKNOWN")

    def test_native_mismatch_keeps_complete_diagnostic_table(self):
        row = trade()
        row["profit_abs"] = "22"
        report = self.report([row])
        self.assertEqual(report["status"], "MISMATCH")
        self.assertTrue(report["complete"])
        self.assertEqual(len(report["trades"]), 1)
        self.assertEqual(report["trades"][0]["native_profit_abs"], "22")
        self.assertEqual(report["trades"][0]["native_reconciliation_delta"], "0.79")

    def test_offsetting_mismatches_do_not_cancel(self):
        first, second = trade(index=0), trade(index=1)
        first["profit_abs"], second["profit_abs"] = "23.79", "21.79"
        report = self.report([first, second])
        self.assertEqual(report["status"], "MISMATCH")
        self.assertEqual(report["reconciliation"]["native_aggregate_delta"], "0")
        self.assertFalse(report["reconciliation"]["all_trades_agree"])

    def test_aggregate_native_mismatch(self):
        data = exported()
        data["strategy"]["Control"]["profit_total_abs"] = "200"
        report = cf.build_cashflow_evidence(data, "Control", params())
        self.assertEqual(report["status"], "MISMATCH")
        self.assertEqual(report["native_profit_total_abs"], "200")

    def test_native_rounding_small_delta_explicit_not_rewrite(self):
        row = trade()
        row["profit_abs"] = "22.79000001"
        report = self.report([row])
        self.valid(report)
        self.assertEqual(report["trades"][0]["native_reconciliation_delta"], "-0.00000001")
        self.assertEqual(report["trades"][0]["native_profit_abs"], "22.79000001")

    def test_count_and_shape_mismatches(self):
        for key, value in (("total_trades", 0), ("total_trades", 1.0), ("total_trades", True),
                           ("total_trades", -1), ("trades", None), ("trades", {})):
            data = exported()
            data["strategy"]["Control"][key] = value
            self.assertFalse(cf.build_cashflow_evidence(data, "Control", params())["valid"])
        data = exported()
        data["strategy"]["Control"].update(wins=1, draws=0, losses=1)
        self.assertFalse(cf.build_cashflow_evidence(data, "Control", params())["valid"])
        data = exported()
        data["strategy"]["Control"]["trade_count_short"] = 1
        self.assertFalse(cf.build_cashflow_evidence(data, "Control", params())["valid"])

    def test_summary_and_comparison_counts_must_agree(self):
        for key in ("results_per_pair", "results_per_enter_tag", "exit_reason_summary", "mix_tag_stats"):
            data = exported()
            data["strategy"]["Control"][key] = [{"key": "one", "trades": 1}, {"key": "TOTAL", "trades": 1}]
            self.valid(cf.build_cashflow_evidence(data, "Control", params()))
            data["strategy"]["Control"][key][0]["trades"] = 2
            self.assertFalse(cf.build_cashflow_evidence(data, "Control", params())["valid"])
        data = exported()
        data["strategy_comparison"] = [{"key": "Control", "trades": 2}]
        self.assertFalse(cf.build_cashflow_evidence(data, "Control", params())["valid"])
        data = exported()
        data["strategy"]["Control"].update(wins=0, losses=1, draws=0)
        self.assertFalse(cf.build_cashflow_evidence(data, "Control", params())["valid"])

    def test_large_collection_complete_at_hard_limit(self):
        rows = [trade(index=i) for i in range(cf.MAX_TRADES)]
        report = self.report(rows)
        self.valid(report)
        self.assertEqual(len(report["trades"]), 10000)
        self.assertEqual(len(report["transactions"]), 50000)
        self.assertEqual(report["totals"]["fees"], "2100")
        self.assertEqual(report["totals"]["native_profit_abs"], "227900")

    def test_over_limit_fail_never_truncate_or_iterate(self):
        data = exported([])
        data["strategy"]["Control"].update(trades=[None] * 10001, total_trades=10001)
        with patch.object(cf, "_trade", side_effect=AssertionError("must not iterate")):
            report = cf.build_cashflow_evidence(data, "Control", params())
        self.assertFalse(report["complete"])
        self.assertEqual(report["count"]["emitted"], 0)
        self.assertEqual(report["errors"][0]["code"], "trade_limit_exceeded")
        p = params()
        p["cashflow_evidence_contract"]["max_trades"] = 1
        self.assertFalse(self.report([trade(index=0), trade(index=1)], p)["valid"])

    def test_duplicate_and_unsupported_position_models(self):
        self.assertFalse(self.report([trade(), trade()])["valid"])
        for key, value in (("nr_of_successful_entries", 2), ("nr_of_successful_exits", 2),
                           ("is_open", True), ("has_open_orders", True), ("is_short", "false"),
                           ("orders", []), ("pair", "BTC/USD:BTC"), ("exit_reason", "liquidation"),
                           ("stake_amount", "200"), ("interest_rate", "0.01")):
            row = trade()
            row[key] = value
            self.assertFalse(self.report([row])["valid"], key)

    def test_order_quantity_price_base_fee_and_funding_checks(self):
        for key, value in (("amount", "1"), ("safe_price", "101"), ("ft_fee_base", "0.01"),
                           ("filled", "1"), ("remaining", "1"), ("is_open", True),
                           ("ft_order_side", "sell"), ("order_filled_timestamp", 0)):
            row = trade()
            row["orders"][0][key] = value
            self.assertFalse(self.report([row])["valid"], key)
        row = trade()
        row["orders"][0]["funding_fee"] = "1"
        self.assertFalse(self.report([row])["valid"])
        row["orders"][1]["funding_fee"] = "2"
        self.valid(self.report([row]))
        row["orders"][1]["funding_fee"] = "-2"
        self.assertFalse(self.report([row])["valid"])

    def test_native_margin_based_fee_cost_is_not_the_fee_formula(self):
        row = trade()
        row.update(fee_open_cost="0.02", fee_close_cost=None)
        self.assertEqual(self.valid(self.report([row]))[0]["fee_open"], "0.1")

    def test_full_report_replay_and_input_immutability(self):
        data, p = exported(), params()
        old_data, old_p = copy.deepcopy(data), copy.deepcopy(p)
        first = cf.build_cashflow_evidence(data, "Control", p)
        other = json.loads(json.dumps(data, sort_keys=True))
        second = cf.build_cashflow_evidence(other, "Control", p)
        self.assertEqual(first, second)
        self.assertEqual(data, old_data)
        self.assertEqual(p, old_p)
        with localcontext() as context:
            context.prec = 3
            context.traps[Inexact] = True
            self.assertEqual(cf.build_cashflow_evidence(data, "Control", p), first)
        p["cashflow_evidence_contract"]["slippage"]["open_rate"] = "0.0006"
        changed = cf.build_cashflow_evidence(data, "Control", p)
        self.assertNotEqual(first["canonical_sha256"], changed["canonical_sha256"])
        self.assertEqual(first["input_sha256"], changed["input_sha256"])

    def test_development_not_independent_acceptance_or_oos(self):
        report = self.report()
        self.assertTrue(report["builder_side"])
        self.assertEqual(report["evidence_class"], "development")
        for key in ("independent_acceptance", "oos_promotion_eligible", "live_trading_authorized"):
            self.assertFalse(report[key])


class LoaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / "worker-tests")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_decimal_json_zip_replay(self):
        text = json.dumps(exported()).replace('"fee_open": "0.0005"', '"fee_open": 0.0005')
        plain, zipped = self.root / "export.json", self.root / "export.zip"
        plain.write_text(text, encoding="utf-8")
        with zipfile.ZipFile(zipped, "w") as archive:
            archive.writestr("export.json", text)
            archive.writestr("export.meta.json", "{}")
            archive.writestr("export_config.json", "{}")
        first, second = cf.load_export(plain), cf.load_export(zipped)
        self.assertIsInstance(first["strategy"]["Control"]["trades"][0]["fee_open"], Decimal)
        self.assertEqual(first, second)
        a = cf.build_cashflow_evidence(first, "Control", params())
        b = cf.build_cashflow_evidence(second, "Control", params())
        self.assertEqual(a, b)
        self.assertTrue(a["valid"], a["errors"])

    def test_loader_rejects_duplicates_nan_invalid_json_and_zip_ambiguity(self):
        path = self.root / "bad.json"
        for text in ('{"x": 1, "x": 2}', '{"x": NaN}', '{"x": Infinity}', '[', '[' * 2000):
            path.write_text(text, encoding="utf-8")
            with self.assertRaises(cf.CashflowError):
                cf.load_export(path)
        path = self.root / "ambiguous.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("a.json", "{}")
            archive.writestr("b.json", "{}")
        with self.assertRaises(cf.CashflowError):
            cf.load_export(path)

    def test_loader_bounds_compressed_uncompressed_and_plain(self):
        path = self.root / "large.zip"
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("large.json", " " * 10000)
        with patch.object(cf, "MAX_EXPORT_BYTES", 1000):
            with self.assertRaises(cf.CashflowError):
                cf.load_export(path)
        plain = self.root / "large.json"
        plain.write_text(" " * 10000)
        with patch.object(cf, "MAX_EXPORT_BYTES", 1000):
            with self.assertRaises(cf.CashflowError):
                cf.load_export(plain)

    def test_hash_replay_across_processes(self):
        script = (
            "import sys; sys.path.insert(0, sys.argv[1]); "
            "from test_cashflow import CashflowTests; "
            "print(CashflowTests().report()['canonical_sha256'])"
        )
        hashes = []
        for seed in ("1", "999"):
            environment = dict(os.environ, PYTHONHASHSEED=seed, PYTHONDONTWRITEBYTECODE="1")
            hashes.append(subprocess.check_output(
                [sys.executable, "-B", "-c", script, str(ROOT / "worker-tests")],
                env=environment, text=True,
            ).strip())
        self.assertEqual(hashes[0], hashes[1])


class WorkerIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.worker = object.__new__(worker_module.LocalWorker)
        self.base = object.__new__(base_module.LocalWorker)

    def extract(self, worker, data, p):
        return worker._extract_backtest_metrics(
            data, "Control", p["pair"], "5m", p["timerange"], None,
            {"stdout": "", "stderr": ""}, p,
        )

    def test_additive_fields_and_original_native_legacy_control(self):
        for rows in ([trade()], [trade(True, "-3")], []):
            data, p = exported(rows), params()
            baseline = self.extract(self.base, data, p)
            candidate = self.extract(self.worker, data, p)
            report = candidate.pop("trade_cashflow_evidence")
            self.assertEqual(candidate, baseline)
            self.assertEqual(report["status"], "VALID")
            self.assertEqual(Decimal(str(candidate["profit_total_abs"])),
                             Decimal(report["native_profit_total_abs"]))
            self.assertEqual(candidate["futures_risk"], baseline["futures_risk"])
        self.assertEqual(baseline["fee_estimate"], 0.0)

    def test_disabled_path_exact_baseline_control(self):
        for flag in (None, False):
            p = params()
            if flag is None:
                del p["require_trade_cashflows"]
            else:
                p["require_trade_cashflows"] = flag
            self.assertEqual(self.extract(self.worker, exported(), p),
                             self.extract(self.base, exported(), p))

    def test_complete_mismatch_preserves_historical_metrics(self):
        row = trade()
        row["profit_abs"] = "200"
        data, p = exported([row]), params()
        actual = self.extract(self.worker, data, p)
        report = actual.pop("trade_cashflow_evidence")
        self.assertEqual(actual, self.extract(self.base, data, p))
        self.assertEqual(report["status"], "MISMATCH")
    def test_no_promotion_even_valid_development_cashflows(self):
        for rows in ([trade()], []):
            p = params()
            structured = self.extract(self.worker, exported(rows), p)
            decision = self.worker._decision_from_structured_backtest(structured, p)
            for key in ("promote_candidate", "dry_run_candidate", "live_small_candidate"):
                self.assertFalse(decision[key])

    def run_mocked_pipeline(self, data, p=None, load_error=False):
        p = p or params()
        with tempfile.TemporaryDirectory(dir=ROOT / "worker-tests") as tmp:
            root = Path(tmp)
            layout = {key: root for key in ("user_data_path", "backtest_results_path", "data_path",
                                            "strategies_path", "repo_dir")}
            mocks = {
                "_prepare_research_input_artifact": {},
                "_freqtrade_layout": layout, "_ensure_freqtrade_dirs": None,
                "_resolve_backtest_strategy": ("Control", root / "Control.py", {}),
                "_freqai_backtest_profile": {}, "_write_public_freqtrade_config": root / "config.json",
                "_read_json_config_safe": {}, "_prepare_backtest_data": {"all_ready": True},
                "_prepare_feature_sidecars": {"all_ready": True},
                "_prepare_deterministic_validator_metadata": {"all_ready": True},
                "_backtest_input_dataset_manifest": {},
                "_freqtrade_execution_command": ["MOCK-NO-EXECUTION"],
                "_run_process": {"returncode": 0, "stdout": "", "stderr": ""},
                "_latest_backtest_result_file": root / "export.json",
                "_backtest_export_diagnostics": {}, "_load_backtest_export_json": data,
                "_classify_backtest_failure": "", "_cleanup_ephemeral_strategy_artifact": {},
                "_base_freqtrade_checks": {key: True for key in (
                    "no_exchange_key_confirmed", "no_dry_run_process", "no_live_process", "no_trade_process")},
            }
            for name, result in mocks.items():
                setattr(self.worker, name, Mock(return_value=result))
            if load_error:
                self.worker._load_backtest_export_json.side_effect = cf.CashflowError("invalid_json", "export")
            return self.worker._run_structured_backtest("SYNTHETIC-CONTROL", p)

    def test_worker_pipeline_success_and_mismatch_status_gate(self):
        good = self.run_mocked_pipeline(exported())
        self.assertTrue(good["status_ok"])
        self.assertEqual(good["result_status"], "success")
        row = trade()
        row["profit_abs"] = "200"
        bad = self.run_mocked_pipeline(exported([row]))
        self.assertFalse(bad["status_ok"])
        self.assertNotEqual(bad["result_status"], "success")
        self.assertEqual(bad["failure_reason"], "required_trade_cashflow_evidence_invalid")
        self.assertEqual(len(bad["structured_backtest_result"]["trade_cashflow_evidence"]["trades"]), 1)
        self.assertFalse(bad["promotion_decision"]["promote_candidate"])

    def test_worker_pipeline_unknown_fee_and_parser_failure(self):
        data = exported()
        del data["strategy"]["Control"]["trades"][0]["fee_open"]
        for result in (self.run_mocked_pipeline(data), self.run_mocked_pipeline({}, load_error=True)):
            self.assertFalse(result["status_ok"])
            report = result["structured_backtest_result"]["trade_cashflow_evidence"]
            self.assertFalse(report["valid"])
            self.assertFalse(report["complete"])

    def test_worker_version_main_owned_and_capability_added(self):
        self.assertEqual(worker_module.VERSION, "1.1.23.103")
        self.worker._verified_release_manifest_runtime_capabilities = lambda: []
        capabilities = self.worker.capabilities()
        self.assertIn("freqtrade_trade_cashflow_evidence_v1", capabilities)
        self.assertNotIn("cashflow_evidence_v1", capabilities)
        self.assertEqual(capabilities.count("freqtrade_trade_cashflow_evidence_v1"), 1)

    def test_base_remains_unchanged(self):
        digest = hashlib.sha256((ROOT / "worker-base" / "local_worker_client.py").read_bytes()).hexdigest()
        self.assertEqual(digest, "82f6b776878bbf9056012b3e3c1b0738b642b81f6569851876fa758843fc4f33")


if __name__ == "__main__":
    unittest.main()
