#!/usr/bin/env python3
"""Run original consumer methods on explicit offline boundary fixtures.

This is a consumer counterexample, not a new production adapter or trade replay.
Freqtrade methods are compiled unmodified from the pinned official source.
collect_native reads a real temporary SQLite DB with exact main implementation.
No network, credentials, venue SDK instance, or production file is accessed.
"""
import __future__
import ast
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import re
import sqlite3
import stat
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MethodType, ModuleType, SimpleNamespace


HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parents[2]
BASELINE = "b603b7bd79ad27c782199856fa50341de6b62607"
FT_COMMIT = "5defb92b6064de80c19c197f7d7668015118f4ba"
DEFAULT_FT_SOURCE = DEFAULT_ROOT / "tests/source_fixtures/r55_external_execution/external_sources/freqtradebot_2026_11.py"


class ContractError(ValueError):
    pass


class DependencyException(Exception):
    pass


class OrderBoundary(Exception):
    """Stop before network/SDK transmission and database order mutation."""


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def pinned(path, expected):
    raw = path.read_bytes()
    assert blob(raw) == expected, (str(path), blob(raw), expected)
    return raw


def load_methods(path, expected, names, env, *, cls=None):
    raw = pinned(path, expected)
    tree = ast.parse(raw, filename=str(path))
    container = tree if cls is None else next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
    methods = [n for n in container.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in methods} == set(names)
    compiled = compile(ast.Module(body=methods, type_ignores=[]), str(path), "exec", flags=__future__.annotations.compiler_flag)
    exec(compiled, env)
    return {name: env[name] for name in names}, {
        "path": str(path), "git_blob": blob(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        "methods": [{"name": n.name, "first": n.lineno, "last": n.end_lineno} for n in methods],
    }


def make_strategy(name, trace, *, exits, timeout, stoploss, timeframe):
    def exit_signal(pair, tf, frame, **kw):
        trace.append(["exit_signal", name, tf])
        return False, False, None

    def should_exit(*args, **kw):
        trace.append(["should_exit", name, stoploss])
        return [SimpleNamespace(exit_flag=exits, exit_type="ROI", exit_reason="roi")]

    def timed_out(*args):
        trace.append(["timeout", name])
        return timeout

    def filled(**kw):
        trace.append(["order_filled", name])

    def stop_adjust(*args, **kw):
        trace.append(["after_fill_stop", name])

    def confirm(**kw):
        trace.append(["confirm_exit", name])
        return True

    return SimpleNamespace(
        name=name, timeframe=timeframe, get_exit_signal=exit_signal, should_exit=should_exit,
        ft_check_timed_out=timed_out, order_filled=filled, ft_stoploss_adjust=stop_adjust,
        stoploss=stoploss, use_custom_stoploss=True, order_types={"exit": "market", "stoploss": "market"},
        order_time_in_force={"exit": "GTC"}, confirm_trade_exit=confirm,
    )


def native_method_probes(freqtrade_source):
    trace = []
    opened = []
    enums = SimpleNamespace(EXIT_SIGNAL="EXIT_SIGNAL", ROI="ROI", STOP_LOSS="STOP_LOSS",
        TRAILING_STOP_LOSS="TRAILING_STOP_LOSS", LIQUIDATION="LIQUIDATION", EMERGENCY_EXIT="EMERGENCY_EXIT")
    env = {
        "logger": SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None, debug=lambda *a, **k: None),
        "datetime": datetime, "UTC": timezone.utc, "DependencyException": DependencyException,
        "ExchangeError": type("ExchangeError", (Exception,), {}), "traceback": SimpleNamespace(format_exc=lambda: "unused"),
        "ExitType": enums, "TradingMode": SimpleNamespace(FUTURES="FUTURES"),
        "MarginMode": SimpleNamespace(CROSS="CROSS"), "InsufficientFundsError": type("InsufficientFundsError", (Exception,), {}),
        "Trade": SimpleNamespace(get_open_trades=lambda: list(opened)),
        "strategy_safe_wrapper": lambda callback, **kwargs: callback,
        "constants": SimpleNamespace(CANCEL_REASON={"TIMEOUT": "timeout"}, NON_OPEN_EXCHANGE_STATES={"closed", "canceled"}),
        "update_liquidation_prices": lambda *a, **k: trace.append(["liquidation_update_boundary"]),
    }
    methods, provenance = load_methods(freqtrade_source, "1087e90854d4b3233e05f23c9b80098538626b57",
        ["handle_trade", "_check_and_execute_exit", "execute_trade_exit", "manage_open_orders", "_update_trade_after_fill"], env, cls="FreqtradeBot")
    owner_a = make_strategy("A_original", trace, exits=True, timeout=True, stoploss=-0.05, timeframe="1h")
    active_b = make_strategy("B_current", trace, exits=False, timeout=False, stoploss=-0.30, timeframe="4h")
    trade = SimpleNamespace(id=1, pair="BTC/USDT:USDT", is_open=True, is_short=False, has_open_orders=False,
        amount=1.0, open_rate=100.0, leverage=1.0, entry_side="buy", exit_side="sell", strategy="A_original",
        date_last_filled_utc=datetime(2026, 12, 3, tzinfo=timezone.utc),
        calc_profit_ratio=lambda rate: .1,
        set_funding_fees=lambda value: None,
        adjust_stop_loss=lambda price, stop, **kw: trace.append(["reset_stop", stop]))

    class Harness:
        def __init__(self):
            self.strategy = active_b
            self.config = {"use_exit_signal": True, "stake_currency": "USDT", "dry_run": True}
            self._exit_reason_cache = {}
            self.margin_mode = "ISOLATED"
            self.trading_mode = "FUTURES"
            self.wallets = SimpleNamespace(update=lambda: trace.append(["wallet_update_boundary"]))
            self.dataprovider = SimpleNamespace(get_analyzed_dataframe=self.frame)
            self.exchange = SimpleNamespace(get_rate=lambda *a, **kw: 110.0,
                fetch_order=lambda *a, **kw: {"status": "open"}, get_funding_fees=lambda **kw: 0.0,
                create_order=self.order_boundary)

        def frame(self, pair, tf):
            trace.append(["dataframe", tf])
            return object(), None

        def order_boundary(self, **kwargs):
            trace.append(["order_boundary", self.strategy.name, kwargs["reduceOnly"], kwargs["ordertype"]])
            raise OrderBoundary()

        def update_trade_state(self, *args):
            return False

        def handle_cancel_order(self, *args):
            trace.append(["cancel", self.strategy.name])

        def replace_order(self, *args):
            trace.append(["replace", self.strategy.name])

        def cancel_stoploss_on_exchange(self, trade, **kw):
            return trade

        def _safe_exit_amount(self, trade, pair, amount):
            return amount

        def get_valid_price(self, custom, proposed):
            return custom

    for name, method in methods.items():
        setattr(Harness, name, method)
    bot = Harness()

    # Plausible but too-late integration: choose A only when execute_trade_exit is called.
    def late_route(self, *args, **kwargs):
        trace.append(["late_dispatch", "A_original"])
        old = self.strategy
        self.strategy = owner_a
        try:
            return methods["execute_trade_exit"](self, *args, **kwargs)
        finally:
            self.strategy = old

    bot.execute_trade_exit = MethodType(late_route, bot)
    late_result = bot.handle_trade(trade)
    late_trace = list(trace)
    assert late_result is False and ["should_exit", "B_current", -0.30] in trace
    assert not any(item[0] in {"late_dispatch", "order_boundary"} for item in trace)

    # Diagnostic contrast only: route before the complete decision path.
    trace.clear()
    bot.execute_trade_exit = MethodType(methods["execute_trade_exit"], bot)
    bot.strategy = owner_a
    try:
        bot.handle_trade(trade)
    except OrderBoundary:
        pass
    early_trace = list(trace)
    assert ["dataframe", "1h"] in trace and ["confirm_exit", "A_original"] in trace
    assert ["order_boundary", "A_original", True, "market"] in trace

    # Yet a handle_trade-only route leaves the separate order-maintenance loop on B.
    order = SimpleNamespace(order_id="known-existing-order", status="closed", ft_order_side="buy")
    trade.open_orders = [order]
    opened[:] = [trade]
    trace.clear()
    bot.strategy = active_b
    bot.manage_open_orders()
    wrong_timeout_trace = list(trace)
    assert trace == [["timeout", "B_current"], ["replace", "B_current"]]
    trace.clear()
    bot.strategy = owner_a
    bot.manage_open_orders()
    owner_timeout_trace = list(trace)
    assert trace == [["timeout", "A_original"], ["cancel", "A_original"]]

    # A later fill callback is another independent original-strategy dependency.
    trace.clear()
    bot.strategy = active_b
    bot._update_trade_after_fill(trade, order, send_msg=False)
    wrong_fill_trace = list(trace)
    assert ["reset_stop", -0.30] in trace and ["order_filled", "B_current"] in trace
    trace.clear()
    bot.strategy = owner_a
    bot._update_trade_after_fill(trade, order, send_msg=False)
    owner_fill_trace = list(trace)
    assert ["reset_stop", -0.05] in trace and ["order_filled", "A_original"] in trace

    return {
        "provenance": provenance,
        "late_execute_trade_exit_only": {"result": late_result, "trace": late_trace, "failure": "wrong strategy decides before dispatcher"},
        "route_before_handle_trade": {"trace": early_trace, "result": "reached original reduce-only order boundary; no order sent"},
        "separate_manage_open_orders": {"current_B": wrong_timeout_trace, "original_A": owner_timeout_trace},
        "separate_after_fill": {"current_B": wrong_fill_trace, "original_A": owner_fill_trace},
    }


