"""Bounded normal-run source capture and pure Worker/Hub native recomputation.

Hub callers must independently authenticate the task, claim, archive receipt and
command window. Hashes here bind bytes; they do not authenticate those authorities.
"""
from datetime import datetime
from decimal import Decimal
import hashlib
import io
import json
import math
from pathlib import Path
import re
import stat
import zipfile

from qf_native_execution_contract import check_execution
from qf_research_cashflow import load_export_bytes, _unique_object, _invalid_constant

SCHEMA = 'native_execution_conformance_v1'
CAPABILITY = 'freqtrade_native_execution_conformance_v1123_108'
ARCHIVE_TYPE = 'freqtrade_native_execution_sources'
CAPSULE_SCHEMA = 'native_execution_source_capsule_v1'
ARCHIVE_LIMIT = 32 * 1024 * 1024
META_LIMIT = 1024 * 1024
AUDIT_LIMIT = 256 * 1024
CAPSULE_LIMIT = 36 * 1024 * 1024
PART_LIMITS = {'stats.json': ARCHIVE_LIMIT, 'export_metadata.json': META_LIMIT,
               'strategy.py': META_LIMIT, 'runtime_audit.json': AUDIT_LIMIT}
AUDIT_KEYS = {'schema_version', 'status', 'installed_at', 'bundle_path', 'bundle_sha256',
    'contract_sha256', 'contract_hash_algorithm', 'semantic_class', 'historical_truth',
    'network_mode', 'exchange_id', 'required_symbols', 'raw_exchange_info_sha256',
    'ccxt_version', 'freqtrade_version', 'freqtrade_static_leverage_tiers_sha256',
    'execution_assumption_sha256', 'network_block'}


class SourceError(ValueError):
    pass


def need(condition, code):
    if not condition:
        raise SourceError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def json_object(raw):
    try:
        value = json.loads(raw, parse_float=Decimal, object_pairs_hook=_unique_object,
                           parse_constant=_invalid_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise SourceError('native_source_json_invalid') from None
    need(isinstance(value, dict), 'native_source_object_required')
    return value


def read_bounded(path, limit, role):
    path = Path(path)
    try:
        for part in (path, *path.parents):
            need(not part.is_symlink() and not (hasattr(part, 'is_junction') and part.is_junction()),
                 role + '_link_forbidden')
        before = path.stat()
        need(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= limit, role + '_byte_limit')
        with path.open('rb') as handle:
            raw = handle.read(limit + 1)
        after = path.stat()
        need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
             (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) and
             len(raw) == before.st_size, role + '_changed_during_read')
        return raw
    except FileNotFoundError:
        raise SourceError(role + '_missing') from None
    except OSError:
        raise SourceError(role + '_read_failed') from None


def archive_parts(raw, basename, strategy):
    need(isinstance(raw, bytes) and 0 < len(raw) <= ARCHIVE_LIMIT, 'native_archive_byte_limit')
    need(isinstance(basename, str) and re.fullmatch('[A-Za-z0-9_.-]{1,200}\\.zip', basename),
         'native_archive_basename')
    need(isinstance(strategy, str) and re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,127}', strategy),
         'native_strategy_identifier')
    stem = basename[:-4]
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            need(0 < len(infos) <= 128 and len({item.filename for item in infos}) == len(infos),
                 'native_archive_members')
            need(all('/' not in item.filename and '\\' not in item.filename and ':' not in item.filename
                     and not stat.S_ISLNK(item.external_attr >> 16) for item in infos),
                 'native_archive_member_path')
            candidates = [item.filename for item in infos if item.filename.endswith('.json')
                          and not item.filename.endswith(('_config.json', '.meta.json'))]
            need(candidates == [stem + '.json'], 'native_archive_stats_member')
            output = []
            for name, limit in ((stem + '.json', ARCHIVE_LIMIT),
                                (stem + '_' + strategy + '.py', META_LIMIT)):
                info = archive.getinfo(name)
                need(0 < info.file_size <= limit, 'native_archive_member_byte_limit')
                with archive.open(info) as handle:
                    value = handle.read(limit + 1)
                need(len(value) == info.file_size, 'native_archive_member_size')
                output.append(value)
            return output
    except (zipfile.BadZipFile, KeyError, OSError, RuntimeError, NotImplementedError):
        raise SourceError('native_archive_invalid') from None


