"""Bounded recovery counterexamples: local disposable files, no native calls.

Authority, systemd, native submission and registration are mocked. Regression
assertions cover the two reviewed P1 closures, not canonical acceptance.
"""
import argparse
import ast
from contextlib import nullcontext, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import test_operating_resource as T

HERE = Path(__file__).resolve().parent
INPUT_PINS = {
    'recovery_binding.py': '23ebe91502ccbec2e4fbeffa5388628f61e8fda62b31107247278bdc2f398f0a',
    'run_recovery.py': '197bee43aae1c423eb379d3ce39a7dd5fba94393209bdbf134e3bca91cf71d5d',
    'bind_and_deploy.py': 'ea02242cfbf087e05826410fa32072559cb5a726544777bd4b87cdda47df9212',
}


def isolated(name, path, namespace):
    data = path.read_bytes()
    expected = INPUT_PINS.get(path.name)
    if expected and hashlib.sha256(data).hexdigest() != expected:
        raise AssertionError('reviewed recovery input changed: ' + path.name)
    tree = ast.parse(data, str(path))
    body = [node for node in tree.body
            if not isinstance(node, (ast.Import, ast.ImportFrom))
            and not (isinstance(node, ast.If) and isinstance(node.test, ast.Compare))]
    value = dict(namespace, __name__=name, __file__=str(path))
    exec(compile(ast.Module(body=body, type_ignores=[]), str(path), 'exec'), value)
    return SimpleNamespace(**value)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.E = SimpleNamespace(ROOT=self.root, BASE=self.root / T.G.BASE,
                                 HERE=self.root / T.G.HERE, GUARD_PIN=T.GUARD_SHA)
        self.R = SimpleNamespace(STATE=T.G.STATE, raw=T.G.raw, decode=T.G.decode,
                                 checked=T.G.checked, sha=lambda b: hashlib.sha256(b).hexdigest(),
                                 encoded=T.G.encoded, locked=lambda p: nullcontext(), now=lambda: 'fixture-now')
        self.process = Mock(return_value=dict(status='FIXTURE_PROCESS_COMPLETE_NOT_ACCEPTANCE'))
        class RecoveryPending(Exception):
            def __init__(self, status, reason):
                super().__init__(reason)
                self.status = status

        self.runner = dict(R=self.R, reference=lambda root, path: self.ref(path),
                           process=self.process, protected=lambda root, path: path.mkdir(parents=True),
                           RecoveryPending=RecoveryPending, native=Mock())
        self.E.retained = lambda: (self.runner, None)
        self.E.bound = lambda: (self.runner, None)
        namespace = dict(E=self.E, Path=Path, subprocess=subprocess, json=json)
        self.B = isolated('binding_under_test', HERE / 'recovery_binding.py', namespace)
        self.original = self.root / self.R.STATE / self.B.EVENT
        self.partial = self.E.BASE / 'events' / self.B.EVENT / 'intake'
        self.event = dict(event_id=self.B.EVENT, fixture='same-original-event')
        self.R.event = Mock(return_value=self.event)
        self.put(self.original / 'event.json', self.event)
        self.put(self.original / 'received.json', dict(trigger='NATURAL_OBSERVER', event_id=self.B.EVENT))
        self.put(self.original / 'completion.json', dict(status='FAILURE_PRESERVED_NO_MODEL_RETRY', error=self.B.FAILURE))
        self.put(self.original / 'config.json', dict(fixture='old-config'))
        self.put(self.original / 'launch-intent.json', dict(event_id=self.B.EVENT))
        self.put(self.E.HERE / 'live-preflight-r2.json', dict(paid_calls=0,
                 new_allocation_granted=False, live_new_identity_static_verification=True))
        paths = {name: self.original / (filename + '.json') for name, filename in
                 (('event', 'event'), ('received', 'received'), ('completion', 'completion'),
                  ('config', 'config'), ('launch_intent', 'launch-intent'))}
        paths['preflight'] = self.E.HERE / 'live-preflight-r2.json'
        for name in ('proposal_interface', 'material_contract', 'consumer_version'):
            paths[name] = self.partial / (name + '.json')
            self.put(paths[name], dict(fixture=name, original=True))
        self.proof = dict(schema_version='pre_native_same_event_recovery_v1', event_id=self.B.EVENT,
                          paid_retry=False, economic_allocation=False, old_records_preserved=True,
                          bindings={key: self.ref(path) for key, path in paths.items()})
        self.put(self.E.HERE / 'pre-native-recovery.json', self.proof)
        self.control = self.original / 'repairs/intake-r15'
        self.guard = SimpleNamespace(REVISION=T.G.REVISION, actor=Mock(),
                  validate=Mock(return_value=dict(revision=dict(purposes=dict(governance=dict(
                      control=str(self.control.relative_to(self.root))))), trust='MOCK_NOT_HMAC')))
        self.put(self.root / T.G.REVISION, {'fixture': 'revision'})
        self.E.module = lambda *args: self.guard
        self.R.freeze = self.freeze
        self.M = isolated('recovery_wrapper_under_test', HERE / 'run_recovery.py',
                          dict(E=self.E, B=self.B, argparse=argparse, json=json, time=time))
        item = patch('subprocess.run', side_effect=AssertionError('NO_REAL_PROCESS_NETWORK_OR_NATIVE'))
        item.start()
        self.addCleanup(item.stop)

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else T.G.encoded(value))

    def freeze(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(value if isinstance(value, bytes) else T.G.encoded(value))

    def ref(self, path):
        return dict(path=str(path.relative_to(self.root)), sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    def observe_control(self):
        candidate = dict(fixture='qualified-candidate-config',
                         reports=str(T.G.BASE / 'typed-intake-recovery-r15'))
        self.put(self.E.HERE / 'candidate-config.json', candidate)
        self.put(self.control / 'event.json', self.event)
        self.put(self.control / 'config.json', candidate)

    def main_observe(self):
        with patch.object(sys, 'argv', ['test-recovery', '--observe']), redirect_stdout(io.StringIO()):
            self.M.main()

    def test_exact_pre_native_binding_passes_without_writes(self):
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(self.B.verify(self.proof), self.event)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_mutated_original_completion_rejected(self):
        self.put(self.original / 'completion.json', dict(status='forged'))
        with self.assertRaisesRegex(ValueError, 'changed_original:completion'):
            self.B.verify(self.proof)

    def test_original_native_debit_blocks_resume(self):
        for role in ('governance', 'acceptor'):
            with self.subTest(role=role):
                path = self.original / 'native-attempts' / role / 'launch-intent.json'
                self.put(path, {'fixture': 'old-debit'})
                with self.assertRaisesRegex(ValueError, 'original_native_already_debited'):
                    self.B.verify(self.proof)
                path.unlink()

    def test_original_registration_side_effect_blocks_resume(self):
        self.put(self.original / 'registration-intent.json', {'fixture': 'unknown-registration'})
        with self.assertRaisesRegex(ValueError, 'unexpected_original_side_effect'):
            self.B.verify(self.proof)

    def test_current_event_required_for_new_work_not_observation(self):
        self.R.event.return_value = dict(event_id='advanced-pointer')
        with self.assertRaisesRegex(ValueError, 'settlement_changed'):
            self.B.verify(self.proof)
        self.assertEqual(self.B.verify(self.proof, require_current=False), self.event)

    def test_existing_attempt_blocks_fresh_resume(self):
        self.control.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, 'attempt_already_started'):
            self.B.verify(self.proof, require_fresh=True)

    def test_observe_only_must_not_enter_general_process_without_native_intent(self):
        self.observe_control()
        self.main_observe()
        self.process.assert_not_called()

    def test_separate_r15_report_intake_does_not_change_old_partial_proof(self):
        self.observe_control()
        self.put(self.E.BASE / 'typed-intake-recovery-r15' / self.B.EVENT / 'intake/intake.json',
                 {'fixture': 'legitimate-R15-intake'})
        self.main_observe()
        self.process.assert_not_called()
        self.assertEqual(self.B.verify(self.proof, require_current=False), self.event)

    def test_original_partial_archive_relocation_currently_breaks_binding(self):
        source = HERE.parent / 'resource-revision-r1/research_settlement_runner_r1.py'
        data = source.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         '6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f')
        tree = ast.parse(data, str(source))
        selected = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'preserve_partial']
        namespace = dict(R=self.R)
        self.R.require = T.G.require
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(source), 'exec'), namespace)
        namespace['preserve_partial'](self.partial)
        self.assertFalse(self.partial.exists())
        self.assertEqual(len(list(self.partial.parent.glob('intake.partial-*.custody.json'))), 1)
        with self.assertRaises(FileNotFoundError):
            self.B.verify(self.proof, require_current=False)

    def test_observe_existing_governance_cannot_submit_new_acceptor(self):
        """Use the real process function's own globals, like E.retained()."""
        self.observe_control()
        config = T.G.decode(T.G.raw(self.control / 'config.json'))
        config.update(pinned_inputs=[], release=dict(path='fixture-release', sha256='a' * 64),
                      intake_helper='fixture-helper', qualification_adapter='fixture-adapter',
                      engineering_manifest=dict(path='fixture-engineering'), acceptor_invocation='fixture-template')
        self.put(self.control / 'config.json', config)
        self.put(self.E.HERE / 'candidate-config.json', config)
        self.put(self.control / 'native-attempts/governance/launch-intent.json', {'fixture': 'already-reserved'})
        report = self.root / config['reports'] / self.B.EVENT
        self.put(report / 'intake/intake.json', dict(predecessor_policy='fixture-policy'))
        self.put(report / 'intake/native/packing-receipt.json', {})
        self.put(report / 'qualification/manifest.json', {})
        self.put(report / 'qualification/request.txt', b'fixture independent request')
        event = dict(self.event, policy='fixture-policy')
        self.event = event
        self.R.event.return_value = event
        self.put(self.original / 'event.json', event)
        self.proof['bindings']['event'] = self.ref(self.original / 'event.json')
        self.put(self.E.HERE / 'pre-native-recovery.json', self.proof)
        self.put(self.control / 'event.json', event)
        self.R.physical = T.G.physical
        self.R.require = T.G.require
        self.R.validate_config = Mock()
        prep = SimpleNamespace(installed=Mock(return_value=('MOCK_FINITE', {})), current=Mock())
        adapter = SimpleNamespace(prepare=Mock())
        fresh_native = Mock(return_value=(report / 'acceptor/receipt.json', 'fixture-final'))
        source = HERE.parent / 'resource-revision-r1/research_settlement_runner_r1.py'
        data = source.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         '6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f')
        tree = ast.parse(data, str(source))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'process')
        namespace = dict(self.runner, R=self.R, protected=lambda root, path: path,
                         recover_native=Mock(return_value=(report / 'governance/receipt.json', '{"allocate":true}')),
                         module=lambda root, ref, label: prep if label == 'accepted_intake' else adapter,
                         C=SimpleNamespace(validate=Mock()), check_native_window=Mock(),
                         preserve_partial=Mock(), native=fresh_native,
                         finish_registration=Mock(return_value=dict(status='MOCK_REGISTERED_NOT_REAL')))
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), 'exec'), namespace)
        self.runner = namespace
        self.assertIs(self.runner['process'].__globals__, self.runner)
        self.main_observe()
        fresh_native.assert_not_called()
        self.assertFalse((self.control / 'native-attempts/acceptor/launch-intent.json').exists())
        self.assertFalse((self.control / 'completion.json').exists())
        observations = list(self.control.glob('observation-*.json'))
        self.assertEqual(len(observations), 1)
        observation = T.G.decode(T.G.raw(observations[0]))
        self.assertEqual(observation['status'], 'NEXT_NATIVE_PHASE_PENDING_EXPLICIT_CONTINUATION')
        self.assertTrue(observation['no_paid_retry'])

    def test_baseline_aba_reads_cannot_authorize_unpinned_rollback_buffer(self):
        """Execute only the actual captured-buffer check and intent AST."""
        path = HERE / 'bind_and_deploy.py'
        data = path.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), INPUT_PINS[path.name])
        tree = ast.parse(data, str(path))
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        locked = next(n for n in main.body if isinstance(n, ast.With))
        start = next(i for i, n in enumerate(locked.body) if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == 'before' for t in n.targets))
        stop = next(i for i, n in enumerate(locked.body[start:], start) if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == 'temp' for t in n.targets))
        code = compile(ast.Module(body=locked.body[start:stop], type_ignores=[]), str(path), 'exec')
        active = self.root / '09_configs/research_settlement_receiver.json'
        valid, invalid = b'original pinned config B', b'unpinned config A'
        expected = hashlib.sha256(valid).hexdigest()
        P = SimpleNamespace(CONFIG_PIN=expected, raw=Mock(return_value=invalid),
                            ref=Mock(return_value=dict(path='fixture', sha256=expected)), freeze=Mock())
        namespace = dict(P=P, E=self.E, active=active, hashlib=hashlib)
        with self.assertRaisesRegex(ValueError, 'preimage_identity'):
            exec(code, namespace)
        P.freeze.assert_not_called()
        P.ref.assert_not_called()
        P.raw.assert_called_once_with(active)
        P.raw.reset_mock(return_value=True)
        P.raw.return_value = valid
        exec(code, namespace)
        P.raw.assert_called_once_with(active)
        recorded = P.freeze.call_args.args[1]['before']
        self.assertEqual(recorded, dict(path=str(active.relative_to(self.root)), sha256=expected))
        self.assertEqual(namespace['before'], valid)
        self.assertNotIn(active, [call.args[0] for call in P.ref.call_args_list])


