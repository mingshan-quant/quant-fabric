#!/usr/bin/env python3
"""Single-use Main CLI: registry-only activation with durable intent and recovery."""
import argparse
import ast
import base64
import copy
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
import uuid

MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
OLD = 'carry-cashflow-development-20260909-v6'
NEW = 'carry-cashflow-development-20260909-v7'
OLD_SHA = '7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79'
BASELINE_SOURCE = '00d546d8d92c4f6b72fcf1bff214edd53ee3cf3b610b8a86b0ff1c4a972e5b33'
REGISTRY = '09_configs/research_programs_v1.json'
OLD_PATH = '11_packages/research_programs/'+OLD+'/program.json'
NEW_PATH = '11_packages/research_programs/'+NEW+'/program.json'
POLICY = '10_scripts/task_lifecycle_closure_audit.py'
DB = '14_ledgers/v8_canonical_core.sqlite3'
ADMISSION_LOCK = '14_ledgers/.research_program_admission.lock'
ORIGINALS = {'root-ascent-20260909-carry-001', 'root-ascent-20260909-carry-001-r1',
             'root-ascent-20260909-carry-001-r1-compat1'}
CAP = 'freqtrade_native_execution_conformance_v1123_108'
WORKER_MANIFEST = '11_packages/local-worker-client_windows_v1_manifest.json'
CLAIM_API_PATH = '06_services/cloud-hub-api/main.py'
CLAIM_API_SHA256 = '269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92'


def require(condition, code):
    if not condition:
        raise ValueError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False)+'\n').encode()


def read(path, expected=None):
    path = Path(path).absolute()
    require(path == path.resolve() and path.is_file(), 'regular_file_required')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        require(os.fstat(stream.fileno()).st_size <= 4*1024*1024, 'bounded_file_required')
        raw = stream.read(4*1024*1024+1)
    require(len(raw) <= 4*1024*1024, 'bounded_file_required')
    require(expected is None or sha(raw) == expected, 'CAS:'+path.name)
    return raw


def error_info(error):
    message = str(error)
    return {'type': type(error).__name__, 'code': message if re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', message)
            else 'detail_not_exported'}


class ActivationFailure(RuntimeError):
    def __init__(self, result):
        self.result = result
        super().__init__(result['status'])


