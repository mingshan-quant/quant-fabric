"""Fixed-task stdout-only canonical/evidence projection. No application import or dispatch."""
import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import stat
import time
import types

HERE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
HUB_RELEASE = ROOT / '04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release180'
TASK = 'qf-r10r2-D-binding-metadata180-20261011-001'
SOURCE = 'codex-r10r2-worker180-D-binding-metadata-20261011'
INPUT_SHA = 'b000b1cedd9003dbeb545eb7c2e319f955743369b533d6ea550817aea3b1d532'
CALLER_MANIFEST_SHA = '20deb2dc5af5055ea039e836e4bb7a8f9e358017410cdf58bd6c32f6edaaf95a'
GENERATION = 'd411d99af72a4de9a7420baad99bfc56'
IDENTITY = {'worker_version': '1.1.23.180',
    'package_hash': '606be67dec33f214b39a6f0fd7a4b7f58a340ecb5b814b7f150321381f956ad2',
    'runtime_source_hash': '25b1f7594e73b5cbb9636f7188a2bde861f1458ba0342a1f36630e43ae6ee41a',
    'manifest_identity_hash': '97cfb8166d688a8e6f9a9360214262d91866b723f5e099d4e5268f6291265963',
    'runtime_instance_id': GENERATION}
READER_SHA = '1688b66c96dcd40600a42f14cb0184ffca6943c7b58d3bf835593d5a52042549'
INDEX = 'sqlite_autoindex_outbox_2'
LEDGERS = ('tasks.jsonl', 'results.jsonl', 'evidence_index.jsonl', 'failure_patterns.jsonl')
PAGE_SIZE, MAX_PAGES, MAX_ROWS = 128, 32, 64
ROW_BYTES, TOTAL_BYTES, REPORT_BYTES, OUTPUT_BYTES = 2*1024*1024, 8*1024*1024, 512*1024, 2*1024*1024
sha = lambda raw: hashlib.sha256(raw).hexdigest()
utc = lambda: datetime.now(timezone.utc).isoformat()


class Refusal(ValueError):
    pass


def need(ok, code):
    if not ok:
        raise Refusal(code)


def digest(value):
    need(type(value) is str and re.fullmatch('[0-9a-f]{64}', value), 'sha256_shape')
    return value


def read_plain(path, limit):
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit,
         'plain_single_bounded_file')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        same = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)
        need(same(opened) == same(before), 'file_changed_before_read')
        raw = stream.read(before.st_size)
        need(same(os.fstat(stream.fileno())) == same(before)
             and same(path.lstat()) == same(before) and len(raw) == before.st_size, 'file_changed_during_read')
    return raw


def reference(path, raw):
    return {'path': str(path), 'bytes': len(raw), 'sha256': sha(raw)}


def pinned(path, expected, limit=ROW_BYTES):
    raw = read_plain(path, limit)
    need(sha(raw) == digest(expected), 'fixed_file_identity')
    return raw


def load_evidence_reader(base=HERE):
    raw = pinned(base / 'reuse/collect_maintenance010_r2.py', READER_SHA, 65536)
    nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name == 'read_small_report']
    need(len(nodes) == 1, 'original_evidence_function')
    namespace = {'c': types.SimpleNamespace(need=need, sha=sha), 'os': os, 'stat': stat}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), 'original_read_small_report', 'exec'), namespace)
    return namespace['read_small_report']


def pick(value, keys):
    if not isinstance(value, dict):
        return {}
    out = {}
    for key in keys:
        if key in value:
            item = value[key]
            need(item is None or type(item) in (str, bool, int, float), 'projection_scalar_type')
            need(not isinstance(item, str) or len(item) <= 4096, 'projection_scalar_bound')
            out[key] = item
    return out


