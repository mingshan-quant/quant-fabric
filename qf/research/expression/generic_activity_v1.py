"""Isolated activity-column projection from pinned original panel bytes.

This does not register a job, authenticate archives, or authorize trading.
"""
import gzip
import io

from producer import expression_inputs_v1 as Inputs


class GenericActivity:
    """Expose only validated peer rows strictly before an explicit closed clock."""
    def __init__(self, packet_bytes, futures_bytes, pit_gzip, strategy_bytes, *,
                 packet_sha256, pit_sha256, strategy_sha256):
        self.evidence = Inputs.validate(packet_bytes, futures_bytes, pit_gzip, strategy_bytes,
            packet_sha256=packet_sha256, pit_sha256=pit_sha256, strategy_sha256=strategy_sha256)
        packet=Inputs._json(packet_bytes)
        with gzip.GzipFile(fileobj=io.BytesIO(pit_gzip)) as stream:
            panel=Inputs._json(stream.read(32000001))
        self._frames={}
        import pandas as pd
        for pair, rows in panel['pairs'].items():
            frame=pd.DataFrame(rows,columns=['timestamp','open','high','low','close','volume','quote_volume','count'])
            frame['date']=pd.to_datetime(frame.pop('timestamp'),unit='ms',utc=True)
            self._frames[pair]=frame.set_index('date')
        self._start=packet['data_start_ms'];self._end=packet['data_end_ms']

    def augment(self, pair, frame, *, closed_before_ms):
        import numpy as np
        import pandas as pd
        from producer.expression_snapshot_v1 import _dates, _compare
        if pair not in self._frames or type(closed_before_ms)is not int or closed_before_ms%3600000:
            raise ValueError('generic_activity_identity_or_clock')
        if not self._start < closed_before_ms <= self._end:
            raise ValueError('generic_activity_clock_outside_original')
        dates=_dates(frame)
        if (any(int(d.value//1000000)>=closed_before_ms for d in dates)
                or any(dates[i]-dates[i-1]!=pd.Timedelta(hours=1) for i in range(1,len(dates)))):
            raise ValueError('generic_activity_future_or_gap')
        source=self._frames[pair].reindex(dates)
        _compare(frame,source,pair)
        quote=source['quote_volume'].to_numpy(dtype=float);count=source['count'].to_numpy(dtype=float)
        if not np.isfinite(quote).all() or not np.isfinite(count).all():
            raise ValueError('generic_activity_missing')
        result=frame.copy();result['quote_volume']=quote;result['count']=count
        return result
