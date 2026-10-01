"""Development-only recovery of one explicitly authorized original export.

No subprocess, engine, network, recursive search, caller paths or original-claim
upload. The new recovery task's authenticated envelope carries the Hub's original
custody assertions; these remain assertions until independently checked by Hub.
"""
import hashlib
from contextlib import contextmanager
from decimal import DecimalException
import json
import os
from pathlib import Path
import re
import stat
import zipfile
from datetime import datetime
from qf_research_cashflow import MAX_EXPORT_BYTES, load_export_bytes, CashflowError

SCHEMA = 'original_export_recovery_request_v1'
ORIGINAL_TASK = 'root-ascent-20260909-carry-001-r1-compat1'
ORIGINAL = {
    'task_id': ORIGINAL_TASK,
    'node_id': 'local-01',
    'claim_id': '245bc3d6fea74fcea50813972f58b2bb',
    'result_id': 'result:4b4115ddf1515a47782d521c3430385257b710ddb47f33412a72f4bb2cb9adc3',
    'result_commit_sequence': 2566,
    'result_sha256': '11f885cc20fc54dc82d970c88e1620d3f86bebff1744969e899ddb4d518f26eb',
    'finished_at': '2026-09-09T08:15:43.615061Z',
    'worker_version': '1.1.23.104',
    'worker_source_sha256': 'd661c3c9132c1dafe2ac6bc1cfbf45db6e1e25ff038c59bc9f210a088f2f9cfd',
    'worker_package_sha256': '40f2b67e46bcb7fa153d4604289e56fa76bea060c99fc426aa794a4622bad39f',
}
START = datetime.fromisoformat('2026-09-09T08:15:22+00:00').timestamp()
END = datetime.fromisoformat(ORIGINAL['finished_at'].replace('Z', '+00:00')).timestamp()
MAX_DIRECTORY_ENTRIES = 64
MAX_INVENTORY_BYTES = 64 * 1024 * 1024
NATIVE_STAMP = r'\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}'
EXPORT_NAME = re.compile(r'backtest-result-(?:' + NATIVE_STAMP + '|' + re.escape(ORIGINAL_TASK)
                         + r'(?:-' + NATIVE_STAMP + r')?)\.(?:zip|json)')


class RecoveryError(ValueError):
    def __init__(self, code, diagnostic=None):
        self.code = code
        self.diagnostic = diagnostic
        self.diagnostic_inventory = []
        super().__init__(code)


def diagnostic_error(exc, stage, role):
    families = (
        (RecoveryError, 'RecoveryError', 'validation_failure'),
        (CashflowError, 'CashflowError', 'export_validation_failure'),
        (FileNotFoundError, 'FileNotFoundError', 'file_not_found'),
        (PermissionError, 'PermissionError', 'permission_denied'),
        (NotADirectoryError, 'NotADirectoryError', 'not_a_directory'),
        (IsADirectoryError, 'IsADirectoryError', 'is_a_directory'),
        (json.JSONDecodeError, 'JSONDecodeError', 'json_invalid'),
        (UnicodeError, 'UnicodeError', 'text_encoding_invalid'),
        (zipfile.BadZipFile, 'BadZipFile', 'zip_invalid'),
        (KeyError, 'KeyError', 'key_missing'),
        (DecimalException, 'DecimalException', 'decimal_invalid'),
        (NameError, 'NameError', 'name_undefined'),
        (AttributeError, 'AttributeError', 'shape_invalid'),
        (TypeError, 'TypeError', 'type_invalid'),
        (ValueError, 'ValueError', 'value_invalid'),
        (OSError, 'OSError', 'io_error'),
    )
    name, family = next(((name, family) for cls, name, family in families if isinstance(exc, cls)),
                        ('Exception', 'unexpected_error'))
    number = getattr(exc, 'errno', None)
    number = number if type(number) is int and 0 < number <= 65535 else None
    diagnostic = dict(schema_version='original_export_recovery_diagnostic_v1',
                      stage=stage, source_role=role, exception_class=name, errno=number,
                      error_code=family, audit_validated=False, recovery_allowed=False)
    if isinstance(exc, RecoveryError):
        if exc.diagnostic is None:
            exc.diagnostic = diagnostic
        return exc
    code = ('original_export_' + exc.code if isinstance(exc, CashflowError)
            else 'original_export_' + role + '_' + family)
    return RecoveryError(code, diagnostic)