class Adapter22PrefixTests(unittest.TestCase):
    """Actual new validation prefix, isolated before unchanged source21 logic.

    Acceptance is an explicit mock: checks call ordering and propagation only,
    NOT genuine HMAC. Operating-resource tests cover real _accepted fixture flow.
    """

    def setUp(self):
        path = HERE / 'qualification_adapter22.py'
        data = path.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         '42dd1acc109b0307c10f601ffffcab0a5678a8ee7f716f7362c7d3ad9438c010')
        tree = ast.parse(data, str(path))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_validate')
        cutoff = next(i for i, n in enumerate(function.body) if isinstance(n, ast.Assign)
                      and any(isinstance(t, ast.Name) and t.id == 'migration' for t in n.targets))
        function.body = function.body[:cutoff]
        self.root = Path('/fixture-root')
        hub = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration')
        self.adapter = self.root / hub / 'auto-successor-r1/intake-identity-r15/qualification_adapter22.py'
        self.engineering = self.root / '04_reports/engineering.json'
        self.repair = self.root / '04_reports/review-r15/manifest.json'
        self.helper = dict(path=str(hub / 'auto-successor-r1/intake-identity-r15/prepare_native_intake22.py'),
                           sha256='3562bab82685d8389af94d10f6cf11a0d0ca70e61331a0f4077aa942c400aac9')
        self.payload = dict(receiver_operating_config=dict(intake_helper=self.helper,
                            qualification_adapter=dict(path=str(self.adapter.relative_to(self.root)),
                            sha256=hashlib.sha256(data).hexdigest())))
        self.buffers = {self.adapter: data, self.engineering: b'{}',
                        self.repair: T.G.encoded(self.payload)}
        self.h = SimpleNamespace(decode=T.G.decode, digest=lambda b: hashlib.sha256(b).hexdigest(),
                  MIGRATION_MANIFEST_PATH=str(self.engineering.relative_to(self.root)),
                  INTAKE_REPAIR_MANIFEST_PATH=str(self.repair.relative_to(self.root)),
                  PINS=dict(intake_helper=self.helper['sha256']))

        def read(path, pin=None):
            result = self.buffers[path]
            if pin is not None:
                self.assertEqual(hashlib.sha256(result).hexdigest(), pin)
            return result

        self.h.read = read
        self.h.checked_ref = lambda root, ref: read(root / ref['path'], ref['sha256'])

        def accepted(h, registry, root, manifest):
            if manifest == self.repair and self.unsigned:
                raise ValueError('original_signature_invalid:MOCK_UNSIGNED_R15')
            sig = self.root / '15_hub_acceptance' / ('engineering.json' if manifest == self.engineering else 'repair.json')
            self.buffers[sig] = b'{"mock":"NOT_GENUINE_HMAC"}'
            return dict(path=str(sig.relative_to(self.root)), sha256=hashlib.sha256(self.buffers[sig]).hexdigest()), b'{}'

        self.unsigned = False
        self.accepted = Mock(side_effect=accepted)
        namespace = dict(Path=Path, HUB=hub, __file__=str(self.adapter),
                         require=T.G.require, _accepted=self.accepted)
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), 'exec'), namespace)
        self.validate_prefix = namespace['_validate']

    def call(self):
        return self.validate_prefix(self.root, self.root / '04_reports/packed.json', self.engineering,
                                    (self.h, None, None, 'MOCK_REGISTRY', {}))

    def test_exact_helper_and_adapter_prefix_requires_both_acceptances(self):
        self.call()
        self.assertEqual([c.args[3] for c in self.accepted.call_args_list], [self.engineering, self.repair])

    def test_wrong_helper_rejected_by_actual_adapter22_prefix(self):
        self.payload['receiver_operating_config']['intake_helper'] = dict(self.helper, sha256='0' * 64)
        self.buffers[self.repair] = T.G.encoded(self.payload)
        with self.assertRaisesRegex(ValueError, 'independently_reviewed_intake22'):
            self.call()

    def test_unsigned_r15_propagates_acceptance_rejection(self):
        self.unsigned = True
        with self.assertRaisesRegex(ValueError, 'MOCK_UNSIGNED_R15'):
            self.call()


if __name__ == '__main__':
    unittest.main()
