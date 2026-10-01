"""LOCAL candidate for Main: exact v9 registry-only adapter, never enqueue.

Imports the corrected v2 transaction implementation unchanged. CLI execution is
Main-owned and requires an explicit fresh registry preimage hash. No retry of v8.
"""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
from wait_policy_umbrella import check_wait, recheck_wait, wait_fields, WaitReceiptIO

ROOT = Path('/opt/quant-fabric')
REPORT = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
OLD = 'carry-cashflow-development-20260909-v8'
NEW = 'carry-cashflow-development-20260909-v9'
PARENT_TASK = 'root-ascent-20260909-v8-direction-control-001'
TASK_ID = PARENT_TASK + '-io-repair1'
OLD_PATH = '11_packages/research_programs/' + OLD + '/program.json'
NEW_PATH = '11_packages/research_programs/' + NEW + '/program.json'
OLD_SHA = '50b2f5f18c33aa4102b7a87f35b5e48902a8f57b3fea2f6f1cd12fa5fa78caf6'
NEW_SHA = '0e37032db1ae7db34088505ec7b13ab59e65677275aa869c0311dda4037be756'
TASK_SHA = '0d8e60aa93ddfe5901fa20975489f548dc457b9d288478d6ac244aceb45a0961'
SOURCE_SHA = '11003a310a2d3705076f96bab7fbec38d06ad7c7ccb9a2923a73f6de13874d3d'
FAIL_SHA = 'ea57f419b9adfdf17a36754bf2a3559a4cf508d9014097b0c3dad1cd0974aafa'
FREEZE_SHA = '3cc21c25c07543a4099c95ab49c7c768f27ee02eb048e625b8f21d81f5fef3d2'
REVIEW_SHA = '5f0cb65f55ebbc9c5f576f9df4fb17ca1ac537c0a2c5d28f82bf3670bb082b1b'
WORKER_RECEIPT_SHA = '1bff8f349887ffc669861eccb0dff834b3ba4b60ebb1ae382409d9d598a869ee'
BASE_SHA = '51375b91d88093dfa6b6de0d4d47b4b305d907398315549f511650ea83aeab48'
IO_SHA = '32590f00fc40d9eef5127c9e081f7d769d18c4e7205d65c2a81b89a448a90566'
INSTALL_SHA = '48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
CAP = 'research_artifact_compact_workspace_v1'
WORKER = {'version': '1.1.23.109',
          'package_hash': '21a86ce4800f5414a60d05ab41be0149ceceae909d29ed938af53f706a10368f',
          'source_hash': 'd2bcecd6c20c253764370e9667d728f44a428c8ac3c9e09caa5a820bf116416d',
          'manifest_identity_hash': '32294baa104b986f5d2996995bc3af9ad800599345191a3aac3d5cfa1bbf33db'}
PINS = {
    'research_program_controller.py': 'a1b8f1d6b17aab8a0c5d062c668d274829a5675e9086760a5eb831e0d0692831',
    'research_program_recovery.py': '7f0ecb195c52d8ac3759fa4659102016450a589a2f804e7f348777a9625e42b4',
    'worker_dispatch_gate.py': 'b3559a151358afa66ee489f51eca472a49790e212da2bd557833e4eb1f2ddfad',
    'task_lifecycle_closure_audit.py': 'be0e651f7c146e4d4d7c6c5e63930d9939b9d6c2ef1a57b1af12327dcd0af9ca',
    'safe_task_ingestion.py': '39f7aa243b4ff45481b53223760eda874cc776c86d9e0079fccd7789a6c1f825',
    'development_economic_interpretation.py': '1f75b7a1287edcde5a776474f0de790aeef3eb404802d52893d65bf16c5547f6',
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, code):
    if not condition:
        raise ValueError(code)


