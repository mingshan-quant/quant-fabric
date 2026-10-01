"""Local API CAS/apply/restore behavior; frozen diagnostic tests are not rerun."""
import ast
from datetime import datetime, timezone, timedelta
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
DELIVERY = HERE.parent
N = DELIVERY.parent.parent
sys.dont_write_bytecode = True


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity(path):
    return {'path': str(path), 'sha256': sha(path), 'bytes': path.stat().st_size}


def save(path, value):
    with path.open('x') as handle:
        json.dump(value, handle, indent=2)


def local_only(event, args):
    if event in {'socket.connect', 'subprocess.Popen', 'os.system'}:
        raise RuntimeError('external action forbidden in recovery proof')
    if event == 'open':
        path, mode, flags = args
        writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if writing and isinstance(path, (str, bytes, os.PathLike)):
            assert Path(os.fsdecode(path)).resolve().is_relative_to(HERE), 'write outside isolated recovery'


class FixedTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 9, 13, 15, 0, tzinfo=timezone.utc)


def behavior(root, live):
    tree = ast.parse(live.read_bytes())
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    selected = [functions[name] for name in ('paired_claim_rejection_diagnostic', 'claim_task_atomically') if name in functions]
    task = {'task_id': 'isolated-claim', 'task_type': 'research_paired_calibration',
            'target_node': 'local-01', 'status': 'pending',
            'params': {'research_only': True, 'paired_input': {'sha256': 'a' * 64},
                       'require_cashflow_worker_identity': {'version': '1.1.23.117'}}}
    output = {}
    for case in ('registered_mismatch', 'sqlite_missing', 'positive_claim'):
        calls = []
        def mint(label, value):
            calls.append(label)
            return value
        def validator(*args, **kwargs):
            if case == 'registered_mismatch':
                raise ValueError('paired_owner_allocation_scope')
            if case == 'sqlite_missing':
                return sqlite3.connect((root / 'missing.sqlite').as_uri() + '?mode=ro', uri=True)
            return {'fixture_authorized': True}
        controller = ModuleType('research_program_controller')
        controller.validate_registered_task = validator
        cache = ModuleType('qf_claim_reply_cache')
        cache.prune = lambda *args: calls.append('prune')
        cache.retain = lambda *args: calls.append('retain')
        ns = {'__file__': str(live), 'Path': Path, 'hashlib': hashlib, 'json': json,
              're': re, 'sqlite3': sqlite3, 'fcntl': fcntl,
              'datetime': FixedTime, 'timezone': timezone, 'timedelta': timedelta,
              'TASK_CLAIM_LOCK': root / 'claim.lock', 'PROJECT_ROOT': root,
              'TASKS_LEDGER': root / 'synthetic-tasks.jsonl',
              'latest_task_states': lambda: {task['task_id']: task},
              'task_matches_worker': lambda *args: True,
              'now_iso': lambda: '2026-09-13T15:00:00+00:00',
              'uuid': SimpleNamespace(uuid4=lambda: mint('uuid', SimpleNamespace(hex='synthetic-claim'))),
              'secrets': SimpleNamespace(token_hex=lambda *_: mint('token', 'synthetic-token-not-credential')),
              'task_lease_seconds': lambda *_: 900,
              'task_declared_runtime_pin_blockers': lambda *_: [],
              'v8_submit_command': lambda *args, **kwargs: calls.append('canonical_submit_fixture_only')}
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(live), 'exec'), ns)
        with patch.dict(sys.modules, research_program_controller=controller, qf_claim_reply_cache=cache):
            try:
                response = ns['claim_task_atomically'](task['task_id'], 'local-01', 'synthetic-generation')
                observed = {'response': response, 'calls': calls}
            except sqlite3.Error:
                observed = {'exception_class': 'SQLITE_ERROR', 'calls': calls}
        if case != 'positive_claim':
            assert not calls, 'rejected request reached claim/token/canonical effects'
            if 'response' in observed:
                assert observed['response']['status'] == 'no_task'
                assert 'claim_id' not in observed['response'] and 'lease_token' not in observed['response']
        else:
            assert calls == ['uuid', 'token', 'prune', 'retain', 'canonical_submit_fixture_only']
            assert observed['response']['task']['status'] == 'running'
        output[case] = observed
    return output


