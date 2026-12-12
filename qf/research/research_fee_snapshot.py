"""Freeze a validated fee quotation for a new *research* task.

This library schedules no tasks and does not trade.  Its caller supplies the
scope and authorized pairs from an original prepared rule; the existing
execution-commission reader verifies the authenticated transport.
"""
import base64
import hashlib
import json
import re
from decimal import Decimal
from datetime import datetime
from pathlib import Path

import generated_return_replay as replay
import generated_return_package as package
import supply_core as core
from producer import freqai_research


def bridge_current(origin_root, *, scope, producer, authorized_pairs, pairs, at,
                   candidate_fee_stage=True):
    """Read and validate the existing guest projection without modifying it.

    The transport hash is the original authenticated-read evidence, not a
    claim that this function verifies the response signature independently.
    """
    try:
        import fcntl
        root = Path(origin_root)
        if (not root.is_absolute() or root.resolve() != root
                or type(candidate_fee_stage) is not bool
                or type(pairs) is not list or not pairs or len(set(pairs)) != len(pairs)
                or type(authorized_pairs) is not list or not authorized_pairs
                or len(set(authorized_pairs)) != len(authorized_pairs)
                or not set(pairs) <= set(authorized_pairs)
                or not isinstance(at, datetime) or at.tzinfo is None or at.utcoffset() is None):
            raise ValueError('research_quote_input')
        lock_path = root / 'state/.core-pack.lock'
        if lock_path.is_symlink() or lock_path.resolve() != lock_path or not lock_path.is_file():
            raise ValueError('research_quote_lock_unavailable')
        with lock_path.open('rb') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            leaf = 'candidate_execution_commission' if candidate_fee_stage else 'paper_execution_commission'
            path = root / 'state' / leaf / 'CURRENT.json'
            if path.is_symlink() or path.resolve() != path or not path.is_file() or not 0 < path.stat().st_size <= 50000:
                raise ValueError('research_quote_original_missing')
            raw = path.read_bytes()
            transport = package.original_status_read(root, raw, scope, authorized_pairs,
                                                     candidate_fee_stage=candidate_fee_stage)
            _, gaps = replay.checked_quote(raw, scope, producer, pairs, at)
            if gaps:
                return {'state': 'UNKNOWN', 'reason': 'quote_unavailable', 'gaps': gaps}
            rates = {pair: freqai_research._commission_tariff_roles(raw, pair)['taker'] for pair in pairs}
            return {'state': 'QUOTE_BRIDGE', 'source_sha256': hashlib.sha256(raw).hexdigest(),
                    'source_bytes': len(raw), 'source_base64': base64.b64encode(raw).decode('ascii'),
                    'transport_sha256': transport['sha256'], 'authorized_pairs': list(authorized_pairs),
                    'pairs': list(pairs), 'candidate_fee_stage': candidate_fee_stage,
                    'as_of': at.isoformat(), 'base_fee_bps': str(max(rates.values()) * Decimal(10000)),
                    'actual_costs': 'UNKNOWN'}
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError, ImportError):
        return {'state': 'UNKNOWN', 'reason': 'original_quote_unavailable'}


def snapshot(root, raw, *, origin_root, original_ref, scope, producer,
             authorized_pairs, pairs, at, candidate_fee_stage=True):
    """Return a quote binding, or UNKNOWN without changing existing research.

    A valid snapshot is immutable and content addressed.  It is a quotation,
    not fill evidence. ``authorized_pairs`` must come from the original prepared
    rule, not the wider set of rows returned by the endpoint.
    """
    if (type(raw) is not bytes or type(original_ref) is not dict
            or type(original_ref.get('bytes')) is not int
            or original_ref.get('bytes') != len(raw)
            or original_ref.get('sha256') != hashlib.sha256(raw).hexdigest()):
        return {'state': 'UNKNOWN', 'reason': 'original_reference_mismatch'}
    try:
        if (type(pairs) is not list or not pairs or len(set(pairs)) != len(pairs)
                or type(authorized_pairs) is not list or not authorized_pairs
                or len(set(authorized_pairs)) != len(authorized_pairs)
                or not set(pairs) <= set(authorized_pairs)
                or at.tzinfo is None or at.utcoffset() is None):
            raise ValueError('research_quote_input')
        transport = package.original_status_read(Path(origin_root), raw, scope,
                                                 authorized_pairs, candidate_fee_stage=candidate_fee_stage)
        doc, gaps = replay.checked_quote(raw, scope, producer, pairs, at)
        if gaps:
            return {'state': 'UNKNOWN', 'reason': 'quote_unavailable', 'gaps': gaps}
        rates = {pair: freqai_research._commission_tariff_roles(raw, pair)['taker'] for pair in pairs}
        received = {}
        for source in doc['original_sources']:
            symbol = json.loads(base64.b64decode(source['body_base64'], validate=True))['symbol']
            pair = symbol.removesuffix('USDT') + '/USDT:USDT'
            if pair in rates:
                received[pair] = source['received_at']
        maximum = max(rates.values())
        # Historical SDK receiver makes base and double itself; never pre-double.
        result = {'state': 'QUOTE_SNAPSHOT', 'actual_costs': 'UNKNOWN',
                  'source_sha256': original_ref['sha256'], 'source_bytes': len(raw),
                  'transport_sha256': transport['sha256'],
                  'candidate_fee_stage': candidate_fee_stage,
                  'authorized_pairs': list(authorized_pairs),
                  'valid_until': doc['valid_until'], 'as_of': at.isoformat(),
                  'taker_by_pair': {pair: str(value) for pair, value in rates.items()},
                  'received_at_by_pair': received,
                  'base_fee_bps': str(maximum * Decimal(10000)),
                  'double_fee_bps': str(maximum * Decimal(20000)),
                  'single_fee_basis': 'MAX_POOL_TAKER_QUOTE'}
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError):
        return {'state': 'UNKNOWN', 'reason': 'invalid_quote'}
    root = Path(root)
    if not root.is_absolute() or root.resolve() != root:
        raise ValueError('research_quote_snapshot_root')
    directory = root / 'research_fee_quotes'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or directory.resolve() != directory:
        raise ValueError('research_quote_snapshot_directory')
    destination = directory / (original_ref['sha256'] + '.json')
    core.exclusive(destination, raw, single_link=True)
    result['source_path'] = str(destination)
    return result


