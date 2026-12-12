"""Evidence helper for an already loaded isolated expression strategy.

The calling worker must first authenticate its plan and load the strategy via
its pinned loader. This helper neither authenticates the caller nor grants use.
"""
import hashlib
import json
from pathlib import Path


def bind_loaded_strategy(*, strategy, source_path, source_sha256, packet_bytes, packet_sha256, receipt_bytes, effective_startup=None):
    return _bind(strategy=strategy, source_path=source_path, source_sha256=source_sha256,
                 packet_bytes=packet_bytes, packet_sha256=packet_sha256, receipt_bytes=receipt_bytes,
                 effective_startup=effective_startup, forward=None)


def bind_loaded_forward_strategy(*, strategy, source_path, source_sha256, packet_bytes,
                                 packet_sha256, receipt_bytes, finite_source_bytes,
                                 finite_source_sha256, effective_startup=None):
    """Bind the exact forward class derived from the authenticated finite plan."""
    from producer.expression_renderer_research_v1 import render_forward_from_finite

    forward = render_forward_from_finite(finite_source_bytes, finite_source_sha256)
    if forward['source_sha256'] != source_sha256:
        raise ValueError('startup_forward_source_changed')
    return _bind(strategy=strategy, source_path=source_path, source_sha256=source_sha256,
                 packet_bytes=packet_bytes, packet_sha256=packet_sha256, receipt_bytes=receipt_bytes,
                 effective_startup=effective_startup, forward=forward)


def _bind(*, strategy, source_path, source_sha256, packet_bytes, packet_sha256,
          receipt_bytes, effective_startup, forward):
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
        if type(receipt_bytes) is not bytes or hashlib.sha256(receipt_bytes).hexdigest() != packet['coarse_original_receipt']:
            raise ValueError('startup_receipt_changed')
        receipt = json.loads(receipt_bytes)
        selected = [r for r in receipt['output']['rows'] if r.get('id') == packet['question_id']]
        if len(selected) != 1 or packet['question_id'] not in receipt['effective_ids']:
            raise ValueError('startup_selection_changed')
        chosen = selected[0]
        points = packet['rebalance_points']
        if (not points or chosen['expr'] != packet['expression']
                or chosen['rebalance'] != packet['period_hours']
                or chosen['quantile'] != receipt['spec']['params']['quantile']):
            raise ValueError('startup_selection_changed')
        strategy_type = type(strategy)
        init_file = Path(strategy_type.__init__.__code__.co_filename)
        spec = strategy.panel_spec
        startup = strategy.startup_candle_count
        warmup = spec.warmup_hours
        expected_pairs = tuple(symbol[:-4] + '/USDT:USDT' for symbol in packet['pool'])
        packet_last = points[-1]['executable_open_ms']
        expected_last = packet_last
        if forward is not None:
            exit_method = strategy_type.__dict__.get('populate_exit_trend')
            if (strategy_type.__name__ != forward['strategy_class']
                    or exit_method is None or Path(exit_method.__code__.co_filename) != source
                    or type(warmup) is not int or warmup < 1
                    or (effective_startup is not None and effective_startup < warmup)
                    or packet_last != forward['finite_last_execution_ms']):
                raise ValueError('startup_instance_changed')
            expected_last = None
        if (init_file != source or type(startup) is not int or startup < 1
                or type(warmup) is not int or (startup != warmup if effective_startup is None else
                    type(effective_startup) is not int or startup != effective_startup)
                or spec.expression != packet['expression']
                or spec.rebalance_hours != packet['period_hours']
                or spec.quantile != chosen['quantile']
                or spec.min_n != receipt['spec']['min_n']
                or spec.first_execution_ms != points[0]['executable_open_ms']
                or spec.last_execution_ms != expected_last
                or tuple(spec.pairs) != expected_pairs or len(expected_pairs) != 30
                or len(set(expected_pairs)) != 30):
            raise ValueError('startup_instance_changed')
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError('startup_instance_changed') from exc
    # Re-read after inspecting the instance to detect an ordinary concurrent edit.
    if hashlib.sha256(source.read_bytes()).hexdigest() != source_sha256:
        raise ValueError('startup_source_changed')
    binding = {'schema': 'qf.expression-startup-binding-research.v1',
            'source_sha256': source_sha256, 'packet_sha256': packet_sha256,
            'receipt_sha256': packet['coarse_original_receipt'],
            'startup_hours': warmup, 'scope': 'ISOLATED_UNAUTHENTICATED',
            'qualification': 'NOT_GRANTED'}
    if forward is not None:
        binding.update(schema='qf.expression-forward-startup-binding-research.v1',
                       finite_source_sha256=forward['finite_source_sha256'],
                       finite_last_execution_ms=forward['finite_last_execution_ms'],
                       strategy_class=forward['strategy_class'])
    return binding