class FileIO:
    """Instance-local I/O boundary; tests inject failures without module patching."""
    def __init__(self, event=None):
        self.event = event or (lambda label: None)

    def confirm_directory(self, path, *, label):
        # A durable intent inside a newly created directory also needs its
        # directory entry persisted in the already-existing parent.
        self.event(label+':before_fsync')
        for directory in (path, path.parent):
            fd = os.open(directory, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        self.event(label+':after_fsync')

    def atomic(self, path, raw, mode=0o600, *, label, expected=None, exclusive=False):
        path = Path(path).absolute()
        require(path.parent == path.parent.resolve() and path.parent.is_dir(), 'plain_parent_required')
        temporary = path.with_name('.'+path.name+'.activation-'+uuid.uuid4().hex)
        self.event(label+':before_write')
        try:
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fchmod(stream.fileno(), mode)
                os.fsync(stream.fileno())
            self.event(label+':before_replace')
            if expected is not None:
                read(path, expected)
            if exclusive:
                os.link(temporary, path)
                temporary.unlink()
            else:
                require(not path.is_symlink(), 'target_symlink_refused')
                os.replace(temporary, path)
            self.event(label+':after_replace')
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            self.event(label+':after_fsync')
        finally:
            if temporary.exists():
                try:
                    temporary.unlink()
                except OSError:
                    pass  # Cleanup must not replace the primary write/fsync exception.

    def durable_record(self, path, raw, *, label):
        if path.exists():
            self.confirm_durable(path, sha(raw), label=label+'_reuse')
            return
        self.atomic(path, raw, label=label, exclusive=True)

    def confirm_durable(self, path, expected, *, label):
        path = Path(path).absolute()
        read(path, expected)
        self.event(label+':before_fsync')
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        read(path, expected)
        self.event(label+':after_fsync')


@contextmanager
def file_lock(path):
    path = Path(path).absolute()
    require(path.parent == path.parent.resolve(), 'plain_lock_parent_required')
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


@contextmanager
def canonical_write_fence(root):
    # The native kernel uses BEGIN IMMEDIATE too. This fences SQLite writers even
    # when a non-program task bypasses the program-specific admission flock.
    path = root/DB
    require(path == path.resolve() and path.is_file(), 'canonical_db_required')
    connection = sqlite3.connect(path.as_uri()+'?mode=rw', uri=True, timeout=1, isolation_level=None)
    try:
        connection.execute('BEGIN IMMEDIATE')
        yield
    finally:
        if connection.in_transaction:
            connection.rollback()
        connection.close()


def policy(root, expected):
    values = {}
    for node in ast.parse(read(root/POLICY, expected)).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {'TERMINAL', 'ACTIVE'}:
                    require(target.id not in values, 'ambiguous_native_policy')
                    values[target.id] = ast.literal_eval(node.value)
    require(set(values) == {'TERMINAL', 'ACTIVE'}, 'native_policy_missing')
    for statuses in values.values():
        require(type(statuses) is set and statuses and all(type(s) is str and s == s.lower() for s in statuses), 'native_policy_invalid')
    require(not values['TERMINAL'] & values['ACTIVE'], 'native_policy_conflict')
    return values


def canonical_rows(root):
    connection = sqlite3.connect((root/DB).as_uri()+'?mode=ro', uri=True, timeout=1)
    deadline = time.monotonic()+8
    connection.set_progress_handler(lambda: int(time.monotonic()>deadline), 10000)
    try:
        connection.execute('PRAGMA query_only=ON')
        columns = ('task_id', 'task_type', 'status', 'claim_id', 'params.research_program_id',
                   'params.research_semantic_sha256', 'params.strategy_file_sha256',
                   'params.parameter_set.mode', 'lease_expires_at')
        query = 'SELECT commit_seq,'+','.join("json_extract(payload_json,'$."+k+"')" for k in columns)
        query += ' FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal LIMIT 20001'
        rows = connection.execute(query, (str(root/'14_ledgers/tasks.jsonl'),)).fetchall()
        require(len(rows)<=20000, 'canonical_task_history_bound')
        return [dict(zip(('seq', 'id', 'type', 'status', 'claim', 'program', 'semantic', 'strategy_sha', 'mode', 'lease_expires_at'), row)) for row in rows]
    finally:
        connection.close()


def recount(rows, semantic, classify, native, observed_at):
    require(observed_at.tzinfo is not None, 'observation_timezone_required')
    latest, history, claims = {}, {}, {}
    for row in rows:
        tid = row.get('id')
        require(isinstance(tid, str) and tid, 'canonical_task_identity_missing')
        latest[tid] = row
        history.setdefault(tid, []).append(row)
        if row.get('claim'):
            claims.setdefault(tid, set()).add(row['claim'])
    economic = {tid for tid, rs in history.items() if any(classify(r.get('type'), {}) == 'RESEARCH_EXECUTION' for r in rs)}
    lineage = {tid for tid in economic if tid.startswith('root-ascent-') or any(str(r.get('program') or '').startswith('carry-cashflow-development-') for r in history[tid])}
    require(ORIGINALS <= lineage, 'original_three_missing_from_canonical_history')
    require(not any(r.get('semantic') == semantic for r in rows), 'baseline_semantic_already_admitted_or_observed')
    require(not any(tid in economic and any(r.get('strategy_sha') == BASELINE_SOURCE or
                (tid.startswith('root-ascent-') and (r.get('mode') == 'baseline' or 'baseline' in tid.lower()))
                for r in rs) for tid, rs in history.items()), 'historical_baseline_without_semantic_rejected')
    expired = []
    for tid in sorted(economic):
        row = latest[tid]
        status = str(row.get('status') or '').lower()
        require(status in native['TERMINAL'], 'competing_economic_attempt')
        if status == 'stale_claim':
            try:
                expiry = datetime.fromisoformat(str(row.get('lease_expires_at')).replace('Z', '+00:00'))
                valid = expiry.tzinfo is not None and expiry <= observed_at
            except (ValueError, TypeError):
                valid = False
            require(valid, 'stale_claim_expiry_unproven')
            expired.append({'task_id': tid, 'commit_seq': row['seq'], 'lease_expires_at': row['lease_expires_at']})
    consumed = sum(max(1, len(claims.get(tid, set()))) for tid in lineage)
    require(consumed+1 <= 6, 'lineage_six_attempt_ceiling')
    return {'consumed_attempts': consumed, 'original_three_charged': True, 'new_allocation': 1, 'ceiling': 6,
            'task_ids': sorted(lineage), 'active_economic': [], 'task_metadata_sha256': sha(encoded(rows)),
            'expired_claims': expired, 'retry_authorized': False, 'scheduling_terminality_is_economic_rejection': False}


def candidate_registry(raw, new_sha, old_sha=OLD_SHA):
    registry = json.loads(raw)
    require(registry.get('schema_version') == 'governed_research_program_registry_v1', 'registry_schema')
    active = [e for e in registry['programs'] if e.get('enabled')]
    require(len(active) == 1 and active[0].get('path') == OLD_PATH and active[0].get('sha256') == old_sha, 'exact_old_v6_active_required')
    require(not any(e.get('path') == NEW_PATH for e in registry['programs']), 'v7_already_registered')
    result = copy.deepcopy(registry)
    for entry in result['programs']:
        if entry.get('enabled'):
            entry.update(enabled=False, superseded_by={'path': NEW_PATH, 'sha256': new_sha})
    result['programs'].append({'enabled': True, 'path': NEW_PATH, 'sha256': new_sha})
    return result


def worker_check(api, task, root):
    p = task['params']
    require(p.get('require_native_execution_contract_v1') is True and CAP in task.get('required_capabilities', []), 'native_flag_and_capability_required')
    expected = p['require_cashflow_worker_identity']
    require(expected['version'] == '1.1.23.108' and task['require_worker_version'] == 'V1.1.23.108', 'exact_108_required')
    gate = api.worker_gate(task, root)
    require(gate.get('dispatch_eligible') is True and gate.get('decision') == 'ALLOW' and not gate.get('blockers'), 'worker_dispatch_gate_not_allow')
    age = gate.get('canonical_runtime_age_seconds')
    require(type(age) in (int, float) and 0 <= age <= 180, 'worker_p0_stale_or_future')
    identity = gate.get('canonical_identity') or {}
    require(str(identity.get('worker_version', '')).lstrip('Vv') == expected['version'] and identity.get('runtime_instance_id'), 'worker_version_or_generation')
    for wanted, actual in [('package_hash', 'package_hash'), ('source_hash', 'runtime_source_hash'), ('manifest_identity_hash', 'manifest_identity_hash')]:
        require(identity.get(actual) == expected[wanted], 'worker_exact_identity:'+wanted)
    return identity


def rollback_behavior(api, task, root, original, old_sha):
    require(read(root/REGISTRY) == original, 'rollback_preimage_not_exact')
    candidate_registry(original, '0'*64, old_sha)
    try:
        api.validate_registered_task(task, root)
    except ValueError as error:
        require(str(error) == 'program_admission_identity', 'rollback_unexpected_admission_behavior')
    else:
        raise ValueError('rollback_still_admits_v7')
    return {'old_v6_active': True, 'v7_admission_refused': 'program_admission_identity'}


def desired_binding(task, root):
    expected = task['params']['require_cashflow_worker_identity']
    require(expected['version'] == '1.1.23.108' and task['require_worker_version'] == 'V1.1.23.108'
            and CAP in task['required_capabilities'] and task['params'].get('require_native_execution_contract_v1') is True,
            'exact_native108_task_required')
    raw = read(root/WORKER_MANIFEST)
    manifest = json.loads(raw)
    canonical = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    require(sha(canonical) == expected['manifest_identity_hash'], 'desired_manifest_not_frozen_program_identity')
    for key in ['package_hash', 'source_hash']:
        require(manifest.get(key) == expected[key], 'desired_program_identity:'+key)
    require(str(manifest.get('worker_version') or manifest.get('current_worker_version')).lstrip('Vv') == expected['version'],
            'desired_program_version')
    return sha(raw)


def wait_worker_check(api, task, root):
    manifest_sha = desired_binding(task, root)
    gate = api.worker_gate(task, root)
    if gate.get('decision') == 'ALLOW':
        worker_check(api, task, root)
    else:
        allowed = {'desired_worker_version_mismatch', 'desired_package_hash_mismatch',
                   'desired_runtime_source_hash_mismatch', 'canonical_runtime_stale', 'heartbeat_stale', 'worker_busy',
                   'required_worker_version_below_minimum', 'canonical_capabilities_missing'}
        blockers = gate.get('blockers') or []
        require(gate.get('dispatch_eligible') is False and blockers and all(
            b in allowed or b.startswith('missing_capabilities:') for b in blockers),
            'registration_wait_requires_worker_only_blockers')
    return {'desired_manifest_sha256': manifest_sha, 'observed_decision': gate['decision'],
            'observed_blockers': gate.get('blockers') or [], 'canonical_identity': gate.get('canonical_identity'),
            'registration_is_not_readiness': True}


def ensure_no_v7_task(root, task):
    require(not any(r['id'] == task['task_id'] or r.get('program') == NEW or
                    r.get('semantic') == task['params'].get('research_semantic_sha256')
                    for r in canonical_rows(root)), 'v7_task_exists_registry_restore_cannot_cancel_it')


def observe(path, before, after):
    try:
        digest = sha(read(path))
        return {'registry_state': 'PREIMAGE' if digest == before else 'CANDIDATE' if digest == after else 'FOREIGN', 'observed_registry_sha256': digest}
    except Exception as error:
        return {'registry_state': 'UNREADABLE', 'observation_error': error_info(error)}


def public(report):
    return {k: v for k, v in report.items() if k not in ('old_registry_base64', 'task')}


def change(root, directory, report, source, target, api, io, *, restoring=False):
    """Intent is durable before either registry replacement; failures never reuse preview."""
    intent_name = 'restore-intent.json' if restoring else 'intent.json'
    status = 'RESTORE_INTENT_RECOVERY_REQUIRED' if restoring else 'MUTATION_INTENT_RECOVERY_REQUIRED'
    report = dict(report, status=status, mutation_outcome='UNRESOLVED', enqueue=False)
    intent_bytes = encoded(report)
    io.durable_record(directory/intent_name, intent_bytes, label='restore_intent' if restoring else 'intent')
    report['intent_sha256'] = sha(intent_bytes)
    registry_write_completed = False
    # If this write fails, the immutable intent still states unresolved; registry is untouched.
    try:
        io.atomic(directory/'receipt.json', encoded(report), label='receipt_intent')
        io.atomic(root/REGISTRY, target, report['registry_mode'], label='registry_restore' if restoring else 'registry_enable', expected=sha(source))
        registry_write_completed = True
        require(read(root/REGISTRY) == target, 'registry_readback_failed')
        if restoring:
            report['restore_proof'] = rollback_behavior(api, report['task'], root, target, report['old_program_sha256'])
        else:
            api.validate_registered_task(report['task'], root)
            api.check_modules()
            policy(root, report['lifecycle_policy']['sha256'])
            if report.get('registration_only'):
                require(desired_binding(report['task'], root) == report['worker_identity']['desired_manifest_sha256'],
                        'desired_manifest_changed_during_registration')
        require(read(root/REGISTRY) == target, 'registry_changed_during_validation')
        status = 'RESTORED' if restoring else 'REGISTERED_NATIVE_OBSERVER_NO_ADMISSION' if report.get('registration_only') else 'ENABLED_NO_ENQUEUE'
        report.update(status=status, mutation_outcome='VERIFIED')
        io.atomic(directory/'receipt.json', encoded(report), label='receipt_final')
        return public(report)
    except Exception as primary:
        report.update(status='RECOVERY_REQUIRED', mutation_outcome='UNRESOLVED', primary_error=error_info(primary))
        report.update(observe(root/REGISTRY, report['before_registry_sha256'], report['after_registry_sha256']))
        if not restoring and report['registry_state'] == 'CANDIDATE':
            try:
                ensure_no_v7_task(root, report['task'])
                read(root/OLD_PATH, report['old_program_sha256'])
                read(root/NEW_PATH, report['new_program_sha256'])
                io.durable_record(directory/'recovery-intent.json', encoded(public(report)), label='recovery_intent')
                io.atomic(root/REGISTRY, source, report['registry_mode'], label='registry_rollback', expected=report['after_registry_sha256'])
                report['restore_proof'] = rollback_behavior(api, report['task'], root, source, report['old_program_sha256'])
                report.update(status='ROLLED_BACK', mutation_outcome='VERIFIED_PREIMAGE')
            except Exception as recovery:
                report['recovery_error'] = error_info(recovery)
        report.update(observe(root/REGISTRY, report['before_registry_sha256'], report['after_registry_sha256']))
        if report['registry_state'] == 'FOREIGN':
            report.update(status='FOREIGN_WRITE_PRESERVED', mutation_outcome='FOREIGN_NOT_OVERWRITTEN')
        elif report['registry_state'] == 'PREIMAGE' and not report.get('recovery_error'):
            if restoring and not registry_write_completed:
                report.update(status='RECOVERY_REQUIRED_PREIMAGE_OBSERVED', mutation_outcome='DURABILITY_UNCONFIRMED')
            elif report['status'] != 'ROLLED_BACK':
                report.update(status='RESTORED_WITH_RECEIPT_ERROR' if restoring else 'PREIMAGE_VERIFIED_AFTER_FAILURE', mutation_outcome='VERIFIED_PREIMAGE')
        # Failure evidence is separate from a potentially unwritable final receipt.
        report['evidence_write_errors'] = []
        for filename, label in [('failure.json', 'failure_evidence'), ('receipt.json', 'receipt_failure')]:
            try:
                io.atomic(directory/filename, encoded(report), label=label)
            except Exception as evidence_error:
                report['evidence_write_errors'].append(error_info(evidence_error))
        raise ActivationFailure(public(report)) from primary


def run(root, old_registry_sha, new_sha, api, directory, observer, *, enable=False, old_sha=OLD_SHA, io=None, register_wait=False):
    root, directory = Path(root).resolve(), Path(directory).absolute()
    io = io or FileIO()
    with file_lock(observer):
        api.check_modules()
        native = policy(root, api.policy_sha256)
        original = read(root/REGISTRY, old_registry_sha)
        read(root/OLD_PATH, old_sha)
        program = api.validate_program(json.loads(read(root/NEW_PATH, new_sha)))
        require(program['program_id'] == NEW and len(program['trials']) == 1 and program['budget']['max_executions'] == 1 and not program.get('transport_retry_policy'), 'v7_single_attempt_spec')
        trial = program['trials'][0]
        require(trial['trial_id'] == 'baseline' and not trial.get('depends_on') and not trial.get('when'), 'root_baseline_required')
        semantic = api.digest(trial['research_identity'])
        task = api.build_task(program, {'trial': trial, 'research_semantic_sha256': semantic}, root)
        claim_guard = api.verify_claim_pin_guard(root, task) if enable or register_wait else None
        candidate = candidate_registry(original, new_sha, old_sha)
        before = recount(canonical_rows(root), semantic, api.classify, native, api.now())
        identity = wait_worker_check(api, task, root) if register_wait else worker_check(api, task, root)
        if register_wait:
            api.preview(task, root, candidate, waiting=True)
        else:
            api.preview(task, root, candidate)
        restored = rollback_behavior(api, task, root, original, old_sha)
        report = {'schema_version': 'v7_registry_activation_v5', 'mission': MISSION, 'status': 'PREVIEW_PASS_NOT_ENABLED',
                  'mutation_outcome': 'NO_MUTATION_IN_THIS_PREVIEW', 'before_registry_sha256': sha(original),
                  'after_registry_sha256': sha(encoded(candidate)), 'old_registry_base64': base64.b64encode(original).decode(),
                  'registry_mode': (root/REGISTRY).stat().st_mode & 0o777, 'new_program_sha256': new_sha,
                  'old_program_sha256': old_sha, 'task': task, 'canonical_recount': before, 'worker_identity': identity,
                  'restore_proof': restored, 'preemit_and_ingest_dry_run': 'PASS', 'source_bindings_changed': False,
                  'enqueue': False, 'lifecycle_policy': {'path': POLICY, 'sha256': api.policy_sha256,
                      'terminal': sorted(native['TERMINAL']), 'active': sorted(native['ACTIVE'])},
                  'source_freeze_required': True, 'arbitrary_foreign_file_writers_serialized': False}
        report.update(registration_only=register_wait, admission=False, claim=False,
                      claim_pin_guard_proof=claim_guard,
                      preemit_and_ingest_dry_run=getattr(api, 'last_preview', 'FINITE_TEST_API_ONLY'),
                      readiness_consumer='research_program_controller.observer_candidate -> observer_candidate_bridge -> safe_task_ingestion -> /api/task/claim',
                      fixed_desired_manifest_scope=register_wait,
                      preview_scope='native_source_derived_v7_baseline_artifact_no_outcome_lineages')
        require(directory.parent == directory.parent.resolve(), 'plain_report_parent_required')
        directory.mkdir(mode=0o700, exist_ok=False)
        io.confirm_directory(directory, label='report_directory')
        io.atomic(directory/'preview.json', encoded(report), label='preview', exclusive=True)
        if not enable and not register_wait:
            io.atomic(directory/'receipt.json', encoded(report), label='preview_receipt', exclusive=True)
            return public(report)
        # No preview receipt.json is ever created for an enabling invocation.
        with file_lock(root/ADMISSION_LOCK), canonical_write_fence(root):
            api.check_modules()
            read(root/REGISTRY, old_registry_sha)
            require(recount(canonical_rows(root), semantic, api.classify, native, api.now()) == before, 'canonical_task_state_changed')
            current_worker = wait_worker_check(api, task, root) if register_wait else worker_check(api, task, root)
            require(current_worker == identity, 'worker_generation_changed')
            read(root/NEW_PATH, new_sha)
            read(root/OLD_PATH, old_sha)
            api.check_modules()
            require(policy(root, api.policy_sha256) == native, 'native_policy_changed')
            return change(root, directory, report, original, encoded(candidate), api, io)


def restore(root, intent_path, expected_intent_sha, expected_before_sha, api, observer, *, io=None):
    root, intent_path = Path(root).resolve(), Path(intent_path).absolute()
    io = io or FileIO()
    report = json.loads(read(intent_path, expected_intent_sha))
    require(report.get('schema_version') == 'v7_registry_activation_v5' and report.get('mission') == MISSION, 'intent_identity_required')
    require(report['before_registry_sha256'] == expected_before_sha, 'rollback_operator_preimage_pin')
    original = base64.b64decode(report['old_registry_base64'], validate=True)
    require(sha(original) == expected_before_sha, 'rollback_preimage_hash')
    target = encoded(candidate_registry(original, report['new_program_sha256'], report['old_program_sha256']))
    require(sha(target) == report['after_registry_sha256'], 'rollback_before_after_relation')
    with file_lock(observer), file_lock(root/ADMISSION_LOCK), canonical_write_fence(root):
        api.check_modules()
        read(root/OLD_PATH, report['old_program_sha256'])
        read(root/NEW_PATH, report['new_program_sha256'])
        ensure_no_v7_task(root, report['task'])
        current = read(root/REGISTRY)
        require(current in (original, target), 'foreign_registry_write_preserved')
        if current == original:
            io.confirm_durable(root/REGISTRY, expected_before_sha, label='preimage_confirm')
            proof = rollback_behavior(api, report['task'], root, original, report['old_program_sha256'])
            result = dict(public(report), status='PREIMAGE_VERIFIED_NO_WRITE', mutation_outcome='VERIFIED_PREIMAGE', restore_proof=proof)
            io.atomic(intent_path.parent/'recovery-readback.json', encoded(result), label='recovery_readback')
            return result
        return change(root, intent_path.parent, report, target, original, api, io, restoring=True)


class NativeAPI:
    """Native integration belongs to one fresh CLI process, never a shared embedder."""
    def __init__(self, root, pins, policy_sha256):
        require(threading.current_thread() is threading.main_thread() and threading.active_count() == 1, 'single_use_cli_required')
        require(__name__ == '__main__', 'native_adapter_cli_only')
        self.root, self.pins, self.policy_sha256 = root, pins, policy_sha256
        self.check_modules()
        os.environ['QF_ROOT'] = str(root)
        sys.path.insert(0, str(root/'10_scripts'))
        self.modules = {name: importlib.import_module(name[:-3]) for name in pins}
        self.controller = self.modules['research_program_controller.py']
        native = self.modules['native_execution_result_custody.py']
        require(callable(getattr(native, 'recompute_received', None)), 'strict_native_custody_function_missing')
        source = read(root/'10_scripts/research_program_controller.py').decode()
        require('require_native_execution_contract_v1' in source and 'recompute_received(' in source, 'controller_native_hook_missing')
        self.preview_active = False

    def check_modules(self):
        for name, expected in self.pins.items():
            read(self.root/'10_scripts'/name, expected)
        if getattr(self, '_claim_api_verified', False):
            read(self.root/CLAIM_API_PATH, CLAIM_API_SHA256)

    def verify_claim_pin_guard(self, root, task):
        require(root == self.root, 'claim_api_root_identity')
        pin = task.get('params', {}).get('require_cashflow_worker_identity')
        require(isinstance(pin, dict) and set(pin) == {
            'version', 'package_hash', 'source_hash', 'manifest_identity_hash'}, 'declared_task_pin_required')
        # Read and parse only. Importing the service would run unrelated startup.
        raw = read(root/CLAIM_API_PATH, CLAIM_API_SHA256)
        tree = ast.parse(raw)
        names = {'task_declared_runtime_pin_blockers', 'task_claim', 'claim_task_atomically'}
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
        require(len(functions) == 3 and {n.name for n in functions} == names, 'claim_guard_functions_missing')
        functions = {n.name: n for n in functions}
        def call(function, name):
            calls = [n for n in ast.walk(function) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Name) and n.func.id == name]
            require(len(calls) == 1, 'claim_guard_call_presence')
            return calls[0]
        entry = functions['task_claim']
        atomic = functions['claim_task_atomically']
        early = call(entry, 'task_declared_runtime_pin_blockers')
        final = call(atomic, 'task_declared_runtime_pin_blockers')
        acquire = call(entry, 'claim_task_atomically')
        append = call(atomic, 'v8_submit_command')
        for node, expression in [(early, 'task_declared_runtime_pin_blockers(task, body.node_id, body.worker_generation)'),
                                 (final, 'task_declared_runtime_pin_blockers(current, node_id, worker_generation)')]:
            require(ast.dump(node) == ast.dump(ast.parse(expression, mode='eval').body), 'claim_guard_arguments')
        require(early.lineno < acquire.lineno and final.lineno < append.lineno, 'claim_guard_order')
        require(any(isinstance(n, ast.For) and early in list(ast.walk(n)) for n in ast.walk(entry)), 'claim_guard_loop_required')
        require(any(isinstance(n, ast.With) and final in list(ast.walk(n)) and append in list(ast.walk(n))
                    for n in ast.walk(atomic)), 'claim_guard_atomic_lock_required')
        self._claim_api_verified = True
        return {'scope': 'PINNED_API_SOURCE_ONLY', 'api_path': CLAIM_API_PATH,
                'api_sha256': sha(raw), 'entry_guard_line': early.lineno, 'atomic_guard_line': final.lineno,
                'atomic_append_line': append.lineno, 'api_imported': False,
                'running_service_identity': 'MAIN_EXTERNAL_DEPLOYMENT_RECEIPT_REQUIRED',
                'source_freeze_required': True, 'cross_ledger_cas_claimed': False}

    def now(self):
        return datetime.now(timezone.utc)

    def validate_program(self, program):
        return self.controller.validate_program(program, self.now())

    def digest(self, value):
        return self.controller.digest(value)

    def build_task(self, *args):
        return self.controller.build_task(*args)

    def classify(self, *args):
        return self.modules['worker_dispatch_gate.py'].classify_task_risk(*args)

    def worker_gate(self, task, root):
        return self.modules['worker_dispatch_gate.py'].evaluate_worker_dispatch('local-01', required_capabilities=task['required_capabilities'],
            required_version=task['require_worker_version'], require_idle=True, root=root,
            task_risk_class='RESEARCH_EXECUTION', task_type=task['task_type'])

    def validate_registered_task(self, task, root):
        return self.controller.validate_registered_task(task, root)

    def preview(self, task, root, candidate, *, waiting=False):
        require(__name__ == '__main__' and threading.current_thread() is threading.main_thread()
                and threading.active_count() == 1, 'single_use_cli_required')
        require(not self.preview_active, 'overlapping_native_preview_refused')
        self.preview_active = True
        original = self.controller.load
        gate = self.modules['hypothesis_execution_gate.py']
        original_refresh, original_candidates = gate.load_or_refresh, gate.CANDIDATE_DIR
        class EmptyCandidateView:
            def glob(self, pattern):
                return ()
        def baseline_artifacts():
            p = task['params']
            require(task['task_type'] == 'freqtrade_min_backtest' and p.get('research_program_id') == NEW
                    and p.get('research_program_trial_id') == 'baseline' and p.get('experiment_kind') == 'BASELINE'
                    and not p.get('baseline_lineage_id'), 'private_preview_only_root_baseline')
            read(root/'11_packages/local-worker-client_windows_v1/local_worker_client.py', p['require_cashflow_worker_identity']['source_hash'])
            rows = [row for row in gate.artifact_rows() if row.get('candidate_id') == p['candidate_id']
                    and row.get('contract_sha256') == p['strategy_contract_sha256']]
            require(len(rows) == 1, 'exact_baseline_artifact_required')
            return {'artifacts': rows}, {'lineages': []}
        def load_view(path):
            return copy.deepcopy(candidate) if Path(path) == root/REGISTRY else original(path)
        # Native admission has no registry-view parameter. This one-process scope
        # is entered only under the observer lock and is always unwound.
        self.controller.load = load_view
        gate.CANDIDATE_DIR = EmptyCandidateView()
        gate.load_or_refresh = baseline_artifacts
        try:
            annotated = copy.deepcopy(task)
            require(self.modules['hypothesis_execution_gate.py'].annotate_task(annotated).get('status') == 'PASS', 'pre_emit_not_pass')
            result = self.modules['safe_task_ingestion.py'].ingest_tasks([annotated], source='observer_candidate_bridge_v2',
                protect_hot=True, dry_run=True, write_evidence=False, payload_label='v7_activation_preview',
                capacity_budget=self.modules['observer_candidate_bridge.py'].trusted_program_capacity_budget([annotated]))
            manifest = result.get('manifest') or {}
            require(not manifest.get('skipped') and not manifest.get('canonical_transaction'), 'ingestion_preview_side_effect_or_skip')
            if waiting and manifest.get('errors'):
                errors = manifest['errors']
                require(len(errors) == 1 and not manifest.get('ingested') and str(errors[0].get('error', '')).startswith(
                    ('worker_pool_dispatch_deferred:', 'worker_dispatch_blocked:')), 'not_worker_only_ingestion_denial')
                self.modules['safe_task_ingestion.py'].validate_task_semantics(annotated)
                budget = self.modules['observer_candidate_bridge.py'].trusted_program_capacity_budget([annotated])
                capacity = self.modules['capacity_guard.py'].current_policy(root, **budget)
                require(capacity.get('admission_allowed') is True, 'native_capacity_preflight_denied')
                self.last_preview = {'pre_emit': 'PASS', 'ingestion': 'WORKER_ONLY_DENY',
                                     'nonworker_semantics': 'PASS', 'capacity': 'PASS',
                                     'shared_cache_writes': False, 'outcome_lineages_read': False}
            else:
                require(not manifest.get('errors') and [r['task_id'] for r in manifest.get('ingested', [])] == [task['task_id']],
                        'ingestion_dry_run_not_exact_pass')
                self.last_preview = {'pre_emit': 'PASS', 'ingestion': 'DRY_RUN_PASS',
                                     'shared_cache_writes': False, 'outcome_lineages_read': False}
        finally:
            self.controller.load = original
            gate.load_or_refresh, gate.CANDIDATE_DIR = original_refresh, original_candidates
            self.preview_active = False


