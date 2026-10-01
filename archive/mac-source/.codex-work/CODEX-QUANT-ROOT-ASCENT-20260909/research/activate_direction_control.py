"""Registry-only activation and intent-bound recovery; never enqueue/cancel tasks.

Recovery is for v2 intents created by this version only, NOT the already committed
2026-09-09 17:07:33 activation. Inspect with --recover-intent PATH --intent-sha256
SHA; add --apply only after independent inspection. A visible commit marker is
irreversible here: recovery confirms its durability and repairs receipt only.
Without a marker, rollback requires unchanged canonical history and no v8 work.
"""
import argparse
import copy
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import signal
import sys

ROOT = Path('/opt/quant-fabric')
REPORT = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
OLD = 'carry-cashflow-development-20260909-v7'
NEW = 'carry-cashflow-development-20260909-v8'
REG = ROOT / '09_configs/research_programs_v1.json'
OLD_SHA = '5a55a3629e95e11b9b714983ac9310a215d30bcf80f9a0bf139693cf3a5882bb'
NEW_SHA = '50b2f5f18c33aa4102b7a87f35b5e48902a8f57b3fea2f6f1cd12fa5fa78caf6'
REG_SHA = 'f5d1634428845bf8b53d2e73b42234d1ab20838fc13f7cfcc53aecc05b6b1a36'
OLD_PATH = '11_packages/research_programs/' + OLD + '/program.json'
NEW_PATH = '11_packages/research_programs/' + NEW + '/program.json'
HELPER = REPORT / 'research/v7-activation-v6/enable_v7.py'
SCHEMA = 'direction_control_registration_intent_v2'
TASK_ID = 'root-ascent-20260909-v8-direction-control-001'
SOURCE_SHA = '11003a310a2d3705076f96bab7fbec38d06ad7c7ccb9a2923a73f6de13874d3d'
FREEZER_SHA = 'c64dee648bee2c61a800908e4c44aaa627cd472d7c188eee73461656a4450fa9'
RECOMPUTE_SHA = '49e4528a87d452669e52b52093888219ffa26a435c330ad016fd15d004a41733'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, code):
    if not condition:
        raise ValueError(code)


def history_sha(rows):
    return sha(json.dumps(rows, sort_keys=True, allow_nan=False).encode())


def candidate(raw):
    d = json.loads(raw)
    active = [r for r in d['programs'] if r.get('enabled')]
    require(d.get('schema_version') == 'governed_research_program_registry_v1', 'registry_schema')
    require(len(active) == 1 and active[0]['path'] == OLD_PATH and active[0]['sha256'] == OLD_SHA, 'exact_old_registry_required')
    require(not any(r['path'] == NEW_PATH for r in d['programs']), 'already_registered_no_repeat')
    r = copy.deepcopy(d)
    for row in r['programs']:
        if row.get('enabled'):
            row.update(enabled=False, completed_followed_by={'path':NEW_PATH,'sha256':NEW_SHA},
                       historical_economic_result_preserved=True)
    r['programs'].append({'enabled':True,'path':NEW_PATH,'sha256':NEW_SHA})
    return r


def budget(rows, semantic, source, native, classify, observed_at):
    require(observed_at.tzinfo is not None and observed_at.utcoffset() is not None, 'observation_timezone_required')
    latest, histories, claims = {}, {}, {}
    for row in rows:
        tid = row.get('id')
        require(isinstance(tid, str) and tid, 'canonical_task_identity_missing')
        latest[tid] = row
        histories.setdefault(tid, []).append(row)
        if row.get('claim'):
            claims.setdefault(tid,set()).add(row['claim'])
    economic = {tid for tid, rs in histories.items() if any(
        classify(r.get('type'), {}) == 'RESEARCH_EXECUTION' for r in rs)}
    for tid, rs in histories.items():
        for row in rs:
            owned = tid.startswith('root-ascent-') or str(row.get('program') or '').startswith('carry-cashflow-development-')
            require(not owned or classify(row.get('type'), {}) != 'UNKNOWN', 'unknown_owned_task_risk')
    lineage = {tid for tid in economic if tid.startswith('root-ascent-') or any(
        str(r.get('program') or '').startswith('carry-cashflow-development-') for r in histories[tid])}
    expected = {'root-ascent-20260909-carry-001','root-ascent-20260909-carry-001-r1',
                'root-ascent-20260909-carry-001-r1-compat1','root-ascent-20260909-v7-baseline-001'}
    require(lineage == expected, 'unreviewed_lineage_attempt_or_missing_history')
    require(latest['root-ascent-20260909-v7-baseline-001']['status'] == 'completed', 'v7_completed_result_required')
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
            expired.append({'task_id': tid, 'lease_expires_at': row['lease_expires_at']})
    require(not any(r.get('semantic') == semantic or r.get('strategy_sha') == source for r in rows), 'duplicate_semantic_or_strategy')
    consumed = sum(max(1,len(claims.get(t,set()))) for t in lineage)
    require(consumed == 4 and consumed + 1 <= 6, 'lineage_attempt_budget')
    return {'attempts_charged':consumed,'ceiling':6,'allocation':1,'remaining_unallocated':1,
            'tasks':sorted(lineage),'refund':0,'expired_claims':expired,'task_metadata_sha256':history_sha(rows)}


