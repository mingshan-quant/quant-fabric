"""Staged callable only. Main must coordinate the guard's production bookkeeping.

No CLI, credential access, retries, recovery probes, arbitrary URLs, or orders.
The caller supplies the actual existing guard module after reviewing its scope.
"""
import time

URLS = {
    'spot': 'https://api.binance.com/api/v3/time',
    'usdm': 'https://fapi.binance.com/fapi/v1/time',
    'spot_testnet': 'https://testnet.binance.vision/api/v3/time',
    'usdm_testnet': 'https://demo-fapi.binance.com/fapi/v1/time',
}


def clock_bounds(server_ms, start_ms, end_ms, elapsed_ms, recv_window_ms=5000):
    if end_ms < start_ms or elapsed_ms < 0 or abs((end_ms - start_ms) - elapsed_ms) > 100:
        return {'sample_valid': False, 'reason': 'LOCAL_CLOCK_JUMP_OR_INVALID_SAMPLE'}
    low, high = server_ms - end_ms, server_ms - start_ms
    return {'sample_valid': True, 'rtt_ms': elapsed_ms,
            'server_minus_local_midpoint_ms': (low + high) / 2,
            'server_minus_local_bounds_ms': [low, high],
            'clock_only_recv_window_candidate': -low + 250 < 1000 and high + 250 <= recv_window_ms,
            'recv_window_ms': recv_window_ms, 'margin_ms': 250,
            'signed_auth_proven': False, 'whitelist_proven': False, 'trade_permission_granted': False}


def probe_once(product, guard, *, coordination_reference, verify_identity):
    if not coordination_reference or product not in URLS:
        raise ValueError('main coordination reference and explicit product required')
    identity = verify_identity()
    if identity != {'hostname': 'cloud-hub-01', 'region-id': 'cn-hongkong',
                    'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'eipv4': '47.239.19.85'}:
        raise ValueError('target identity conflict')
    started = time.time_ns() / 1_000_000
    monotonic = time.monotonic_ns() / 1_000_000
    try:
        value = guard.fetch_json(URLS[product], producer='root_ascent_execution_preparedness_clock',
                                 timeout=5, weight=1, min_interval_seconds=60)
    except Exception as exc:
        return {'product': product, 'status': 'DEFERRED_OR_FAILED_NO_RETRY',
                'error_type': type(exc).__name__, 'http_status': getattr(exc, 'status', None),
                'retry_at_ms': getattr(exc, 'retry_at_ms', None),
                'request_attempts_max': 1, 'signed_auth_proven': False}
    ended = time.time_ns() / 1_000_000
    elapsed = time.monotonic_ns() / 1_000_000 - monotonic
    server_ms = value.get('serverTime') if isinstance(value, dict) else None
    if not isinstance(server_ms, int) or isinstance(server_ms, bool):
        return {'product': product, 'status': 'INVALID_TIME_RESPONSE'}
    result = clock_bounds(server_ms, started, ended, elapsed)
    result.update({'product': product, 'url': URLS[product], 'observed_epoch_ms': ended,
                   'server_time_ms': server_ms, 'request_attempts_max': 1,
                   'guard_bookkeeping_mutation': True,
                   'sample_max_age_ms': 60000})
    return result
