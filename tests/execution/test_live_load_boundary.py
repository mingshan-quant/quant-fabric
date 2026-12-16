"""The live engine's load-time financial boundary in install_hooks.

When the hooked FreqtradeBot.__init__ loads a LIVE configuration it refuses
anything but futures, isolated margin, USDT stake, the fixed 20 USDT stake
for non-dynamic bindings, no position adjustment and no stop-loss on the
exchange; it also requires unlimited open trades and, for a dynamic binding,
the policy's engine seed with no available_capital and a tradable ratio of 1.
None of these refusals had a test. The engine here is a synthetic import seam
(as in test_native_exit_guard); the bot is never started and nothing is sent.
Each case changes one field of a configuration that otherwise gets past the
boundary to the next step, loaded_strategy_source, which is replaced by a
sentinel so a pass is visible without a prepared strategy.
"""
from pathlib import Path
import sys
import tempfile
import types
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from executor import freqtrade_bootstrap as boot
from executor.position_policy import dynamic_policy

PAIR = "ETH/USDT:USDT"
REACHED = "reached_strategy_source_after_boundary"


def live_config(**changes):
    config = dict(dry_run=False, exchange={"key": "synthetic", "secret": "synthetic"},
                  max_open_trades=-1, trading_mode="futures", margin_mode="isolated",
                  stake_currency="USDT", stake_amount=20, position_adjustment_enable=False,
                  order_types={"stoploss_on_exchange": False})
    config.update(changes)
    return config


class LiveLoadBoundary(unittest.TestCase):
    def install(self, binding):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name).resolve()
        control = state / "entry_gate.json"
        control.write_text("{}")
        guard = boot.EntryGuard(binding, control, state)

        class Exchange:
            def create_order(self, *, pair, ordertype, side, amount, rate, leverage,
                             time_in_force="GTC", reduceOnly=False, initial_order=True):
                raise AssertionError("no order in a load test")

        class Bot:
            def __init__(self, config):
                self.config = config
                self.exchange = Exchange()
                self.strategy = NS(timeframe="1m", order_types=config.get("order_types", {}))

            def process(self):
                raise AssertionError("not started")

            def get_valid_enter_price_and_stake(self, *args, **kwargs):
                raise AssertionError("not started")

            def execute_entry(self, *args, **kwargs):
                raise AssertionError("not started")

            def execute_trade_exit(self, *args, **kwargs):
                raise AssertionError("not started")

        modules = {name: types.ModuleType(name) for name in (
            "freqtrade", "freqtrade.freqtradebot", "freqtrade.exchange",
            "freqtrade.enums", "freqtrade.exceptions", "freqtrade.persistence")}
        modules["freqtrade"].__version__ = "2026.9"  # Synthetic import seam, not SDK evidence.
        modules["freqtrade.freqtradebot"].FreqtradeBot = Bot
        modules["freqtrade.exchange"].Exchange = Exchange
        modules["freqtrade.exchange"].timeframe_to_seconds = lambda _: 60
        modules["freqtrade.enums"].State = NS(RUNNING="RUNNING", PAUSED="PAUSED")
        modules["freqtrade.exceptions"].DependencyException = type("DependencyException", (Exception,), {})
        modules["freqtrade.persistence"].Trade = NS(get_open_trades=lambda: [])
        for patcher in (patch.dict(sys.modules, modules),
                        patch.object(boot, "atomic", side_effect=AssertionError("unexpected runtime write")),
                        patch.object(boot, "loaded_strategy_source", side_effect=RuntimeError(REACHED))):
            patcher.start()
            self.addCleanup(patcher.stop)
        # Install as the dry-run TEST binding the seam supports, then load as LIVE.
        boot.install_hooks(binding, guard)
        live = patch.object(boot, "execution_environment", return_value="LIVE")
        live.start()
        self.addCleanup(live.stop)
        return Bot

    def binding(self, **changes):
        binding = dict(mode="DRYRUN", package_sha256="a" * 64, run_id="dry-" + "a" * 32,
                       strategy_class="SyntheticStrategy", pairs=[PAIR], leverage_max=1,
                       expires_at="2026-11-01T00:00:00Z")
        binding.update(changes)
        return binding

    def assert_refused(self, Bot, config, reason):
        with self.assertRaisesRegex(RuntimeError, reason):
            Bot(config)

    def test_fixed_stake_live_load_accepts_only_the_signed_boundary(self):
        Bot = self.install(self.binding())
        self.assert_refused(Bot, live_config(), REACHED)
        self.assert_refused(Bot, live_config(stake_amount=20.0), REACHED)
        for change in (dict(trading_mode="spot"), dict(trading_mode="margin"),
                       dict(margin_mode="cross"), dict(margin_mode=""),
                       dict(stake_currency="USDC"), dict(stake_amount=21), dict(stake_amount=19.99),
                       dict(position_adjustment_enable=True), dict(position_adjustment_enable=None),
                       dict(order_types={"stoploss_on_exchange": True}),
                       dict(order_types={"stoploss_on_exchange": None})):
            with self.subTest(change=change):
                self.assert_refused(Bot, live_config(**change), "live_loaded_financial_boundary")

    def test_missing_fields_are_refused_not_defaulted(self):
        Bot = self.install(self.binding())
        for key in ("trading_mode", "margin_mode", "stake_currency", "position_adjustment_enable"):
            with self.subTest(missing=key):
                config = live_config()
                del config[key]
                self.assert_refused(Bot, config, "live_loaded_financial_boundary")
        self.assert_refused(Bot, live_config(order_types={}), "live_loaded_financial_boundary")

    def test_live_load_requires_keys_and_unlimited_open_trades(self):
        Bot = self.install(self.binding())
        self.assert_refused(Bot, live_config(exchange={"key": "synthetic"}), "keyless_dryrun_required")
        self.assert_refused(Bot, live_config(dry_run=True), "keyless_dryrun_required")
        self.assert_refused(Bot, live_config(max_open_trades=float("inf")), REACHED)
        for value in (1, 5, 0, -2, "-1"):
            with self.subTest(max_open_trades=value):
                self.assert_refused(Bot, live_config(max_open_trades=value),
                                    "native_loaded_unlimited_positions_required")

    def test_dynamic_binding_uses_its_own_stake_seed_and_full_ratio(self):
        policy = dynamic_policy()
        Bot = self.install(self.binding(account_gate_scope=dict(
            environment="TEST", live_enabled=False, account_policy=policy)))
        seed = float(policy["engine_stake_seed"])
        good = dict(stake_amount=seed, tradable_balance_ratio=1)
        # A dynamic binding is exempt from the fixed 20 USDT stake, not from the rest.
        self.assert_refused(Bot, live_config(**good), REACHED)
        self.assert_refused(Bot, live_config(**good, margin_mode="cross"), "live_loaded_financial_boundary")
        for change in (dict(stake_amount=20), dict(tradable_balance_ratio=0.99),
                       dict(tradable_balance_ratio=None), dict(available_capital=1000)):
            with self.subTest(change=change):
                self.assert_refused(Bot, live_config(**(good | change)), "dynamic_loaded_policy_mismatch")


if __name__ == "__main__":
    unittest.main()