class RegistrationInterrupted(RuntimeError):
    pass


class RegistrationFailure(RuntimeError):
    def __init__(self, result):
        self.result = result
        super().__init__(result['status'])


@contextmanager
def interruption_guard():
    interrupted = False
    def handler(signum, frame):
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            raise RegistrationInterrupted('termination_requested')
    previous = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        for s in previous:
            signal.signal(s, handler)
        yield
    finally:
        for s, saved in previous.items():
            signal.signal(s, saved)


def commit_bytes(old, intent_hash, after_hash):
    return old.encoded({'schema': 'direction_control_commit_v2', 'intent_sha256': intent_hash,
                        'registry_sha256': after_hash, 'program_sha256': NEW_SHA})


def load_intent(old, path, expected_hash):
    raw = old.read(path, expected_hash)
    intent = json.loads(raw)
    require(raw == old.encoded(intent), 'canonical_intent_bytes_required')
    require(intent.get('schema') == SCHEMA and intent.get('program_sha256') == NEW_SHA,
            'v2_intent_required_legacy_registration_not_recoverable')
    require(intent.get('before_registry_sha256') == REG_SHA and intent.get('task_id') == TASK_ID
            and intent.get('strategy_sha256') == SOURCE_SHA, 'intent_identity')
    before = old.read(path.parent / 'registry.preimage.json', REG_SHA)
    after = old.encoded(candidate(before))
    require(sha(after) == intent['after_registry_sha256'], 'intent_registry_relation')
    require(isinstance(intent.get('semantic_sha256'), str) and len(intent['semantic_sha256']) == 64,
            'intent_semantic_identity')
    return intent, before, after


def recovery_state(root, directory, intent, old, rows):
    current = old.read(root / '09_configs/research_programs_v1.json')
    intent_hash = sha(old.encoded(intent))
    commit = directory / 'commit.json'
    if commit.exists():
        old.read(commit, sha(commit_bytes(old, intent_hash, intent['after_registry_sha256'])))
        return 'COMMITTED_RECEIPT_REPAIR_ONLY' if sha(current) == intent['after_registry_sha256'] else 'COMMITTED_REGISTRY_MOVED_PRESERVED'
    if sha(current) not in {intent['before_registry_sha256'], intent['after_registry_sha256']}:
        return 'FOREIGN_WRITE_PRESERVED'
    if any(r.get('id') == intent['task_id'] or r.get('program') == NEW
           or r.get('semantic') == intent['semantic_sha256'] or r.get('strategy_sha') == intent['strategy_sha256']
           for r in rows):
        return 'WORK_OBSERVED_PRESERVED'
    if history_sha(rows) != intent['budget']['task_metadata_sha256']:
        return 'TASK_HISTORY_CHANGED_PRESERVED'
    return 'PREIMAGE_VERIFY_ONLY' if sha(current) == intent['before_registry_sha256'] else 'UNCOMMITTED_ROLLBACK_ELIGIBLE'