def metadata_report(report):
    if not isinstance(report, dict):
        return None
    out = pick(report, ('proposed_control_root', 'proposed_control_root_exists', 'known_head_exists',
        'known_pending_exists', 'disk_wide_absence_proven', 'external_pending_source',
        'external_pending_and_all_writer_exclusion'))
    metadata = report.get('metadata')
    if isinstance(metadata, dict):
        out['metadata'] = pick(metadata, ('actual_config_path', 'config_sha256', 'binding_keys_equal'))
        for side in ('disk', 'memory'):
            holder = metadata.get(side)
            if not isinstance(holder, dict):
                continue
            selected = {}
            for key in ('research_d_io_binding_ref', 'research_d_io_required'):
                if isinstance(holder.get(key), dict):
                    selected[key] = pick(holder[key], ('present', 'is_null', 'valid_type', 'value'))
                    if isinstance(holder[key].get('reference'), dict):
                        selected[key]['reference'] = pick(holder[key]['reference'], ('path', 'sha256'))
            out['metadata'][side] = selected
    if 'known_references' in report:
        refs = report['known_references']
        need(isinstance(refs, list) and len(refs) <= 2, 'known_reference_count')
        out['known_references'] = [pick(ref, ('status', 'path', 'observed_sha256', 'binding_sha256',
            'checkpoint_root', 'checkpoint_directory_exists', 'head_exists', 'pending_intent_exists')) for ref in refs]
    control = report.get('control_growth_observation')
    if isinstance(control, dict):
        out['control_growth_observation'] = pick(control, ('status', 'exception_class',
            'initial_required_bound_bytes', 'allocation_unit_source', 'reservation_issued'))
        volume = (control.get('native_journal_head') or {}).get('volume') or {}
        out['control_growth_observation']['volume'] = pick(volume, ('allocation_unit_bytes',))
    return out


def project(body):
    out = pick(body, ('task_id', 'timestamp', 'event', 'status', 'task_type', 'target_node', 'node_id',
        'ingestion_source', 'require_worker_version', 'task_risk_class', 'created_at', 'claimed_at',
        'claimed_by', 'running_at', 'running_by', 'claim_id', 'lease_seconds', 'lease_expires_at',
        'lease_fencing_required', 'lease_token_sha256', 'worker_generation', 'completed_at', 'completed_by',
        'result_id', 'result_status', 'result_fence_status', 'details_hash', 'result_details_hash',
        'has_evidence', 'producer_attestation_status', 'producer_attestation_hash', 'evidence_id',
        'stored_as', 'content_sha256', 'size_bytes', 'pattern_name', 'reason',
        'expected_claim_id', 'expected_worker_generation'))
    attestation = body.get('producer_attestation')
    if isinstance(attestation, dict):
        selected = pick(attestation, ('schema_version', 'attestation_hash', 'attestation_status',
            'authenticated_scope', 'node_id', 'producer_role', 'runtime_identity_match'))
        selected['runtime_identity'] = pick(attestation.get('runtime_identity'), tuple(IDENTITY) + ('worker_generation', 'startup_owner'))
        selected['lineage'] = pick(attestation.get('lineage'), ('task_id', 'claim_id', 'result_id'))
        actual = selected['runtime_identity']
        selected['expected180_identity_comparison'] = {
            key: ('MATCH' if actual[key] == expected else 'MISMATCH') if key in actual else 'UNKNOWN_MISSING'
            for key, expected in IDENTITY.items()}
        out['producer_attestation'] = selected
    details = body.get('details')
    if isinstance(details, dict):
        out['details'] = pick(details, ('engine_started', 'admission_issued', 'FT_active_PATH_default_changed',
            'cost_implementation_changed', 'new_ledger', 'evidence_count', 'status_ok', 'failure_code',
            'exception_class', 'automatic_retry', 'Provider', 'provider_calls', 'api_calls'))
        if 'report' in details:
            out['details']['report'] = metadata_report(details['report'])
    return out