def capture_export_sources(result_file, run_dir, strategy):
    path, run = Path(result_file), Path(run_dir)
    need(path.parent.resolve() == run.resolve(), 'native_archive_not_current_run_directory')
    raw = read_bounded(path, ARCHIVE_LIMIT, 'native_archive')
    stats, embedded = archive_parts(raw, path.name, strategy)
    metadata = read_bounded(path.with_suffix('.meta.json'), META_LIMIT, 'native_export_metadata')
    return dict(archive=raw, basename=path.name, stats=stats, embedded=embedded,
                metadata=metadata)


def capture_export(result_file, run_dir, strategy):
    snapshot = capture_export_sources(result_file, run_dir, strategy)
    return dict(snapshot, export=load_export_bytes(snapshot['stats']))


def execution_window(backtest):
    try:
        dates = [datetime.fromisoformat(backtest[key].replace('Z', '+00:00'))
                 for key in ('started_at', 'finished_at')]
        need(all(value.tzinfo is not None for value in dates) and dates[0] <= dates[1],
             'native_command_window')
        return [math.floor(dates[0].timestamp()), math.ceil(dates[1].timestamp())]
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise SourceError('native_command_window') from None


def make_capsule(snapshot, audit_raw, window):
    need(isinstance(audit_raw, bytes) and 0 < len(audit_raw) <= AUDIT_LIMIT, 'native_runtime_audit_byte_limit')
    audit = json_object(audit_raw)
    need(set(audit) <= AUDIT_KEYS and audit.get('schema_version') == 'freqtrade_offline_metadata_runtime_audit_v1',
         'native_runtime_audit_field_scope')
    parts = {'stats.json': snapshot['stats'], 'export_metadata.json': snapshot['metadata'],
             'strategy.py': snapshot['embedded'], 'runtime_audit.json': audit_raw}
    source = dict(schema_version=CAPSULE_SCHEMA,
        worker_observed_native_zip_basename=snapshot['basename'],
        worker_observed_native_zip_sha256=sha(snapshot['archive']),
        native_zip_hash_scope='worker_observed_not_recomputed_from_filtered_capsule',
        execution_window_seconds=list(window),
        files={name: {'sha256': sha(raw), 'bytes': len(raw)} for name, raw in parts.items()})
    parts['source.json'] = json.dumps(source, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as archive:
        for name, raw in sorted(parts.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 9, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    raw = output.getvalue()
    need(len(raw) <= CAPSULE_LIMIT, 'native_capsule_byte_limit')
    return raw


def read_capsule(raw):
    need(isinstance(raw, bytes) and 0 < len(raw) <= CAPSULE_LIMIT, 'native_capsule_byte_limit')
    limits = dict(PART_LIMITS, **{'source.json': 16384})
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            need(len(infos) == len(limits) and {item.filename for item in infos} == set(limits),
                 'native_capsule_exact_members')
            parts = {}
            for info in infos:
                need(not stat.S_ISLNK(info.external_attr >> 16) and 0 < info.file_size <= limits[info.filename],
                     'native_capsule_member_limit')
                with archive.open(info) as handle:
                    value = handle.read(limits[info.filename] + 1)
                need(len(value) == info.file_size, 'native_capsule_member_size')
                parts[info.filename] = value
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError):
        raise SourceError('native_capsule_invalid') from None
    source = json_object(parts.pop('source.json'))
    need(set(source) == {'schema_version', 'worker_observed_native_zip_basename',
        'worker_observed_native_zip_sha256', 'native_zip_hash_scope', 'execution_window_seconds', 'files'} and
        source['schema_version'] == CAPSULE_SCHEMA and
        source['native_zip_hash_scope'] == 'worker_observed_not_recomputed_from_filtered_capsule' and
        isinstance(source['worker_observed_native_zip_sha256'], str) and
        re.fullmatch('[0-9a-f]{64}', source['worker_observed_native_zip_sha256']) and
        isinstance(source['worker_observed_native_zip_basename'], str) and
        re.fullmatch('[A-Za-z0-9_.-]{1,200}\\.zip', source['worker_observed_native_zip_basename']),
        'native_capsule_source_schema')
    need(source['files'] == {name: {'sha256': sha(value), 'bytes': len(value)} for name, value in parts.items()},
         'native_capsule_source_hash_mismatch')
    need(all(type(item['bytes']) is int for item in source['files'].values()), 'native_capsule_source_size_type')
    return source, parts


def recompute_native_execution(capsule_raw, params, summary, expected_run_seconds):
    """Pure paired Hub entry; no producer status input or native-config fallback."""
    source, parts = read_capsule(capsule_raw)
    need(isinstance(expected_run_seconds, (list, tuple)) and len(expected_run_seconds) == 2 and
         all(type(value) is int and value > 0 for value in expected_run_seconds) and
         expected_run_seconds[0] <= expected_run_seconds[1] and
         source['execution_window_seconds'] == list(expected_run_seconds), 'native_command_window_binding')
    need(isinstance(source['execution_window_seconds'], list) and
         all(type(value) is int for value in source['execution_window_seconds']), 'native_command_window_type')
    export = load_export_bytes(parts['stats.json'])
    metadata = json_object(parts['export_metadata.json'])
    audit = json_object(parts['runtime_audit.json'])
    need(set(audit) <= AUDIT_KEYS and audit.get('schema_version') == 'freqtrade_offline_metadata_runtime_audit_v1',
         'native_runtime_audit_field_scope')
    contract = params.get('deterministic_validator_metadata') or {}
    need(audit.get('status') == 'installed' and
         audit.get('bundle_sha256') == contract.get('bundle_sha256') and
         audit.get('contract_sha256') == contract.get('execution_contract_sha256') and
         isinstance(audit.get('bundle_sha256'), str) and re.fullmatch('[0-9a-f]{64}', audit['bundle_sha256']) and
         isinstance(audit.get('contract_sha256'), str) and re.fullmatch('[0-9a-f]{64}', audit['contract_sha256']) and
         audit.get('network_block') == 'ccxt_sync_and_async_fetch_for_binanceusdm' and
         audit.get('freqtrade_version') == contract.get('freqtrade_version_expected'),
         'native_runtime_audit_contract')
    try:
        installed = datetime.fromisoformat(audit['installed_at'].replace('Z', '+00:00'))
        need(installed.tzinfo is not None and expected_run_seconds[0] <= installed.timestamp() <= expected_run_seconds[1],
             'native_runtime_audit_window')
    except (ValueError, KeyError, TypeError, AttributeError):
        raise SourceError('native_runtime_audit_window') from None
    report = check_execution(export, metadata, params, params['strategy_class'], parts['strategy.py'],
        audit['freqtrade_version'], summary=summary, expected_run_seconds=tuple(expected_run_seconds))
    cash = report.pop('cashflow')
    report['cashflow_sha256'] = cash.get('canonical_sha256')
    report['cashflow_status'] = cash.get('status')
    native = export['strategy'].get(params['strategy_class']) or {}
    fields = ('strategy_name', 'pairlist', 'trading_mode', 'stake_currency', 'timeframe', 'timeframe_detail',
        'timerange', 'starting_balance', 'dry_run_wallet', 'stake_amount', 'max_open_trades_setting',
        'max_open_trades', 'backtest_start_ts', 'backtest_end_ts', 'backtest_run_start_ts',
        'backtest_run_end_ts', 'freqtrade_version')
    report['native_settings'] = {key: str(native[key]) if isinstance(native[key], Decimal) else native[key]
                                 for key in fields if key in native}
    report['source'] = source
    report['capsule_sha256'] = sha(capsule_raw)
    report['conformance_scope'] = 'requested_supported_native_fields_and_summary_only'
    report['conformant'] = (params.get('require_native_execution_contract_v1') is True and
        len(report['checks']) == 8 and all(value['quality'] == 'MATCH' for value in report['checks'].values()))
    return report


def make_versioned_cost_capsule(*args, **kwargs):
    """Explicit v2 source envelope; the strict v1 API above is unchanged."""
    from qf_freqtrade_cost_consumer import make_capsule_v2
    return make_capsule_v2(*args, **kwargs)


def recompute_versioned_cost_capsule(raw, *, authority, receipt):
    """Worker and Hub use this identical original-source consumer."""
    from qf_freqtrade_cost_consumer import recompute_v2
    return recompute_v2(raw, authority=authority, receipt=receipt)


def recover_versioned_cost_capsule(raw, *, original_authority, original_receipt):
    from qf_freqtrade_cost_consumer import recover_v2
    return recover_v2(raw, original_authority=original_authority, original_receipt=original_receipt)


def settle_versioned_cost_originals(capsule, report_raw, *, original_authority,
                                   capsule_receipt, report_receipt):
    """Same dual-original entry for Worker, Hub and recovery; no launcher."""
    from qf_freqtrade_cost_consumer import settle_produced
    return settle_produced(capsule, report_raw, authority=original_authority,
                           capsule_receipt=capsule_receipt, report_receipt=report_receipt)