def reconcile(root, directory, intent, before, after, old, io, install, guard, *, apply=False):
    """Caller holds observer/admission locks and canonical SQLite writer fence."""
    rows = old.canonical_rows(root)
    state = recovery_state(root, directory, intent, old, rows)
    result = {'schema': SCHEMA, 'status': state, 'intent_sha256': sha(old.encoded(intent)),
              'observed_registry_sha256': sha(old.read(root / '09_configs/research_programs_v1.json')),
              'registry_written': False, 'enqueue': False, 'formal_acceptance': False}
    if not apply or state in {'FOREIGN_WRITE_PRESERVED', 'COMMITTED_REGISTRY_MOVED_PRESERVED',
                             'WORK_OBSERVED_PRESERVED', 'TASK_HISTORY_CHANGED_PRESERVED'}:
        return result
    registry = root / '09_configs/research_programs_v1.json'
    if state == 'COMMITTED_RECEIPT_REPAIR_ONLY':
        io.confirm_durable(directory / 'commit.json', sha(commit_bytes(old, result['intent_sha256'], sha(after))), label='commit_reconfirm')
        old.read(registry, sha(after))
        result['status'] = 'REGISTERED_NATIVE_OBSERVER_NO_ENQUEUE'
        result['commit_sha256'] = sha(commit_bytes(old, result['intent_sha256'], sha(after)))
    else:
        # Recheck immediately before restoration. No task or claim may be undone.
        guard()
        require(recovery_state(root, directory, intent, old, old.canonical_rows(root)) == state,
                'recovery_state_changed_no_restore')
        if state == 'UNCOMMITTED_ROLLBACK_ELIGIBLE':
            install(registry, before, intent['metadata'], expected_sha256=sha(after))
            result['registry_written'] = True
        old.read(registry, sha(before))
        io.confirm_durable(registry, sha(before), label='preimage_confirm')
        result['status'] = 'ROLLED_BACK' if result['registry_written'] else 'PREIMAGE_VERIFIED_NO_WRITE'
    result['observed_registry_sha256'] = sha(old.read(registry))
    io.atomic(directory / 'receipt.json', old.encoded(result), label='recovery_receipt')
    return result