def selected_rows(db, root, floor, ceiling, deadline):
    need(type(floor) is int and type(ceiling) is int and 0 <= floor <= ceiling
         and ceiling-floor <= 20000, 'bounded_commit_range_required')
    def query(sql, args=()):
        need(time.monotonic() < deadline, 'query_deadline')
        rows = db.execute(sql, args).fetchall()
        need(time.monotonic() < deadline, 'query_deadline')
        return rows
    columns = query("PRAGMA index_info('sqlite_autoindex_outbox_2')")
    need([row[2] for row in columns] == ['commit_seq', 'ordinal'], 'outbox_index_contract')
    allowed = {str(root/'14_ledgers'/name) for name in LEDGERS}
    matched, scanned, total = [], 0, 0
    last = (floor, 9223372036854775807)
    for page in range(MAX_PAGES):
        rows = query('SELECT commit_seq,ordinal,ledger_path FROM outbox INDEXED BY ' + INDEX +
            ' WHERE (commit_seq,ordinal)>(?,?) AND commit_seq<=? ORDER BY commit_seq,ordinal LIMIT ?',
            (*last, ceiling, PAGE_SIZE))
        for seq, ordinal, ledger in rows:
            need(type(seq) is int and type(ordinal) is int and (seq, ordinal) > last, 'index_key_order')
            last = (seq, ordinal)
            scanned += 1
            if ledger not in allowed:
                continue
            size = query('SELECT length(CAST(payload_json AS BLOB)) FROM outbox INDEXED BY ' + INDEX +
                ' WHERE commit_seq=? AND ordinal=?', (seq, ordinal))[0][0]
            need(type(size) is int and 0 <= size <= ROW_BYTES and total+size <= TOTAL_BYTES, 'canonical_byte_budget')
            total += size
            raw = query('SELECT payload_json FROM outbox INDEXED BY ' + INDEX +
                ' WHERE commit_seq=? AND ordinal=?', (seq, ordinal))[0][0]
            need(isinstance(raw, str) and len(raw.encode('utf-8')) == size, 'canonical_utf8_size')
            body = json.loads(raw)
            need(isinstance(body, dict), 'canonical_object_required')
            if body.get('task_id') != TASK:
                continue
            need(len(matched) < MAX_ROWS, 'matched_row_budget')
            matched.append({'commit_seq': seq, 'ordinal': ordinal, 'ledger_path': ledger,
                'payload_utf8_bytes': size, 'payload_utf8_sha256': sha(raw.encode('utf-8')),
                'declared_payload_sha256': body.get('_v8_payload_sha256'), 'body': body})
        if len(rows) < PAGE_SIZE:
            return matched, {'metadata_rows_examined': scanned, 'payload_bytes_read': total,
                'pages': page+1, 'complete_bounded_window': True}
    raise Refusal('page_budget_incomplete_not_absence')


def evidence(rows, root, reader, deadline):
    output, seen, reserved = [], set(), 0
    for row in rows:
        if row['ledger_path'] != str(root/'14_ledgers/evidence_index.jsonl'):
            continue
        body = row['body']
        name, expected, size = body.get('stored_as'), body.get('content_sha256'), body.get('size_bytes')
        item = {'index_commit': row['commit_seq'], 'index_ordinal': row['ordinal'],
                'index_payload_utf8_sha256': row['payload_utf8_sha256']}
        try:
            need(time.monotonic() < deadline, 'evidence_deadline')
            need(type(name) is str and name.endswith('.json') and Path(name).name == name
                 and '/' not in name and '\\' not in name and name not in ('.', '..'), 'evidence_name_scope')
            digest(expected)
            key = (name, expected)
            if key in seen:
                continue
            seen.add(key)
            need(len(seen) <= 4 and type(size) is int and 0 <= size <= REPORT_BYTES
                 and reserved+size <= 1024*1024, 'evidence_byte_budget')
            reserved += size
            directory = root/'03_evidence/inbox'
            need(directory.resolve() == directory, 'evidence_directory_alias')
            path = directory/name
            need(path.resolve().parent == directory, 'evidence_path_escape')
            raw = reader(path, expected, size)
            value = json.loads(raw)
            need(isinstance(value, dict) and value.get('task_id') == TASK, 'evidence_exact_task')
            item.update(source=reference(path, raw), readback='HASH_AND_TASK_MATCHED', projection=project(value))
            if isinstance(value.get('report'), dict):
                item['report'] = metadata_report(value['report'])
            need(time.monotonic() < deadline, 'evidence_deadline')
        except (OSError, ValueError, TypeError, KeyError) as error:
            item.update(readback='UNAVAILABLE_OR_MISMATCH_NOT_TASK_FAILURE', error_type=type(error).__name__)
            if isinstance(error, Refusal):
                item['failure_code'] = str(error)
        output.append(item)
    return output


