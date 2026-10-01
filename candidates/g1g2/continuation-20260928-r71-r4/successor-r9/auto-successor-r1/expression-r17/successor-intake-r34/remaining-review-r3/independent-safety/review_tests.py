"""Offline regression/defect probes. All writes stay below this directory."""
import ast
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import py_compile
import subprocess
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

OUT = Path(__file__).resolve().parent
HERE = OUT.parent
PARENT = HERE.parent
AUTO = PARENT.parent.parent
SOURCES = {
    'scoped': HERE / 'scoped_review.py',
    'guard': PARENT / 'bounded_receiver_resource34_r2.py',
    'original': AUTO / 'choices-compat-r16/operating_resource.py',
    'relay': PARENT / 'relay-continuation-r37/research_settlement_relay_r37.py',
    'runner': PARENT / 'runner-fresh-process-r36/research_settlement_runner_r36.py',
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def module(name):
    path = SOURCES[name]
    tree = ast.parse(path.read_bytes(), filename=str(path))
    # Skip entrypoints and runner's process-global sys.path/bytecode changes.
    tree.body = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom,
                 ast.FunctionDef, ast.ClassDef, ast.Assign))]
    mod = types.ModuleType('offline_' + name)
    mod.__file__ = str(path)
    exec(compile(tree, str(path), 'exec', dont_inherit=True), mod.__dict__)
    return mod


class ScopedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=OUT, prefix='scratch-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.s, self.g, self.o, self.r, self.n = [module(k) for k in SOURCES]
        self.n.R = self.r
        self.s.ROOT = self.root
        self.s.HERE = self.root / '04_reports/residual'
        self.s.HERE.mkdir(parents=True)
        self.s.__file__ = str(self.s.HERE / 'scoped_review.py')
        self.g.freeze(Path(self.s.__file__), b'offline runtime identity\n')
        self.s.STATE = self.root / self.o.STATE
        self.s.STATE.mkdir(mode=0o700, parents=True)
        self.s.CONTROL = self.s.STATE / 'scoped-review-successor11-residual'
        self.s.REVISION = self.s.CONTROL / 'resource.json'
        self.s.INTENT = self.s.CONTROL / 'native-attempts/acceptor/launch-intent.json'
        self.s.PARENT_RESOURCE = self.s.STATE / 'resource-revisions/receiver-source-r34-r2/revision.json'
        self.s.PARENT_RESOURCE.parent.mkdir(parents=True)
        self.s.REPORT = self.root / '04_reports/old-review'
        (self.s.REPORT / 'qualification').mkdir(parents=True)
        (self.s.REPORT / 'acceptor').mkdir()
        self.s.TARGET = self.s.REPORT / 'qualification/manifest.json'
        self.g.freeze(self.s.TARGET, {'fixture': 'original manifest'})
        self.s.TARGET_PIN = sha(self.s.TARGET.read_bytes())
        self.g.freeze(self.s.REPORT / 'acceptor/DISPOSITION.json', {'status': 'WITHHELD_NOT_SIGNED'})
        self.request = b'Offline residual review only.\n'
        self.g.freeze(self.s.HERE / 'request.txt', self.request)
        self.g.freeze(self.root / '04_reports/owner.txt', b'synthetic continuing delegation')
        self.owner = self.g.reference(self.root, self.root / '04_reports/owner.txt')
        self.upper = {'expires_at': (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                      'authorization': {'source': self.owner, 'mission': self.g.MISSION}}
        self.g.freeze(self.root / '04_reports/upper.json', self.upper)
        upper_ref = self.g.reference(self.root, self.root / '04_reports/upper.json')
        for name in ('source', 'receiver'):
            self.g.freeze(self.root / ('04_reports/' + name + '.json'), {'fixture': name})
        parent = {'quantity_basis': 'MAIN_SELECTED_WITHIN_CONTINUING_OWNER_DELEGATION_NOT_OWNER_LITERAL',
                  'owner_source': self.owner, 'upper_config': upper_ref,
                  'source_manifest': self.g.reference(self.root, self.root / '04_reports/source.json'),
                  'manifest': self.g.reference(self.root, self.root / '04_reports/receiver.json')}
        self.g.freeze(self.s.PARENT_RESOURCE, parent)
        self.s.PARENT_RESOURCE_PIN = sha(self.s.PARENT_RESOURCE.read_bytes())
        self.history = {}
        for i in range(55):
            p = self.s.STATE / ('old-%02d' % i) / 'native-attempts/acceptor/launch-intent.json'
            p.parent.mkdir(parents=True)
            self.g.freeze(p, {'unit': 'qf-native-old-%02d' % i, 'status': 'UNKNOWN_NO_RETRY'})
            self.history[p] = p.read_bytes()
        self.g.validate = Mock(return_value={'revision': parent})
        self.g.actor = Mock()
        self.g.quiet = Mock()
        self.verifier = types.SimpleNamespace(_accepted=Mock(return_value=({}, b'{}')))
        self.g.authority = Mock(return_value=(self.o, object(), self.verifier, object()))
        self.s.runtime = lambda: (self.g, self.r, self.n, self.o)
        template = ['systemd-run', '--unit=qf-native-old',
                    '--property=ProtectSystem=strict', '--property=ProtectHome=yes',
                    '--property=ReadWritePaths=' + str(self.root / '04_reports/template'),
                    '/usr/bin/env', '-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS',
                    'capture-wrapper-never-executed', 'run', '--state-dir', str(self.root / '04_reports/template/capture'),
                    '--task-id', self.g.MISSION, '--source-id', 'existing-hermes-governance-acceptor',
                    '--run-id', 'old', '--attempt-id', 'old', '--authorization-ref', 'old', '--timeout', '480',
                    '--', self.n.HERMES_INLINE_EXECUTABLE, 'chat', '-Q', '--format', 'stream-json',
                    '--provider', 'synthetic-provider', '--model', 'synthetic-model', '--reasoning', 'high',
                    '--toolsets', 'file,terminal', '--max-turns', '48', '--run-budget', '450',
                    '--query-file', str(self.root / '04_reports/template/request.txt')]
        self.g.freeze(self.root / '04_reports/template.json', {'args': template})
        self.g.NATIVE_TEMPLATE = self.g.reference(self.root, self.root / '04_reports/template.json')
        # Every possible subprocess is trapped, including systemctl and paid argv.
        self.calls = []
        self.failure = None
        self.no_receipt = False
        self.capture_failure = None

        def process(args, **kwargs):
            self.calls.append(args)
            if args[0] == 'systemctl':
                return subprocess.CompletedProcess(args, 0, '', '')
            if self.failure == 'timeout':
                raise subprocess.TimeoutExpired(args, 20)
            if not self.no_receipt:
                p = self.s.HERE / 'native/capture/run/attempt/receipt.json'
                p.parent.mkdir(parents=True)
                self.g.freeze(p, {'fixture': 'receipt'})
            return subprocess.CompletedProcess(args, 1 if self.failure else 0, '', 'synthetic only')

        self.process_patch = patch.object(subprocess, 'run', side_effect=process)
        self.process_patch.start()
        self.addCleanup(self.process_patch.stop)
        self.o.quiet = Mock()

        def capture(*args):
            if self.capture_failure:
                raise ValueError(self.capture_failure)
            return self.s.HERE / 'native/capture/run/attempt/receipt.json', {'text': 'synthetic disposition'}, {'native_success': True}

        self.n.inline_capture = Mock(side_effect=capture)

    def prepare(self):
        with redirect_stdout(io.StringIO()):
            self.s.prepare()

    def run_review(self, observe=False):
        with redirect_stdout(io.StringIO()):
            self.s.run(observe)

    def assert_history_unchanged(self):
        self.assertTrue(all(p.read_bytes() == data for p, data in self.history.items()))

    def test_prepare_preserves_55_exact_bytes_and_one_new_budget(self):
        self.prepare()
        value = self.s.validate()[-1]
        self.assertEqual(value['limits'], self.s.LIMITS)
        self.assertEqual(len(value['historical_intents']), 55)
        self.assertEqual(value['original_manifest']['sha256'], self.s.TARGET_PIN)
        self.assertFalse(self.s.INTENT.exists())
        self.assertFalse(self.calls)
        self.assert_history_unchanged()

    def test_prepare_second_attempt_refuses(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, 'prepared_once'):
            self.prepare()

    def test_history_mutation_refuses(self):
        self.prepare()
        next(iter(self.history)).write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'reference_hash'):
            self.s.validate()

    def test_target_mutation_refuses(self):
        self.prepare()
        self.s.TARGET.write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'reference_hash'):
            self.s.validate()

    def test_undeclared_56th_intent_refuses(self):
        self.prepare()
        p = self.s.STATE / 'other/native-attempts/acceptor/launch-intent.json'
        p.parent.mkdir(parents=True)
        self.g.freeze(p, {'unit': 'qf-native-other'})
        with self.assertRaisesRegex(ValueError, 'exact_global_inventory'):
            self.s.validate()

    def test_run_debits_once_preserves_history_and_does_not_restart_session(self):
        self.prepare()
        self.run_review()
        args = self.calls[0]
        self.assertNotIn('--resume', args)
        self.assertNotIn('--session-id', args)
        self.assertEqual(args[args.index('--model') + 1], 'synthetic-model')
        self.assertEqual(args[args.index('--authorization-ref') + 1], 'manifest-sha256:' + self.s.TARGET_PIN)
        self.assertIn('--property=ReadOnlyPaths=' + str(self.s.STATE), args)
        self.assertEqual(len(self.o.inventory(self.root)), 56)
        with self.assertRaisesRegex(ValueError, 'never_repeat_paid_review'):
            self.run_review()
        self.assertEqual(len(self.calls), 1)
        self.assert_history_unchanged()

    def test_nonzero_submission_debit_is_preserved_no_retry(self):
        self.prepare()
        self.failure = 'nonzero'
        with self.assertRaisesRegex(ValueError, 'submission_failure_preserved'):
            self.run_review()
        self.assertTrue(self.s.INTENT.is_file())
        self.assertTrue((self.s.HERE / 'native/submission.json').is_file())
        with self.assertRaisesRegex(ValueError, 'never_repeat_paid_review'):
            self.run_review()
        self.assertEqual(len(self.calls), 1)
        self.assert_history_unchanged()

    def test_timeout_preserves_debit_but_has_no_submission_or_outcome(self):
        self.prepare()
        self.failure = 'timeout'
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_review()
        self.assertTrue(self.s.INTENT.exists())
        self.assertFalse((self.s.HERE / 'native/submission.json').exists())
        self.assertFalse((self.s.HERE / 'native/outcome.json').exists())
        with self.assertRaisesRegex(ValueError, 'never_repeat_paid_review'):
            self.run_review()
        self.assertEqual(len(self.calls), 1)

    def test_unit_ended_without_receipt_leaves_no_outcome(self):
        self.prepare()
        self.no_receipt = True
        with self.assertRaisesRegex(ValueError, 'unit_ended_without_receipt'):
            self.run_review()
        self.assertTrue(self.s.INTENT.exists())
        self.assertFalse((self.s.HERE / 'native/outcome.json').exists())

    def test_observe_does_not_submit_or_rewrite_intent(self):
        self.prepare()
        self.run_review()
        intent = self.s.INTENT.read_bytes()
        self.calls.clear()
        self.run_review(observe=True)
        self.assertFalse(self.calls)
        self.assertEqual(self.s.INTENT.read_bytes(), intent)

    def test_capture_failure_preserved_not_success(self):
        self.prepare()
        self.capture_failure = 'synthetic capture refusal'
        self.run_review()
        result = self.g.decode(self.g.raw(self.s.HERE / 'native/outcome.json'))
        self.assertEqual(result['status'], 'NATIVE_CAPTURE_FAILURE_PRESERVED')
        self.assertFalse(result['signature_checked'])
        self.assertFalse(result['allocation_registered'])

    def test_confirm_request_swap_restore_launches_unpinned_text(self):
        self.prepare()
        real_validate = self.s.validate
        changed = False

        def validate_then_swap():
            nonlocal changed
            result = real_validate()
            if not changed:
                changed = True
                (self.s.HERE / 'request.txt').write_bytes(b'UNPINNED SYNTHETIC REQUEST')
            return result

        real_args = self.n.inline_arguments

        def args_then_restore(*args):
            result = real_args(*args)
            (self.s.HERE / 'request.txt').write_bytes(self.request)
            return result

        self.s.validate = validate_then_swap
        self.n.inline_arguments = args_then_restore
        self.run_review()
        invocation = self.g.decode(self.g.raw(self.s.HERE / 'native/invocation.json'))
        frozen = self.g.decode(self.g.raw(self.s.REVISION))
        self.assertNotEqual(invocation['request_sha256'], frozen['request']['sha256'])
        self.assertIn('UNPINNED SYNTHETIC REQUEST', self.calls[0])
        self.assertEqual((self.s.HERE / 'request.txt').read_bytes(), self.request)

    def test_confirm_expired_observation_is_blocked(self):
        self.prepare()
        self.run_review()
        future = datetime.now(timezone.utc) + timedelta(days=2)

        class Future(datetime):
            @classmethod
            def now(cls, tz=None):
                return future

        with patch.object(self.s, 'datetime', Future):
            with self.assertRaisesRegex(ValueError, 'finite_window'):
                self.run_review(observe=True)

    def test_confirm_current_intent_identity_not_validated(self):
        self.prepare()
        self.g.freeze(self.s.INTENT, {'unit': 'qf-native-wrong-session', 'authorization_ref': 'wrong-target'})
        self.s.validate()

    def test_confirm_old_quiet_ignores_active_qualification_wrapper(self):
        old_quiet = module('original').quiet
        new_quiet = module('guard').quiet

        def systemctl(args, **kwargs):
            # systemctl list-units returns only units matching requested patterns.
            active = 'qf-source-qualification.service loaded active running synthetic\n'
            text = active if 'qf-source-qualification*' in args else ''
            return subprocess.CompletedProcess(args, 0, text, '')

        with patch.object(subprocess, 'run', side_effect=systemctl):
            old_quiet(self.root, {'run_id': self.s.RUN_ID, 'control': str(self.s.CONTROL.relative_to(self.root))})
            with self.assertRaisesRegex(ValueError, 'parallel_execution'):
                new_quiet({'purposes': {'acceptor': {'wrapper_unit': 'qf-settlement-residual.service'}}}, 'acceptor')

    def test_confirm_source_pin_does_not_pin_executed_bytecode(self):
        p = self.root / 'cached_module.py'
        evil = b"MARKER = 'cached'\n"
        safe = b"MARKER = 'source'\n"
        self.assertEqual(len(evil), len(safe))
        p.write_bytes(evil)
        timestamp = p.stat().st_mtime
        py_compile.compile(str(p), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
        p.write_bytes(safe)
        os.utime(p, (timestamp, timestamp))
        loaded = self.s.load(p, sha(safe))
        self.assertEqual(loaded.MARKER, 'cached')
        self.assertEqual(sha(p.read_bytes()), sha(safe))


if __name__ == '__main__':
    before = {k: sha(p.read_bytes()) for k, p in SOURCES.items()}
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ScopedTests))
    after = {k: sha(p.read_bytes()) for k, p in SOURCES.items()}
    evidence = {'scope': 'OFFLINE_SOFTWARE_REVIEW_NOT_HERMES_ACCEPTANCE',
                'inputs_before': before, 'inputs_after': after, 'inputs_unchanged': before == after,
                'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
                'paid_launches': 0, 'hub_mutations': 0, 'hermes_signatures': 0,
                'authority_signature_and_capture_positives': 'SYNTHETIC_STUBS_NOT_LIVE_PROOF',
                'unittest_output': stream.getvalue()}
    (OUT / 'evidence.json').write_text(json.dumps(evidence, indent=2) + '\n')
    print(stream.getvalue(), end='')
    print(json.dumps({k: v for k, v in evidence.items() if k != 'unittest_output'}, indent=2))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
