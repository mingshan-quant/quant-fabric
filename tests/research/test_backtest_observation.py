"""Synthetic stream checks and optional official-SDK component fixtures.

The SDK fixture uses real LocalTrade profit calculation and the real native
backtest_loop. Only its outer scheduling/data driver and exit/order callbacks
are substituted. It is not a complete Backtesting initialization, fill engine,
market experiment, or evidence of full-engine economic equivalence.
"""
from contextlib import ExitStack, nullcontext
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer.backtest_observation import observe_backtests, read_observation, _terminal_open_only

try:
    import freqtrade
    import freqtrade.optimize.backtesting as B
    from freqtrade.enums import RunMode, TradingMode
    from freqtrade.persistence import LocalTrade, Order
    SDK = freqtrade.__version__ in ("2026.10", "2026.11")
except ImportError:
    SDK = False

BINDING = dict(source_commit="a"*40, strategy_sha256="b"*64, input_sha256="c"*64)
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
END = START + timedelta(hours=3)
PAIR, BLOCKED = "ETH/USDT:USDT", "SOL/USDT:USDT"


def header():
    return dict(kind="HEADER", schema_version=1, engine="2026.10", binding=deepcopy(BINDING),
        start=START.isoformat(), end=END.isoformat(), step_seconds=3600,
        capital_basis="ALL_COMMITTED_ACCOUNT_CAPITAL", initial_capital_usdt="1000",
        price_basis="CANDLE_OPEN_BEFORE_BAR_EXECUTION", execution="SIMULATED_OFFICIAL_BACKTEST")


def point(hour, equity, *, phase="BEFORE_BAR", gaps=()):
    return dict(kind="POINT", at=(START+timedelta(hours=hour)).isoformat(), phase=phase,
                equity_usdt=equity, closed_profit_usdt="0", positions=[], gaps=list(gaps))


def records():
    # Declared POINT values test the reader, not the SDK's accounting writer.
    return [header(), point(0, "1000", phase="INITIAL"), point(1, "999"),
            point(2, "1009"), point(3, "1009", phase="FINAL")]


def write_stream(path, rows, *, complete=True, balance="1009"):
    raw = b"".join((json.dumps(row, sort_keys=True, separators=(",", ":"))+"\n").encode() for row in rows)
    if complete:
        end = dict(kind="END", records=len(rows), sha256=hashlib.sha256(raw).hexdigest(), final_balance=balance)
        raw += (json.dumps(end, sort_keys=True, separators=(",", ":"))+"\n").encode()
    path.write_bytes(raw)


