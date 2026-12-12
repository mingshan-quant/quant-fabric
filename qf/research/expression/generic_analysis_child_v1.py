"""Full-pool Freqtrade analysis adapter; experimental, never grants trading."""
import hashlib
import json
from pathlib import Path

_DECODER=None

def panel_provider(packet, data_root, binding, events):
    """Expose only the already validated raw events before a closed signal clock."""
    import pandas as pd
    from bisect import bisect_left

    lo, hi = packet['data_start_ms'], packet['data_end_ms']
    hour = 3600000
    pairs = {symbol[:-4]+'/USDT:USDT' for symbol in packet['pool']}
    if (binding.get('data_root') != data_root or set(binding['pairs']) != pairs
            or set(events) != pairs or not lo < hi or lo % hour or hi % hour):
        raise ValueError('generic_funding_identity')
    values = {}
    for pair, source in binding['pairs'].items():
        if (source.get('time_resolution_contract') != 'EXACT_MS_V1'
                or source.get('start_ms') != lo or source.get('end_ms') != hi
                or source.get('archive_parent', {}).get('index', {}).get('sha256')
                != packet['exact_funding_index_sha256']):
            raise ValueError('generic_funding_coverage')
        rows = tuple(events[pair])
        times = tuple(row[0] for row in rows)
        if not rows or times != tuple(sorted(times)) or not lo <= times[0] <= times[-1] < hi:
            raise ValueError('generic_funding_events')
        values[pair] = times, rows
    index = pd.date_range(pd.Timestamp(lo, unit='ms', tz='UTC'), periods=(hi-lo)//hour, freq='h')

    def before(pair, until_ms):
        if (pair not in values or type(until_ms) is not int
                or not lo < until_ms <= hi or until_ms % hour):
            raise ValueError('generic_funding_cutoff')
        times, rows = values[pair]
        return {'events': rows[:bisect_left(times, until_ms)],
                'known': pd.Series(True, index=index[:(until_ms-lo)//hour], dtype=bool)}
    return before


def pinned(path,digest):
    p=Path(path)
    if not p.is_absolute() or p.is_symlink() or p.resolve()!=p or not p.is_file():
        raise ValueError('generic_analysis_source_changed')
    raw=p.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('generic_analysis_source_changed')
    return raw


def bound_panel(packet, contract):
    """Rebuild the same raw clock from pinned files, without changing the runner."""
    from types import ModuleType
    import sys

    pins = contract.get('funding_pins')
    if type(pins) is not dict or set(pins) != {'clock', 'lineage', 'manifest', 'binding'}:
        raise ValueError('generic_funding_pins')
    root = Path(contract['source_root']) / 'producer'
    data = Path(contract['data_root'])
    raw = pinned(data / 'MANIFEST.json', pins['manifest'])
    # By first query the runner has loaded the pinned lineage reader for fees.
    lineage = sys.modules.get('producer.funding_source_lineage_v1')
    helper = root / 'funding_source_lineage_v1.py'
    if getattr(lineage, '__file__', None) != str(helper):
        raise ValueError('generic_funding_lineage')
    pinned(helper, pins['lineage'])
    path = root / 'research_funding_clock.py'
    model = ModuleType('_qf_panel_clock')
    model.__file__ = str(path)
    exec(compile(pinned(path, pins['clock']), str(path), 'exec'), model.__dict__)
    pairs = [symbol[:-4] + '/USDT:USDT' for symbol in packet['pool']]
    binding = model.make_binding(data, json.loads(raw), pairs, manifest_bytes=raw)
    encoded = json.dumps(binding, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                         allow_nan=False).encode()
    if hashlib.sha256(encoded).hexdigest() != pins['binding']:
        raise ValueError('generic_funding_binding')
    events = model.load_events(binding, manifest_bytes=raw)
    return panel_provider(packet, contract['data_root'], binding, events)


def install(contract):
    global _DECODER
    import pandas as pd
    from producer.expression_snapshot_v1 import _dates, _compare
    keys={'data_root','packet_path','packet_sha256','strategy_path','strategy_sha256','candidate_hash','attempt_id','mode','timerange'}
    activity_keys={'activity_path','activity_sha256','original_futures_dir'}
    v4_keys={'v4_startup','receipt_path','receipt_sha256','source_root','package_sha256'}
    if (type(contract) is not dict or (set(contract)-v4_keys-{'forward','funding_pins'}) not in (keys,keys|{'clock_ms'},keys|activity_keys,keys|activity_keys|{'clock_ms'})
            or ('forward' in contract and not v4_keys<=set(contract))
            or (bool(set(contract)&v4_keys) and not v4_keys<=set(contract))
            or contract['mode'] not in ('lookahead-analysis','recursive-analysis')):
        raise ValueError('generic_analysis_contract')
    clock=contract.get('clock_ms')
    if clock is not None and (contract['mode']!='recursive-analysis' or type(clock)is not int or clock%3600000):
        raise ValueError('generic_analysis_clock')
    packet=json.loads(pinned(contract['packet_path'],contract['packet_sha256']))
    strategy_bytes=pinned(contract['strategy_path'],contract['strategy_sha256'])
    if v4_keys<=set(contract):
        from producer.expression_startup_identity_research_v1 import bind_loaded_strategy
        from freqtrade.resolvers import StrategyResolver
        receipt=pinned(contract['receipt_path'],contract['receipt_sha256'])
        proposal=contract['v4_startup']
        forward=contract.get('forward')
        if 'forward' in contract and (type(forward) is not dict or set(forward)!={
                'finite_source_path','finite_source_sha256','strategy_class','terminal_target_sha256','analysis_plan_id'}):
            raise ValueError('generic_forward_startup_contract')
        if (type(proposal)is not dict or type(proposal.get('strategy_startup'))is not int
                or proposal.get('base_hours')!=proposal['strategy_startup']
                or type(proposal.get('requested')) is not list or not proposal['requested']
                or any(type(n) is not int or n < proposal['strategy_startup'] for n in proposal['requested'])):
            raise ValueError('generic_v4_startup_contract')
        original_load=StrategyResolver.load_strategy
        def guarded_load(config):
            strategy=original_load(config)
            effective=None
            if contract['mode']=='recursive-analysis' and 'startup_candle_count' in config:
                effective=config['startup_candle_count']
                if type(effective) is not int or effective not in set(proposal['requested'])|{proposal['strategy_startup']}:
                    raise ValueError('generic_v4_startup_changed')
            binding=dict(strategy=strategy,source_path=contract['strategy_path'],
                source_sha256=contract['strategy_sha256'],packet_bytes=pinned(contract['packet_path'],contract['packet_sha256']),
                packet_sha256=contract['packet_sha256'],receipt_bytes=receipt,effective_startup=effective)
            marker='QF_V4_STARTUP_BINDING_V1 '
            if forward is None:
                evidence=bind_loaded_strategy(**binding)
            else:
                from producer.expression_startup_identity_research_v1 import bind_loaded_forward_strategy

                if (type(strategy).__name__!=forward['strategy_class'] or config.get('dry_run') is not True):
                    raise ValueError('generic_forward_startup_changed')
                ancestor=pinned(forward['finite_source_path'],forward['finite_source_sha256'])
                evidence=bind_loaded_forward_strategy(**binding,finite_source_bytes=ancestor,
                    finite_source_sha256=forward['finite_source_sha256'])
                evidence.update(terminal_target_sha256=forward['terminal_target_sha256'],
                                analysis_plan_id=forward['analysis_plan_id'])
                marker='QF_FORWARD_STARTUP_BINDING_V1 '
            if evidence['startup_hours']!=proposal['strategy_startup']:
                raise ValueError('generic_v4_startup_changed')
            print(marker+json.dumps(dict(evidence,attempt_id=contract['attempt_id'],
                candidate_hash=contract['candidate_hash']),sort_keys=True,separators=(',',':')),flush=True)
            return strategy
        StrategyResolver.load_strategy=staticmethod(guarded_load)
    from producer.backtest_observation import precise_sdk_json_candles
    _DECODER=precise_sdk_json_candles();_DECODER.__enter__()
    pairs=[s[:-4]+'/USDT:USDT' for s in packet['pool']]
    if len(pairs)!=30 or len(set(pairs))!=30:raise ValueError('generic_analysis_pool')
    root=Path(contract['data_root']);references={};original_bytes={}
    for pair in pairs:
        name=pair.replace('/','_').replace(':','_')+'-1h-futures.json';pin=packet['path_members'][name]
        raw=pinned(str(root/'futures'/name),pin['sha256'])
        if len(raw)!=pin['bytes']:raise ValueError('generic_analysis_original_changed')
        frame=pd.DataFrame(json.loads(raw),columns=['timestamp','open','high','low','close','volume'])
        frame['date']=pd.to_datetime(frame.pop('timestamp'),unit='ms',utc=True);references[pair]=frame.set_index('date')
        if 'activity_path' in contract:
            original_bytes[name]=pinned(str(Path(contract['original_futures_dir'])/name),pin['sha256'])
    activity=None
    if 'activity_path' in contract:
        from producer.expression_generic_activity_v1 import GenericActivity
        activity_raw=pinned(contract['activity_path'],contract['activity_sha256'])
        packet_raw=pinned(contract['packet_path'],contract['packet_sha256'])
        activity=GenericActivity(packet_raw,original_bytes,activity_raw,strategy_bytes,
            packet_sha256=contract['packet_sha256'],pit_sha256=contract['activity_sha256'],
            strategy_sha256=contract['strategy_sha256'])
    from freqtrade.data.dataprovider import DataProvider
    from freqtrade.configuration.timerange import TimeRange
    needs_funding = v4_keys <= set(contract) and 'funding_rate_last' in packet.get('expression', '')
    if needs_funding != ('funding_pins' in contract):
        raise ValueError('generic_funding_pins')
    if needs_funding:
        before = None
        def signal_events(self, *, pair, until_ms):
            nonlocal before
            stop = TimeRange.parse_timerange(self._config.get('timerange')).stopts
            if not stop or type(until_ms) is not int or until_ms > stop * 1000:
                raise ValueError('generic_funding_future')
            if before is None:
                before = bound_panel(packet, contract)
            return before(pair, until_ms)
        DataProvider.get_qf_panel_funding = signal_events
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
        if activity is not None:frame=activity.augment(pair,frame,closed_before_ms=int(end.value//1000000))
        return frame
    DataProvider.get_pair_dataframe=bounded
    if activity is not None:
        from freqtrade.optimize.backtesting import Backtesting
        prior_load=Backtesting.load_bt_data
        def activity_data(self):
            data,timerange=prior_load(self)
            interval=TimeRange.parse_timerange(self.config.get('timerange'))
            if not interval.stopts:raise ValueError('generic_analysis_end_missing')
            end=pd.Timestamp(interval.stopts,unit='s',tz='UTC')
            for pair,frame in data.items():
                if pair not in references or frame.empty:continue
                dates=_dates(frame)
                if dates[-1]>end:raise ValueError('generic_analysis_future_row')
                if dates[-1]==end:frame=frame.iloc[:-1].copy()
                data[pair]=activity.augment(pair,frame,closed_before_ms=int(end.value//1000000))
            return data,timerange
        Backtesting.load_bt_data=activity_data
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
        from copy import deepcopy
        from freqtrade.data.history import get_timerange

        original = LookaheadAnalysis.prepare_data
        original_get_result = LookaheadAnalysis.get_result
        entry_endpoint = None

        def get_result(backtesting, processed):
            if entry_endpoint is None:
                return original_get_result(backtesting, processed)
            first, last = get_timerange(processed)
            # Only the engine's end clock moves. The source rows have already
            # been clipped and the strategy never receives an endpoint price.
            if (set(processed) != set(pairs)
                    or last + pd.Timedelta(hours=1) != entry_endpoint
                    or any(frame.empty or _dates(frame)[-1] != last
                           for frame in processed.values())):
                raise ValueError('generic_lookahead_entry_boundary_unbound')
            print('QF_LOOKAHEAD_ENTRY_CLOCK_V1 ' + json.dumps({
                'signal_rows_end': last.isoformat(),
                'execution_end': entry_endpoint.isoformat(),
                'pairs': len(processed),
            }, sort_keys=True), flush=True)
            return backtesting.backtest(processed=deepcopy(processed),
                                        start_date=first, end_date=entry_endpoint)

        def prepare(self, holder, selected):
            nonlocal entry_endpoint
            if len(selected) != 1:
                return original(self, holder, selected)
            prior_endpoint = entry_endpoint
            if activity is not None and any(holder is row for row in self.entry_varHolders):
                entry_endpoint = holder.to_dt
            try:
                original(self, holder, pairs)
                rows = holder.result['results']
                if 'pair' not in rows:
                    raise ValueError('generic_analysis_pair_missing')
                holder.result['results'] = rows.loc[rows['pair'] == selected[0]].copy()
            finally:
                entry_endpoint = prior_endpoint

        LookaheadAnalysis.get_result = staticmethod(get_result)
        LookaheadAnalysis.prepare_data = prepare
        old=LookaheadAnalysisSubFunctions.calculate_config_overrides
        def economics(config):
            saved={k:config.get(k) for k in ('stake_amount','dry_run_wallet','available_capital','max_open_trades','fee')}
            updated=old(config)
            for key,value in saved.items():
                if value is not None:updated[key]=value
            return updated
        LookaheadAnalysisSubFunctions.calculate_config_overrides=staticmethod(economics)
