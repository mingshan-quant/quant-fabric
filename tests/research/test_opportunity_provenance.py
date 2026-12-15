from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import hashlib, json, sys, tempfile, unittest
import freqtrade
import pandas as pd
from freqtrade.optimize import backtesting as B
from freqtrade.persistence import LocalTrade, Order
from producer.backtest_observation import observation_engine, observe_backtests, read_observation

PAIR = "ETH/USDT:USDT"
OTHER = "BTC/USDT:USDT"
START = datetime(2025, 2, 1, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)
END = START + 2*HOUR
BINDING = {"source_commit": "a"*40, "strategy_sha256": "b"*64, "input_sha256": "c"*64}
if freqtrade.__version__ == "2026.11":
    # The 2026.11 observer only runs from its frozen source; bind it as test_backtest_observation does.
    _observer = Path(sys.modules[observe_backtests.__module__].__file__).resolve()
    _content = _observer.read_bytes()
    BINDING["backtest_observation"] = {"engine": "2026.11", "path": str(_observer),
        "bytes": len(_content), "sha256": hashlib.sha256(_content).hexdigest()}

def noop(*a, **kw): pass

def sample_row(at, flags):
    row = [None] * (max(B.ENTER_TAG_IDX, B.EXIT_TAG_IDX) + 1)
    row[B.DATE_IDX] = at
    for k in (B.OPEN_IDX, B.HIGH_IDX, B.LOW_IDX, B.CLOSE_IDX):
        row[k] = 100.
    for k, val in zip((B.LONG_IDX,B.ELONG_IDX,B.SHORT_IDX,B.ESHORT_IDX),flags):
        row[k] = val
    return row

def trace(flags, *, members=(PAIR,), detail=False, skew=False, dynamic=True, bypass=False, other=False,
          pending_entry=False, missing_detail_minute=None):
    LocalTrade.reset_trades()
    engine=object.__new__(B.Backtesting)
    engine._can_short=True
    engine._position_stacking=False
    engine.timeframe_td,engine.timeframe_secs=HOUR,3600
    engine.timeframe_detail_td=timedelta(minutes=15) if detail else None
    engine.dynamic_pairlist=dynamic
    engine.available_pairs=[PAIR, OTHER] if other else [PAIR]
    engine.pairlists=NS(whitelist=list(members),refresh_pairlist=noop)
    engine._set_progress_step=engine.check_abort=engine._increment_progress=engine._capture_wallet=noop
    engine._is_backtest_runmode=False  # 2026.11 wallet/pair captures are outside this fixture
    config=dict(stake_currency="USDT",dry_run=True,margin_mode="isolated",trading_mode="futures",dry_run_wallet=1000)
    engine.strategy=NS(config=config,bot_loop_start=noop,ignore_expired_candle=lambda *a:False)
    engine.dataprovider=NS(_set_dataframe_max_index=noop,_set_dataframe_max_date=noop)
    engine.required_startup=0
    engine.strategy.max_open_trades=2
    engine.wallets=NS(update=noop)
    engine.manage_open_orders=lambda *args:False
    engine._try_close_open_order=lambda *args:False
    first=START if skew else START+HOUR
    a=sample_row(first,flags); b=sample_row(first+HOUR,[1,0,0,0] if skew else [0,0,0,0])
    input_data={PAIR:[a,b]}
    if other:
        input_data[OTHER]=[sample_row(START+HOUR,[0,0,0,0]),sample_row(END,[0,0,0,0])]
    engine.detail_data={}
    if detail:
        minutes = [minute for minute in (0, 15, 30, 45) if minute != missing_detail_minute]
        engine.detail_data[PAIR] = pd.DataFrame({
            "date": [START + HOUR + timedelta(minutes=minute) for minute in minutes],
            "open": 100., "high": 101., "low": 99., "close": 100.,
        })
    def drive(instance, processed, start, end):
        rows=instance._get_ohlcv_as_lists(processed)
        for at,pair,row,last,direction in instance.time_pair_generator(start,end,list(rows),rows):
            instance.backtest_loop(row,pair,at,direction,pending_entry and at < end)
        if pending_entry:
            instance.handle_left_open(LocalTrade.bt_trades_open_pp,rows)
        return {"final_balance":1000.}
    def offpath(instance,start,end,pairs,data):
        yield start+HOUR,PAIR,data[PAIR][0],False,"long"
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        stack.enter_context(patch.object(B.Backtesting,"backtest",drive))
        stack.enter_context(patch.object(B.Backtesting,"_get_ohlcv_as_lists",lambda inst,data:data))
        if pending_entry:
            def fixture_entry(instance,pair,row,direction):
                at=row[B.DATE_IDX]
                trade=LocalTrade(id=71,pair=pair,is_open=True,is_short=False,amount=0.,leverage=1.,open_date=at)
                trade.orders=[Order(id=73,order_id="73",ft_order_side="buy",side="buy",ft_pair=pair,
                                    order_type="limit",ft_is_open=True,status="open",amount=2.,filled=0.,
                                    remaining=2.,price=90.,ft_price=90.,order_date=at.replace(tzinfo=None))]
                LocalTrade.add_bt_trade(trade)
                return trade
            stack.enter_context(patch.object(B.Backtesting,"_enter_trade",fixture_entry))
            stack.enter_context(patch.object(B.PairLocks,"is_pair_locked",staticmethod(lambda *a,**kw:False)))
        if bypass: stack.enter_context(patch.object(B.Backtesting,"time_pair_generator",offpath))
        path=Path(folder)/"observations.jsonl"
        with observe_backtests(path,BINDING):
            engine.backtest(input_data,START,END)
        records=[json.loads(line) for line in path.read_text().splitlines()]
        if not detail:
            # Native grid evidence can be sparse when pair is absent.
            read_observation(path,binding=BINDING,initial_capital=1000,final_balance=1000,
                             engine=observation_engine(BINDING))
        return records