def load_module(name, path, expected):
    require(path.is_file() and path == path.resolve() and sha(path.read_bytes()) == expected, 'module_pin:' + name)
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def candidate(raw):
    before = json.loads(raw)
    require(before.get('schema_version') == 'governed_research_program_registry_v1', 'registry_schema')
    active = [r for r in before['programs'] if r.get('enabled')]
    require(len(active) == 1 and active[0]['path'] == OLD_PATH and active[0]['sha256'] == OLD_SHA, 'exact_v8_active_required')
    require(not any(r['path'] == NEW_PATH for r in before['programs']), 'v9_already_registered_no_repeat')
    after = copy.deepcopy(before)
    for row in after['programs']:
        if row.get('enabled'):
            row.update(enabled=False, engineering_followed_by={'path': NEW_PATH, 'sha256': NEW_SHA},
                       historical_task_attempt_preserved=True, historical_attempt_charged=True)
    after['programs'].append({'enabled': True, 'path': NEW_PATH, 'sha256': NEW_SHA})
    return after


def primitives(path, registry_sha):
    require(isinstance(registry_sha, str) and re.fullmatch('[0-9a-f]{64}', registry_sha), 'registry_hash_required')
    core = load_module('private_v9_transaction', path, BASE_SHA)
    core.OLD, core.NEW, core.OLD_PATH, core.NEW_PATH = OLD, NEW, OLD_PATH, NEW_PATH
    core.OLD_SHA, core.NEW_SHA, core.REG_SHA = OLD_SHA, NEW_SHA, registry_sha
    core.TASK_ID, core.SOURCE_SHA = TASK_ID, SOURCE_SHA
    core.SCHEMA = 'v9_local_materialization_registration_intent_v2'
    core.candidate = candidate
    original_state = core.recovery_state

    def state(root, directory, intent, old, rows):
        result = original_state(root, directory, intent, old, rows)
        if result != 'WORK_OBSERVED_PRESERVED':
            return result
        proof = intent.get('predecessor') or {}
        parent = [r for r in rows if r.get('id') == PARENT_TASK]
        related = [r for r in rows if r.get('id') == TASK_ID or r.get('program') == NEW
                   or r.get('semantic') == intent['semantic_sha256'] or r.get('strategy_sha') == SOURCE_SHA]
        if (not parent or any(r.get('id') != PARENT_TASK for r in related)
                or proof.get('failure_sha256') != FAIL_SHA or proof.get('task_id') != PARENT_TASK
                or core.history_sha(parent) != proof.get('task_metadata_sha256')
                or core.history_sha(rows) != intent['budget']['task_metadata_sha256']):
            return result
        current = sha(old.read(root / '09_configs/research_programs_v1.json'))
        return 'PREIMAGE_VERIFY_ONLY' if current == intent['before_registry_sha256'] else 'UNCOMMITTED_ROLLBACK_ELIGIBLE'

    core.recovery_state = state
    return core


def budget(core, rows, semantic, native, classify, now, proof):
    parent = [r for r in rows if r.get('id') == PARENT_TASK]
    require(parent and parent[-1].get('status') == 'failed', 'v8_stable_failed_required')
    require(proof.get('task_id') == PARENT_TASK and proof.get('failure_sha256') == FAIL_SHA
            and proof.get('economic_identity_unchanged') is True
            and proof.get('task_metadata_sha256') == core.history_sha(parent), 'v8_failure_proof_required')
    claims = {r['claim'] for r in parent if r.get('claim')}
    require(isinstance(proof.get('claim_id'), str) and bool(proof['claim_id'])
            and claims == {proof['claim_id']}, 'v8_exact_single_claim_required')
    require(all(r.get('type') == 'freqtrade_min_backtest' and r.get('program') == OLD
                and r.get('semantic') == semantic and r.get('strategy_sha') == SOURCE_SHA for r in parent), 'v8_identity_drift')
    count = core.budget([r for r in rows if r.get('id') != PARENT_TASK], semantic, SOURCE_SHA, native, classify, now)
    count.update(attempts_charged=5, remaining_unallocated=0,
                 tasks=sorted(count['tasks'] + [PARENT_TASK]), task_metadata_sha256=core.history_sha(rows))
    return count