def main():
    assert not (HERE / 'recovery-receipt.json').exists(), 'existing proof: reconcile, do not overwrite'
    protected = [identity(DELIVERY / name) for name in ('test-receipt.json', 'manifest.json', 'plan.json',
                 'preimage/main.py', 'candidate/06_services/cloud-hub-api/main.py')]
    assert json.loads((DELIVERY / 'test-receipt.json').read_bytes())['pass'] is True
    assert json.loads((DELIVERY / 'test-receipt.json').read_bytes())['tests'] == 12
    source_helper = N.parent / 'research-operating-20260913/deployment-recovery/deploy_hub_delta.py'
    assert sha(source_helper) == 'de64c573e05b996d5583d87b67e03587b25df610a4c3cc02e1c201a557c79929'
    helper_path = HERE / 'deploy_hub_delta.py'
    with helper_path.open('xb') as out:
        out.write(source_helper.read_bytes())
    spec = importlib.util.spec_from_file_location('isolated_existing_deployer', helper_path)
    helper = importlib.util.module_from_spec(spec)
    sys.addaudithook(local_only)
    spec.loader.exec_module(helper)
    root, stage = HERE / 'fixture/root', HERE / 'fixture/stage'
    root.mkdir(parents=True); stage.mkdir(parents=True)
    pointer = root / '00_root_seed/current_root_package.json'
    pointer.parent.mkdir()
    shutil.copyfile(N / 'hub-integration/r3/root_pointer.json', pointer)
    lock = root / 'existing-deployment.lock'; lock.touch()
    (root / 'claim.lock').touch()
    plan = json.loads((DELIVERY / 'plan.json').read_bytes())
    assert len(plan['files']) == 1
    plan = dict(plan, existing_locks=[str(lock)])
    row = plan['files'][0]
    live, source = root / row['target'], stage / row['source']
    live.parent.mkdir(parents=True); source.parent.mkdir(parents=True)
    shutil.copyfile(DELIVERY / 'preimage/main.py', live)
    shutil.copyfile(DELIVERY / row['source'], source)
    save(HERE / 'isolated-plan.json', plan)
    before = behavior(root, live)
    before_stat = live.stat()
    dry = helper.apply(root, stage, plan, 'dry-run')
    assert sha(live) == row['before_sha256'] and live.stat().st_ino == before_stat.st_ino
    assert not (stage / 'preimage').exists()
    applied = helper.apply(root, stage, plan, 'apply')
    assert sha(live) == row['after_sha256']
    after = behavior(root, live)
    assert after['sqlite_missing']['response']['blockers'] == ['SQLITE_ERROR']
    assert after['registered_mismatch']['response']['blockers'] == ['paired_owner_allocation_scope']
    assert after['registered_mismatch']['response']['diagnostic']['failed_stage'] == 'HUB_CLAIM_AUTHORITY'
    assert after['positive_claim'] == before['positive_claim']
    restore = helper.apply(root, stage, plan, 'restore-before-first-new-seal')
    restored = behavior(root, live)
    assert restored == before
    assert live.read_bytes() == (DELIVERY / 'preimage/main.py').read_bytes()
    assert restored['sqlite_missing']['exception_class'] == 'SQLITE_ERROR'
    assert all(sha(Path(item['path'])) == item['sha256'] for item in protected)
    receipts = [identity(path) for path in sorted(stage.glob('*-receipt.json'))]
    assert len(receipts) == 3
    save(HERE / 'recovery-receipt.json', {
        'at': datetime.now(timezone.utc).isoformat(), 'pass': True,
        'dry_run': dry, 'apply': applied, 'restore': restore, 'helper_receipts': receipts,
        'before_behavior': before, 'applied_behavior': after, 'restored_behavior': restored,
        'exact_r1_bytes_restored': True, 'dry_run_target_unchanged': True,
        'positive_claim_behavior_unchanged': True, 'rejections_mint_no_claim_or_token': True,
        'known_r1_uncaught_sqlite_restored_not_health': True,
        'preserved_frozen_artifacts': protected, 'existing_helper': identity(helper_path),
        'proof_scope': 'Actual installed API AST; isolated validator/cache/kernel ports; real SQLite missing-file failure. No live API/worker proof.',
        'hub_writes': False, 'frozen_tests_rerun': False, 'independent_acceptance': False})
    save(HERE / 'manifest.json', {'status': 'RECOVERY_PROOF_READY_FOR_MAIN',
         'parent_frozen_manifest': identity(DELIVERY / 'manifest.json'),
         'recovery_receipt': identity(HERE / 'recovery-receipt.json'),
         'files': [identity(path) for path in sorted(HERE.rglob('*')) if path.is_file()],
         'no_self_acceptance': True, 'hub_writes': False})
    print(json.dumps({'status': 'READY', 'receipt': identity(HERE / 'recovery-receipt.json'),
                      'manifest': identity(HERE / 'manifest.json')}))


if __name__ == '__main__':
    main()