class DecisionProvenance(unittest.TestCase):
    def test_record_sdk_parent_before_detail_replacement_and_each_processing_clock(self):
        rows=trace([1,0,0,0],detail=True)
        outcomes=[r for r in rows if r["kind"]=="OUTCOME"]
        self.assertEqual(4,len(outcomes))
        self.assertEqual([f"2025-02-01T01:{m}:00+00:00" for m in ("00","15","30","45")],[r["at"] for r in outcomes])
        self.assertEqual({(START+HOUR).isoformat()},{r["entry_decision_origin"]["parent_at"] for r in outcomes})
        self.assertTrue(all(r["entry_decision_origin"]["direction"]=="long" for r in outcomes))
        self.assertTrue(all(r["entry_events"]==[] and r["new_order_ids"]==[] for r in outcomes))
    def test_misaligned_detail_candle_is_distinct_from_the_processing_clock(self):
        boundary = START + HOUR + timedelta(minutes=15)
        for missing, consumed, verdict in ((15, 30, "MISALIGNED"), (45, 15, "ALIGNED")):
            rows = trace([1, 0, 0, 0], detail=True, missing_detail_minute=missing)
            tick, = [r for r in rows if r["kind"] == "OUTCOME" and r["at"] == boundary.isoformat()]
            with self.subTest(missing=missing):
                self.assertEqual((START + HOUR).isoformat(), tick["entry_decision_origin"]["parent_at"])
                self.assertEqual((START + HOUR + timedelta(minutes=consumed)).isoformat(),
                                 tick["consumed_candle_at"])
                self.assertEqual(verdict, tick["candle_time_alignment"])

    def test_equal_clock_records_select_different_real_parent(self):
        cases=[trace([1,0,0,0],skew=True,dynamic=d) for d in [False, True]]
        first=[next(r for r in rows if r["kind"]=="OUTCOME") for rows in cases]
        self.assertEqual([(START+HOUR).isoformat()]*2,[r["at"] for r in first])
        self.assertEqual([START.isoformat(),(START+HOUR).isoformat()],[r["entry_decision_origin"]["parent_at"] for r in first])
    def test_membership_and_native_undirected_evaluation_stay_distinct(self):
        evaluated=trace([1,1,0,0])
        absent=trace([1,1,0,0],members=())
        self.assertFalse(any(r["kind"]=="OUTCOME" for r in evaluated+absent))
        self.assertEqual([PAIR],[e["pair"] for r in evaluated for e in r.get("entry_evaluations",[])])
        self.assertFalse(any(r.get("entry_evaluations") for r in absent))
        self.assertTrue(any(r.get("entry_pool_members")==[PAIR] for r in evaluated))
        self.assertTrue(any(r.get("entry_pool_members")==[] and r["managed_outside_entry_pool"]==[] for r in absent))
        # A totally empty pair list on the first bar produced no original POINT then.
        # The later/final snapshot is not evidence of the previous unsampled bar.
        self.assertFalse(any(r.get("entry_pool_revision") for r in absent if r.get("at")==(START+HOUR).isoformat()))
    def test_current_pool_and_actual_native_evaluation_on_the_same_signal_time(self):
        source = (START+HOUR).isoformat()
        for members, expected in (((PAIR,OTHER), True), ((OTHER,), False)):
            with self.subTest(members=members):
                rows=trace([1,1,0,0], members=members, other=True)
                target=[r for r in rows if r["kind"]=="SIGNAL" and r["at"]==source and r["pair"]==PAIR]
                self.assertEqual(1,len(target))
                point=next(r for r in rows if r["kind"]=="POINT" and r["at"]==source)
                self.assertEqual(expected,PAIR in point["entry_pool_members"])
                self.assertEqual([],point["managed_outside_entry_pool"])
                decisions=[s for r in rows for s in r.get("entry_evaluations",[]) if s["parent_at"]==source and s["pair"]==PAIR]
                self.assertEqual(int(expected),len(decisions))
                if expected:
                    self.assertIsNone(decisions[0]["direction"])
    def test_native_call_and_window_end_disposition_share_fixture_order_identity(self):
        rows=trace([1,0,0,0],pending_entry=True)
        outcome=next(r for r in rows if r["kind"]=="OUTCOME" and r["entry_events"])
        self.assertEqual((START+HOUR).isoformat(),outcome["entry_decision_origin"]["parent_at"])
        self.assertEqual([{"branch":"ENTRY_CALL_RETURNED","trade_id":71}],outcome["entry_events"])
        self.assertEqual([[71,73]],outcome["new_order_ids"])
        terminal,=[t for r in rows for t in r.get("entry_order_terminations",[])]
        self.assertEqual((PAIR,71,73,"NATIVE_WINDOW_END_DISCARD"),
                         (terminal["pair"],terminal["trade_id"],terminal["native_order_id"],terminal["reason"]))
        self.assertEqual(0.0,terminal["native_order"]["filled"])
    def test_alternate_generator_with_no_native_evaluation_stays_unknown(self):
        rows=trace([1,0,0,0],bypass=True)
        self.assertEqual("UNKNOWN",next(r for r in rows if r["kind"]=="OUTCOME")["entry_decision_origin"])
        self.assertFalse(any(r.get("entry_pool_revision") for r in rows))