def sqlite_probe(main_root):
    environment_source = main_root / "executor/execution_environment.py"
    collector_source = main_root / "executor/freqtrade_supervisor.py"
    raw = pinned(environment_source, "a83c22bf9ce5054b32873614964fc4f1f625057d")
    executor = ModuleType("executor")
    executor.__path__ = []
    module = ModuleType("executor.execution_environment")
    exec(compile(raw, str(environment_source), "exec"), module.__dict__)
    sys.modules["executor"] = executor
    sys.modules["executor.execution_environment"] = module
    env = {"Path": Path, "re": re, "stat": stat, "sqlite3": sqlite3, "closing": closing,
        "Decimal": Decimal, "ContractError": ContractError,
        "_json": lambda data: json.dumps(data, sort_keys=True, separators=(",", ":")).encode(),
        "sha256": lambda b: hashlib.sha256(b).hexdigest()}
    functions, provenance = load_methods(collector_source, "39a7cd7b0e0a38f33ecfb7751fbe588fc23fb34e",
        ["_decimal", "collect_native"], env)
    binding = {"mode": "DRYRUN", "run_id": "writer-A", "package_sha256": "a" * 64,
        "strategy_class": "A_original", "pairs": ["BTC/USDT:USDT", "ETH/USDT:USDT"]}
    with TemporaryDirectory(prefix="r56-consumer-") as tmp:
        state = Path(tmp) / binding["package_sha256"] / "state"
        state.mkdir(parents=True)
        (state.parent / "input").mkdir()
        (state.parent / "input/binding.json").write_bytes(env["_json"](binding))
        db = state / "trades.dryrun.sqlite"
        with closing(sqlite3.connect(db)) as c, c:
            c.execute("CREATE TABLE trades (id INTEGER PRIMARY KEY, strategy TEXT, pair TEXT, is_short INTEGER, is_open INTEGER, amount REAL, leverage REAL, open_rate REAL)")
            c.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, ft_trade_id INTEGER, ft_pair TEXT, order_id TEXT, filled REAL, amount REAL, price REAL, average REAL, status TEXT, ft_is_open INTEGER, ft_order_side TEXT, order_date TEXT)")
            for i, pair in enumerate(binding["pairs"], 1):
                c.execute("INSERT INTO trades VALUES (?,?,?,?,?,?,?,?)", (i, "A_original", pair, 0, 1, 1.0, 1.0, 100.0))
                c.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (i, i, pair, f"dry_run_{i}", 1.0, 1.0, 100.0, 100.0, "closed", 0, "buy", "2026-12-03 00:00:00"))
        before = db.read_bytes()
        original = functions["collect_native"](state, binding)
        assert len(original["trades"]) == 2 and db.read_bytes() == before
        with closing(sqlite3.connect(db)) as c, c:
            c.execute("UPDATE trades SET strategy='B_current' WHERE id=2")
        mixed_before = db.read_bytes()
        try:
            functions["collect_native"](state, binding)
        except ContractError as err:
            mixed_error = str(err)
        else:
            raise AssertionError("Expected current collector to reject mixed strategy ownership")
        assert mixed_error == "native_trade_binding" and db.read_bytes() == mixed_before
        return {"provenance": provenance, "all_original_A": {"trades": len(original["trades"]), "unchanged_after_read": True},
            "mixed_original_A_current_B": {"error": mixed_error, "unchanged_after_read": True},
            "fixture_isolation": "temporary SQLite; preserved original trade IDs/order IDs; no production writes"}