@contextmanager
def recovery_step(stage, role):
    try:
        yield
    except Exception as exc:
        raise diagnostic_error(exc, stage, role) from None


def require(ok, code):
    if not ok:
        raise RecoveryError(code)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def valid_sha(value):
    return isinstance(value, str) and bool(re.fullmatch('[0-9a-f]{64}', value))


def validate_request(request, node_id):
    keys = {'schema_version', 'operation', 'original_custody', 'original_params',
            'original_params_sha256', 'original_identity', 'strategy'}
    if request.get('operation') == 'recover':
        keys |= {'export_basename', 'export_sha256', 'local_audit_pins'}
    require(set(request) == keys and request.get('schema_version') == SCHEMA
            and request.get('operation') in {'inventory', 'recover'}, 'recovery_contract_invalid')
    custody = request.get('original_custody')
    require(isinstance(custody, dict) and set(custody) == set(ORIGINAL) | {'runtime_instance_id'},
            'original_custody_fields_invalid')
    require(all(custody.get(k) == v for k, v in ORIGINAL.items()) and node_id == ORIGINAL['node_id'],
            'original_custody_mismatch')
    runtime = custody.get('runtime_instance_id')
    require(isinstance(runtime, str) and bool(re.fullmatch('[A-Za-z0-9_.:-]{1,160}', runtime)),
            'original_runtime_required')
    params = request.get('original_params')
    require(isinstance(params, dict) and fingerprint(params) == request.get('original_params_sha256'),
            'original_params_hash_mismatch')
    require(params.get('require_trade_cashflows') is True
            and (params.get('cashflow_evidence_contract') or {}).get('evidence_class') == 'development',
            'development_cashflow_only')
    artifact = params.get('research_input_artifact') or {}
    require(isinstance(artifact, dict) and artifact.get('source_mode') == 'hub_prepared_offline',
            'original_offline_artifact_required')
    identity = request.get('original_identity')
    expected = {k: params.get(k) for k in ('strategy_artifact_sha256', 'strategy_contract_sha256',
                                         'execution_contract_sha256')}
    expected.update(input_bundle_sha256=artifact.get('bundle_sha256'),
                    input_manifest_sha256=artifact.get('manifest_sha256'))
    require(identity == expected and all(valid_sha(value) for value in expected.values()),
            'original_execution_input_strategy_identity_mismatch')
    strategy = request.get('strategy')
    require(isinstance(strategy, str) and bool(re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,127}', strategy))
            and strategy in {params.get('strategy_name'), params.get('strategy_class'), params.get('strategy')},
            'original_strategy_mismatch')
    require(all(isinstance(params.get(k), str) and params[k] for k in ('pair', 'timeframe', 'timerange')),
            'original_research_dimensions_missing')
    if request['operation'] == 'recover':
        require(isinstance(request.get('export_basename'), str)
                and EXPORT_NAME.fullmatch(request['export_basename'])
                and valid_sha(request.get('export_sha256')), 'exact_export_pin_required')
        require(isinstance(request.get('local_audit_pins'), dict)
                and all(valid_sha(v) for v in request['local_audit_pins'].values()), 'local_audit_pins_required')


def reject_link(path):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode)
            and not (getattr(info, 'st_file_attributes', 0) & 0x400), 'recovery_link_forbidden')
    return info


def read_original(path, max_bytes=None, check_timestamp=True):
    max_bytes = MAX_EXPORT_BYTES if max_bytes is None else max_bytes
    before = reject_link(path)
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1, 'recovery_regular_single_link_file_required')
    require(before.st_size <= max_bytes, 'recovery_export_byte_limit')
    # Timestamp is only an additional exclusion check, never identity proof.
    require(not check_timestamp or START - 2 <= before.st_mtime <= END + 2,
            'recovery_export_outside_original_execution')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), 'recovery_export_changed')
        raw = stream.read(max_bytes + 1)
        after = os.fstat(stream.fileno())
    current = reject_link(path)
    signature = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    require(len(raw) == before.st_size and len(raw) <= max_bytes
            and signature(before) == signature(after) == signature(current), 'recovery_export_changed')
    return raw