def main():
    sys.dont_write_bytecode = True
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('/opt/quant-fabric'))
    parser.add_argument('--old-registry-sha256', required=True)
    parser.add_argument('--new-program-sha256', required=True)
    parser.add_argument('--module-pins', type=Path, required=True)
    parser.add_argument('--module-pins-sha256', required=True)
    parser.add_argument('--lifecycle-policy-sha256', required=True)
    parser.add_argument('--report-dir', type=Path, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--enable', action='store_true')
    modes.add_argument('--register-wait', action='store_true', help='Register the frozen plan only; keep native observer/ingestion/claim gates unchanged')
    modes.add_argument('--restore', type=Path)
    parser.add_argument('--intent-sha256')
    args = parser.parse_args()
    require(args.root == Path('/opt/quant-fabric'), 'main_exact_hub_root_required')
    allowed = args.root/'04_reports'/MISSION
    require(args.report_dir.absolute().is_relative_to(allowed), 'report_scope')
    if args.restore:
        require(args.restore.absolute().is_relative_to(allowed) and args.intent_sha256, 'pinned_mission_intent_required')
        require(json.loads(read(args.restore, args.intent_sha256))['new_program_sha256'] == args.new_program_sha256,
                'restore_operator_program_pin')
    pins = json.loads(read(args.module_pins, args.module_pins_sha256))
    mandatory = {'research_program_controller.py', 'native_execution_result_custody.py', 'qf_native_execution_contract.py',
                 'safe_task_ingestion.py', 'hypothesis_execution_gate.py', 'worker_dispatch_gate.py', 'observer_candidate_bridge.py', 'v8_canonical_kernel.py', 'capacity_guard.py'}
    require(set(pins) == mandatory, 'complete_main_reviewed_module_pins_required')
    api = NativeAPI(args.root, pins, args.lifecycle_policy_sha256)
    observer = Path('/run/lock/quant-fabric-research-observer.lock')
    try:
        result = restore(args.root, args.restore, args.intent_sha256, args.old_registry_sha256, api, observer) if args.restore else run(
            args.root, args.old_registry_sha256, args.new_program_sha256, api, args.report_dir, observer, enable=args.enable, register_wait=args.register_wait)
        print(json.dumps(result, sort_keys=True))
    except ActivationFailure as error:
        print(json.dumps(error.result, sort_keys=True), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