class ObservationReader(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name)/"observation.jsonl"

    def read(self, **kwargs):
        return read_observation(self.path, binding=BINDING, initial_capital="1000", final_balance="1009", **kwargs)

    def assert_rejected_or_unknown(self):
        try:
            result = self.read()
        except ValueError:
            return
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertFalse(result["ranking_allowed"])

    def test_complete_sealed_stream_retains_the_full_capital_path(self):
        write_stream(self.path, records())
        result = self.read()
        self.assertFalse(result["ranking_allowed"])
        self.assertEqual(result["unknown_points"], 0)
        self.assertEqual([Decimal(p["equity_usdt"]) for p in result["equity_path"]],
                         list(map(Decimal, ("1000", "999", "1009", "1009"))))

    def test_new_stream_cannot_switch_the_engine_of_an_existing_consumer(self):
        binding = dict(BINDING, backtest_observation={"engine": "2026.11"})
        rows = records()
        rows[0].update(engine="2026.11", binding=binding)
        write_stream(self.path, rows)
        inputs = dict(binding=binding, initial_capital="1000", final_balance="1009")
        with self.assertRaisesRegex(ValueError, "observation_engine_binding"):
            read_observation(self.path, **inputs)
        rows[0]["engine"] = "2026.10"
        write_stream(self.path, rows)
        with self.assertRaisesRegex(ValueError, "observation_grid_contract"):
            read_observation(self.path, **inputs, engine="2026.11")
        rows[0]["engine"] = "2026.11"
        write_stream(self.path, rows)
        report = read_observation(self.path, **inputs, engine="2026.11")
        self.assertEqual(report["unknown_points"], 0)
        self.assertFalse(report["ranking_allowed"])

    def test_missing_grid_mark_is_unknown_instead_of_carried_or_filled_flat(self):
        rows = records(); del rows[3]
        write_stream(self.path, rows)
        result = self.read()
        self.assertEqual(result["equity_path"][2]["equity_usdt"], "UNKNOWN")
        self.assertGreater(result["unknown_points"], 0)

    def test_explicit_missing_price_or_partial_gap_cannot_green_a_numeric_point(self):
        for gap in ("COMMON_TIME_OPEN_PRICE_MISSING", "PARTIAL_OR_ADJUSTED_OPEN_POSITION"):
            with self.subTest(gap=gap):
                rows = records(); rows[3]["gaps"] = [gap]
                write_stream(self.path, rows)
                result = self.read()
                self.assertEqual(result["equity_path"][2]["equity_usdt"], "UNKNOWN")
                self.assertGreater(result["unknown_points"], 0)

    def test_no_end_wrong_binding_duplicate_point_and_changed_raw_bytes_are_not_complete(self):
        write_stream(self.path, records(), complete=False)
        self.assert_rejected_or_unknown()
        rows = records(); rows[0]["binding"]["input_sha256"] = "d"*64
        write_stream(self.path, rows)
        self.assert_rejected_or_unknown()
        rows = records(); rows.insert(3, deepcopy(rows[2]))
        write_stream(self.path, rows)
        self.assert_rejected_or_unknown()
        write_stream(self.path, records())
        self.path.write_bytes(self.path.read_bytes().replace(b'"1009"', b'"9009"', 1))
        self.assert_rejected_or_unknown()

    def test_margin_capital_or_disagreeing_endpoint_cannot_pass_as_the_bound_account(self):
        rows = records(); rows[0]["capital_basis"] = "SINGLE_LEG_MARGIN"
        write_stream(self.path, rows)
        self.assert_rejected_or_unknown()
        rows = records(); rows[-1]["equity_usdt"] = "1234"
        write_stream(self.path, rows)
        self.assert_rejected_or_unknown()

    def test_signals_and_orderless_outcomes_are_observations_not_fills(self):
        rows = records()
        rows[2:2] = [dict(kind="SIGNAL", pair=p, at=(START+timedelta(hours=1)).isoformat(), flags=[1, 0, 0, 0])
                     for p in (PAIR, BLOCKED)] + [dict(kind="OUTCOME", pair=p,
            at=(START+timedelta(hours=1)).isoformat(), direction="long", can_enter=False,
            order_state_changed=False, new_order_ids=[], outcome="NATIVE_PROCESSING_OBSERVED_NOT_A_VENUE_FILL")
            for p in (PAIR, BLOCKED)]
        write_stream(self.path, rows)
        result = self.read()
        self.assertEqual((result["counts"]["SIGNAL"], result["counts"]["OUTCOME"]), (2, 2))
        self.assertEqual(result["equity_path"][-1]["equity_usdt"], "1009")
        self.assertFalse(result["ranking_allowed"])

    def minute_rows(self, minutes=180):
        meta=header();meta.update(step_seconds=60,end=(START+timedelta(minutes=minutes)).isoformat())
        rows=[meta]
        for i in range(minutes+1):
            value='1009' if i==minutes else str(Decimal('1000')+Decimal(i)/20)
            rows.append(dict(kind='POINT',at=(START+timedelta(minutes=i)).isoformat(),
                phase='INITIAL' if not i else 'FINAL' if i==minutes else 'BEFORE_BAR',
                equity_usdt=value,gaps=[]))
        return rows

    def test_minute_stream_selects_exact_hourly_equity_and_keeps_native_identity(self):
        rows=self.minute_rows();write_stream(self.path,rows);before=self.path.read_bytes()
        result=self.read(grid_step_seconds=3600,expected_window=(header()['start'],header()['end']))
        self.assertEqual([p['equity_usdt']for p in result['equity_path']],['1000','1003','1006','1009'])
        self.assertEqual((result['native_grid_step_seconds'],result['grid_step_seconds']),(60,3600))
        self.assertEqual(result['projection']['native_points'],181)
        self.assertEqual(result['counts']['POINT'],181)
        self.assertEqual(result['unknown_points'],0);self.assertFalse(result['ranking_allowed'])
        self.assertEqual(self.path.read_bytes(),before)

    def test_downsampling_does_not_hide_a_missing_unknown_or_badly_ordered_native_point(self):
        for fault in ('missing','unknown','duplicate','nonfinite'):
            with self.subTest(fault=fault):
                rows=self.minute_rows()
                if fault=='missing':del rows[31]
                elif fault=='unknown':rows[31].update(equity_usdt='UNKNOWN',gaps=['PARTIAL_OR_ADJUSTED_OPEN_POSITION'])
                elif fault=='duplicate':rows.insert(32,deepcopy(rows[31]))
                else:rows[31]['equity_usdt']='Infinity'
                write_stream(self.path,rows)
                if fault in ('duplicate','nonfinite'):
                    with self.assertRaises(ValueError):self.read(grid_step_seconds=3600)
                else:
                    result=self.read(grid_step_seconds=3600)
                    self.assertGreater(result['unknown_points'],0)
                    self.assertEqual(result['projection']['native_missing_points' if fault=='missing'
                        else 'native_unknown_points'],1)

    def test_projection_refuses_coarse_prices_and_unaligned_or_different_actual_end_before_body(self):
        write_stream(self.path,records())
        with self.assertRaisesRegex(ValueError,'observation_projection_grid_contract'):
            self.read(grid_step_seconds=60)
        meta=header();meta.update(step_seconds=60,end='2026-01-01T02:59:00Z')
        self.path.write_bytes((json.dumps(meta)+'\nNOT_DECODEABLE_FINANCIAL_BODY\n').encode())
        with self.assertRaisesRegex(ValueError,'observation_projection_boundary_not_on_grid'):
            self.read(grid_step_seconds=3600)
        meta=header();self.path.write_bytes((json.dumps(meta)+'\nNOT_DECODEABLE_FINANCIAL_BODY\n').encode())
        with self.assertRaisesRegex(ValueError,'observation_effective_window_mismatch'):
            self.read(grid_step_seconds=3600,expected_window=(meta['start'],'2026-01-02T00:00:00Z'))

    def test_more_than_native_point_bound_is_streamed_into_bounded_common_grid(self):
        # 100,080 native minute intervals exceed the old reader's native path
        # limit, while only 1,669 exact hourly points must be retained.
        rows=self.minute_rows(100080);write_stream(self.path,rows)
        del rows
        with self.assertRaisesRegex(ValueError,'observation_grid_contract'):self.read()
        result=self.read(grid_step_seconds=3600)
        self.assertEqual(len(result['equity_path']),1669)
        self.assertEqual(result['projection']['native_points'],100081)
        self.assertEqual(result['unknown_points'],0)

    def test_intermediate_final_cannot_erase_an_unknown_native_point(self):
        rows=self.minute_rows();rows[31].update(equity_usdt='UNKNOWN',gaps=['PARTIAL_OR_ADJUSTED_OPEN_POSITION'])
        rows.insert(32,dict(rows[31],phase='FINAL',equity_usdt='1001.5',gaps=[]))
        write_stream(self.path,rows)
        with self.assertRaisesRegex(ValueError,'observation_point_phase_or_boundary'):
            self.read(grid_step_seconds=3600)

    def test_actual_terminal_reconciliation_keeps_the_original_unknown_count(self):
        rows=self.minute_rows();final=deepcopy(rows[-1])
        rows[-1].update(phase='BEFORE_BAR',equity_usdt='UNKNOWN',gaps=['PARTIAL_OR_ADJUSTED_OPEN_POSITION'])
        rows.append(final);write_stream(self.path,rows)
        result=self.read(grid_step_seconds=3600)
        self.assertEqual((result['unknown_points'],result['projection']['native_unknown_points']),(0,0))
        self.assertEqual(result['projection']['raw_unknown_records'],1)
        self.assertEqual(result['projection']['terminal_reconciled_unknown_points'],1)

    def test_unselected_nonpositive_equity_cannot_become_a_valid_risk_scale(self):
        from producer.research_evaluation import is_risk_scale
        for value in ('0','-1','1e31','1e-31',' 1001.5 ',1001.5):
            with self.subTest(native_equity=value):
                rows=self.minute_rows();rows[31]['equity_usdt']=value;write_stream(self.path,rows)
                raw=self.read()
                result=self.read(grid_step_seconds=3600)
                self.assertEqual(result['projection']['native_invalid_equity_records'],1)
                for path,step in ((raw['equity_path'],60),(result['equity_path'],3600)):
                    scale=is_risk_scale(path,grid_step_seconds=step,target_annual_volatility='0.20',
                        valuation_convention='NATIVE_PRE_BAR_WITH_TERMINAL_FORCE_EXIT')
                    self.assertEqual(scale['status'],'UNKNOWN')


