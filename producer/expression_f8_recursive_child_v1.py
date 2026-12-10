"""F8 recursive evidence in one isolated research child; never grants admission."""
import hashlib
import json
import re
from pathlib import Path
import pandas as pd
from producer.expression_snapshot_v1 import ClosedPeerSnapshot, _compare, _dates
from producer import expression_f8_recursive_proof_v1 as Proof

MARKER = 'QF_F8_RECURSIVE_V1 '


def _file(path):
    path=Path(path)
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or path.resolve()!=path:
        raise ValueError('f8_child_file_scope')
    return path.read_bytes()


def install(contract):
    """Install solely inside the pinned Freqtrade subprocess."""
    required={'data_root','clock_ms','strategy_path','strategy_sha256','candidate_hash','attempt_id'}
    if type(contract) is not dict or set(contract)!=required:
        raise ValueError('f8_child_contract')
    for key in ('strategy_sha256','candidate_hash','attempt_id'):
        value=contract[key]
        if type(value) is not str or len(value)!=64 or any(c not in '0123456789abcdef' for c in value):
            raise ValueError('f8_child_identity')
    root=Path(contract['data_root'])
    if not root.is_absolute() or root.is_symlink() or not root.is_dir() or root.resolve()!=root:
        raise ValueError('f8_child_data_root')
    raw_strategy=_file(contract['strategy_path'])
    if hashlib.sha256(raw_strategy).hexdigest()!=contract['strategy_sha256']:
        raise ValueError('f8_child_strategy_changed')
    base=root/'expression-b';profile=json.loads(_file(base/'profile'));packet_bytes=_file(base/'packet')
    pit=_file(base/'pit');original=_file(base/'source')
    from producer.expression_b_structural_v1 import fixed_f8
    variant=fixed_f8(original)
    if (not raw_strategy.startswith(variant) or re.fullmatch(
            rb'\n\nclass QFThinNR[0-9a-f]{16}\(QFExpressionPanel\):\n    pass\n',
            raw_strategy[len(variant):]) is None):
        raise ValueError('f8_child_variant_changed')
    pairs,clocks=Proof._pairs_and_clocks(packet_bytes)
    clock=contract['clock_ms']
    if type(clock) is not int or clock not in clocks:raise ValueError('f8_child_clock')
    names={pair:pair.replace('/','_').replace(':','_')+'-1h-futures.json' for pair in pairs}
    snapshot=ClosedPeerSnapshot(profile,packet_bytes,{name:_file(root/'futures'/name) for name in names.values()},pit,original)
    from freqtrade.data.dataprovider import DataProvider
    from freqtrade.configuration.timerange import TimeRange
    from freqtrade.optimize.backtesting import Backtesting
    from freqtrade.optimize.analysis.recursive import RecursiveAnalysis
    underlying=DataProvider.get_pair_dataframe
    def bounded(self,pair,timeframe=None,candle_type=''):
        frame=underlying(self,pair,timeframe,candle_type)
        if pair not in snapshot._original or timeframe not in (None,'1h') or frame.empty:return frame
        dates=_dates(frame);tr=TimeRange.parse_timerange(self._config.get('timerange'))
        if not tr.stopts:raise ValueError('f8_child_end_missing')
        end=pd.Timestamp(tr.stopts,unit='s',tz='UTC')
        if dates[-1]>end:raise ValueError('f8_child_future_row')
        if dates[-1]==end:frame=frame.iloc[:-1].copy();dates=_dates(frame)
        if dates[-1]+pd.Timedelta(hours=1)!=end:raise ValueError('f8_child_stale_peer')
        reference=snapshot._original[pair].set_index('date').reindex(dates)
        _compare(frame,reference,pair)
        if len(dates)>1 and any(dates[i]-dates[i-1]!=pd.Timedelta(hours=1) for i in range(1,len(dates))):
            raise ValueError('f8_child_peer_gap')
        out=frame.copy();out['quote_volume']=reference['quote_volume'].to_numpy();out['count']=reference['count'].to_numpy()
        return out
    DataProvider.get_pair_dataframe=bounded
    old_load=Backtesting.load_bt_data
    def closed_data(self):
        self.pairlists._whitelist=list(pairs)
        data,timerange=old_load(self);tr=TimeRange.parse_timerange(self.config.get('timerange'))
        if not tr.stopts or set(data)!=set(pairs):raise ValueError('f8_child_target_pool')
        end=pd.Timestamp(tr.stopts,unit='s',tz='UTC')
        for pair,frame in data.items():
            dates=_dates(frame)
            if dates[-1]>end:raise ValueError('f8_child_target_future')
            if dates[-1]==end:data[pair]=frame.iloc[:-1].copy();dates=_dates(data[pair])
            if dates[-1]+pd.Timedelta(hours=1)!=end:raise ValueError('f8_child_target_stale')
        return data,timerange
    Backtesting.load_bt_data=closed_data
    old_analyze=RecursiveAnalysis.analyze_indicators
    def typed(row):
        return {'clock_ms':int(pd.Timestamp(row['date']).value//1000000),'score':float(row['panel_score']),
                'eligible':int(row['panel_eligible_count']),'rebalance':bool(row['panel_rebalance']),
                'long':bool(row['panel_long']),'short':bool(row['panel_short'])}
    def observe(self):
        original_pair=self.pair_to_used;parts=self.partial_varHolder_array
        old_analyze(self);original_diff=dict(self.dict_recursive);samples=[]
        try:
            for pair in pairs:
                for part in parts:
                    self.pair_to_used=pair;self.partial_varHolder_array=[part];self.dict_recursive={}
                    old_analyze(self)
                    full=self.full_varHolder.indicators[pair];partial=part.indicators[pair]
                    if full.empty or partial.empty:raise ValueError('f8_child_empty')
                    samples.append({'pair':pair,'startup':part.startup_candle,'base_rows':len(full),
                        'part_rows':len(partial),'base':typed(full.iloc[-1]),'part':typed(partial.iloc[-1]),
                        'official_diff':dict(self.dict_recursive)})
        finally:
            self.pair_to_used=original_pair;self.partial_varHolder_array=parts;self.dict_recursive=original_diff
        trace={'schema':Proof.SCHEMA,'source_sha256':Proof.F8_SHA256,'clock_ms':clock,'samples':samples}
        print(MARKER+json.dumps(trace,sort_keys=True,separators=(',',':'),allow_nan=False),flush=True)
    RecursiveAnalysis.analyze_indicators=observe
