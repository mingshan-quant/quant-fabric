"""Pinned isolated F8 diagnostic adapter; no execution or qualification authority."""
import hashlib,json,re,sys
from pathlib import Path
import pandas as pd
from producer.expression_snapshot_v1 import ClosedPeerSnapshot, _compare, _dates
from producer import expression_f8_recursive_proof_v1 as Proof


def _file(path):
    path=Path(path)
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or path.resolve()!=path:
        raise ValueError('f8_analysis_file_scope')
    return path.read_bytes()


def install(contract):
    required={'data_root','strategy_path','strategy_sha256','candidate_hash','attempt_id','mode','timerange'}
    if type(contract) is not dict or set(contract)!=required or contract['mode'] not in ('lookahead-analysis','recursive-analysis'):
        raise ValueError('f8_analysis_contract')
    for key in ('strategy_sha256','candidate_hash','attempt_id'):
        value=contract[key]
        if type(value) is not str or re.fullmatch('[0-9a-f]{64}',value) is None:raise ValueError('f8_analysis_identity')
    if len(sys.argv)<2 or sys.argv[1]!=contract['mode']:raise ValueError('f8_analysis_mode')
    root=Path(contract['data_root'])
    if not root.is_absolute() or root.is_symlink() or not root.is_dir() or root.resolve()!=root:raise ValueError('f8_analysis_root')
    raw=_file(contract['strategy_path'])
    if hashlib.sha256(raw).hexdigest()!=contract['strategy_sha256']:raise ValueError('f8_analysis_strategy_changed')
    base=root/'expression-b';profile=json.loads(_file(base/'profile'));packet=_file(base/'packet');pit=_file(base/'pit');original=_file(base/'source')
    from producer.expression_b_structural_v1 import fixed_f8
    variant=fixed_f8(original)
    if (not raw.startswith(variant) or re.fullmatch(rb'\n\nclass QFThinNR[0-9a-f]{16}\(QFExpressionPanel\):\n    pass\n',raw[len(variant):]) is None):
        raise ValueError('f8_analysis_variant_changed')
    pairs,_=Proof._pairs_and_clocks(packet);names={p:p.replace('/','_').replace(':','_')+'-1h-futures.json' for p in pairs}
    snapshot=ClosedPeerSnapshot(profile,packet,{name:_file(root/'futures'/name) for name in names.values()},pit,original)
    from freqtrade.data.dataprovider import DataProvider
    from freqtrade.configuration.timerange import TimeRange
    underlying=DataProvider.get_pair_dataframe
    def bounded(self,pair,timeframe=None,candle_type=''):
        frame=underlying(self,pair,timeframe,candle_type)
        if pair not in snapshot._original or timeframe not in (None,'1h') or frame.empty:return frame
        dates=_dates(frame);tr=TimeRange.parse_timerange(self._config.get('timerange'))
        if not tr.stopts:raise ValueError('f8_analysis_end_missing')
        end=pd.Timestamp(tr.stopts,unit='s',tz='UTC')
        if dates[-1]>end:raise ValueError('f8_analysis_future_row')
        if dates[-1]==end:frame=frame.iloc[:-1].copy();dates=_dates(frame)
        reference=snapshot._original[pair].set_index('date').reindex(dates);_compare(frame,reference,pair)
        if len(dates)>1 and any(dates[i]-dates[i-1]!=pd.Timedelta(hours=1) for i in range(1,len(dates))):raise ValueError('f8_analysis_peer_gap')
        out=frame.copy();out['quote_volume']=reference['quote_volume'].to_numpy();out['count']=reference['count'].to_numpy();return out
    DataProvider.get_pair_dataframe=bounded
    if contract['mode']=='lookahead-analysis':
        from freqtrade.optimize.analysis.lookahead import LookaheadAnalysis
        from freqtrade.optimize.analysis.lookahead_helpers import LookaheadAnalysisSubFunctions
        old=LookaheadAnalysis.prepare_data
        def prepare(self,varholder,selected):
            if len(selected)==1 and len(pairs)>1:
                old(self,varholder,pairs);rows=varholder.result['results']
                if 'pair' not in rows:raise ValueError('f8_analysis_result_pair_missing')
                varholder.result['results']=rows.loc[rows['pair']==selected[0]].copy()
            else:old(self,varholder,selected)
        LookaheadAnalysis.prepare_data=prepare
        override=LookaheadAnalysisSubFunctions.calculate_config_overrides
        def economics(config):
            saved={k:config.get(k) for k in ('stake_amount','dry_run_wallet','available_capital','max_open_trades','fee')}
            updated=override(config)
            for key,value in saved.items():
                if value is not None:updated[key]=value
            return updated
        LookaheadAnalysisSubFunctions.calculate_config_overrides=staticmethod(economics)
    else:
        from freqtrade.optimize.backtesting import Backtesting
        old_load=Backtesting.load_bt_data
        def closed_data(self):
            self.pairlists._whitelist=list(pairs);data,timerange=old_load(self);tr=TimeRange.parse_timerange(self.config.get('timerange'))
            if not tr.stopts or set(data)!=set(pairs):raise ValueError('f8_analysis_target_pool')
            end=pd.Timestamp(tr.stopts,unit='s',tz='UTC')
            for pair,frame in data.items():
                dates=_dates(frame)
                if dates[-1]>end:raise ValueError('f8_analysis_target_future')
                if dates[-1]==end:data[pair]=frame.iloc[:-1].copy()
            return data,timerange
        Backtesting.load_bt_data=closed_data
