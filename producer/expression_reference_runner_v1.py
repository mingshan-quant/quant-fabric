"""Isolated, fixed-original-B signal recomputation; never an order or a live runner.

This deliberately permits only the already measured B source/config bytes. It
must not be used for C or treated as a trusted clock, report, or qualification.
"""
import hashlib
import sys
import threading
import types
import pandas as pd
from producer import expression_inputs_v1 as Inputs
from producer.expression_snapshot_v1 import BoundPeerProvider, ClosedPeerSnapshot

# These identify one already frozen research input, not an extensible allowlist.
ORIGINAL_B_SHA256='e5e2beccf926be08c3cde09ed1b0f332ee36f6ab0113727212c85709f1754c78'
ORIGINAL_CONFIG_SHA256='e0e366439e25000fcef6987af1a254722621495594f77c2b46f1f546f0e6fe28'
_CORE_MODULE='_qf_expression_f2d9661a9e0be0d6'
_MODULE_LOCK=threading.RLock()
_ABSENT=object()


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


class FrozenOriginalConfirmation:
    """Recompute fixed B signals locally, then compare the original cache.

    The caller still controls provider, frame and clock; this is not a security
    boundary or evidence of independent real-world time, causality, or C identity.
    """
    def __init__(self, snapshotter, source_bytes, config_bytes, *, on_error=None):
        if (type(snapshotter) is not ClosedPeerSnapshot or type(source_bytes) is not bytes
                or type(config_bytes) is not bytes or _sha(source_bytes)!=ORIGINAL_B_SHA256
                or _sha(config_bytes)!=ORIGINAL_CONFIG_SHA256
                or snapshotter._pins.get('original_source')!=ORIGINAL_B_SHA256
                or snapshotter._pins.get('execution_config')!=ORIGINAL_CONFIG_SHA256
                or (on_error is not None and not callable(on_error))):
            raise ValueError('reference_original_identity_changed')
        config=Inputs._json(config_bytes)
        if (type(config) is not dict or config.get('dry_run') is not True
                or config.get('timeframe')!='1h' or type(config.get('exchange')) is not dict
                or config['exchange'].get('pair_whitelist')!=list(snapshotter._original)):
            raise ValueError('reference_original_configuration_changed')
        self._snapshotter=snapshotter;self._source=source_bytes;self._config=config;self._on_error=on_error

    def confirm(self, provider, *, target_pair, target_frame, decision_ms, current_time,
                order_type, amount, rate, time_in_force, entry_tag, side):
        """Return False on mismatch; this method only calls research strategy functions."""
        try:
            if side not in ('long','short') or type(decision_ms) is not int:
                return False
            timestamp=pd.Timestamp(current_time)
            if timestamp.tz is None or int(timestamp.value//1000000)!=decision_ms:
                return False
            frames=self._snapshotter.snapshot(provider,target_pair=target_pair,
                                               target_frame=target_frame,decision_ms=decision_ms)
            # The bytes were checked against the fixed public source above; do
            # not extend this to a caller-provided source or unreviewed variant.
            with _MODULE_LOCK:
                prior=sys.modules.get(_CORE_MODULE,_ABSENT)
                try:
                    module=types.ModuleType('_qf_frozen_b_reference')
                    exec(compile(self._source,'<qf-frozen-b-reference>','exec'),module.__dict__)
                    strategy=module.QFExpressionPanel(dict(self._config))
                    strategy.dp=BoundPeerProvider(frames)
                    clean=frames[target_pair][['date','open','high','low','close','volume']].copy()
                    reference=strategy.populate_indicators(clean,{'pair':target_pair})
                    reference=strategy.populate_entry_trend(reference,{'pair':target_pair})
                    reference=strategy.populate_exit_trend(reference,{'pair':target_pair})
                    strategy.dp=BoundPeerProvider(frames,analyzed_provider=provider,target_pair=target_pair,
                                                   decision_ms=decision_ms,reference_analyzed=reference)
                    return strategy.confirm_trade_entry(target_pair,order_type,amount,rate,time_in_force,
                                                        current_time,entry_tag,side) is True
                finally:
                    if prior is _ABSENT:
                        sys.modules.pop(_CORE_MODULE,None)
                    else:
                        sys.modules[_CORE_MODULE]=prior
        except Exception as error:
            if self._on_error is not None:
                try:self._on_error(type(error).__name__)
                except Exception:pass
            return False