def collect(intent_sha, floor, reconcile=False, root=ROOT, caller_dir=None, reader_base=HERE):
    started = utc()
    deadline = time.monotonic()+15
    caller_dir = caller_dir or HUB_RELEASE/'metadata180-caller-r1/metadata'
    intent_path = caller_dir/'ingest.intent.json'
    intent_raw = pinned(intent_path, intent_sha, 256*1024)
    intent = json.loads(intent_raw)
    worker = intent.get('worker') or {}
    need(intent.get('task_id') == TASK and intent.get('mode') == 'ingest'
         and intent.get('input_sha256') == INPUT_SHA and worker.get('generation') == GENERATION
         and worker.get('version') == IDENTITY['worker_version']
         and worker.get('package_hash') == IDENTITY['package_hash']
         and worker.get('source_hash') == IDENTITY['runtime_source_hash']
         and worker.get('manifest_identity_hash') == IDENTITY['manifest_identity_hash'], 'exact180_ingest_intent')
    need(type(floor) is int and type(intent.get('pre_call_canonical_ceiling')) is int
         and floor == intent['pre_call_canonical_ceiling'] and floor >= 0, 'floor_must_equal_actual_intent')
    expected_task = json.loads(pinned(caller_dir/'INPUT.NOT_ISSUED.json', INPUT_SHA))
    result_path = caller_dir/'ingest.result.json'
    result = None
    result_source = None
    if os.path.lexists(result_path):
        raw = read_plain(result_path, 256*1024)
        result_source = reference(result_path, raw)
        result = json.loads(raw)
        need(result.get('intent_sha256') == intent_sha and result.get('task_id') == TASK
             and result.get('mode') == 'ingest', 'result_intent_identity')
    confirmed = bool(result and result.get('state') == 'RETURNED_CONFIRMED' and result.get('returncode') == 0)
    need(confirmed or reconcile, 'UNKNOWN_requires_explicit_readonly_reconcile')
    reader = load_evidence_reader(reader_base)
    path = root/'14_ledgers/v8_canonical_core.sqlite3'
    need(path.resolve() == path and stat.S_ISREG(path.lstat().st_mode), 'fixed_DB_regular_no_alias')
    db = sqlite3.connect('file:'+str(path)+'?mode=ro', uri=True, timeout=2)
    try:
        db.execute('PRAGMA query_only=ON')
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        db.execute('BEGIN')
        ceiling = db.execute('SELECT COALESCE(MAX(commit_seq),0) FROM commits').fetchone()[0]
        rows, coverage = selected_rows(db, root, floor, ceiling, deadline)
        ingestions = []
        for row in rows:
            body = row['body']
            if row['ledger_path'] == str(root/'14_ledgers/tasks.jsonl') and body.get('status') == 'pending':
                need(all(body.get(k) == v for k, v in expected_task.items())
                     and body.get('ingestion_source') == SOURCE, 'same_task_payload_conflict')
                commit = db.execute('SELECT commit_seq,command_id,commit_sha256 FROM commits WHERE commit_seq=?',
                                    (row['commit_seq'],)).fetchone()
                need(commit and str(commit[1]).startswith('task_ingestion:'), 'registration_transaction_required')
                ingestions.append(dict(zip(('commit_seq', 'command_id', 'commit_sha256'), commit)))
        confirmed_commit_found = (any(x['commit_seq'] == result.get('commit_seq') for x in ingestions)
                                  if confirmed else None)
    finally:
        db.close()
    reports = evidence(rows, root, reader, deadline)
    result_rows = [row for row in rows if row['ledger_path'] == str(root/'14_ledgers/results.jsonl')]
    projected = [{**{k: v for k, v in row.items() if k != 'body'}, 'projection': project(row['body'])} for row in rows]
    need(time.monotonic() < deadline, 'capture_deadline')
    return {'schema': 'fixed180_metadata_bounded_readback_v1', 'task_id': TASK,
        'started_utc': started, 'finished_utc': utc(), 'read_status': 'COMPLETE_BOUNDED_WINDOW',
        'canonical': {'path': str(path), 'mode': 'ro', 'query_only': True, 'floor_exclusive': floor,
            'ceiling_inclusive': ceiling, 'index': INDEX, 'WAL': 'NORMAL_READ_TRANSACTION_NO_IMMUTABLE_NO_COPY', **coverage},
        'intent_source': reference(intent_path, intent_raw), 'ingest_result_source': result_source,
        'expected180_identity': IDENTITY,
        'ingest_returned_confirmed': confirmed, 'confirmed_ingest_commit_found': confirmed_commit_found,
        'registration': ingestions, 'records': projected, 'evidence': reports,
        'result_observation': 'RESULT_ROWS_OBSERVED_NOT_INTERPRETED_AS_PASS' if result_rows else 'RESULT_NOT_OBSERVED_IN_THIS_WINDOW',
        'absence_is_not_failure_or_no_effect': True, 'no_redispatch_authorized': True,
        'metadata_branch_may_have_no_evidence_file': True,
        'consumption_scope': 'Observed task claim/lease/result/fence only. Missing cost fields do not prove zero bill or refund; old costs unchanged.',
        'full_checkpoint_charge_global_pending_proven': False,
        'new_tasks': 0, 'Provider_calls_by_collector': 0, 'application_imported': False,
        'explicit_filesystem_writes': False, 'raw_DB_or_config_exported': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--intent-sha256', required=True)
    parser.add_argument('--floor-exclusive', required=True, type=int)
    parser.add_argument('--reconcile-unknown', action='store_true')
    args = parser.parse_args()
    need(HERE == HUB_RELEASE/'metadata180-result-readback-r1', 'fixed_Hub_readback_stage')
    def timeout(signum, frame):
        raise TimeoutError('bounded_reader_deadline')
    signal.signal(signal.SIGALRM, timeout)
    signal.setitimer(signal.ITIMER_REAL, 20)
    try:
        value = collect(digest(args.intent_sha256), args.floor_exclusive, args.reconcile_unknown)
        raw = (json.dumps(value, ensure_ascii=True, allow_nan=False, indent=2)+'\n').encode()
        need(len(raw) <= OUTPUT_BYTES, 'output_bound_no_truncation')
        print(raw.decode(), end='')
        return 0
    except Exception as error:
        print(json.dumps({'schema': 'fixed180_metadata_bounded_readback_error_v1', 'task_id': TASK,
            'read_status': 'INCOMPLETE_OR_FAILED_NOT_TASK_FAILURE', 'error_type': type(error).__name__,
            'failure_code': str(error) if isinstance(error, Refusal) else 'READ_OR_PARSE_ERROR',
            'absence_claimed': False, 'no_redispatch_authorized': True, 'production_writes': False}))
        return 2
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


if __name__ == '__main__':
    raise SystemExit(main())
