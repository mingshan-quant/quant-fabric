"""Actual bounded Worker active/outbox inventory, not a whole-volume witness.

Reads the existing owner and durable queues under the original instance/claim
guard. Missing historical identities and writers outside these original paths
stay UNKNOWN. No second ledger, network, mutation, cleanup or released charge.
"""
import ast
import contextlib
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time
from types import CodeType, MethodType

SCHEMA = 'original_current_owner_domain_inventory_v1'
MAX_FILES = 512
MAX_BYTES = 8 * 1024 * 1024
MAX_FILE_BYTES = 512 * 1024
MAX_SECONDS = 2


def need(ok, reason):
    if not ok:
        raise ValueError('D_owner_domain:' + reason)


def shape(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns,
            value.st_ctime_ns, value.st_nlink)


def plain(path, *, directory=False):
    path = Path(path)
    need(path.is_absolute() and path.resolve(strict=False) == path, 'physical_path_required')
    for part in (path, *path.parents):
        try:
            value = part.lstat()
        except FileNotFoundError:
            need(part == path, 'ancestor_absent')
            return None
        need(not stat.S_ISLNK(value.st_mode) and
             not getattr(value, 'st_file_attributes', 0) & 0x400, 'reparse_or_link')
    value = path.lstat()
    need((stat.S_ISDIR(value.st_mode) if directory else
          stat.S_ISREG(value.st_mode) and value.st_nlink == 1), 'object_type_or_alias')
    return value


def read(path, limit=MAX_FILE_BYTES):
    before = plain(path)
    need(before is not None and 0 <= before.st_size <= limit, 'file_bound')
    with Path(path).open('rb') as stream:
        need(shape(os.fstat(stream.fileno())) == shape(before), 'open_changed')
        raw = stream.read(limit + 1)
        need(shape(os.fstat(stream.fileno())) == shape(before), 'read_changed')
    need(len(raw) == before.st_size and shape(plain(path)) == shape(before), 'path_changed')
    return raw, shape(before)


def code_member(code, name):
    found = [item for item in code.co_consts if isinstance(item, CodeType) and item.co_name == name]
    need(len(found) == 1, 'compiled_member:' + name)
    return found[0]


def method_source(receiver, name):
    """Bind actual inherited receiver/code/globals to its original source."""
    method = getattr(receiver, name)
    need(type(method) is MethodType and method.__self__ is receiver and
         name not in vars(receiver), 'original_bound_method:' + name)
    function = method.__func__
    wrapper = None
    if function.__globals__ is vars(contextlib):
        wrapped = getattr(function, '__wrapped__', None)
        # Recognize only the stdlib contextmanager wrapper and its one exact
        # original generator. An arbitrary __wrapped__ attribute is not proof.
        probe = contextlib.contextmanager(lambda: None)
        need(function.__code__ == probe.__code__ and function.__closure__ and
             len(function.__closure__) == 1 and
             function.__closure__[0].cell_contents is wrapped and
             wrapped is not None and wrapped.__closure__ is None,
             'original_contextmanager_wrapper:' + name)
        wrapper, function = function, wrapped
    path = Path(function.__globals__['__file__']).absolute()
    raw, _ = read(path, 1024 * 1024)
    compiled = compile(raw, str(path), 'exec', dont_inherit=True)
    candidates = []
    for node in ast.parse(raw).body:
        if isinstance(node, ast.ClassDef) and any(
                isinstance(item, ast.FunctionDef) and item.name == name for item in node.body):
            klass = function.__globals__.get(node.name)
            if klass is not None and isinstance(receiver, klass):
                declared = next(item for item in node.body if isinstance(item, ast.FunctionDef) and item.name == name)
                need((wrapper is None and not declared.decorator_list) or
                     (wrapper is not None and len(declared.decorator_list) == 1 and
                      isinstance(declared.decorator_list[0], ast.Name) and
                      declared.decorator_list[0].id == 'contextmanager' and
                      function.__globals__.get('contextmanager') is contextlib.contextmanager),
                     'original_method_decorator:' + name)
                candidates.append(code_member(code_member(compiled, node.name), name))
    need(len(candidates) == 1 and function.__code__ == candidates[0] and
         not function.__closure__, 'source_code_changed:' + name)
    return {str(path): hashlib.sha256(raw).hexdigest()}