def register_transaction(root, directory, intent, before, after, old, io, install, validate, guard):
    """commit.json is authoritative; receipt.json is a repairable projection."""
    registry = root / '09_configs/research_programs_v1.json'
    require(not (directory / 'commit.json').exists(), 'existing_commit_no_repeat')
    require(sha(before) == intent['before_registry_sha256'] and sha(after) == intent['after_registry_sha256'], 'transaction_bytes')
    io.durable_record(directory / 'intent.json', old.encoded(intent), label='intent')
    intent_hash = sha(old.encoded(intent))
    with interruption_guard():
        try:
            guard()
            io.atomic(directory / 'receipt.json', old.encoded({'schema': SCHEMA, 'status': 'INTENT_UNRESOLVED',
                      'intent_sha256': intent_hash}), label='receipt_intent')
            install(registry, after, intent['metadata'], expected_sha256=sha(before))
            validate()
            old.read(registry, sha(after))
            io.durable_record(directory / 'commit.json', commit_bytes(old, intent_hash, sha(after)), label='commit')
            result = reconcile(root, directory, intent, before, after, old, io, install, guard, apply=True)
            require(result['status'] == 'REGISTERED_NATIVE_OBSERVER_NO_ENQUEUE', 'commit_registry_changed')
            return result
        except BaseException as primary:
            result = {'schema': SCHEMA, 'status': 'RECOVERY_REQUIRED', 'intent_sha256': intent_hash,
                      'error': old.error_info(primary), 'enqueue': False, 'formal_acceptance': False}
            try:
                result.update(reconcile(root, directory, intent, before, after, old, io, install, guard, apply=True))
            except BaseException as recovery:
                result['recovery_error'] = old.error_info(recovery)
            # A failure record is an invocation error, not an assertion of rollback.
            # Receipt success is valid only with the exact commit marker and registry.
            try:
                io.atomic(directory / 'failure.json', old.encoded(result), label='failure_evidence')
            except BaseException:
                pass  # Durable intent/commit and live readback remain authoritative.
            raise RegistrationFailure(result) from primary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--test-receipt-sha256')
    p.add_argument('--recover-intent', type=Path)
    p.add_argument('--intent-sha256')
    args = p.parse_args()
    require(not sys.flags.optimize, 'optimized_python_forbidden')
    require(bool(args.recover_intent) == bool(args.intent_sha256), 'recovery_intent_and_hash_required')
    require(args.recover_intent is not None or args.test_receipt_sha256, 'test_receipt_hash_required')
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(REPORT/'research'),str(ROOT/'10_scripts')]
    from deploy_api_pin_guard import host_identity, metadata, install, frozen, record
    host = host_identity()
    assert sha(HELPER.read_bytes()) == '32590f00fc40d9eef5127c9e081f7d769d18c4e7205d65c2a81b89a448a90566'
    spec = importlib.util.spec_from_file_location('prior_activation_io',HELPER)
    old = importlib.util.module_from_spec(spec); spec.loader.exec_module(old)
    pins = json.loads((REPORT/'research/v7-activation-pins.json').read_bytes())
    def check_pins():
        for name, digest in pins.items():
            assert sha((ROOT/'10_scripts'/name).read_bytes()) == digest, 'native_module_drift:' + name
        assert sha((ROOT/OLD_PATH).read_bytes()) == OLD_SHA
        assert sha((ROOT/NEW_PATH).read_bytes()) == NEW_SHA
        assert sha((ROOT/'06_services/cloud-hub-api/main.py').read_bytes()) == '269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92'
        assert sha((ROOT/'00_root_seed/current_root_package.json').read_bytes()) == 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
    check_pins()
    import worker_dispatch_gate as dispatch
    policy_path = ROOT/'10_scripts/task_lifecycle_closure_audit.py'
    policy_hash = sha(old.read(policy_path))
    native = old.policy(ROOT, policy_hash)
    io = old.FileIO()
    if args.recover_intent:
        intent_path = args.recover_intent.absolute()
        scope = REPORT/'research/direction-control-v8'
        require(intent_path == intent_path.resolve() and intent_path.name == 'intent.json'
                and intent_path.parent.parent == scope, 'scoped_plain_intent_required')
        with old.file_lock(Path('/run/lock/quant-fabric-research-observer.lock')), \
                old.file_lock(ROOT/'14_ledgers/.research_program_admission.lock'), old.canonical_write_fence(ROOT):
            intent, before, after = load_intent(old, intent_path, args.intent_sha256)
            def recovery_guard():
                check_pins()
                old.read(policy_path, policy_hash)
                count = budget(old.canonical_rows(ROOT), intent['semantic_sha256'], intent['strategy_sha256'],
                               native, dispatch.classify_task_risk, datetime.now(timezone.utc))
                require(count == intent['budget'], 'task_history_changed_no_restore')
            with interruption_guard():
                result = reconcile(ROOT, intent_path.parent, intent, before, after, old, io, install,
                                   recovery_guard, apply=args.apply)
            print(json.dumps(result))
        return
    test_path = REPORT/'research/direction-control-tests/TEST_RECEIPT.json'
    assert sha(test_path.read_bytes()) == args.test_receipt_sha256
    tests = json.loads(test_path.read_bytes())
    assert tests['passed'] is True and tests['tests'] >= 12
    require(tests.get('main_source_sha256') == FREEZER_SHA and tests.get('derived_source_sha256') == SOURCE_SHA
            and tests.get('v7_evidence_sha256') == RECOMPUTE_SHA, 'test_receipt_candidate_binding')
    import research_program_controller as controller
    import hypothesis_execution_gate as gate
    import safe_task_ingestion as ingestion
    import observer_candidate_bridge as observer
    now = datetime.now(timezone.utc)
    program = controller.validate_program(json.loads((ROOT/NEW_PATH).read_bytes()),now)
    assert len(program['trials']) == 1 and program['budget']['max_executions'] == 1 and not program.get('transport_retry_policy')
    trial = program['trials'][0]
    semantic = controller.digest(trial['research_identity'])
    task = controller.build_task(program,{'trial':trial,'research_semantic_sha256':semantic},ROOT)
    require(task['task_id'] == TASK_ID and task['params']['strategy_file_sha256'] == SOURCE_SHA, 'exact_frozen_task_required')
    out = REPORT/'research/direction-control-v8'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    with old.file_lock(Path('/run/lock/quant-fabric-research-observer.lock')):
        before = old.read(REG,REG_SHA)
        new_registry = candidate(before)
        after = old.encoded(new_registry)
        count = budget(old.canonical_rows(ROOT),semantic,SOURCE_SHA,native,dispatch.classify_task_risk,datetime.now(timezone.utc))
        eligibility = dispatch.evaluate_worker_dispatch('local-01',required_capabilities=task['required_capabilities'],
            required_version=task['require_worker_version'],require_idle=True,root=ROOT,
            task_risk_class='RESEARCH_EXECUTION',task_type=task['task_type'])
        assert eligibility.get('dispatch_eligible') and eligibility['decision'] == 'ALLOW'
        identity = eligibility['canonical_identity']; wanted = task['params']['require_cashflow_worker_identity']
        for key, actual in [('package_hash','package_hash'),('source_hash','runtime_source_hash'),('manifest_identity_hash','manifest_identity_hash')]:
            assert identity[actual] == wanted[key]
        assert 0 <= eligibility['canonical_runtime_age_seconds'] <= 180
        # Private one-process registry view. The exact root-level min-backtest
        # consumes only its fresh artifact, never fee/OOS lineage eligibility.
        old_load, old_refresh = controller.load, gate.load_or_refresh
        controller.load = lambda path: copy.deepcopy(new_registry) if Path(path)==REG else old_load(path)
        try:
            artifacts = [r for r in gate.artifact_rows() if r.get('candidate_id')==task['params']['candidate_id'] and r.get('contract_sha256')==task['params']['strategy_contract_sha256']]
            assert len(artifacts)==1 and task['task_type']=='freqtrade_min_backtest' and not task['params'].get('baseline_lineage_id')
            gate.load_or_refresh = lambda: ({'artifacts':artifacts},{'lineages':[]})
            annotated = copy.deepcopy(task)
            assert gate.annotate_task(annotated)['status']=='PASS'
            preview = ingestion.ingest_tasks([annotated],source='observer_candidate_bridge_v2',protect_hot=True,
                dry_run=True,write_evidence=False,payload_label='direction_control_v8_preview',
                capacity_budget=observer.trusted_program_capacity_budget([annotated]))
            m = preview['manifest']
            assert not m.get('errors') and not m.get('skipped') and not m.get('canonical_transaction')
            assert [r['task_id'] for r in m.get('ingested',[])]==[task['task_id']]
            controller.validate_registered_task(task,ROOT)
        finally:
            controller.load,gate.load_or_refresh=old_load,old_refresh
        try:
            controller.validate_registered_task(task,ROOT)
        except ValueError as e:
            assert str(e)=='program_admission_identity'
        else:
            raise AssertionError('preimage_still_admits_new_control')
        out.mkdir(mode=0o700, exist_ok=False)
        io.confirm_directory(out, label='report_directory')
        frozen(out/'registry.preimage.json',before)
        proof={'host':host,'timestamp':datetime.now(timezone.utc).isoformat(),'program_sha256':NEW_SHA,
            'before_registry_sha256':sha(before),'after_registry_sha256':sha(after),'budget':count,
            'worker_identity':identity,'pre_emit':'PASS','ingestion':'DRY_RUN_PASS','enqueue_by_builder':False,
            'rollback_behavior':'prior_registry_rejects_unregistered_new_program','formal_acceptance':False,
            'test_receipt_sha256':args.test_receipt_sha256,'module_pins':pins}
        record(out/'preview.json',proof)
        if not args.apply:
            print(json.dumps({'status':'PREVIEW_PASS','proof':str(out/'preview.json')})); return
        info=metadata(REG)
        with old.file_lock(ROOT/'14_ledgers/.research_program_admission.lock'),old.canonical_write_fence(ROOT):
            def task_guard():
                check_pins()
                old.read(policy_path, policy_hash)
                require(budget(old.canonical_rows(ROOT),semantic,SOURCE_SHA,native,dispatch.classify_task_risk,
                               datetime.now(timezone.utc)) == count, 'canonical_task_history_changed')
            task_guard()
            fresh = dispatch.evaluate_worker_dispatch('local-01',required_capabilities=task['required_capabilities'],
                required_version=task['require_worker_version'],require_idle=True,root=ROOT,
                task_risk_class='RESEARCH_EXECUTION',task_type=task['task_type'])
            require(fresh.get('dispatch_eligible') and fresh.get('decision') == 'ALLOW'
                    and 0 <= fresh['canonical_runtime_age_seconds'] <= 180
                    and fresh['canonical_identity'] == identity, 'worker_changed_before_registration')
            old.read(REG,REG_SHA)
            intent = dict(proof, schema=SCHEMA, metadata=info, task_id=TASK_ID,
                          strategy_sha256=SOURCE_SHA, semantic_sha256=semantic, status='INTENT_UNRESOLVED')
            result = register_transaction(ROOT, out, intent, before, after, old, io, install,
                                          lambda: controller.validate_registered_task(task,ROOT), task_guard)
        print(json.dumps({'status':result['status'],'receipt':str(out/'receipt.json'),
                          'sha256':sha((out/'receipt.json').read_bytes())}))


if __name__=='__main__':
    try:
        main()
    except RegistrationFailure as error:
        print(json.dumps(error.result))
        raise SystemExit(1)
