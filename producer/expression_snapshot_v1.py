"""Research-only closed peer snapshots; no writer, order, or admission authority.

A caller must supply the real strategy callback's target frame and execution clock.
The supplied profile is only hash-bound; its scientific authority remains unverified.
"""
import gzip
import hashlib
import io
import json
import numpy as np
import pandas as pd
from producer import expression_inputs_v1 as Inputs


class SnapshotError(ValueError):
    pass


def _dates(frame):
    if not isinstance(frame, pd.DataFrame) or 'date' not in frame or frame.empty:
        raise SnapshotError('snapshot_frame_missing')
    idx = pd.DatetimeIndex(frame['date'])
    if idx.tz is None or idx.hasnans or idx.has_duplicates or not idx.is_monotonic_increasing:
        raise SnapshotError('snapshot_clock_invalid')
    return idx.tz_convert('UTC')


def _compare(actual, expected, label):
    for col in ('open','high','low','close','volume'):
        if col not in actual or col not in expected:
            raise SnapshotError('snapshot_column_missing:' + label + ':' + col)
        try:
            left=actual[col].to_numpy(dtype=float);right=expected[col].to_numpy(dtype=float)
        except (TypeError,ValueError,OverflowError) as error:
            raise SnapshotError('snapshot_numeric_invalid:' + label + ':' + col) from error
        if not np.isfinite(left).all() or not np.isfinite(right).all() or not np.array_equal(left.view(np.uint64),right.view(np.uint64)):
            raise SnapshotError('snapshot_original_mismatch:' + label + ':' + col)


