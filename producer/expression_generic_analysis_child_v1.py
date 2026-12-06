"""Full-pool Freqtrade analysis adapter; experimental, never grants trading."""
import hashlib
import json
from pathlib import Path

_DECODER=None

def install(contract):
    global _DECODER
    import pandas as pd
    from producer.expression_snapshot_v1 import _dates, _compare
    keys={'data_root','packet_path','packet_sha256','strategy_path','strategy_sha256','candidate_hash','attempt_id','mode','timerange'}
    if (type(contract) is not dict or set(contract) not in (keys,keys|{'clock_ms'})
            or contract['mode'] not in ('lookahead-analysis','recursive-analysis')):
        raise ValueError('generic_analysis_contract')
    clock=contract.get('clock_ms')
    if clock is not None and (contract['mode']!='recursive-analysis' or type(clock)is not int or clock%3600000):
        raise ValueError('generic_analysis_clock')
    def pinned(path,digest):
        p=Path(path)
        if not p.is_absolute() or p.is_symlink() or p.resolve()!=p or not p.is_file():
            raise ValueError('generic_analysis_source_changed')
        raw=p.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('generic_analysis_source_changed')
        return raw
    packet=json.loads(pinned(contract['packet_path'],contract['packet_sha256']))
    pinned(contract['strategy_path'],contract['strategy_sha256'])
    from producer.backtest_observation import precise_sdk_json_candles
    _DECODER=precise_sdk_json_candles();_DECODER.__enter__()
    pairs=[s[:-4]+'/USDT:USDT' for s in packet['pool']]
    if len(pairs)!=30 or len(set(pairs))!=30:raise ValueError('generic_analysis_pool')
    root=Path(contract['data_root']);references={}
    for pair in pairs:
        name=pair.replace('/','_').replace(':','_')+'-1h-futures.json';pin=packet['path_members'][name]
        raw=pinned(str(root/'futures'/name),pin['sha256'])
        if len(raw)!=pin['bytes']:raise ValueError('generic_analysis_original_changed')
        frame=pd.DataFrame(json.loads(raw),columns=['timestamp','open','high','low','close','volume'])
        frame['date']=pd.to_datetime(frame.pop('timestamp'),unit='ms',utc=True);references[pair]=frame.set_index('date')
    from freqtrade.data.dataprovider import DataProvider
    from freqtrade.configuration.timerange import TimeRange
    previous=DataProvider.get_pair_dataframe
    def bounded(self,pair,timeframe=None,candle_type=''):
        frame=previous(self,pair,timeframe,candle_type)
        if pair not in references or timeframe not in (None,'1h') or frame.empty:return frame
        dates=_dates(frame);interval=TimeRange.parse_timerange(self._config.get('timerange'))
        if not interval.stopts:raise ValueError('generic_analysis_end_missing')
        end=pd.Timestamp(interval.stopts,unit='s',tz='UTC')
        if dates[-1]>end:raise ValueError('generic_analysis_future_row')
        if dates[-1]==end:frame=frame.iloc[:-1].copy();dates=_dates(frame)
        _compare(frame,references[pair].reindex(dates),pair)
        if len(dates)>1 and any(dates[i]-dates[i-1]!=pd.Timedelta(hours=1) for i in range(1,len(dates))):
            raise ValueError('generic_analysis_peer_gap')
        return frame
    DataProvider.get_pair_dataframe=bounded
    if clock is not None:
        from freqtrade.optimize.backtesting import Backtesting
        from freqtrade.optimize.analysis.recursive import RecursiveAnalysis
        old_load=Backtesting.load_bt_data
        def closed_data(self):
            self.pairlists._whitelist=list(pairs);data,timerange=old_load(self)
            interval=TimeRange.parse_timerange(self.config.get('timerange'))
            if not interval.stopts or set(data)!=set(pairs):raise ValueError('generic_recursive_pool')
            end=pd.Timestamp(interval.stopts,unit='s',tz='UTC')
            for pair,frame in data.items():
                dates=_dates(frame)
                if dates[-1]>end:raise ValueError('generic_recursive_future')
                if dates[-1]==end:data[pair]=frame.iloc[:-1].copy();dates=_dates(data[pair])
                if dates[-1]+pd.Timedelta(hours=1)!=end:raise ValueError('generic_recursive_stale')
            return data,timerange
        Backtesting.load_bt_data=closed_data
        prior=RecursiveAnalysis.analyze_indicators
        def typed(row):
            return {'clock_ms':int(pd.Timestamp(row['date']).value//1000000),'score':float(row['panel_score']),
                'eligible':int(row['panel_eligible_count']),'rebalance':bool(row['panel_rebalance']),
                'long':bool(row['panel_long']),'short':bool(row['panel_short'])}
        def observe(self):
            original_pair=self.pair_to_used;parts=self.partial_varHolder_array;prior(self);original_diff=dict(self.dict_recursive);samples=[]
            try:
                for pair in pairs:
                    for part in parts:
                        self.pair_to_used=pair;self.partial_varHolder_array=[part];self.dict_recursive={};prior(self)
                        full=self.full_varHolder.indicators[pair];partial=part.indicators[pair]
                        if full.empty or partial.empty:raise ValueError('generic_recursive_empty')
                        samples.append({'pair':pair,'startup':part.startup_candle,'base_rows':len(full),'part_rows':len(partial),
                            'base':typed(full.iloc[-1]),'part':typed(partial.iloc[-1]),'official_diff':dict(self.dict_recursive)})
            finally:
                self.pair_to_used=original_pair;self.partial_varHolder_array=parts;self.dict_recursive=original_diff
            print('QF_GENERIC_RECURSIVE_V1 '+json.dumps({'packet_sha256':contract['packet_sha256'],'clock_ms':clock,
                'samples':samples},sort_keys=True,separators=(',',':'),allow_nan=False),flush=True)
        RecursiveAnalysis.analyze_indicators=observe
        return
    if contract['mode']=='lookahead-analysis':
        from freqtrade.optimize.analysis.lookahead import LookaheadAnalysis
        from freqtrade.optimize.analysis.lookahead_helpers import LookaheadAnalysisSubFunctions
        original=LookaheadAnalysis.prepare_data
        def prepare(self,holder,selected):
            if len(selected)==1:
                original(self,holder,pairs);rows=holder.result['results']
                if 'pair' not in rows:raise ValueError('generic_analysis_pair_missing')
                holder.result['results']=rows.loc[rows['pair']==selected[0]].copy()
            else:original(self,holder,selected)
        LookaheadAnalysis.prepare_data=prepare
        old=LookaheadAnalysisSubFunctions.calculate_config_overrides
        def economics(config):
            saved={k:config.get(k) for k in ('stake_amount','dry_run_wallet','available_capital','max_open_trades','fee')}
            updated=old(config)
            for key,value in saved.items():
                if value is not None:updated[key]=value
            return updated
        LookaheadAnalysisSubFunctions.calculate_config_overrides=staticmethod(economics)