def run(main_root, freqtrade_source):
    if not __debug__:
        raise RuntimeError("assertions_required_run_without_optimization")
    return {"status": "PASS", "baseline": BASELINE, "freqtrade_commit": FT_COMMIT,
        "environment": "OFFLINE_UNMODIFIED_METHODS_EXPLICIT_BOUNDARY_FIXTURES_AND_REAL_SQLITE",
        "native_paths": native_method_probes(freqtrade_source), "collector": sqlite_probe(main_root),
        "limits": ["Not a full Freqtrade installation or deployed-runtime test", "Strategy behaviors and external services are explicit fixtures",
            "No claim about the real three trades' actual exit signal", "Diagnostic early routing is not production adoption",
            "No order transmitted; execution stops at the create_order boundary"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main-root", type=Path, default=DEFAULT_ROOT,
                        help="Checkout containing exact b603 consumer source blobs; defaults to this repository")
    parser.add_argument("--freqtrade-source", type=Path, default=DEFAULT_FT_SOURCE,
                        help="Pinned official freqtradebot.py; defaults to the retained PR1056 fixture")
    parser.add_argument("--output", type=Path, help="Optional JSON report path; otherwise print the full report")
    args = parser.parse_args()
    result = run(args.main_root.resolve(), args.freqtrade_source.resolve())
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output is not None:
        args.output.write_text(rendered)
        print(json.dumps({"status": result["status"], "result": str(args.output.resolve())}, ensure_ascii=False))
    else:
        print(rendered, end="")
