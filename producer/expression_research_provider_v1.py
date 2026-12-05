"""Instance-local bounded PIT mapping for research; no native writer or order APIs.

The caller-supplied cutoff and upstream provider are not authenticated by this
module.  Never treat this adapter as runner admission or a diagnostic receipt.
"""
import numpy as np
import pandas as pd
from producer.expression_snapshot_v1 import ClosedPeerSnapshot, SnapshotError, _compare, _dates


class ProviderError(ValueError):
    pass


class ClosedResearchProvider:
    """Project verified PIT activity onto exactly the provider's closed rows."""
    def __init__(self, snapshot, upstream, decision_ms):
        if (type(snapshot) is not ClosedPeerSnapshot or not callable(getattr(upstream,'get_pair_dataframe',None))
                or type(decision_ms) is not int or decision_ms < 0 or decision_ms % 3600000):
            raise ProviderError('research_provider_context_invalid')
        self._original={pair:frame.copy(deep=True) for pair,frame in snapshot._original.items()}
        self._upstream=upstream
        self._cutoff=pd.Timestamp(decision_ms,unit='ms',tz='UTC')

    def get_pair_dataframe(self, pair, timeframe=None, candle_type=''):
        if pair not in self._original or timeframe != '1h' or candle_type not in ('','futures'):
            raise ProviderError('research_provider_request_invalid')
        try:
            frame=self._upstream.get_pair_dataframe(pair=pair,timeframe=timeframe,candle_type=candle_type)
            dates=_dates(frame)
            if dates[-1] >= self._cutoff:
                raise ProviderError('research_provider_future_row')
            if len(dates)>1 and any((dates[i]-dates[i-1])!=pd.Timedelta(hours=1) for i in range(1,len(dates))):
                raise ProviderError('research_provider_gap')
            if dates[-1] + pd.Timedelta(hours=1) != self._cutoff:
                raise ProviderError('research_provider_stale')
            original=self._original[pair].set_index('date').reindex(dates)
            _compare(frame,original,pair)
            count=original['count'].to_numpy(dtype=float);quote=original['quote_volume'].to_numpy(dtype=float)
            if (not np.isfinite(count).all() or not np.isfinite(quote).all() or np.any(count<0)
                    or np.any(count!=np.floor(count)) or np.any(quote<0) or np.any((count==0)&(quote>0))):
                raise ProviderError('research_provider_activity_invalid')
            out=frame[['date','open','high','low','close','volume']].copy(deep=True)
            out['count']=count;out['quote_volume']=quote
            return out
        except SnapshotError as exc:
            raise ProviderError('research_provider_source_invalid:'+str(exc)) from exc


class FixedBResearchProvider(ClosedResearchProvider):
    """Fixed B's measured 192-hour warmup; not a general runner admission."""
    def __init__(self, snapshot, upstream, decision_ms, source_bytes):
        import hashlib
        from producer import expression_reference_runner_v1 as Reference
        if (type(snapshot) is not ClosedPeerSnapshot or type(source_bytes) is not bytes
                or hashlib.sha256(source_bytes).hexdigest()!=Reference.ORIGINAL_B_SHA256
                or snapshot._pins.get('original_source')!=Reference.ORIGINAL_B_SHA256):
            raise ProviderError('research_provider_fixed_b_source_invalid')
        super().__init__(snapshot,upstream,decision_ms)

    def get_pair_dataframe(self, pair, timeframe=None, candle_type=''):
        result=super().get_pair_dataframe(pair,timeframe,candle_type)
        if len(result)<192:
            raise ProviderError('research_provider_fixed_b_insufficient_history')
        return result
