"""Raw source binding and the actual SDK funding/trade consumer, without I/O."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd
from freqtrade.enums import TradingMode
from freqtrade.exchange import Exchange
from freqtrade.optimize.backtesting import Backtesting
from freqtrade.persistence import LocalTrade

from qf.research import research_funding_clock as F


class ResearchFundingClock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.pair = "BTC/USDT:USDT"
        self.open = datetime(2025, 1, 1, 8, tzinfo=timezone.utc)
        ms = int(self.open.timestamp() * 1000)
        rows = [dict(symbol="BTCUSDT", fundingTime=stamp, fundingRate="0.01", markPrice=mark)
                for stamp, mark in ((ms, "100"), (ms+1, "110"), (ms+3600000, "120"))]
        self.source = self.root / ("public-funding/BTCUSDT/" + str(ms) + ".json")
        self.source.parent.mkdir(parents=True)
        raw = json.dumps(rows).encode()
        self.source.write_bytes(raw)
        self.manifest = {"download_receipt": {"funding_completion": {
            "BTC_USDT_USDT-1h-funding_rate.json": {"verified_original_events": True, "rows": len(rows),
                "pages": [{"path": str(self.source.relative_to(self.root)), "bytes": len(raw),
                           "sha256": sha256(raw).hexdigest(), "rows": len(rows)}]}}}}
        (self.root / "MANIFEST.json").write_text(json.dumps(self.manifest))

    def _install(self):
        binding = F.make_binding(self.root, self.manifest, [self.pair])
        original_fee = Exchange.calculate_funding_fees
        # Only replace the SDK's file/exchange loading. The installed adapter,
        # original _run_funding_fees and actual LocalTrade remain real consumers.
        loader = patch.object(Backtesting, "_load_bt_data_detail",
                              lambda engine: setattr(engine, "futures_data", {self.pair: pd.DataFrame()}))
        loader.start()
        state = F.install(binding)
        self.addCleanup(loader.stop)
        self.addCleanup(state["restore"])
        engine = Backtesting.__new__(Backtesting)
        engine.config = {"datadir": str(self.root)}
        engine.pairlists = SimpleNamespace(whitelist=[self.pair])
        engine.exchange = Exchange.__new__(Exchange)
        engine.exchange._exchange_ws = None
        engine.trading_mode = TradingMode.FUTURES
        engine.funding_fee_timeframe_secs = 3600
        engine._load_bt_data_detail()
        return engine, state, original_fee

    def test_original_milliseconds_and_prices_are_not_hourly_projections(self):
        binding = F.make_binding(self.root, self.manifest, [self.pair])
        rows = F.load_events(binding)[self.pair]
        self.assertEqual(rows[1][0] - rows[0][0], 1)
        self.assertEqual([row[2] for row in rows], [100., 110., 120.])

    def test_boundary_model_runs_inside_sdk_trade_state(self):
        engine, state, _ = self._install()
        for short in (False, True):
            trade = LocalTrade(pair=self.pair, amount=2., is_short=short, open_date=self.open,
                               open_rate=100., stake_amount=200., fee_open=0., fee_close=0.,
                               exchange="binance", trading_mode=TradingMode.FUTURES)
            engine._run_funding_fees(trade, self.open, force=True)
            self.assertEqual(trade.funding_fees, 0.)
            engine._run_funding_fees(trade, self.open + timedelta(milliseconds=1), force=True)
            self.assertAlmostEqual(trade.funding_fees, 2.2 if short else -2.2)
            engine._run_funding_fees(trade, self.open + timedelta(hours=1), force=True)
            self.assertAlmostEqual(trade.funding_fees, 4.6 if short else -4.6)
            # An unchanged-price trade's actual SDK PnL includes this funding.
            self.assertAlmostEqual(trade.calc_profit(100.), 4.6 if short else -4.6)
        self.assertEqual(state["installed"], [(self.pair,)])

    def test_next_position_does_not_pay_the_previous_exit_settlement_twice(self):
        engine, _, _ = self._install()
        fee = engine.exchange.calculate_funding_fees
        frame = engine.futures_data[self.pair]
        end = self.open + timedelta(hours=1)
        self.assertAlmostEqual(fee(frame, 2., False, self.open, end), -4.6)
        self.assertEqual(fee(frame, 2., False, end, end + timedelta(hours=1)), 0.)

    def test_funding_page_bytes_after_the_closed_window_do_not_change_its_charges(self):
        rows = json.loads(self.source.read_bytes())
        rows[-1]["markPrice"] = "1000000"
        raw = json.dumps(rows).encode()
        self.source.write_bytes(raw)
        pin = self.manifest["download_receipt"]["funding_completion"]["BTC_USDT_USDT-1h-funding_rate.json"]["pages"][0]
        pin.update(bytes=len(raw), sha256=sha256(raw).hexdigest())
        (self.root / "MANIFEST.json").write_text(json.dumps(self.manifest))
        engine, _, _ = self._install()
        fee = engine.exchange.calculate_funding_fees
        frame = engine.futures_data[self.pair]
        self.assertAlmostEqual(fee(frame, 2., False, self.open, self.open + timedelta(seconds=1)), -2.2)
        self.assertAlmostEqual(fee(frame, 2., False, self.open, self.open + timedelta(hours=1)), -20002.2)

    def test_missing_mark_changed_page_or_manifest_are_visible_errors(self):
        binding = F.make_binding(self.root, self.manifest, [self.pair])
        raw = self.source.read_bytes()
        self.source.write_bytes(raw.replace(b'"110"', b'"111"'))
        with self.assertRaisesRegex(ValueError, "source_changed"):
            F.load_events(binding)
        self.source.write_bytes(raw)
        (self.root / "MANIFEST.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "source_changed"):
            F.load_events(binding)
        (self.root / "MANIFEST.json").write_text(json.dumps(self.manifest))
        rows = json.loads(raw);rows[1].pop("markPrice")
        updated = json.dumps(rows).encode();self.source.write_bytes(updated)
        pin = self.manifest["download_receipt"]["funding_completion"]['BTC_USDT_USDT-1h-funding_rate.json']["pages"][0]
        pin.update(bytes=len(updated), sha256=sha256(updated).hexdigest())
        (self.root / "MANIFEST.json").write_text(json.dumps(self.manifest))
        with self.assertRaisesRegex(ValueError, "settlement_mark"):
            F.make_binding(self.root, self.manifest, [self.pair])

    def test_no_silent_fallback_for_a_frame_or_path_outside_frozen_scope(self):
        engine, _, _ = self._install()
        frame = engine.futures_data[self.pair].copy();frame.attrs.clear()
        with self.assertRaisesRegex(ValueError, "unbound_frame"):
            engine.exchange.calculate_funding_fees(frame, 2., False, self.open, self.open)
        engine.config['datadir'] = str(self.root.parent)
        with self.assertRaisesRegex(ValueError, "backtest_input_changed"):
            engine._load_bt_data_detail()


if __name__ == "__main__":
    unittest.main()