def check_worker(dispatch, task, root):
    result = dispatch.evaluate_worker_dispatch('local-01', required_capabilities=task['required_capabilities'],
        required_version=task['require_worker_version'], require_idle=True, root=root,
        task_risk_class='RESEARCH_EXECUTION', task_type=task['task_type'])
    require(result.get('dispatch_eligible') is True and result.get('decision') == 'ALLOW'
            and 0 <= result['canonical_runtime_age_seconds'] <= 180, 'worker109_not_fresh_idle_eligible')
    identity = result['canonical_identity']
    require(str(identity.get('worker_version', '')).lstrip('Vv') == WORKER['version'], 'worker109_version')
    for expected, actual in [('package_hash', 'package_hash'), ('source_hash', 'runtime_source_hash'),
                             ('manifest_identity_hash', 'manifest_identity_hash')]:
        require(identity.get(actual) == WORKER[expected], 'worker109_pin:' + expected)
    return copy.deepcopy(WORKER)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--registry-sha256', required=True)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--register-wait', action='store_true', help='Registration-only exact native DEFER; --apply still required for registry write')
    parser.add_argument('--recover-intent', type=Path)
    parser.add_argument('--intent-sha256')
    args = parser.parse_args()
    require(not sys.flags.optimize, 'optimized_python_forbidden')
    require(bool(args.recover_intent) == bool(args.intent_sha256), 'recovery_pair_required')
    sys.dont_write_bytecode = True
    core = primitives(REPORT / 'research/local-materialization-recovery/activation/transaction_core_v2.py', args.registry_sha256)
    old = load_module('v9_native_io', REPORT / 'research/v7-activation-v6/enable_v7.py', IO_SHA)
    deploy = load_module('v9_registry_io', REPORT / 'research/deploy_api_pin_guard.py', INSTALL_SHA)
    host = deploy.host_identity()
    area = REPORT / 'research/local-materialization-recovery'
    reg = ROOT / '09_configs/research_programs_v1.json'

    def pins():
        for name, digest in PINS.items():
            old.read(ROOT / '10_scripts' / name, digest)
        old.read(ROOT / OLD_PATH, OLD_SHA)
        old.read(ROOT / NEW_PATH, NEW_SHA)
        old.read(ROOT / '06_services/cloud-hub-api/main.py', '269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92')
        old.read(ROOT / '00_root_seed/current_root_package.json', 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d')
        old.read(area / 'freeze-receipt.json', FREEZE_SHA)
        review = json.loads(old.read(area / 'review/SUCCESSOR_TEST_RECEIPT.json', REVIEW_SHA))
        require(review.get('passed') is True and review.get('tests') == 54, 'review_required')

    pins()
    sys.path.insert(0, str(ROOT / '10_scripts'))
    import research_program_controller as controller
    import research_program_recovery as recovery
    import worker_dispatch_gate as dispatch
    native = old.policy(ROOT, PINS['task_lifecycle_closure_audit.py'])
    program = controller.validate_program(json.loads(old.read(ROOT / NEW_PATH, NEW_SHA)), datetime.now(timezone.utc))
    trial = program['trials'][0]
    old.read(ROOT / trial['task_payload_path'], TASK_SHA)
    semantic = controller.digest(trial['research_identity'])
    task = controller.build_task(program, {'trial': trial, 'research_semantic_sha256': semantic}, ROOT)
    require(task['task_id'] == TASK_ID and task['params']['require_cashflow_worker_identity'] == WORKER
            and task['require_worker_version'] == 'V1.1.23.109', 'exact_frozen_v9_task')

    def fresh_state():
        pins()
        rows = old.canonical_rows(ROOT)
        parent = [r for r in rows if r.get('id') == PARENT_TASK]
        require(parent, 'v8_history_missing')
        proof = {'task_id': PARENT_TASK, 'failure_sha256': FAIL_SHA, 'claim_id': parent[-1].get('claim'),
                 'task_metadata_sha256': core.history_sha(parent), 'economic_identity_unchanged': True}
        count = budget(core, rows, semantic, native, dispatch.classify_task_risk, datetime.now(timezone.utc), proof)
        # Exact frozen reviewed predecessor plus native current body/claim custody.
        ref = program['engineering_predecessors'][0]
        require(len(program['engineering_predecessors']) == 1 and ref['task_id'] == PARENT_TASK
                and ref['evidence_sha256'] == FAIL_SHA and ref['reason'] == 'pre_execution_local_materialization_repair', 'exact_predecessor')
        tasks, _ = controller.canonical_program_rows(program, ROOT)
        previous = next(t for t in reversed(tasks) if t['task_id'] == PARENT_TASK)
        recovery.validate_materialization_repair(ref, previous, task)
        selection, _ = controller.program_runtime(program, ROOT)
        require(selection['status'] == 'READY' and not selection.get('transport_retry_attempt'), 'native_predecessor_custody_not_ready')
        return {'budget': count, 'predecessor': proof}

    out_root = area / 'activation/runs'
    with old.file_lock(Path('/run/lock/quant-fabric-research-observer.lock')), \
            old.file_lock(ROOT / '14_ledgers/.research_program_admission.lock'), old.canonical_write_fence(ROOT):
        if args.recover_intent:
            path = args.recover_intent.absolute()
            require(path == path.resolve() and path.name == 'intent.json' and path.parent.parent == out_root, 'scoped_v9_intent_required')
            intent, before, after = core.load_intent(old, path, args.intent_sha256)
            require(intent.get('freeze_receipt_sha256') == FREEZE_SHA, 'intent_freeze_binding')
            def recovery_guard():
                current = fresh_state()
                require(current['budget'] == intent['budget'] and current['predecessor'] == intent['predecessor'], 'history_changed_preserve')
            recovery_io = old.FileIO()
            if intent.get('registration_wait') is True:
                recovery_io = WaitReceiptIO(recovery_io, old, intent['native_worker_gate_observation'])
            with core.interruption_guard():
                result = core.reconcile(ROOT, path.parent, intent, before, after, old, recovery_io, deploy.install,
                                        recovery_guard, apply=args.apply)
            if intent.get('registration_wait') is True:
                result.update(wait_fields(intent['native_worker_gate_observation']))
            print(json.dumps(result))
            return
        before = old.read(reg, args.registry_sha256)
        after = old.encoded(candidate(before))
        initial = fresh_state()
        observation = check_wait(dispatch, task, ROOT, old.read) if args.register_wait else None
        worker = copy.deepcopy(WORKER) if args.register_wait else check_worker(dispatch, task, ROOT)
        saved_load = controller.load
        controller.load = lambda path: json.loads(after) if Path(path) == reg else saved_load(path)
        try:
            controller.validate_registered_task(task, ROOT)
        finally:
            controller.load = saved_load
        if not args.apply:
            preview = dict(initial, status='PREVIEW_PASS_NO_WRITE', before_registry_sha256=sha(before),
                           after_registry_sha256=sha(after), worker_identity=worker, enqueue=False)
            if args.register_wait:
                preview.update(wait_fields(observation), status='PREVIEW_REGISTER_WAIT_NO_WRITE')
            print(json.dumps(preview))
            return
        def guard():
            require(fresh_state() == initial, 'canonical_history_changed')
            if args.register_wait:
                recheck_wait(dispatch, task, ROOT, old.read, observation)
            else:
                check_worker(dispatch, task, ROOT)
        guard()
        out = out_root / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        out.mkdir(parents=True, mode=0o700, exist_ok=False)
        io = old.FileIO()
        io.confirm_directory(out_root.parent, label='activation_directory')
        io.confirm_directory(out_root, label='runs_directory')
        io.confirm_directory(out, label='run_directory')
        io.durable_record(out / 'registry.preimage.json', before, label='preimage')
        intent = dict(initial, schema=core.SCHEMA, task_id=TASK_ID, strategy_sha256=SOURCE_SHA,
            semantic_sha256=semantic, program_sha256=NEW_SHA, before_registry_sha256=sha(before),
            after_registry_sha256=sha(after), metadata=deploy.metadata(reg), freeze_receipt_sha256=FREEZE_SHA,
            worker_cas_receipt_sha256=WORKER_RECEIPT_SHA, worker_identity=worker, host=host,
            enqueue=False, formal_acceptance=False)
        if args.register_wait:
            intent.update(wait_fields(observation), registration_wait=True)
            io = WaitReceiptIO(io, old, observation)
        try:
            result = core.register_transaction(ROOT, out, intent, before, after, old, io, deploy.install,
                                              lambda: controller.validate_registered_task(task, ROOT), guard)
        except core.RegistrationFailure as error:
            if args.register_wait:
                error.result.update(wait_fields(observation))
            print(json.dumps(error.result))
            raise SystemExit(1)
        if args.register_wait:
            result.update(wait_fields(observation))
        print(json.dumps(dict(result, receipt=str(out / 'receipt.json'), receipt_sha256=sha(old.read(out / 'receipt.json')))))


if __name__ == '__main__':
    main()