def recover_original_export(request, results_root, node_id, work_root=None):
    candidate = None
    try:
        with recovery_step('request_validation', 'request'):
            validate_request(request, node_id)
        with recovery_step('directory_validation', 'original_task_directory'):
            root = Path(results_root).absolute()
            for path in (*reversed(root.parents), root):
                reject_link(path)
            task_dir = root / 'quant_fabric_structured' / ORIGINAL_TASK
            require(stat.S_ISDIR(reject_link(task_dir.parent).st_mode)
                    and stat.S_ISDIR(reject_link(task_dir).st_mode), 'original_task_directory_required')
            require(work_root is not None, 'trusted_worker_work_root_required')
        from qf_original_export_audit import bind_original_sources
        evidence = {
            'schema_version': 'original_export_recovery_evidence_v1',
            'operation': request['operation'], 'original_custody': dict(request['original_custody']),
            'original_params_sha256': request['original_params_sha256'],
            'original_identity': dict(request['original_identity']),
            'recovery_request_sha256': fingerprint(request), 'strategy': request['strategy'],
            'custody_status': 'hub_asserted_original_lineage_requires_independent_verification',
            'original_engine_rerun': False, 'independent_acceptance': False,
            'oos_promotion_eligible': False,
        }
        if request['operation'] == 'inventory':
            files = []
            total_bytes = 0
            with recovery_step('directory_scan', 'original_task_directory'), os.scandir(task_dir) as entries:
                for count, entry in enumerate(entries, 1):
                    require(count <= MAX_DIRECTORY_ENTRIES, 'recovery_inventory_entry_limit')
                    if not EXPORT_NAME.fullmatch(entry.name):
                        continue
                    candidate = None
                    with recovery_step('export_read', 'native_export'):
                        require(total_bytes + reject_link(task_dir / entry.name).st_size <= MAX_INVENTORY_BYTES,
                                'recovery_inventory_byte_limit')
                        raw = read_original(task_dir / entry.name)
                    total_bytes += len(raw)
                    candidate = dict(basename=entry.name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                                     discovery_only=True, audit_validated=False, recovery_allowed=False)
                    with recovery_step('source_binding', 'original_audit'):
                        binding = bind_original_sources(request, root, Path(work_root), task_dir,
                                                        task_dir / entry.name, raw)
                    binding.pop('source_bodies_base64', None)
                    files.append(dict(basename=entry.name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                                      local_audit_pins=binding['source_sha256'],
                                      original_execution_audit=binding))
            evidence['original_exports'] = sorted(files, key=lambda f: f['basename'])
            evidence['structured_backtest_result'] = {}
            return evidence
        with recovery_step('export_read', 'native_export'):
            raw = read_original(task_dir / request['export_basename'])
            digest = hashlib.sha256(raw).hexdigest()
            require(digest == request['export_sha256'], 'original_export_hash_mismatch')
        with recovery_step('source_binding', 'original_audit'):
            binding = bind_original_sources(request, root, Path(work_root), task_dir,
                                            task_dir / request['export_basename'], raw)
            require(binding['source_sha256'] == request['local_audit_pins'], 'original_local_audit_pin_mismatch')
        with recovery_step('export_parse', 'native_export'):
            data = load_export_bytes(raw, request['export_basename'].endswith('.zip'))
            require(isinstance(data, dict) and isinstance(data.get('strategy'), dict)
                    and set(data['strategy']) == {request['strategy']}, 'original_export_strategy_mismatch')
        evidence.update(original_export_sha256=digest, original_export_basename=request['export_basename'],
                        original_execution_audit=binding,
                        original_export_bytes=len(raw), export_data=data, original_export_raw=raw,
                        original_params=request['original_params'])
        return evidence
    except Exception as exc:
        failure = diagnostic_error(exc, 'recovery_internal', 'original_audit')
        if candidate is not None:
            # One already-read, timestamp-eligible candidate only. This is not
            # an authenticated inventory selection and carries no audit pins.
            failure.diagnostic_inventory = [candidate]
        raise failure from None
