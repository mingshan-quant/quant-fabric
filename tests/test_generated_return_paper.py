"""Real SDK configuration/resolver tests; synthetic parent, no future PNL claim."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import subprocess
import sys
import unittest
from unittest.mock import patch

from freqtrade.configuration import Configuration
from freqtrade.configuration.config_validation import validate_config_consistency
from freqtrade.enums import RunMode
from freqtrade.persistence import init_db
from freqtrade.persistence.key_value_store import KeyValueStore
from freqtrade.resolvers import StrategyResolver
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core' / 'producer'))
import research_generator as generator
from producer import freqai_historical_run as history
from producer import generated_return_paper as paper
from producer import historical_return_strategy as original


START = "2027-01-01T00:00:00Z"
END = "2027-01-04T00:00:00Z"
NOW = datetime(2026, 12, 31, 23, tzinfo=timezone.utc)


class GeneratedReturnPaper(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        base = getattr(self, "base_currency", "BTC")
        pair = f"{base}/USDT:USDT"
        pricing = dict(order_book_top=1, price_side="same", use_order_book=True)
        config = dict(dry_run=True, trading_mode="futures", margin_mode="isolated", timeframe="1h",
                      stake_currency="USDT", max_open_trades=1, dry_run_wallet=2500, available_capital=2500,
                      stake_amount=100, fee=.0015, tradable_balance_ratio=.99, datadir=str(self.root),
                      exchange=dict(name="binance", pair_whitelist=[pair], skip_pair_validation=True),
                      entry_pricing=pricing, exit_pricing=pricing, pairlists=[dict(method="StaticPairList")],
                      unfilledtimeout=dict(entry=10, exit=10))
        mechanism = Path(original.__file__).read_bytes()
        sources = {"producer/historical_return_strategy.py": dict(bytes=len(mechanism), sha256=paper._hash(mechanism))}
        data = {"SYNTHETIC-parent-price.json": "a" * 64}
        identity = dict(strategy="QFHistoricalReturn", pair=pair, timeframe="1h",
                        timerange="20261001-20261015", capital=2500, stake_amount=100, fee_per_side=.0015,
                        data_sha256=data, public_metadata_sha256="b" * 64)
        funding = dict(path="SYNTHETIC-parent-funding.json", bytes=1, sha256="c" * 64)
        spec = generator.example_spec()
        spec["decision_delay"] = "1h"
        spec["split"]["windows"][0]["role"] = "development"
        spec["families"][0]["parameter_grid"]["lookback"] = ["6h"]
        spec["data_snapshot"]["sha256"] = history._generated_digest(data)
        spec["evaluator"]["sha256"] = history._generated_digest(dict(
            sources=sources, capital=2500, stake_amount=100, public_metadata_sha256="b" * 64,
            raw_funding_manifest=funding["sha256"], fill_assumption="FREQTRADE_NATIVE_BAR_OPEN_WITH_PER_NOTIONAL_COST"))
        universe = dict(schema="pit_universe/v1", source_kind="historical_events", coverage="complete",
                        events=[dict(symbol=f"{base}USDT", exchange="binance_usdm", market="perpetual", quote="USDT",
                                     effective_at="2026-09-01T00:00:00Z", known_at="2026-09-01T00:00:00Z", eligible=True)])
        self.campaign, self.universe = spec, universe
        candidate = generator.generate_page(spec, universe, [], limit=1)["candidates"][0]
        self.assertEqual(candidate["status"], "PROPOSED")
        self.trial = candidate["trial_id"]
        raw = paper._raw(candidate)
        path = self.root / "CANDIDATE.json"
        path.write_bytes(raw)
        self.plan = dict(recipe_identity=dict(identity, generator_mechanism=candidate["candidate_id"],
                                             return_settings=original.from_candidate(candidate)),
                         base_config=config, counts_as_new_hypothesis=True, warmup_bars=8, source_files=sources,
                         raw_funding_manifest=funding,
                         generated_candidate=dict(path=str(path), bytes=len(raw), sha256=paper._hash(raw)))
        self.plan_path = self.root / "PLAN.json"
        self.plan_path.write_bytes(paper._raw(self.plan))

    def prepare(self, **kwargs):
        return paper.prepare(self.plan_path, self.trial, kwargs.pop("start", START), kwargs.pop("end", END),
                             self.root / "papers", now=kwargs.pop("now", NOW), **kwargs)

    def load(self, result, *, mode=RunMode.DRY_RUN):
        config = Configuration({"config": [result["config_path"]], "verbosity": -1}, mode).get_config()
        strategy = StrategyResolver.load_strategy(config)
        validate_config_consistency(config)
        return config, strategy

    def test_real_sdk_consumes_emitted_configuration_and_embedded_strategy(self):
        result = self.prepare()
        config, strategy = self.load(result)
        self.assertEqual(strategy.__class__.__name__, "QFFrozenReturnPaper")
        self.assertEqual((strategy.lookback_hours, strategy.hold_hours, strategy.threshold), (6, 6, 0))
        self.assertEqual(config["fee"], .0015)
        self.assertEqual((config["dry_run_wallet"], config["available_capital"], config["max_open_trades"]), (2500, 2500, 1))
        self.assertEqual(strategy.leverage("BTC/USDT:USDT", NOW, 100, 20, 50, "", "long"), 1)
        frozen = json.loads((Path(result["config_path"]).parent / "strategies/FORWARD.json").read_bytes())
        self.assertEqual(frozen["parent_trial_id"], self.trial)
        self.assertEqual(frozen["parent_plan"]["sha256"], paper._hash(self.plan_path.read_bytes()))
        self.assertEqual(frozen["economic_qualification"], "NOT_GRANTED")
        self.assertEqual(frozen["costs"]["actual_fills_fees_funding"], "UNKNOWN")
        self.assertNotEqual(frozen["costs"]["historical_fill"], frozen["costs"]["forward_fill"])
        self.assertEqual(result["trade_argv"][2:5], ["freqtrade", "trade", "--config"])
        self.assertNotIn("analysis_argv", result)

    def test_signal_and_exit_parity_on_frozen_window_and_complete_hold_censoring(self):
        _, forward = self.load(self.prepare())
        cfg = dict(dry_run=True, runmode=RunMode.BACKTEST, timeframe="1h",
                   qf_return_history=dict(lookback_hours=6, hold_hours=6, threshold=0, end=END))
        backtest = original.QFHistoricalReturn(cfg)
        dates = pd.date_range("2026-12-31T12:00:00Z", "2027-01-04T03:00:00Z", freq="h")
        frame = pd.DataFrame(dict(date=dates, close=[100 + i for i in range(len(dates))], volume=1))
        past = backtest.populate_entry_trend(backtest.populate_indicators(frame.copy(), {}), {})
        future = forward.populate_entry_trend(forward.populate_indicators(frame.copy(), {}), {})
        active = dates + pd.Timedelta(hours=1) >= pd.Timestamp(START)
        pd.testing.assert_series_equal(past.loc[active, "closed_return"], future.loc[active, "closed_return"])
        pd.testing.assert_series_equal(past.loc[active, "enter_long"], future.loc[active, "enter_long"])
        self.assertEqual(future.loc[~active, "enter_long"].sum(), 0)
        self.assertEqual(future.loc[dates + pd.Timedelta(hours=7) >= pd.Timestamp(END), "enter_long"].sum(), 0)
        opened = datetime(2027, 1, 3, 22, tzinfo=timezone.utc)
        trade = SimpleNamespace(open_date_utc=opened)
        for elapsed in (5, 6, 10):
            when = opened + timedelta(hours=elapsed)
            self.assertEqual(forward.custom_exit("BTC/USDT:USDT", trade, when, 100, 0),
                             backtest.custom_exit("BTC/USDT:USDT", trade, when, 100, 0))
        self.assertEqual(forward.custom_exit("BTC/USDT:USDT", trade, opened + timedelta(hours=6), 100, 0),
                         "historical_return_duration")

    def test_external_near_high_paper_keeps_historical_signal_instead_of_return_fallback(self):
        campaign = deepcopy(self.campaign)
        campaign['families'] = [dict(family_id='distance_to_week_high_continuation',
            source_ref='https://wp.ffu.vse.cz/pdfs/wps/2023/01/03.pdf',
            expression=dict(op='gte', args=[dict(op='safe_div', args=[dict(op='field', name='close'),
                dict(op='rolling_max', duration='6h', args=[dict(op='field', name='high')])]),
                dict(op='const', type='ratio', value=.95)]), parameter_grid={}, baseline='flat')]
        candidate, = generator.generate_page(campaign, self.universe, [], limit=1)['candidates']
        self.trial = candidate['trial_id']
        path = self.root / 'CANDIDATE.json'
        raw = paper._raw(candidate)
        path.write_bytes(raw)
        self.plan['generated_candidate'] = dict(path=str(path), bytes=len(raw), sha256=paper._hash(raw))
        self.plan['recipe_identity'].update(generator_mechanism=candidate['candidate_id'],
                                          return_settings=original.from_candidate(candidate))
        self.plan_path.write_bytes(paper._raw(self.plan))
        result = self.prepare()
        _, forward = self.load(result)
        self.assertEqual(forward.signal_kind, 'near_high_ratio')
        settings = dict(original.from_candidate(candidate), end=END)
        backtest = original.QFHistoricalReturn(dict(dry_run=True, runmode=RunMode.BACKTEST,
                                                   timeframe='1h', qf_return_history=settings))
        dates = pd.date_range('2026-12-31T12:00:00Z', '2027-01-04T03:00:00Z', freq='h')
        close = [100 + i for i in range(len(dates))]
        high = [value * 2 if i % 12 == 0 else value + 1 for i, value in enumerate(close)]
        frame = pd.DataFrame(dict(date=dates, close=close, high=high, volume=1))
        past = backtest.populate_entry_trend(backtest.populate_indicators(frame.copy(), {}), {})
        future = forward.populate_entry_trend(forward.populate_indicators(frame.copy(), {}), {})
        active = dates + pd.Timedelta(hours=1) >= pd.Timestamp(START)
        pd.testing.assert_series_equal(past.loc[active, 'near_high_ratio'], future.loc[active, 'near_high_ratio'])
        pd.testing.assert_series_equal(past.loc[active, 'enter_long'], future.loc[active, 'enter_long'])
        self.assertGreater(int(future['enter_long'].sum()), 0)
        self.assertGreater(int((future.loc[active, 'enter_long'] == 0).sum()), 0)
        self.assertEqual(future.loc[~active, 'enter_long'].sum(), 0)
        frozen = json.loads((Path(result['config_path']).parent / 'strategies/FORWARD.json').read_bytes())
        self.assertEqual(frozen['settings']['signal_kind'], 'near_high_ratio')
        self.assertEqual(frozen['economic_qualification'], 'NOT_GRANTED')

    def test_current_closed_bar_required_and_expiry_never_opens_but_still_exits(self):
        _, strategy = self.load(self.prepare())
        now = datetime(2027, 1, 1, 2, 5, tzinfo=timezone.utc)
        row = pd.DataFrame(dict(date=[pd.Timestamp("2027-01-01T01:00:00Z")], enter_long=[1]))
        strategy.dp = SimpleNamespace(get_analyzed_dataframe=lambda *a: (row, now))
        def accept(when=now, pair="BTC/USDT:USDT"):
            return strategy.confirm_trade_entry(pair, "limit", 1, 100, "GTC", when, "tag", "long")
        self.assertTrue(accept())
        self.assertFalse(accept(now + timedelta(hours=1)))
        self.assertFalse(accept(now - timedelta(hours=1)))
        self.assertFalse(accept(pair="ETH/USDT:USDT"))
        self.assertFalse(accept(datetime(2027, 1, 3, 18, tzinfo=timezone.utc)))
        self.assertFalse(accept(datetime(2027, 1, 4, 1, tzinfo=timezone.utc)))
        self.assertFalse(strategy.check_entry_timeout("BTC/USDT:USDT", None, None, now))
        self.assertTrue(strategy.check_entry_timeout("BTC/USDT:USDT", None, None,
                                                   datetime(2027, 1, 3, 18, tzinfo=timezone.utc)))
        gap = pd.DataFrame(dict(date=pd.to_datetime(["2027-01-01T00:00:00Z", "2027-01-01T02:00:00Z"]),
                                close=[100, 120], volume=1))
        observed = strategy.populate_entry_trend(strategy.populate_indicators(gap, {}), {})
        self.assertEqual(observed["enter_long"].sum(), 0)

    def test_live_parent_change_credentials_and_mutated_fee_are_rejected(self):
        result = self.prepare()
        cfg = json.loads(Path(result["config_path"]).read_bytes())
        for mutation in (dict(dry_run=False), dict(fee=.0001), dict(stoploss=-.1),
                         dict(minimal_roi={"0": .01}), dict(trailing_stop=True)):
            changed = dict(cfg, **mutation)
            other = self.root / "mutated.json"
            other.write_bytes(paper._raw(changed))
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, "generated_return_paper"):
                self.load(dict(result, config_path=str(other)))
        changed = deepcopy(cfg)
        changed["exchange"]["key"] = "SYNTHETIC-NOT-A-CREDENTIAL"
        other = self.root / "credentials.json"
        other.write_bytes(paper._raw(changed))
        with self.assertRaisesRegex(ValueError, "generated_return_paper_credentials"):
            self.load(dict(result, config_path=str(other)))
        with self.assertRaisesRegex(ValueError, "generated_return_paper_only"):
            self.load(result, mode=RunMode.LIVE)
        self.plan["source_files"]["producer/historical_return_strategy.py"]["sha256"] = "0" * 64
        self.plan_path.write_bytes(paper._raw(self.plan))
        with self.assertRaisesRegex(ValueError, "historical_return_cost_and_source_binding"):
            self.prepare()

    def test_database_owner_and_exchange_endpoint_cannot_be_redirected(self):
        result = self.prepare()
        cfg = json.loads(Path(result["config_path"]).read_bytes())
        for mutation, error in ((dict(db_url="sqlite:///foreign.sqlite"), "database_changed"),
                                (dict(user_data_dir=str(self.root)), "database_changed"),
                                (dict(exchange=dict(cfg["exchange"], ccxt_config=dict(urls=dict(api="http://invalid")))),
                                 "exchange_override"),
                                (dict(exchange=dict(cfg["exchange"], ccxt_sync_config=dict(urls=dict(api="http://invalid")))),
                                 "exchange_override")):
            path = self.root / "redirected.json"
            path.write_bytes(paper._raw(dict(cfg, **mutation)))
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, error):
                self.load(dict(result, config_path=str(path)))
        config, strategy = self.load(result)
        init_db(config["db_url"])
        strategy.ft_bot_start()
        self.assertEqual(KeyValueStore.get_string_value("qf_generated_return_owner"), result["freeze_sha256"])
        with self.assertRaisesRegex(ValueError, "generated_return_paper_writer_busy"):
            self.load(result)
        strategy._book_writer.close()
        _, resumed = self.load(result)
        resumed.ft_bot_start()
        KeyValueStore.store_value("qf_generated_return_owner", "OTHER-SYNTHETIC-BOOK")
        with self.assertRaisesRegex(ValueError, "database_unbound_or_changed"):
            resumed.ft_bot_start()

    def test_idempotent_prepared_bundle_reopens_after_start_without_new_identity(self):
        before = self.prepare()
        after = self.prepare(now=datetime(2027, 1, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(before, after)
        with self.assertRaisesRegex(ValueError, "preregister_before_start"):
            self.prepare(start="2026-12-30T00:00:00Z")
        with self.assertRaisesRegex(ValueError, "forward_scope"):
            self.prepare(end="2027-01-01T06:00:00Z")
        strategy = Path(before["config_path"]).parent / "strategies/strategy.py"
        strategy.write_bytes(strategy.read_bytes() + b"\n# changed\n")
        with self.assertRaisesRegex(ValueError, "existing_changed"):
            self.prepare()

    def test_atomic_freeze_and_config_recover_after_publication_interruptions(self):
        real_link = os.link
        for filename, after_link in (("FORWARD.json", False), ("FORWARD.json", True),
                                     ("config.json", False), ("config.json", True)):
            with self.subTest(filename=filename, after_link=after_link), TemporaryDirectory() as tmp:
                root = Path(tmp)
                def interrupted(src, dst):
                    if Path(dst).name == filename:
                        if after_link:
                            real_link(src, dst)
                        raise OSError("injected_publication_interrupt")
                    return real_link(src, dst)
                def prepare(now=NOW):
                    return paper.prepare(self.plan_path, self.trial, START, END, root, now=now)
                with patch.object(paper.core.os, "link", side_effect=interrupted):
                    with self.assertRaisesRegex(OSError, "injected_publication_interrupt"):
                        prepare()
                folder = next(root.glob("return1h-*"))
                freeze = folder / "strategies/FORWARD.json"
                config = folder / "config.json"
                self.assertEqual(freeze.exists(), filename != "FORWARD.json" or after_link)
                self.assertEqual(config.exists(), filename == "config.json" and after_link)
                original = freeze.read_bytes() if freeze.exists() else None
                if original:
                    json.loads(original)
                result = prepare(NOW + timedelta(seconds=1))
                self.load(result)
                if original:
                    self.assertEqual(freeze.read_bytes(), original)
                self.assertEqual(result, prepare())
                self.assertFalse(list(folder.rglob(".core-freeze-*")))

    def test_concurrent_same_identity_preserves_first_complete_book(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda now: self.prepare(now=now), (NOW, NOW + timedelta(seconds=1))))
        self.assertEqual(results[0], results[1])
        result = results[0]
        self.load(result)
        folder = Path(result["config_path"]).parent
        book = folder / "trades.dryrun.sqlite"
        book.write_bytes(b"existing-book-sentinel")
        config_raw = Path(result["config_path"]).read_bytes()
        self.assertEqual(self.prepare(now=NOW + timedelta(seconds=2)), result)
        self.assertEqual(book.read_bytes(), b"existing-book-sentinel")
        self.assertEqual(Path(result["config_path"]).read_bytes(), config_raw)

    def test_real_cli_generates_an_sdk_consumable_bundle(self):
        source = Path(__file__).resolve().parents[1]
        env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(source / "core/producer"), str(source))))
        start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
        stamp = lambda value: value.isoformat().replace("+00:00", "Z")
        completed = subprocess.run([sys.executable, "-m", "producer.generated_return_paper", "--plan", str(self.plan_path),
                                    "--trial-id", self.trial, "--start", stamp(start), "--end", stamp(start + timedelta(days=3)),
                                    "--out", str(self.root / "papers")],
                                   cwd=source, env=env, capture_output=True, text=True, check=True, timeout=30)
        result = json.loads(completed.stdout)
        self.assertTrue(Path(result["config_path"]).is_file())
        _, strategy = self.load(result)
        self.assertEqual(strategy.hold_hours, 6)
        self.assertEqual(result["economic_qualification"], "NOT_GRANTED")


if __name__ == "__main__":
    unittest.main()
