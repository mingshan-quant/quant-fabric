"""Frozen UTC-hour study through real SDK callbacks/loop and original queue."""
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'tools'), str(ROOT/'core/producer'), str(ROOT/'producer')]
import build_research_queue as Q
import continuing_plan as C

BTC, ETH = 'BTC/USDT:USDT', 'ETH/USDT:USDT'


def profile(direction):
    return json.loads((ROOT/'producer/research_profiles'/('utc_hour_'+direction+'.json')).read_text())


def subject(direction):
    cfg = profile(direction)
    _, name, fast, slow, roi, stop = cfg['coordinates'][0]
    row = dict(param_id=name, ema_fast=fast, ema_slow=slow, minimal_roi=roi, stoploss=stop)
    namespace = {}
    exec(C.research_strategy(row, 'UtcHour', cfg), namespace)
    return namespace['QFThinUtcHour']({})


class UtcHourResearch(unittest.TestCase):
    def frame(self, negative=False):
        dates = pd.date_range('2025-01-01', periods=240, freq='h', tz='UTC')
        frame = pd.DataFrame(dict(date=dates, open=100., volume=1.))
        # For signal t=200 (08:00), historical 09:00->10:00 returns.
        for day in range(1,8):
            frame.loc[202-24*day,'open'] = 99. if negative else 101.
        return frame

    def signals(self, frame, direction='follow'):
        instance=subject(direction)
        return instance.populate_entry_trend(instance.populate_indicators(frame.copy(),{'pair':BTC}),{})

    def test_actual_target_hour_is_next_open_not_current_or_two_hours_early(self):
        for negative in (False,True):
            frame=self.frame(negative); out=self.signals(frame)
            side='short' if negative else 'long'
            self.assertEqual(out.loc[200,'enter_'+side],1)
            self.assertEqual(out.loc[199,['enter_long','enter_short']].sum(),0)
            # Only the required 09->10 UTC historical edges matter.
            altered=frame.copy(); altered.loc[200-24,'open']=1e9
            self.assertEqual(self.signals(altered).loc[200,'enter_'+side],1)
            target_edge=frame.copy(); target_edge.loc[202-24,'open']=100.
            target_edge.loc[202-48,'open']=110. if negative else 90.
            self.assertEqual(self.signals(target_edge).loc[200,'enter_'+side],0)

    def test_missing_timestamp_zero_volume_nonfinite_and_seven_samples(self):
        frame=self.frame()
        for mode in ('missing_start','missing_end','zero_volume','nonfinite','nonpositive','off_hour'):
            changed=frame.copy()
            if mode=='missing_start':changed=changed.drop(index=201-24)
            elif mode=='missing_end':changed=changed.drop(index=202-24)
            elif mode=='zero_volume':changed.loc[201-24,'volume']=0.
            elif mode=='nonfinite':changed.loc[202-24,'open']=float('inf')
            elif mode=='nonpositive':changed.loc[201-24,'open']=0.
            else:changed.loc[201-24,'date']+=timedelta(minutes=1)
            with self.subTest(mode=mode):
                self.assertEqual(self.signals(changed).loc[200,['enter_long','enter_short']].sum(),0)
        # Unrelated holes do not shift the time keys or fabricate adjacent returns.
        changed=frame.drop(index=100)
        self.assertEqual(self.signals(changed).loc[200,'enter_long'],1)
        self.assertEqual(self.signals(frame.iloc[34:]).loc[200,['enter_long','enter_short']].sum(),0)

    def test_append_future_changes_never_change_prefix_and_arms_only_swap(self):
        frame=self.frame(); prefix=self.signals(frame.iloc[:201])
        frame.loc[201:,'open']=1e9
        after=self.signals(frame)
        columns=['utc_hour_positive','utc_hour_negative','enter_long','enter_short']
        pd.testing.assert_frame_equal(prefix[columns],after.iloc[:201][columns])
        follow=self.signals(self.frame()); fade=self.signals(self.frame(),'fade')
        pd.testing.assert_series_equal(follow.enter_long,fade.enter_short,check_names=False)
        pd.testing.assert_series_equal(follow.enter_short,fade.enter_long,check_names=False)

    def test_exact_eight_profiles_unchanged_and_invalid_configuration_refused(self):
        original=json.loads(Q.build(ROOT/'producer/research_profiles',with_mark_price_deviation=True))
        raw=Q.build(ROOT/'producer/research_profiles',with_utc_hour=True); new=json.loads(raw)
        self.assertEqual(new['profiles'][:8],original['profiles'])
        self.assertEqual(len(new['profiles']),10); self.assertLessEqual(len(raw),32768)
        hashes=[]
        for entry in new['profiles']:
            cfg=entry['value']; _,name,fast,slow,roi,stop=cfg['coordinates'][0]
            source=C.research_strategy(dict(param_id=name,ema_fast=fast,ema_slow=slow,
                minimal_roi=roi,stoploss=stop),'Frozen',cfg)
            hashes.append(C.H.mechanism_semantic_hash(source))
        self.assertEqual(len(set(hashes)),10)
        for key,value in (('lookback_days',True),('lookback_days',11),('entry_return',float('nan')),
                          ('holding_hours',0),('holding_hours',2),('arm','BEST_HOUR')):
            invalid=profile('follow'); invalid['utc_hour_seasonality'][key]=value
            with self.subTest(key=key,value=value),self.assertRaisesRegex(ValueError,'utc_hour_seasonality'):
                C.research_configuration(invalid)

    def test_real_sdk_entry_and_exit_are_one_hour_apart_after_signal_close(self):
        import freqtrade.optimize.backtesting as B
        for direction in ('follow','fade'):
            instance=subject(direction); pair=BTC; live={pair:[]};opened=[];closed=[]
            engine=SimpleNamespace(_position_stacking=False,wallets=SimpleNamespace(update=lambda:None),
                manage_open_orders=lambda *a:False,trade_slot_available=lambda n:True,
                _try_close_open_order=lambda *a:False)
            def enter(pair,row,side):
                short=side=='short'
                trade=SimpleNamespace(is_short=short,entry_side='sell' if short else 'buy',
                    exit_side='buy' if short else 'sell',has_open_position=True,
                    open_date_utc=row[B.DATE_IDX],select_order=lambda *a,**kw:None)
                live[pair].append(trade);opened.append(trade);return trade
            def exit_trade(trade,row,at):
                if instance.custom_exit(pair,trade,at,100.,0.):
                    closed.append(at);live[pair].remove(trade)
            engine._enter_trade=enter;engine._check_trade_exit=exit_trade
            bars=self.signals(self.frame(),direction)
            with patch.object(B,'LocalTrade',SimpleNamespace(bt_trades_open_pp=live,bt_open_open_trade_count=0)), \
                 patch.object(B.PairLocks,'is_pair_locked',return_value=False):
                for _,bar in bars.iloc[200:203].iterrows():
                    row=[None]*(B.DATE_IDX+1);row[B.DATE_IDX]=bar.date.to_pydatetime()+timedelta(hours=1)
                    side='long' if bar.enter_long else 'short' if bar.enter_short else None
                    B.Backtesting.backtest_loop(engine,tuple(row),pair,row[B.DATE_IDX],side,True)
            self.assertEqual(len(opened),1)
            self.assertEqual(opened[0].open_date_utc,bars.loc[201,'date'].to_pydatetime())
            self.assertEqual(opened[0].is_short,direction=='fade')
            self.assertEqual(closed,[opened[0].open_date_utc+timedelta(hours=1)])
            self.assertEqual(live[pair],[])


if __name__=='__main__':unittest.main()