def names(path, limit, bounded):
    """Consume at most limit+1 native entries before refusing an oversized queue."""
    result = []
    for item in path.iterdir():
        bounded(); need(len(result) < limit, 'file_count_bound')
        result.append(item)
    return sorted(result, key=lambda item: item.name)


def fingerprint(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def identify(document, *, kind, path, records):
    """No task-only dedup, status/fee-based release, or invented old input hash."""
    need(type(document) is dict, 'queue_document_shape')
    payload = document.get('payload') if kind == 'result' else document
    need(type(payload) is dict, 'queue_payload_shape')
    task = payload.get('task_id')
    context = payload.get('claim_context') or document.get('claim_context') or payload
    need(type(context) is dict, 'claim_context_shape')
    input_sha = payload.get('D_input_sha256') or payload.get('input_sha256')
    claim = context.get('claim_id')
    generation = context.get('worker_generation') or context.get('generation')
    matches = [row for row in records if task == row.get('task_id') and
        bool(claim) and claim == row.get('claim_id') and
        bool(generation) and generation == row.get('generation') and
        fingerprint(input_sha) and input_sha == row.get('input_sha256')]
    need(len(matches) <= 1, 'ambiguous_original_overlap')
    return {'path': str(path), 'kind': kind, 'task_id': task,
        'claim_id': claim, 'generation': generation,
        'input_sha256': input_sha if fingerprint(input_sha) else None,
        'exact_retained_reservation_overlap': bool(matches),
        'released': False, 'future_allocated_growth_bound_bytes': None,
        'future_shared_D_peak_bound_bytes': None,
        'reason': 'EXACT_ORIGINAL_IDENTITY_ALREADY_COUNTED' if matches else
                  'DURABLE_QUEUE_IDENTITY_OR_FUTURE_WRITER_BOUND_UNKNOWN'}


def scan(directories, records, *, clock=time.monotonic):
    """Finite current original queue paths only; no recursive disk inventory."""
    started = clock(); total = 0; seen = set(); rows = []; snapshots = []; files = []
    need(type(directories) is list and len(directories) <= 514, 'directory_bound')
    def bounded():
        need(0 <= clock() - started <= MAX_SECONDS, 'inventory_deadline')
    for kind, path in directories:
        bounded(); path = Path(path)
        need(kind in ('result', 'evidence'), 'queue_kind')
        key = str(path).casefold()
        if key in seen:
            continue
        seen.add(key); before = plain(path, directory=True)
        if before is None:
            snapshots.append((path, None, None)); continue
        entries = names(path, MAX_FILES-len(files), bounded)
        listing = [item.name for item in entries]
        need(len({name.casefold() for name in listing}) == len(listing), 'namespace_alias')
        snapshots.append((path, shape(before), listing))
        for item in entries:
            bounded(); value = plain(item)
            need(value is not None, 'queue_entry_disappeared')
            files.append((item, shape(value)))
            if item.suffix.casefold() != '.json':
                # Payloads are retained stock, not task/index authority.
                rows.append({'path': str(item), 'kind': kind, 'released': False,
                    'exact_retained_reservation_overlap': False, 'input_sha256': None,
                    'future_allocated_growth_bound_bytes': None,
                    'future_shared_D_peak_bound_bytes': None,
                    'reason': 'RAW_PAYLOAD_NOT_AN_AUTHORITY_RECORD'})
                continue
            raw, _ = read(item); total += len(raw)
            need(total <= MAX_BYTES, 'aggregate_byte_bound')
            document = json.loads(raw)
            row = identify(document, kind=kind, path=item, records=records)
            row['record_sha256'] = hashlib.sha256(raw).hexdigest(); rows.append(row)
    for path, before, listing in snapshots:
        bounded(); current = plain(path, directory=True)
        if before is None:
            need(current is None, 'absent_queue_created')
        else:
            need(current is not None and shape(current) == before and
                 [item.name for item in names(path, len(listing), bounded)] == listing,
                 'queue_namespace_changed')
    for path, before in files:
        bounded(); need(shape(plain(path)) == before, 'terminal_queue_changed')
    bounded()
    return {'rows': rows, 'original_queue_paths': [str(path) for _, path in directories],
        'queue_path_interval_complete': True, 'bytes_read': total,
        'noncanonical_pending_growth_bytes': None if any(
            not row['exact_retained_reservation_overlap'] for row in rows) else 0,
        'noncanonical_pending_peak_bytes': None if any(
            not row['exact_retained_reservation_overlap'] for row in rows) else 0,
        'all_external_writers_covered': False,
        'coverage': 'current_original_Worker_durable_queues_only_not_global_D',
        'complete_external_input_index': None, 'released_records': 0,
        'automatic_retry': False, 'refund': False}


def collect(prepared, *, current_compute):
    import qf_d_ft2026_8_resource_join as original
    from qf_research_d_io import input_identity
    need(type(prepared) is original.Prepared and prepared._seal is original._SEAL,
         'actual_original_capture_required')
    worker, io = prepared.worker, prepared.io
    started = datetime.now(timezone.utc); tick = time.monotonic()
    pins = method_source(io, 'outbox_dirs')
    pins.update(method_source(io, 'paths'))
    pins.update(method_source(io.owner, 'guard'))
    source_raw, _ = read(Path(__file__).absolute(), 1024 * 1024)
    pins[str(Path(__file__).absolute())] = hashlib.sha256(source_raw).hexdigest()
    prepared.check()
    identity = (worker._runtime_instance_id, worker._runtime_source_hash, worker.node_id)
    records = []
    for task_id, record in prepared.state[0]['reservations'].items():
        records.append({'task_id': task_id, 'claim_id': record.get('claim_id'),
            'generation': record.get('generation'),
            'input_sha256': record['request'].get('input_sha256')})
    directories = [('result', Path(worker.result_outbox_dir).absolute()),
                   ('evidence', Path(worker.evidence_outbox_dir).absolute())]
    for kind in ('result', 'evidence'):
        directories += [(kind, Path(path).absolute()) for path in io.outbox_dirs(kind)]
    with io.owner.guard(prepared.task):
        value = scan(directories, records)
        # Both original owner classes validate actual on-disk task/input/claim
        # in guard(); legacy LocalStorageOwner has no _original_task method.
    prepared.check()
    for path, digest in pins.items():
        raw, _ = read(Path(path), 1024 * 1024)
        need(hashlib.sha256(raw).hexdigest() == digest, 'terminal_source_changed')
    need(identity == (worker._runtime_instance_id, worker._runtime_source_hash, worker.node_id),
         'terminal_generation_changed')
    now = datetime.now(timezone.utc)
    need(0 <= time.monotonic() - tick <= 5 and 0 <= (now - started).total_seconds() <= 5,
         'terminal_observation_stale')
    value.update(schema=SCHEMA, scope_sha256=io.scope_hash, root_count=11,
        task_id=prepared.task['task_id'], input_sha256=input_identity(prepared.task),
        generation=identity[0], runtime_source_sha256=identity[1],
        started_at=started.isoformat(), checked_at=now.isoformat(), source_pins=pins,
        current_compute_observation=deepcopy(current_compute),
        retained_input_entries=[{'task_id': row['task_id'], 'input_sha256': row['input_sha256']}
            for row in records if fingerprint(row.get('input_sha256'))] +
            [{'task_id': row.get('task_id'), 'input_sha256': row['input_sha256']}
             for row in value['rows'] if fingerprint(row.get('input_sha256'))],
        execution_eligible=False, checkpoint_written=False)
    return value