@unittest.skipUnless(SDK, "Official FT 2026.10 or 2026.11 is absent")
class OfficialObservationComponents(unittest.TestCase):
    def test_writer_refuses_different_engine_before_creating_original(self):
        other = "2026.10" if freqtrade.__version__ == "2026.11" else "2026.11"
        with self.assertRaisesRegex(ValueError, "observation_sdk_not_verified"):
            with observe_backtests(self.path, dict(BINDING, backtest_observation={"engine": other})):
                self.fail("wrong writer engine reached observation")
        self.assertFalse(self.path.exists())

    def test_ft11_rejects_same_version_with_different_sdk_bytes(self):
        if freqtrade.__version__ != "2026.11":
            self.skipTest("2026.11 SDK pin only")
        changed_sdk = self.path.with_name("changed_sdk.py")
        changed_sdk.write_bytes(Path(B.__file__).read_bytes() + b"\n# changed\n")
        with patch.object(B, "__file__", str(changed_sdk)):
            with self.assertRaisesRegex(ValueError, "observation_sdk_not_verified"):
                with observe_backtests(self.path, self.binding):
                    self.fail("changed SDK reached observation")
        self.assertFalse(self.path.exists())

    def test_ft11_rejects_unbound_observer_source(self):
        if freqtrade.__version__ != "2026.11":
            self.skipTest("2026.11 observer pin only")
        binding = dict(self.binding, backtest_observation={"engine": "2026.11"})
        with self.assertRaisesRegex(ValueError, "observation_sdk_source_mismatch"):
            with observe_backtests(self.path, binding):
                self.fail("unbound observer reached observation")
        self.assertFalse(self.path.exists())

    def test_exact_grid_preserves_the_sdk_terminal_fill_price(self):
        from gzip import compress
        from freqtrade.data.history.datahandlers import jsondatahandler as data
        from freqtrade.enums import CandleType
        from freqtrade.exchange import price_to_precision
        from ccxt import TICK_SIZE
        from producer import backtest_observation as observation

        root = self.path.parent
        pair, timeframe, kind = 'ADA/USDT:USDT', '1h', CandleType.FUTURES
        handler = data.JsonGzDataHandler(root)
        source = handler._pair_data_filename(root, pair, timeframe, kind)
        source.parent.mkdir(parents=True)
        source.write_bytes(compress(b'[[1764547200000,0.4139,0.4139,0.4139,0.4139,0]]'))
        original = data.read_json

        def native_main(argv):
            self.assertEqual(argv, ['backtesting'])
            candle = handler._ohlcv_load(pair, timeframe, None, kind).iloc[0]
            self.assertEqual(candle['open'], 0.4139)
            price = price_to_precision(candle['open'], 0.0001, TICK_SIZE)
            row = [None] * (max(B.HIGH_IDX, B.LOW_IDX) + 1)
            row[B.HIGH_IDX], row[B.LOW_IDX] = candle['high'], candle['low']
            self.assertTrue(B.Backtesting._get_order_filled(None, price, tuple(row)))
            return 0

        grid = dict(start=START.isoformat(), end=END.isoformat(), step_seconds=3600)
        with (patch.object(sys, 'argv', ['freqtrade', 'backtesting']),
              patch('freqtrade.main.main', side_effect=native_main),
              patch.object(observation, 'observe_backtests', return_value=nullcontext())):
            with self.assertRaises(SystemExit) as exited:
                observation.run(self.path, {'backtest_valuation_grid': grid})
        self.assertEqual(exited.exception.code, 0)
        self.assertIs(data.read_json, original)

    def test_exact_cutoff_requires_open_only_sentinel_without_editing_input(self):
        import pandas as pd
        binding=dict(backtest_valuation_grid=dict(start=START.isoformat(),end=END.isoformat(),step_seconds=3600))
        frame=pd.DataFrame([dict(date=END,open=100.,high=100.,low=100.,close=100.,volume=0.)])
        before=frame.copy(deep=True)
        _terminal_open_only({PAIR:frame},START,END,binding)
        pd.testing.assert_frame_equal(frame,before)
        for key,value in [('high',150.),('low',50.),('close',90.),('volume',1.)]:
            changed=frame.copy();changed.loc[0,key]=value
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'terminal_future_bar'):
                _terminal_open_only({PAIR:changed},START,END,binding)
        # Legacy observations are not silently reinterpreted or rewritten.
        _terminal_open_only({PAIR:changed},START,END,{})

    def test_exact_cutoff_rejects_missing_duplicate_and_wrong_window(self):
        import pandas as pd
        binding=dict(backtest_valuation_grid=dict(start=START.isoformat(),end=END.isoformat(),step_seconds=3600))
        row=dict(date=END,open=100.,high=100.,low=100.,close=100.,volume=0.)
        frame=pd.DataFrame([row])
        for changed in (frame.iloc[:0],pd.DataFrame([row,row])):
            with self.assertRaisesRegex(ValueError,'terminal_open_required'):
                _terminal_open_only({PAIR:frame,BLOCKED:changed},START,END,binding)
        with self.assertRaisesRegex(ValueError,'effective_window_mismatch'):
            _terminal_open_only({PAIR:frame},START,END+timedelta(hours=1),binding)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name)/"native.jsonl"
        self.binding = BINDING
        if freqtrade.__version__ == "2026.11":
            observer = Path(sys.modules[observe_backtests.__module__].__file__).resolve()
            content = observer.read_bytes()
            self.binding = dict(BINDING, backtest_observation={
                "engine": "2026.11", "path": str(observer), "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            })
        self.enterContext(patch.object(socket.socket, "connect", side_effect=AssertionError("NETWORK_FORBIDDEN")))

    def component(self, *, observed=True, funding=0, missing_mark=False, partial=False,
                  sample_entries=False, gate_cases=False):
        trade = LocalTrade(id=1, pair=PAIR, exchange="binance", is_open=True, is_short=False,
            amount=1., open_rate=100., open_date=START, stake_amount=100., leverage=1.,
            fee_open=.01, fee_close=.02, fee_open_cost=1., fee_close_cost=None,
            funding_fees=funding, trading_mode=TradingMode.FUTURES, open_trade_value=101.)
        trade.orders = [Order(id=1, order_id="synthetic-entry", ft_pair=PAIR, ft_order_side="buy",
            ft_is_open=False, status="closed", amount=1., filled=1., remaining=0., average=100., price=100.)]
        if partial:
            trade.orders.append(Order(id=2, order_id="synthetic-partial-exit", ft_pair=PAIR, ft_order_side="sell",
                ft_is_open=False, status="closed", amount=.5, filled=.5, remaining=0., average=100., price=100.))
            trade.amount = .5
        self.assertTrue(trade.has_open_position)
        self.assertEqual(trade.nr_of_successful_entries, 1)
        self.assertEqual(trade.nr_of_successful_exits, 1 if partial else 0)
        engine = object.__new__(B.Backtesting)  # Explicit component fixture; no fake SDK constructor.
        # Actual SDK __init__ fields used by the unmodified _collate_rejected.
        # Exporting signals exercises its real rejected-row/tag branch too.
        engine.config = dict(dry_run=True, dry_run_wallet=1000., trading_mode="futures",
            margin_mode="isolated", export="signals", runmode=RunMode.BACKTEST)
        engine.strategy = SimpleNamespace(config=engine.config)
        engine.rejected_dict = {}
        engine._is_backtest_runmode = True
        engine.timeframe_td = timedelta(hours=1)
        engine._position_stacking = False
        engine.wallets = SimpleNamespace(update=lambda: None)
        engine.manage_open_orders = lambda *args: False
        engine.trade_slot_available = lambda *args: sample_entries
        engine._try_close_open_order = lambda *args: False
        engine._check_trade_exit = lambda *args: None  # No exit is executed in this component fixture.
        entry_calls = []
        def sample_enter(instance, pair, row, direction, stake_amount=None, trade=None):
            entry_calls.append((pair, row[B.DATE_IDX].hour, trade.id if trade else None))
            if trade is not None:
                return trade
            return LocalTrade(id=2) if row[B.DATE_IDX].hour == 2 else None

        def manage_existing(trade, at, row):
            # An existing order can be replaced through the same SDK method.
            if at.hour == 1:
                engine._enter_trade(PAIR, row, "long", None, trade)
            else:
                engine._enter_trade(PAIR, row, "long", trade=trade)
            return False

        if sample_entries:
            engine.manage_open_orders = manage_existing

        def check_from_callback(trade, at, row):
            B.PairLocks.is_pair_locked(PAIR, row[B.DATE_IDX], "long")
            return False

        if gate_cases:
            engine.manage_open_orders = check_from_callback

        def bar(hour, price):
            row = [0]*(max(B.DATE_IDX, B.OPEN_IDX, B.LONG_IDX, B.ELONG_IDX, B.SHORT_IDX,
                          B.ESHORT_IDX, B.ENTER_TAG_IDX)+1)
            row[B.DATE_IDX], row[B.OPEN_IDX], row[B.LONG_IDX] = START+timedelta(hours=hour), price, 1
            row[B.ENTER_TAG_IDX] = "SYNTHETIC_RAW_ENTRY"
            return row
        eth = [bar(1, 100.), bar(2, 110.)]
        data = {PAIR: eth[:1] if missing_mark else eth, BLOCKED: [bar(1, 100.), bar(2, 100.)]}
        ticks = [(row[B.DATE_IDX], pair, tuple(row)) for pair, rows in data.items() for row in rows]
        ticks.sort(key=lambda tick: (tick[0], tick[1]))
        def driver(instance, processed, start_date, end_date):
            converted = instance._get_ohlcv_as_lists(processed)
            for at, pair, row in instance.time_pair_generator(converted):
                can_enter = not (gate_cases and pair == BLOCKED and at.hour == 2)
                instance.backtest_loop(row, pair, at, "long", can_enter)
            return dict(final_balance=1000., open_amount=trade.amount, order_ids=[o.id for o in trade.orders],
                        rejected_signals={pair: len(rows) for pair, rows in instance.rejected_dict.items()},
                        entry_calls=entry_calls)
        native_loop = B.Backtesting.backtest_loop
        with ExitStack() as stack:
            stack.enter_context(patch.object(B.Backtesting, "_enter_trade", sample_enter))
            native_collate = B.Backtesting._collate_rejected
            for name, value in dict(bt_trades=[], bt_trades_open=[trade], bt_trades_open_pp={PAIR: [trade], BLOCKED: []},
                                    bt_total_profit=0., bt_open_open_trade_count=1).items():
                stack.enter_context(patch.object(LocalTrade, name, value))
            def pair_lock(pair, now=None, side="*"):
                return gate_cases and pair == BLOCKED and now.hour == 1
            stack.enter_context(patch.object(B.PairLocks, "is_pair_locked", staticmethod(pair_lock)))
            native_pair_lock = vars(B.PairLocks)["is_pair_locked"]
            stack.enter_context(patch.object(B.Backtesting, "backtest", driver))
            stack.enter_context(patch.object(B.Backtesting, "_get_ohlcv_as_lists", lambda instance, processed: processed))
            stack.enter_context(patch.object(B.Backtesting, "time_pair_generator", lambda instance, *args: iter(ticks)))
            if observed:
                with observe_backtests(self.path, self.binding):
                    result = engine.backtest(data, START, END)
                self.assertIs(B.Backtesting.backtest_loop, native_loop)
                self.assertIs(B.Backtesting.backtest, driver)
                self.assertIs(B.Backtesting._enter_trade, sample_enter)
                self.assertIs(B.Backtesting._collate_rejected, native_collate)
                self.assertIs(vars(B.PairLocks)["is_pair_locked"], native_pair_lock)
                rows = [json.loads(raw) for raw in self.path.read_text().splitlines()]
            else:
                result, rows = engine.backtest(data, START, END), []
        return rows, result

    def test_native_open_mark_fee_and_funding_without_hypothetical_exit_charge(self):
        # Wallet/closed profit stay 1000/0. Entry fee=1; mark PnL rises by10.
        # No actual exit: neither2 nor2.2 is charged. Funding is separate.
        for funding, first, second in ((0, 999., 1009.), (-.5, 998.5, 1008.5)):
            with self.subTest(funding=funding):
                self.path.unlink(missing_ok=True)
                rows, _ = self.component(funding=funding)
                points = [r for r in rows if r["kind"] == "POINT" and r["phase"] == "BEFORE_BAR"]
                self.assertAlmostEqual(float(points[0]["equity_usdt"]), first, places=7)
                self.assertAlmostEqual(float(points[1]["equity_usdt"]), second, places=7)
                self.assertTrue(all(Decimal(r["closed_profit_usdt"]) == 0 for r in points))

    def test_missing_price_partial_or_unknown_funding_never_fill_equity_with_zero(self):
        for name, options in (("missing_mark", dict(missing_mark=True)), ("partial", dict(partial=True)),
                              ("funding_unknown", dict(funding=None))):
            with self.subTest(case=name):
                self.path.unlink(missing_ok=True)
                rows, _ = self.component(**options)
                points = [r for r in rows if r["kind"] == "POINT" and r["phase"] == "BEFORE_BAR"]
                self.assertTrue(any(r["equity_usdt"] == "UNKNOWN" and r["gaps"] for r in points))

    def test_raw_blocked_signals_survive_and_native_component_result_is_unchanged(self):
        _, baseline = self.component(observed=False)
        rows, observed = self.component()
        self.assertEqual(observed, baseline)
        self.assertGreaterEqual(observed["rejected_signals"].get(BLOCKED, 0), 1)
        signals = [r for r in rows if r["kind"] == "SIGNAL"]
        outcomes = [r for r in rows if r["kind"] == "OUTCOME"]
        self.assertEqual((len(signals), {r["pair"] for r in signals}), (4, {PAIR, BLOCKED}))
        self.assertEqual(len(outcomes), 4)
        self.assertTrue(all(not r["new_order_ids"] and not r["order_state_changed"] for r in outcomes))
        self.assertEqual(baseline["entry_calls"], [])
        for outcome in outcomes:
            expected = [] if outcome["pair"] == PAIR else [dict(branch="NO_TRADE_SLOT")]
            self.assertEqual(outcome["entry_events"], expected)
            self.assertEqual(outcome["entry_gate"], dict(position_stacking=False,
                pair_lock_check="NOT_REACHED" if outcome["pair"] == PAIR else "CLEAR"))

    def test_native_pair_lock_gate_ignores_callbacks_and_unavailable_candles(self):
        _, baseline = self.component(observed=False, gate_cases=True)
        rows, observed = self.component(gate_cases=True)
        self.assertEqual(observed, baseline)
        self.assertEqual(observed["rejected_signals"], {})
        outcomes = [r for r in rows if r["kind"] == "OUTCOME"]
        self.assertEqual([(r["pair"], r["can_enter"], r["entry_gate"]["pair_lock_check"]) for r in outcomes],
            [(PAIR, True, "NOT_REACHED"), (BLOCKED, True, "LOCKED"),
             (PAIR, True, "NOT_REACHED"), (BLOCKED, False, "NOT_REACHED")])
        self.assertTrue(all(not r["entry_events"] for r in outcomes))

    def test_native_entry_return_is_recorded_without_counting_existing_order_replacements(self):
        _, baseline = self.component(observed=False, sample_entries=True)
        rows, observed = self.component(sample_entries=True)
        self.assertEqual(observed, baseline)
        self.assertEqual(observed["entry_calls"], [(PAIR, 1, 1), (BLOCKED, 1, None),
                                                    (PAIR, 2, 1), (BLOCKED, 2, None)])
        outcomes = [r for r in rows if r["kind"] == "OUTCOME"]
        self.assertEqual([r["entry_events"] for r in outcomes], [
            [], [dict(branch="ENTRY_CALL_RETURNED", trade_id=None)],
            [], [dict(branch="ENTRY_CALL_RETURNED", trade_id=2)]])
        self.assertTrue(all(not r["new_order_ids"] for r in outcomes))


    def test_real_sdk_preserves_originals_of_timed_out_replaced_canceled_and_window_end_entries(self):
        def order(identity, *, amount=2., filled=0., remaining=2.):
            return Order(id=identity, order_id=str(identity), ft_order_side="buy", side="buy",
                         ft_pair=PAIR, ft_is_open=True, status="open", amount=amount, filled=filled,
                         remaining=remaining, price=90., ft_price=90., order_date=START.replace(tzinfo=None))

        def trade(identity, entry):
            result = LocalTrade(id=identity, pair=PAIR, is_open=True, is_short=False, amount=0.,
                                leverage=1., open_date=START)
            result.orders = [entry]
            return result

        def exercise(observed):
            timed, replaced, canceled, last = [trade(i, order(i)) for i in range(1, 5)]
            replaced.orders[0].filled = .5
            replaced.orders[0].remaining = 1.5
            engine = object.__new__(B.Backtesting)
            engine.config = dict(dry_run=True, dry_run_wallet=1000., trading_mode="futures",
                                 margin_mode="isolated", runmode=RunMode.BACKTEST)
            engine.strategy = SimpleNamespace(config=engine.config, ft_check_timed_out=lambda *_: True,
                                              adjust_order_price=lambda **_: 91.)
            engine.timeframe_td = timedelta(hours=1)
            engine.timedout_entry_orders = engine.canceled_entry_orders = engine.replaced_entry_orders = 0

            def replace(_engine, pair, row, direction, *, trade, **_):
                self.assertEqual((pair, direction), (PAIR, "long"))
                trade.orders.append(order(5, amount=1.5, remaining=1.5))

            def driver(instance, *_):
                self.assertIs(instance.check_order_cancel(timed, timed.orders[0], START+timedelta(hours=1)), True)
                self.assertIs(instance.check_order_replace(replaced, replaced.orders[0], START+timedelta(hours=1),
                                                           (0,) * (B.OPEN_IDX+1)), False)
                instance.cancel_open_orders(canceled, START+timedelta(hours=2))
                instance.handle_left_open(LocalTrade.bt_trades_open_pp, {})
                return dict(final_balance=1000., timeouts=instance.timedout_entry_orders,
                            replacements=instance.replaced_entry_orders, cancellations=instance.canceled_entry_orders,
                            replacement_ids=[item.id for item in replaced.orders],
                            remaining_native_trades=len(LocalTrade.bt_trades_open_pp[PAIR]))

            with ExitStack() as stack:
                for name, value in dict(bt_trades=[], bt_trades_open=[last], bt_trades_open_pp={PAIR: [last]},
                                        bt_total_profit=0., bt_open_open_trade_count=1).items():
                    stack.enter_context(patch.object(LocalTrade, name, value))
                stack.enter_context(patch.object(B.Backtesting, "backtest", driver))
                stack.enter_context(patch.object(B.Backtesting, "_enter_trade", replace))
                if observed:
                    stack.enter_context(observe_backtests(self.path, self.binding))
                return engine.backtest({}, START, END)

        self.assertEqual(exercise(True), exercise(False))
        rows = [json.loads(raw) for raw in self.path.read_bytes().splitlines()]
        final, = [row for row in rows if row.get("phase") == "FINAL"]
        terminations = final["entry_order_terminations"]
        self.assertEqual([row["reason"] for row in terminations], [
            "NATIVE_ENTRY_TIMEOUT", "NATIVE_ENTRY_CANCEL_OR_REPLACE",
            "NATIVE_CANCEL_OPEN_ORDERS", "NATIVE_WINDOW_END_DISCARD"])
        self.assertEqual([row["native_order_id"] for row in terminations], [1, 2, 3, 4])
        self.assertEqual(terminations[1]["replacement_native_order_ids"], [5])
        self.assertEqual((terminations[1]["native_order"]["filled"], terminations[1]["native_order"]["remaining"]),
                         (.5, 1.5))
        self.assertEqual(terminations[-1]["at"], END.isoformat())


if __name__ == "__main__":
    unittest.main()
