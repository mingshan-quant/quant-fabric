"""Evidence helper for an already loaded isolated expression strategy.

The calling worker must first authenticate its plan and load the strategy via
its pinned loader. This helper neither authenticates the caller nor grants use.
"""
import hashlib
import json
from pathlib import Path


def bind_loaded_strategy(*, strategy, source_path, source_sha256, packet_bytes, packet_sha256):
    source = Path(source_path)
    if (not source.is_absolute() or source.is_symlink() or not source.is_file()
            or source.resolve() != source or type(source_sha256) is not str
            or hashlib.sha256(source.read_bytes()).hexdigest() != source_sha256):
        raise ValueError('startup_source_changed')
    if (type(packet_bytes) is not bytes or type(packet_sha256) is not str
            or hashlib.sha256(packet_bytes).hexdigest() != packet_sha256):
        raise ValueError('startup_packet_changed')
    try:
        packet = json.loads(packet_bytes)
        init_file = Path(type(strategy).__init__.__code__.co_filename)
        spec = strategy.panel_spec
        startup = strategy.startup_candle_count
        warmup = spec.warmup_hours
        expected_pairs = tuple(symbol[:-4] + '/USDT:USDT' for symbol in packet['pool'])
        if (init_file != source or type(startup) is not int or startup < 1
                or type(warmup) is not int or startup != warmup
                or spec.expression != packet['expression']
                or spec.rebalance_hours != packet['period_hours']
                or tuple(spec.pairs) != expected_pairs or len(expected_pairs) != 30
                or len(set(expected_pairs)) != 30):
            raise ValueError('startup_instance_changed')
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError('startup_instance_changed') from exc
    # Re-read after inspecting the instance to detect an ordinary concurrent edit.
    if hashlib.sha256(source.read_bytes()).hexdigest() != source_sha256:
        raise ValueError('startup_source_changed')
    return {'schema': 'qf.expression-startup-binding-research.v1',
            'source_sha256': source_sha256, 'packet_sha256': packet_sha256,
            'startup_hours': startup, 'scope': 'ISOLATED_UNAUTHENTICATED',
            'qualification': 'NOT_GRANTED'}