class ClosedPeerSnapshot:
    """Immutable source bytes; each call reconstructs 30 peers at one explicit clock."""
    def __init__(self, profile, packet_bytes, futures_bytes, pit_gzip, original_strategy):
        if type(profile) is not dict or type(profile.get('profile_id')) is not str:
            raise SnapshotError('snapshot_profile_invalid')
        body={k:v for k,v in profile.items() if k!='profile_id'}
        encoded=json.dumps(body,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        required={'schema','engine','pins','pit_lineage_sha256','settlement_events_sha256','source_relation',
                  'state','manifest_authority','input_fingerprint_authority','settlement_authority',
                  'variant_semantics','original_writer','diagnostic_receipts','economic_qualification','profile_id'}
        pin_keys={'manifest','packet','pit','original_source','variant_source','variant_suffix',
                  'settlement_index','execution_config'}
        if (set(profile)!=required or hashlib.sha256(encoded).hexdigest()!=profile['profile_id']
                or profile.get('schema')!='qf.expression-profile-inputs.v1' or profile.get('engine')!='2026.11'
                or type(profile.get('pins')) is not dict or set(profile['pins'])!=pin_keys
                or profile.get('state')!='PREPARED_UNREGISTERED'
                or profile.get('original_writer')!='NOT_CONNECTED'
                or profile.get('diagnostic_receipts')!='NOT_EXECUTED'
                or profile.get('economic_qualification')!='NOT_GRANTED'):
            raise SnapshotError('snapshot_profile_invalid')
        pins=profile['pins']
        relation=profile['source_relation']
        if (type(relation) is not dict or relation.get('original_sha256')!=pins['original_source']
                or relation.get('variant_sha256')!=pins['variant_source']
                or relation.get('suffix_sha256')!=pins['variant_suffix']):
            raise SnapshotError('snapshot_profile_source_mismatch')
        Inputs.validate(packet_bytes,futures_bytes,pit_gzip,original_strategy,
                        packet_sha256=pins['packet'],pit_sha256=pins['pit'],
                        strategy_sha256=pins['original_source'])
        packet=Inputs._json(packet_bytes)
        pit=Inputs._json(gzip.decompress(pit_gzip))
        self._original={}
        for symbol in packet['pool']:
            pair=symbol[:-4]+'/USDT:USDT';name=pair.replace('/','_').replace(':','_')+'-1h-futures.json'
            raw=futures_bytes[name]
            frame=pd.read_json(io.BytesIO(raw),orient='values')
            frame.columns=['date','open','high','low','close','volume']
            frame['date']=pd.to_datetime(frame['date'],unit='ms',utc=True).dt.as_unit('ms')
            rows=pit['pairs'][pair]
            frame['quote_volume']=[r[6] for r in rows];frame['count']=[r[7] for r in rows]
            self._original[pair]=frame
        self.profile_id=profile['profile_id']
        self._pins=dict(pins)

    def snapshot(self, provider, *, target_pair, target_frame, decision_ms):
        if target_pair not in self._original or not callable(getattr(provider,'get_pair_dataframe',None)):
            raise SnapshotError('snapshot_target_or_provider_invalid')
        if type(decision_ms) is not int or decision_ms < 0 or decision_ms % 3600000:
            raise SnapshotError('snapshot_decision_invalid')
        dates=_dates(target_frame)
        if any(int(x.value//1000000) != int(dates[0].value//1000000)+i*3600000 for i,x in enumerate(dates)):
            raise SnapshotError('snapshot_target_gap')
        if int(dates[-1].value//1000000)+3600000 != decision_ms:
            raise SnapshotError('snapshot_target_not_closed')
        original=self._original[target_pair].set_index('date').reindex(dates)
        _compare(target_frame,original,'target')
        out={}
        for pair, frozen in self._original.items():
            received=provider.get_pair_dataframe(pair=pair,timeframe='1h',candle_type='')
            received_dates=_dates(received)
            # A provider may expose later rows; never pass them to the strategy.
            cutoff=pd.Timestamp(decision_ms,unit='ms',tz='UTC')
            visible=received.loc[received_dates < cutoff].copy()
            visible_dates=_dates(visible)
            aligned=visible.set_index(visible_dates).reindex(dates)
            original_aligned=frozen.set_index('date').reindex(dates)
            _compare(aligned,original_aligned,pair)
            quote=original_aligned['quote_volume'].to_numpy(dtype=float)
            count=original_aligned['count'].to_numpy(dtype=float)
            if (not np.isfinite(quote).all() or not np.isfinite(count).all()
                    or np.any(quote<0) or np.any(count<0) or np.any(count!=np.floor(count))
                    or np.any((count==0)&(quote>0))):
                raise SnapshotError('snapshot_activity_invalid:' + pair)
            aligned=aligned[['open','high','low','close','volume']].copy()
            aligned['date']=dates;aligned['quote_volume']=quote;aligned['count']=count
            out[pair]=aligned.reset_index(drop=True)
        return out


class BoundPeerProvider:
    """Serve a caller-supplied peer map without fallback to live data.

    This constructor does not authenticate the map. The caller must use a
    separately verified snapshot. An optional analyzed provider is constrained
    to one target/clock and a caller-supplied reference; that reference is not authenticated.
    Order APIs are absent; runner integration must be separately reviewed.
    """
    def __init__(self, frames, *, analyzed_provider=None, target_pair=None, decision_ms=None, reference_analyzed=None):
        if type(frames) is not dict or len(frames)!=30:
            raise SnapshotError('snapshot_provider_pool_invalid')
        self._frames={pair:frame.copy(deep=True) for pair,frame in frames.items()}
        self._analyzed_provider=analyzed_provider
        self._target_pair=target_pair
        self._decision_ms=decision_ms
        if analyzed_provider is not None:
            if (target_pair not in self._frames or type(decision_ms) is not int
                    or decision_ms < 0 or decision_ms % 3600000
                    or not callable(getattr(analyzed_provider,'get_analyzed_dataframe',None))):
                raise SnapshotError('snapshot_analyzed_binding_invalid')
            dates=_dates(self._frames[target_pair])
            if int(dates[-1].value//1000000)+3600000 != decision_ms:
                raise SnapshotError('snapshot_analyzed_clock_invalid')
            reference_dates=_dates(reference_analyzed)
            if not reference_dates.equals(dates):
                raise SnapshotError('snapshot_reference_clock_invalid')
            _compare(reference_analyzed,self._frames[target_pair],'reference')
            self._check_signals(reference_analyzed,reference_dates)
            self._reference=reference_analyzed.copy(deep=True)

    def get_pair_dataframe(self, pair, timeframe=None, candle_type=''):
        if pair not in self._frames or timeframe not in (None,'1h') or candle_type not in ('','futures'):
            raise SnapshotError('snapshot_provider_request_invalid')
        return self._frames[pair].copy(deep=True)

    @staticmethod
    def _check_signals(frame, dates):
        needed=('enter_long','enter_short','panel_execution_ms')
        if any(k not in frame for k in needed):
            raise SnapshotError('snapshot_analyzed_fields_missing')
        for idx, date in enumerate(dates):
            row=frame.iloc[idx];timestamp=int(date.value//1000000)
            if (row['panel_execution_ms'] != timestamp+3600000
                    or row['enter_long'] not in (0,1) or row['enter_short'] not in (0,1)):
                raise SnapshotError('snapshot_analyzed_signal_invalid')

    def get_analyzed_dataframe(self, pair, timeframe):
        if (self._analyzed_provider is None or pair != self._target_pair or timeframe != '1h'):
            raise SnapshotError('snapshot_analyzed_request_invalid')
        frame, updated = self._analyzed_provider.get_analyzed_dataframe(pair=pair, timeframe=timeframe)
        dates=_dates(frame)
        latest=self._decision_ms-3600000
        if any(int(d.value//1000000)>latest for d in dates):
            raise SnapshotError('snapshot_analyzed_clock_invalid')
        earliest=_dates(self._frames[pair])[0]
        frame=frame.loc[dates>=earliest].copy()
        dates=_dates(frame)
        millis=[int(d.value//1000000) for d in dates]
        if millis[-1]!=latest:
            raise SnapshotError('snapshot_analyzed_clock_invalid')
        frozen=self._frames[pair].set_index('date').reindex(dates)
        _compare(frame,frozen,'analyzed')
        self._check_signals(frame,dates)
        reference=self._reference.set_index('date').reindex(dates)
        for col in ('enter_long','enter_short','panel_execution_ms'):
            if not np.array_equal(frame[col].to_numpy(),reference[col].to_numpy()):
                raise SnapshotError('snapshot_analyzed_signal_changed:' + col)
        return frame.copy(deep=True),updated
