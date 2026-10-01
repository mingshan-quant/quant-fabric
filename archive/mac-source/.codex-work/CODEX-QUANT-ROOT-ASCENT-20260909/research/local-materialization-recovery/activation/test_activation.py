"""Bounded local v9 budget/recovery tests; no production main is invoked."""
import copy
from datetime import datetime, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parent
AREA = HERE.parent
RESEARCH = AREA.parent
D = RESEARCH.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import activate_v9 as a


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


past = module('pinned_native_test_helpers', RESEARCH / 'test_direction_activation.py')
NOW = datetime(2026, 9, 9, 18, tzinfo=timezone.utc)
PROGRAM = json.loads((AREA / 'program.json').read_bytes())
SEMANTIC = a.sha(json.dumps(PROGRAM['trials'][0]['research_identity'], sort_keys=True,
                           ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode())


def registry():
    return {'schema_version': 'governed_research_program_registry_v1', 'programs': [
        {'enabled': False, 'path': 'historical/program.json', 'sha256': 'e' * 64, 'untouched': True},
        {'enabled': True, 'path': a.OLD_PATH, 'sha256': a.OLD_SHA}]}


def rows():
    before = past.Tests().rows()
    parent = dict(id=a.PARENT_TASK, type='freqtrade_min_backtest', status='claimed', claim='v8-claim',
                  program=a.OLD, semantic=SEMANTIC, strategy_sha=a.SOURCE_SHA, seq=100)
    return before + [parent, dict(parent, status='failed', seq=101)]


class Fixture:
    def __init__(self, path, event=None):
        self.root = Path(path)
        self.out = self.root / 'out'
        self.out.mkdir()
        self.reg = self.root / '09_configs/research_programs_v1.json'
        self.reg.parent.mkdir()
        self.before = past.old.encoded(registry())
        self.after = past.old.encoded(a.candidate(self.before))
        self.core = a.primitives(HERE / 'transaction_core_v2.py', a.sha(self.before))
        self.reg.write_bytes(self.before)
        self.reg.chmod(0o640)
        self.info = past.deploy.metadata(self.reg)
        self.rows = rows()
        self.old = SimpleNamespace(read=past.old.read, encoded=past.old.encoded, error_info=past.old.error_info,
                                   canonical_rows=lambda root: copy.deepcopy(self.rows))
        self.io = past.old.FileIO(event)
        self.installs = []
        self.on_validate = None
        parent = self.rows[-2:]
        self.proof = dict(task_id=a.PARENT_TASK, failure_sha256=a.FAIL_SHA, claim_id='v8-claim',
                         task_metadata_sha256=self.core.history_sha(parent), economic_identity_unchanged=True)
        count = self.count()
        self.intent = dict(schema=self.core.SCHEMA, task_id=a.TASK_ID, strategy_sha256=a.SOURCE_SHA,
            semantic_sha256=SEMANTIC, program_sha256=a.NEW_SHA, before_registry_sha256=a.sha(self.before),
            after_registry_sha256=a.sha(self.after), budget=count, predecessor=self.proof, metadata=self.info,
            freeze_receipt_sha256=a.FREEZE_SHA)
        (self.out / 'registry.preimage.json').write_bytes(self.before)

    def count(self):
        return a.budget(self.core, self.rows, SEMANTIC, past.POLICY, past.CLASSIFY, NOW, self.proof)

    def guard(self):
        a.require(self.count() == self.intent['budget'], 'history_changed')

    def install(self, path, raw, info, expected_sha256=None):
        a.require(path == self.reg, 'registry_only')
        past.deploy.install(path, raw, info, expected_sha256=expected_sha256)
        self.installs.append('after' if raw == self.after else 'before')

    def validate(self):
        a.require(self.reg.read_bytes() == self.after, 'candidate_readback')
        if self.on_validate:
            self.on_validate()

    def run(self):
        return self.core.register_transaction(self.root, self.out, self.intent, self.before, self.after,
            self.old, self.io, self.install, self.validate, self.guard)

    def recover(self, apply=False):
        return self.core.reconcile(self.root, self.out, self.intent, self.before, self.after,
            self.old, self.io, self.install, self.guard, apply=apply)

    def work(self, status='running'):
        self.rows.append(dict(id=a.TASK_ID, type='freqtrade_min_backtest', status=status,
            claim='v9-claim', program=a.NEW, semantic=SEMANTIC, strategy_sha=a.SOURCE_SHA))


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE, prefix='activation-test-')
        self.addCleanup(self.temp.cleanup)

    def fixture(self, event=None):
        return Fixture(self.temp.name, event)

    def test_actual_frozen_bindings_and_cas(self):
        for path, digest in [(AREA / 'program.json', a.NEW_SHA),
                (AREA / 'direction_control_repair.task.json', a.TASK_SHA),
                (AREA / 'freeze-receipt.json', a.FREEZE_SHA),
                (D / 'worker-v109/CAS_RECEIPT.json', a.WORKER_RECEIPT_SHA),
                (AREA / 'review/SUCCESSOR_TEST_RECEIPT.json', a.REVIEW_SHA)]:
            self.assertEqual(a.sha(path.read_bytes()), digest)
        receipt = json.loads((D / 'worker-v109/CAS_RECEIPT.json').read_bytes())
        self.assertEqual(a.WORKER, {'version': receipt['version'], 'source_hash': receipt['source_sha256'],
            'package_hash': receipt['package_sha256'], 'manifest_identity_hash': receipt['manifest_identity_sha256']})
        task = json.loads((AREA / 'direction_control_repair.task.json').read_bytes())
        self.assertEqual(task['task_id'], a.TASK_ID)
        self.assertEqual(task['params']['require_cashflow_worker_identity'], a.WORKER)
        self.assertEqual(PROGRAM['budget']['max_executions'], 1)
        self.assertEqual(PROGRAM['continuation_lineage']['old_attempts_charged'], 5)

    def test_five_charged_same_claim_lifecycle_dedup(self):
        f = self.fixture()
        self.assertEqual(f.count()['attempts_charged'], 5)
        self.assertEqual(f.count()['remaining_unallocated'], 0)
        f.rows.insert(0, dict(f.rows[0]))
        self.assertEqual(f.count()['attempts_charged'], 5)

    def test_no_refund_sixth_attempt_or_second_parent_claim(self):
        f = self.fixture()
        for extra in [dict(f.rows[0], claim='extra-old-claim'), dict(f.rows[-1], claim='extra-v8-claim'),
                      dict(f.rows[0], id='root-ascent-extra')]:
            saved = copy.deepcopy(f.rows)
            f.rows.insert(0, extra)
            with self.assertRaises(ValueError):
                f.count()
            f.rows = saved

    def test_only_exact_failed_parent_can_be_exempt(self):
        f = self.fixture()
        for key, value in [('failure_sha256', '0' * 64), ('economic_identity_unchanged', False),
                           ('task_metadata_sha256', '0' * 64), ('claim_id', None)]:
            saved = copy.deepcopy(f.proof)
            f.proof[key] = value
            with self.assertRaises(ValueError):
                f.count()
            f.proof = saved
        for status in ('claimed', 'running', 'completed', 'stale_claim'):
            f.rows[-1]['status'] = status
            with self.assertRaises(ValueError):
                f.count()

    def test_all_other_duplicates_and_foreign_inflight_deny(self):
        f = self.fixture()
        for extra in [dict(f.rows[-1], id='renamed', program=None),
                      dict(f.rows[0], id='foreign', semantic=SEMANTIC),
                      dict(f.rows[0], id='foreign', strategy_sha=a.SOURCE_SHA),
                      dict(f.rows[0], id='foreign', type='freqtrade_parameter_matrix', status='running')]:
            f.rows.append(extra)
            with self.assertRaises(ValueError):
                f.count()
            f.rows.pop()

    def test_native_expired_stale_claim_only(self):
        f = self.fixture()
        f.rows[0]['status'] = 'stale_claim'
        for value in (None, 'invalid', '2099-01-01T00:00:00Z', '2026-09-09T10:00:00'):
            f.rows[0]['lease_expires_at'] = value
            with self.assertRaises(ValueError):
                f.count()
        f.rows[0]['lease_expires_at'] = '2026-09-09T17:00:00Z'
        self.assertEqual(f.count()['attempts_charged'], 5)

    def test_registry_preserves_history_and_refuses_repeat(self):
        before = registry()
        after = a.candidate(past.old.encoded(before))
        self.assertEqual(before['programs'][0], after['programs'][0])
        self.assertTrue(after['programs'][1]['historical_attempt_charged'])
        with self.assertRaises(ValueError):
            a.candidate(past.old.encoded(after))
        before['programs'][-1]['sha256'] = 'f' * 64
        with self.assertRaises(ValueError):
            a.candidate(past.old.encoded(before))

    def test_commit_and_receipt_failure_preserve_registry(self):
        fired = []
        def event(label):
            if label == 'recovery_receipt:after_replace' and not fired:
                fired.append(label)
                raise OSError('receipt_failure')
        f = self.fixture(event)
        with self.assertRaises(f.core.RegistrationFailure) as error:
            f.run()
        self.assertEqual(error.exception.result['status'], 'REGISTERED_NATIVE_OBSERVER_NO_ENQUEUE')
        self.assertEqual(f.installs, ['after'])
        self.assertEqual(past.deploy.metadata(f.reg), f.info)
        with self.assertRaises(ValueError):
            f.run()

    def test_uncommitted_rollback_allows_only_unchanged_historical_v8(self):
        f = self.fixture()
        f.on_validate = lambda: (_ for _ in ()).throw(ValueError('validation_failed'))
        with self.assertRaises(f.core.RegistrationFailure) as error:
            f.run()
        self.assertEqual(error.exception.result['status'], 'ROLLED_BACK')
        self.assertEqual(f.installs, ['after', 'before'])
        self.assertEqual(f.rows, rows())

    def test_new_work_always_preserved_even_failed(self):
        f = self.fixture()
        f.reg.write_bytes(f.after)
        for status in ('pending', 'claimed', 'running', 'failed', 'completed'):
            f.rows = rows()
            f.work(status)
            self.assertEqual(f.recover(True)['status'], 'WORK_OBSERVED_PRESERVED')
        self.assertEqual(f.installs, [])

    def test_changed_parent_or_foreign_state_preserved(self):
        f = self.fixture()
        f.reg.write_bytes(f.after)
        f.rows[-1]['seq'] += 1
        self.assertEqual(f.recover(True)['status'], 'WORK_OBSERVED_PRESERVED')
        f.reg.write_bytes(b'foreign')
        self.assertEqual(f.recover(True)['status'], 'FOREIGN_WRITE_PRESERVED')
        self.assertEqual(f.installs, [])

    def test_committed_repair_with_inflight_is_receipt_only(self):
        f = self.fixture()
        f.run()
        f.work()
        self.assertEqual(f.recover(True)['status'], 'REGISTERED_NATIVE_OBSERVER_NO_ENQUEUE')
        self.assertEqual(f.installs, ['after'])

    def test_read_only_recovery_and_intent_pins(self):
        f = self.fixture()
        f.reg.write_bytes(f.after)
        self.assertEqual(f.recover()['status'], 'UNCOMMITTED_ROLLBACK_ELIGIBLE')
        self.assertEqual(f.installs, [])
        path = f.out / 'intent.json'
        path.write_bytes(past.old.encoded(f.intent))
        self.assertEqual(f.core.load_intent(f.old, path, a.sha(path.read_bytes()))[1:], (f.before, f.after))
        with self.assertRaises(ValueError):
            f.core.load_intent(f.old, path, '0' * 64)

    def test_worker109_exact_fresh_idle_pins_required(self):
        good = dict(dispatch_eligible=True, decision='ALLOW', canonical_runtime_age_seconds=1,
                    canonical_identity=dict(worker_version='V1.1.23.109', package_hash=a.WORKER['package_hash'],
                        runtime_source_hash=a.WORKER['source_hash'], manifest_identity_hash=a.WORKER['manifest_identity_hash']))
        task = {'required_capabilities': [a.CAP], 'require_worker_version': 'V1.1.23.109', 'task_type': 'freqtrade_min_backtest'}
        self.assertEqual(a.check_worker(SimpleNamespace(evaluate_worker_dispatch=lambda *x, **k: good), task, Path(self.temp.name)), a.WORKER)
        for key, value in [('dispatch_eligible', False), ('canonical_runtime_age_seconds', 181), ('decision', 'DENY')]:
            bad = dict(good, **{key: value})
            with self.assertRaises(ValueError):
                a.check_worker(SimpleNamespace(evaluate_worker_dispatch=lambda *x, **k: bad), task, Path(self.temp.name))

    def test_sigterm_rollback_and_sigkill_manual_recovery(self):
        for mode in ('term', 'kill'):
            with tempfile.TemporaryDirectory(dir=HERE, prefix='activation-test-') as directory:
                result = subprocess.run([sys.executable, '-B', __file__, '--child', directory, mode],
                                        capture_output=True, text=True, timeout=10)
                root = Path(directory)
                before = (root / 'out/registry.preimage.json').read_bytes()
                if mode == 'term':
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)['status'], 'ROLLED_BACK')
                else:
                    self.assertEqual(result.returncode, -signal.SIGKILL)
                    core = a.primitives(HERE / 'transaction_core_v2.py', a.sha(before))
                    path = root / 'out/intent.json'
                    intent, before, after = core.load_intent(past.old, path, a.sha(path.read_bytes()))
                    adapter = SimpleNamespace(read=past.old.read, encoded=past.old.encoded, canonical_rows=lambda root: rows())
                    def guard():
                        a.require(a.budget(core, rows(), SEMANTIC, past.POLICY, past.CLASSIFY, NOW,
                                  intent['predecessor']) == intent['budget'], 'recovery_history')
                    self.assertEqual(core.reconcile(root, path.parent, intent, before, after, adapter,
                        past.old.FileIO(), past.deploy.install, guard, apply=True)['status'], 'ROLLED_BACK')
                self.assertEqual((root / '09_configs/research_programs_v1.json').read_bytes(), before)


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--child':
        root = Path(sys.argv[2]).resolve()
        a.require(root.parent == HERE and root.name.startswith('activation-test-'), 'isolated_child_only')
        f = Fixture(root)
        f.on_validate = lambda: os.kill(os.getpid(), signal.SIGTERM if sys.argv[3] == 'term' else signal.SIGKILL)
        try:
            f.run()
        except f.core.RegistrationFailure as error:
            print(json.dumps(error.result))
            raise SystemExit(0)
        raise SystemExit(1)
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    print(json.dumps({'schema': 'local_v9_registration_adapter_tests_v1', 'tests': result.testsRun,
        'passed': result.wasSuccessful(), 'observed_at_utc': datetime.now(timezone.utc).isoformat(),
        'adapter_sha256': a.sha((HERE / 'activate_v9.py').read_bytes()),
        'tests_sha256': a.sha(Path(__file__).read_bytes()), 'primitives_sha256': a.BASE_SHA,
        'program_sha256': a.NEW_SHA, 'task_sha256': a.TASK_SHA, 'freeze_receipt_sha256': a.FREEZE_SHA,
        'worker_cas_receipt_sha256': a.WORKER_RECEIPT_SHA, 'output': output.getvalue(),
        'production_main_executed': False, 'canonical_writes': 0, 'enqueue': False,
        'formal_acceptance': False, 'xattrs': 'native' if past.XATTR_NATIVE else 'empty fixture shim',
        'scope': 'actual frozen input pins; native classification/policy and real local fs/signal recovery; synthetic canonical rows'}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