def bind_task(root, task_sha256, quote, *, at, origin_root=None, expected_binding_sha256=None):
    """Freeze one quotation for one immutable task, or recover the original.

    The task's creator must bind the returned record to its own original
    registration transaction.  This function itself does not register work.
    """
    root = Path(root)
    if (not root.is_absolute() or root.resolve() != root or type(task_sha256) is not str
            or not isinstance(at, datetime) or at.tzinfo is None or at.utcoffset() is None
            or re.fullmatch('[a-f0-9]{64}', task_sha256) is None):
        raise ValueError('research_fee_task_identity')
    directory = root / 'research_fee_tasks'
    path = directory / (task_sha256 + '.json')

    def verify(binding):
        if (type(binding) is not dict or binding.get('task_sha256') != task_sha256
                or type(binding.get('quote')) is not dict
                or binding['quote'].get('state') != 'QUOTE_SNAPSHOT'):
            raise ValueError('research_fee_task_binding_changed')
        original = binding['quote']
        if type(original.get('candidate_fee_stage')) is not bool:
            raise ValueError('research_fee_task_origin_stage')
        source = Path(original['source_path'])
        if (source.is_symlink() or source.resolve() != source or not source.is_file()
                or source.parent != root / 'research_fee_quotes'
                or source.name != original['source_sha256'] + '.json'
                or hashlib.sha256(source.read_bytes()).hexdigest() != original['source_sha256']):
            raise ValueError('research_fee_task_original_changed')
        raw = source.read_bytes()
        try:
            doc = freqai_research._commission_document(raw)
            scope = {key: doc[key] for key in ('account_scope', 'reader_source_commit')}
            rates = original['taker_by_pair']
            pairs = list(rates)
            authorized = original['authorized_pairs']
            if (type(authorized) is not list or not authorized or len(set(authorized)) != len(authorized)
                    or not set(pairs) <= set(authorized)):
                raise ValueError('research_fee_task_scope_changed')
            created = datetime.fromisoformat(original['as_of'])
            _, gaps = replay.checked_quote(raw, scope, doc['producer_id'], pairs, created)
            expected = {pair: str(freqai_research._commission_tariff_roles(raw, pair)['taker'])
                        for pair in pairs}
            received = {}
            for ref in doc['original_sources']:
                row = json.loads(base64.b64decode(ref['body_base64'], validate=True))
                pair = row['symbol'].removesuffix('USDT') + '/USDT:USDT'
                if pair in expected:
                    received[pair] = ref['received_at']
            maximum = max(Decimal(value) for value in expected.values())
            if (gaps or rates != expected or received != original['received_at_by_pair']
                    or original['source_bytes'] != len(raw) or original['valid_until'] != doc['valid_until']
                    or original['base_fee_bps'] != str(maximum * Decimal(10000))
                    or original['double_fee_bps'] != str(maximum * Decimal(20000))
                    or original['single_fee_basis'] != 'MAX_POOL_TAKER_QUOTE'
                    or original['actual_costs'] != 'UNKNOWN'):
                raise ValueError('research_fee_task_projection_changed')
        except (KeyError, TypeError, AttributeError, OverflowError) as error:
            raise ValueError('research_fee_task_projection_changed') from error
        return binding

    if path.exists() or path.is_symlink():
        if path.is_symlink() or path.resolve() != path:
            raise ValueError('research_fee_task_binding_alias')
        saved = path.read_bytes()
        if (type(expected_binding_sha256) is not str
                or hashlib.sha256(saved).hexdigest() != expected_binding_sha256):
            raise ValueError('research_fee_task_original_pin_required')
        value = verify(json.loads(saved))
        return dict(value, binding_sha256=expected_binding_sha256)
    if type(quote) is not dict or quote.get('state') != 'QUOTE_SNAPSHOT':
        return {'state': 'UNKNOWN', 'reason': 'quote_unavailable'}
    binding = verify({'task_sha256': task_sha256, 'quote': quote})
    created = datetime.fromisoformat(quote['as_of'])
    expires = freqai_research._commission_utc(quote['valid_until'])
    if at < created or at >= expires:
        return {'state': 'UNKNOWN', 'reason': 'quote_not_valid_for_new_task'}
    try:
        if origin_root is None:
            raise ValueError('research_fee_origin_required')
        raw = Path(quote['source_path']).read_bytes()
        document = freqai_research._commission_document(raw)
        scope = {key: document[key] for key in ('account_scope', 'reader_source_commit')}
        original = package.original_status_read(Path(origin_root), raw, scope,
                                                quote['authorized_pairs'],
                                                candidate_fee_stage=quote['candidate_fee_stage'])
        if original['sha256'] != quote['transport_sha256']:
            raise ValueError('research_fee_transport_changed')
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        return {'state': 'UNKNOWN', 'reason': 'original_authorization_unavailable'}
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or directory.resolve() != directory:
        raise ValueError('research_fee_task_directory')
    core.exclusive(path, core.canonical(binding), single_link=True)
    return dict(binding, binding_sha256=hashlib.sha256(core.canonical(binding)).hexdigest())
