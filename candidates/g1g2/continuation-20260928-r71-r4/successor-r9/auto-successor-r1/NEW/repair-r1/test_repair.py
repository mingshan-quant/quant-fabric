"""Offline only: real choices fields, synthetic custody, original adapter doubles.

No fixture is a live capture, signature, registered allocation or acceptance.
"""
import ast
import contextlib
import copy
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import threading
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.append(str(BASE))
import settlement_runner as S
import settlement_choices_contract as C
R = S.R
spec = importlib.util.spec_from_file_location('frozen_tests', BASE / 'test_settlement_runner.py')
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)

ACTUAL = json.loads('''{"allocate":true,"exclusive_new_reservation":true,"policy_id":"economic-loop-c01-finite-governed-successor-09","decision_id":"qf-finite-decision-20260929T073637Z-economic-loop-c01-finite-governed-successor-09","resource_id":"economic-loop-c01-finite-governed-successor-09-exclusive-r1","at_utc":"2026-09-29T07:36:37Z","not_before":"2026-09-29T07:36:37Z","expires_at":"2026-10-05T07:36:37Z","resource_source_ids":["governance_candidates:1","governance_candidates:2","governance_candidates:3","governance_candidates:4"],"caps":{"max_proposals":2,"max_economic_executions":1,"max_model_seconds":300,"max_task_seconds":1800,"max_concurrent_executions":1,"max_output_tokens_per_call":8192}}''')
AUTH = {'native_max_calls': 6, 'automatic_paid_retries': 0, 'parallel': 1, 'per_native_seconds': 240}


def intake(predecessor=None):
    return {'source_pins': {'research_development_finite_allocation.py': C.FINITE_SHA},
            'predecessor_policy': predecessor,
            'skeletons': {'policy': {'research_profile': {'policy': {'timeout_seconds': 240, 'max_tokens': 8192}}}},
            'evidence': [{'id': 'governance_candidates:' + str(i), 'role': 'governance_candidates',
                          'reference': {'path': 'evidence/fixture-' + str(i), 'sha256': 'a' * 64}}
                         for i in range(1, 5)]}


def corrected():
    result = copy.deepcopy(ACTUAL)
    result['decision_id'] = 'SYNTHETIC-short-correction-not-paid-output'
    return result


class ChoiceContracts(unittest.TestCase):
    def test_runner_imports_installed_relay_at_original_path(self):
        relay = types.ModuleType('research_settlement_relay')
        spec = importlib.util.spec_from_file_location('repair_import_probe', HERE / 'settlement_runner.py')
        runner = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {'research_settlement_relay': relay}):
            spec.loader.exec_module(runner)
        self.assertIs(runner.R, relay)

    def test_original_configuration_pins_frozen_relay_not_installed_relay(self):
        spec = importlib.util.spec_from_file_location('original_deploy_pin_probe', BASE / 'deploy.py')
        deploy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(deploy)
        root = Path('/synthetic-root-never-written')
        frozen = root / deploy.TARGET
        files = {name: ('SYNTHETIC ' + name).encode() for name in deploy.SOURCES.values()}
        with mock.patch.object(deploy, 'ref', side_effect=lambda root, rel: {'path': rel, 'sha256': 'a' * 64}), \
                mock.patch.object(deploy, 'initial_predecessor', return_value={'path': 'old/policy.json', 'sha256': 'b' * 64}), \
                mock.patch.object(deploy.R, 'raw', return_value=b'{"evidence": []}'), \
                mock.patch.object(deploy.R, 'freeze'):
            config = deploy.configuration(root, frozen, files)
        pins = {ref['path']: ref['sha256'] for ref in config['pinned_inputs']}
        self.assertNotIn(deploy.RELAY, pins)
        self.assertEqual(pins[deploy.TARGET + '/settlement_relay.py'], R.sha(files['settlement_relay.py']))
        self.assertEqual(pins[deploy.RUNNER], R.sha(files['settlement_runner.py']))
        self.assertEqual(pins[deploy.ADAPTER], R.sha(files['qualification_adapter.py']))

    def test_actual_single_line_choice_bytes_match_reported_sha(self):
        self.assertEqual(R.sha(json.dumps(ACTUAL).encode()),
                         '846e8092834142da68afe846d71862ca47d2d0e84df15623f50b2092141eb6d1')

    def test_actual_82_reproduces_failure_and_81_is_boundary(self):
        self.assertEqual(len(ACTUAL['decision_id']), 82)
        with self.assertRaisesRegex(ValueError, 'decision_id'):
            C.validate(intake(), ACTUAL)
        for size in (1, 2, 81, 82):
            value = corrected()
            value['decision_id'] = 'a' * size
            if size in (2, 81):
                C.validate(intake(), value)
            else:
                with self.assertRaises(ValueError):
                    C.validate(intake(), value)

    def test_regex_matches_exact_pinned_original_F_source(self):
        source = (BASE.parent / 'allocation-integration-r1/10_scripts/research_development_finite_allocation.py').read_bytes()
        self.assertEqual(R.sha(source), C.FINITE_SHA)
        tree = ast.parse(source)
        patterns = [n.args[0].value for n in ast.walk(tree) if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Attribute) and n.func.attr == 'fullmatch'
                    and isinstance(n.args[0], ast.Constant)]
        self.assertEqual(patterns.count(C.ID), 2)
        self.assertIsNone(re.fullmatch(C.ID, ACTUAL['decision_id']))

    def test_each_non_id_field_cannot_change(self):
        for key in C.FIELDS:
            if key == 'decision_id':
                continue
            with self.subTest(key=key):
                value = corrected()
                if isinstance(value[key], bool):
                    value[key] = False
                elif isinstance(value[key], dict):
                    value[key]['max_proposals'] = 3
                elif isinstance(value[key], list):
                    value[key] = value[key][:-1]
                else:
                    value[key] += 'x'
                with self.assertRaises(ValueError):
                    C.correction(intake(), ACTUAL, value)

    def test_schema_types_keys_unicode_prefix_and_caps(self):
        variants = []
        for field, val in [('decision_id', 'nonascii-\u4e2d'), ('decision_id', 'id\n'),
                           ('resource_id', 'x'), ('policy_id', 'wrong-prefix'),
                           ('allocate', 1), ('at_utc', '2026-09-29T07:36:37')]:
            obj = corrected()
            obj[field] = val
            variants.append(obj)
        for key, val in [('max_proposals', True), ('max_economic_executions', -1),
                         ('max_model_seconds', 301), ('max_model_seconds', 239),
                         ('max_task_seconds', 1801), ('max_output_tokens_per_call', 8191)]:
            obj = corrected()
            obj['caps'][key] = val
            variants.append(obj)
        variants += [dict(corrected(), rationale='extra'), {k: v for k, v in corrected().items() if k != 'caps'}]
        for obj in variants:
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                C.validate(intake(), obj)

    def test_prompt_and_validation_use_one_descriptor_without_default_budget(self):
        descriptor = C.contract(intake())
        self.assertIn(json.dumps(descriptor, sort_keys=True), C.prompt(intake()))
        self.assertNotIn('default', json.dumps(descriptor))
        self.assertEqual(C.correction(intake(), ACTUAL, corrected()), corrected())
        changed = intake()
        changed['source_pins']['research_development_finite_allocation.py'] = '0' * 64
        with self.assertRaises(ValueError):
            C.prompt(changed)


class NativeContracts(B.NativeContracts):
    def control_dir(self):
        directory = super().control_dir()
        config = self.read(directory / 'config.json')
        if 'authorization' not in config:
            config['authorization'] = AUTH
            ref = self.write(directory / 'config.json', config)
            self.write(directory / 'received.json', {'config_sha256': ref['sha256']})
        return directory

    def test_unknown_legacy_intents_exhaust_six_without_refund(self):
        for i in range(6):
            self.write(self.root / R.STATE / str(i) / 'native-attempts/governance/launch-intent.json',
                       {'status': 'UNKNOWN_NO_RECEIPT'})
        with self.assertRaises(S.RecoveryPending) as raised:
            self.invoke()
        self.assertEqual(raised.exception.status, 'NATIVE_TOTAL_EXHAUSTED')
        self.subprocess.assert_not_called()

    def test_shared_lock_allows_at_most_six_reservations(self):
        barrier = threading.Barrier(8)
        def reserve(i):
            directory = S.protected(self.root, self.root / R.STATE / str(i))
            ref = self.write(directory / 'config.json', {'expires_at': '2100-01-01T00:00:00Z', 'authorization': AUTH})
            self.write(directory / 'received.json', {'config_sha256': ref['sha256']})
            barrier.wait(timeout=5)
            try:
                return S.reserve_native(self.root, directory, directory / 'native-attempts/governance/launch-intent.json',
                                        {'status': 'UNKNOWN'})
            except S.RecoveryPending as exc:
                self.assertEqual(exc.status, 'NATIVE_TOTAL_EXHAUSTED')
                return False
        with ThreadPoolExecutor(max_workers=8) as executor:
            self.assertEqual(sum(executor.map(reserve, range(8))), 6)
        self.subprocess.assert_not_called()


class RepairContracts(NativeContracts):
    def setUp(self):
        super().setUp()
        self.fixture()
        self.event = R.event(self.root)
        self.original = S.protected(self.root, self.root / R.STATE / self.event['event_id'])
        self.event_path = self.original / 'event.json'
        self.write(self.event_path, self.event)
        self.config.update(authorization=AUTH, reports='04_reports/settlement',
            intake_helper=self.write('inputs/intake.py', b'# inert original adapter double\n'),
            qualification_adapter=self.write('inputs/adapter.py', b'# inert original adapter double\n'),
            evidence_index=self.write('inputs/evidence.json', {}), release=self.write('inputs/release.json', {}),
            engineering_manifest=self.write('inputs/engineering.json', {}),
            research_feedback=self.write('inputs/feedback.txt', b'not needed for correction'),
            governance_invocation=self.template, acceptor_invocation=self.template)
        self.config['max_events'] = 3
        old_config = self.write(self.original / 'config.json', self.config)
        self.write(self.original / 'received.json', {'event_id': self.event['event_id'], 'config_sha256': old_config['sha256']})
        self.write(self.original / 'launch-intent.json', {'event_id': self.event['event_id']})
        self.report = self.root / self.config['reports'] / self.event['event_id']
        self.write(self.report / 'intake/intake.json', intake(self.event['policy']))
        self.responses = {'original': json.dumps(ACTUAL), 'correction': json.dumps(corrected()),
                          'acceptor': json.dumps({'signature_path': str(self.root / '15_hub_acceptance/fixture.json'),
                                                 'registry_event_id': 'FIXTURE_NOT_ACCEPTANCE'})}
        self.write('15_hub_acceptance/fixture.json', {'fixture': True})
        self.subprocess.side_effect = self.submit_stage
        S.native(self.root, self.report / 'governance', self.template, 'SYNTHETIC old request',
                 'intake-sha256:' + R.sha(R.raw(self.report / 'intake/intake.json')),
                 self.event['event_id'][:20] + '-gov', control_dir=self.original)
        old_choices = self.write(self.report / 'intake/choices.json', self.responses['original'].encode())
        failure = self.write(self.original / 'completion.json', {'status': 'FAILURE_PRESERVED_NO_MODEL_RETRY',
                            'error': 'ValueError:finite_allocation:decision_identity'})
        self.old_bytes = {p: R.raw(p) for p in (self.original / 'completion.json', self.report / 'intake/choices.json',
                                              self.original / 'config.json', self.original / 'received.json')}
        self.active = dict(self.config, max_events=2)
        self.active['runner'] = self.write('10_scripts/research_settlement_runner_repair_r1.py',
                                          R.raw(Path(S.__file__)))
        helper = self.write('10_scripts/research_settlement_choices_contract.py', R.raw(Path(C.__file__)))
        relay = self.write('10_scripts/research_settlement_relay.py', R.raw(Path(R.__file__)))
        self.active['pinned_inputs'] = [*self.config['pinned_inputs'], self.active['runner'], helper, relay]
        self.enterContext(mock.patch.object(S, '__file__', str(self.root / self.active['runner']['path'])))
        self.enterContext(mock.patch.object(C, '__file__', str(self.root / helper['path'])))
        self.enterContext(mock.patch.object(R, '__file__', str(self.root / relay['path'])))
        active_ref = self.write('09_configs/repaired_receiver.json', self.active)
        self.instruction_path = self.original / 'repairs/repair-r1/instruction.json'
        self.instruction = {'schema_version': 'settlement_same_contract_repair_r1', 'event_id': self.event['event_id'],
            'authorization': 'ONE_EXPLICIT_DECISION_ID_CORRECTION', 'original_config': old_config,
            'completion': failure, 'choices': old_choices,
            'capture_binding': S.reference(self.root, self.original / 'native-attempts/governance/capture-binding.json'),
            'active_config': active_ref}
        self.write(self.instruction_path, self.instruction)
        self.control = self.instruction_path.parent
        self.repaired_report = self.report / 'repair-r1'
        self.prep, self.adapter = mock.Mock(), mock.Mock()
        self.prep.installed.return_value = (object(), {})
        self.prep.pack.side_effect = self.pack
        self.adapter.prepare.side_effect = self.qualify
        self.adapter.register.return_value = {'status': 'REGISTERED_READ_BACK_NOT_ACCEPTANCE'}
        self.enterContext(mock.patch.object(S, 'module', side_effect=lambda root, ref, name:
                                           self.prep if name == 'accepted_intake' else self.adapter))

    def submit_stage(self, args, **kwargs):
        self.assertEqual(args[0], 'systemd-run')
        self.folder = Path(args[args.index('--query-file') + 1]).parent
        self.run_id = args[args.index('--run-id') + 1]
        self.authorization = args[args.index('--authorization-ref') + 1]
        stage = 'acceptor' if self.run_id.endswith('-qual') else 'correction' if '-repair-r1-' in self.run_id else 'original'
        self.capture(text=self.responses[stage])
        return subprocess.CompletedProcess(args, 0, '', '')

    def pack(self, path, pin, choices_path, capture_path, capture_sha):
        self.assertEqual(path.parent, choices_path.parent)
        self.assertEqual(R.sha(R.raw(path)), pin)
        self.assertEqual(R.sha(R.raw(capture_path)), capture_sha)
        C.validate(self.read(path), self.read(choices_path))
        self.write(path.parent / 'native/packing-receipt.json', {'scope': 'ADAPTER_DOUBLE_NOT_QUALIFICATION'})

    def qualify(self, root, folder, *args):
        self.write(folder / 'manifest.json', {'scope': 'ADAPTER_DOUBLE_NOT_QUALIFICATION'})
        self.write(folder / 'request.txt', b'Original independent signer must decide; fixture never signs.')

    def main(self):
        output = io.StringIO()
        with mock.patch.object(R, 'ROOT', self.root), mock.patch.object(sys, 'argv', ['runner',
             '--event', str(self.event_path), '--config', str(self.original / 'config.json'),
             '--repair-instruction', str(self.instruction_path)]), contextlib.redirect_stdout(output):
            S.main()
        return json.loads(output.getvalue())

    def test_same_event_original_failure_preserved_three_total_then_replay_zero(self):
        result = self.main()
        self.assertEqual(result['status'], 'REGISTERED_AWAITING_ORIGINAL_OBSERVER')
        self.assertEqual(result['event_id'], self.event['event_id'])
        self.assertEqual(self.subprocess.call_count, 3)
        self.assertEqual(self.main(), result)
        self.assertEqual(self.subprocess.call_count, 3)
        self.assertEqual(self.adapter.register.call_count, 1)
        for path, raw in self.old_bytes.items():
            self.assertEqual(R.raw(path), raw)
        request = R.raw(self.repaired_report / 'governance/request.txt').decode()
        self.assertIn(self.responses['original'], request)
        self.assertNotIn('not needed for correction', request)
        invocation = self.read(self.control / 'native-attempts/governance/invocation.json')['args']
        self.assertEqual(invocation[invocation.index('--max-turns') + 1], '2')
        self.assertEqual(self.read(self.control / 'lineage.json')['original_failure'], self.instruction['completion'])

    def test_second_id_failure_never_retries_or_qualifies(self):
        self.responses['correction'] = json.dumps(ACTUAL)
        result = self.main()
        self.assertEqual(result['status'], 'FAILURE_PRESERVED_NO_MODEL_RETRY')
        self.assertEqual(self.main(), result)
        self.assertEqual(self.subprocess.call_count, 2)
        self.adapter.prepare.assert_not_called()

    def test_malformed_correction_never_retries_or_qualifies(self):
        self.responses['correction'] = '{"allocate":true,"allocate":false}'
        result = self.main()
        self.assertEqual(result['status'], 'FAILURE_PRESERVED_NO_MODEL_RETRY')
        self.assertEqual(self.main(), result)
        self.assertEqual(self.subprocess.call_count, 2)
        self.adapter.prepare.assert_not_called()

    def test_changed_resource_decision_is_not_accepted(self):
        changed = corrected()
        changed['caps']['max_proposals'] = 3
        self.responses['correction'] = json.dumps(changed)
        self.assertEqual(self.main()['status'], 'FAILURE_PRESERVED_NO_MODEL_RETRY')
        self.assertEqual(self.subprocess.call_count, 2)
        self.adapter.prepare.assert_not_called()

    def test_submission_unknown_then_late_capture_no_second_correction(self):
        real = self.submit_stage
        def timeout(args, **kwargs):
            self.folder = Path(args[args.index('--query-file') + 1]).parent
            self.run_id = args[args.index('--run-id') + 1]
            self.authorization = args[args.index('--authorization-ref') + 1]
            raise subprocess.TimeoutExpired(args, 20)
        self.subprocess.side_effect = timeout
        self.assertEqual(self.main()['status'], 'NATIVE_SUBMISSION_UNKNOWN')
        self.assertFalse((self.control / 'completion.json').exists())
        self.capture(text=self.responses['correction'])
        self.subprocess.side_effect = real
        self.assertEqual(self.main()['status'], 'REGISTERED_AWAITING_ORIGINAL_OBSERVER')
        self.assertEqual(self.subprocess.call_count, 3)

    def test_instruction_mutation_or_old_hash_mismatch_never_submits(self):
        self.instruction['choices']['sha256'] = '0' * 64
        self.write(self.instruction_path, self.instruction)
        self.assertEqual(self.main()['status'], 'FAILURE_PRESERVED_NO_MODEL_RETRY')
        self.assertEqual(self.subprocess.call_count, 1)

    def test_active_config_cannot_extend_frozen_window_or_refill(self):
        self.active['expires_at'] = '2101-01-01T00:00:00+00:00'
        self.instruction['active_config'] = self.write('09_configs/repaired_receiver.json', self.active)
        self.write(self.instruction_path, self.instruction)
        self.assertEqual(self.main()['status'], 'FAILURE_PRESERVED_NO_MODEL_RETRY')
        self.assertEqual(self.subprocess.call_count, 1)

    def test_new_versioned_runner_does_not_replace_original_pinned_bytes(self):
        self.config['pinned_inputs'].append(self.config['runner'])
        ref = self.write(self.original / 'config.json', self.config)
        self.instruction['original_config'] = ref
        self.write(self.original / 'received.json', {'event_id': self.event['event_id'], 'config_sha256': ref['sha256']})
        self.write(self.instruction_path, self.instruction)
        before = R.checked(self.root, self.config['runner'])
        self.assertEqual(self.main()['status'], 'REGISTERED_AWAITING_ORIGINAL_OBSERVER')
        self.assertEqual(R.checked(self.root, self.config['runner']), before)

    def test_unpinned_or_wrong_actual_repair_executable_cannot_launch(self):
        self.active['runner'] = self.config['runner']
        self.instruction['active_config'] = self.write('09_configs/repaired_receiver.json', self.active)
        self.write(self.instruction_path, self.instruction)
        self.assertEqual(self.main()['status'], 'FAILURE_PRESERVED_NO_MODEL_RETRY')
        self.assertEqual(self.subprocess.call_count, 1)

    def test_registration_unknown_recovery_has_no_paid_replay(self):
        self.adapter.register.side_effect = [TimeoutError('unknown original commit'),
                                            {'status': 'REGISTERED_READ_BACK_NOT_ACCEPTANCE'}]
        first = self.main()
        self.assertEqual(first['status'], 'REGISTRATION_OUTCOME_UNKNOWN')
        self.assertNotIn('allocation', first)
        self.assertFalse((self.control / 'completion.json').exists())
        self.assertEqual(self.main()['status'], 'REGISTERED_AWAITING_ORIGINAL_OBSERVER')
        self.assertEqual(self.subprocess.call_count, 3)
        calls = self.adapter.register.call_args_list
        self.assertEqual(calls[0], calls[1])

    def test_correction_crosses_expiry_no_first_acceptor_or_paid_replay(self):
        clock = [datetime(2099, 1, 1, tzinfo=timezone.utc)]
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock[0]
        submit = self.submit_stage
        def crossing(args, **kwargs):
            result = submit(args, **kwargs)
            clock[0] = datetime(2101, 1, 1, tzinfo=timezone.utc)
            return result
        self.subprocess.side_effect = crossing
        with mock.patch.object(S, 'datetime', Clock):
            for _ in range(2):
                self.assertEqual(self.main()['status'], 'RECEIVER_WINDOW_EXPIRED_NO_NEW_NATIVE')
        self.assertEqual(self.subprocess.call_count, 2)
        self.assertFalse((self.control / 'native-attempts/acceptor/launch-intent.json').exists())
        self.assertFalse((self.control / 'completion.json').exists())

    def test_started_acceptor_capture_collected_after_expiry_without_new_model(self):
        submit = self.submit_stage
        def delayed_acceptor(args, **kwargs):
            self.folder = Path(args[args.index('--query-file') + 1]).parent
            self.run_id = args[args.index('--run-id') + 1]
            self.authorization = args[args.index('--authorization-ref') + 1]
            if self.run_id.endswith('-qual'):
                raise subprocess.TimeoutExpired(args, 20)
            return submit(args, **kwargs)
        self.subprocess.side_effect = delayed_acceptor
        self.assertEqual(self.main()['status'], 'NATIVE_SUBMISSION_UNKNOWN')
        self.capture(text=self.responses['acceptor'])
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2101, 1, 1, tzinfo=timezone.utc)
        with mock.patch.object(S, 'datetime', Clock):
            self.assertEqual(self.main()['status'], 'REGISTERED_AWAITING_ORIGINAL_OBSERVER')
        self.assertEqual(self.subprocess.call_count, 3)

    def test_old_one_repair_two_and_next_normal_two_are_five_not_refunded(self):
        self.main()
        other = S.protected(self.root, self.root / R.STATE / ('b' * 64))
        ref = self.write(other / 'config.json', self.active)
        self.write(other / 'received.json', {'config_sha256': ref['sha256']})
        for role, suffix in (('governance', '-gov'), ('acceptor', '-qual')):
            S.native(self.root, self.root / '04_reports/next' / role, self.template, 'SYNTHETIC next event',
                     'SYNTHETIC', 'next-normal' + suffix, control_dir=other)
        self.assertEqual(self.subprocess.call_count, 5)
        base = self.root / R.STATE
        self.assertEqual(len(list(base.glob('*/native-attempts/*/launch-intent.json'))) +
                         len(list(base.glob('*/repairs/*/native-attempts/*/launch-intent.json'))), 5)

    def test_max_events_two_keeps_original_event_debit(self):
        self.write(R.CONFIG, self.active)
        second = dict(self.event, event_id='b' * 64)
        with mock.patch.object(R, 'event', return_value=second):
            result = R.reconcile(self.root, runner=self.launch)
        self.assertTrue(result['launched'])
        self.write(self.root / R.STATE / second['event_id'] / 'completion.json', {'status': 'FIXTURE_COMPLETED'})
        third = dict(self.event, event_id='c' * 64)
        with mock.patch.object(R, 'event', return_value=third):
            result = R.reconcile(self.root, runner=self.launch)
        self.assertEqual(result['status'], 'WAIT_RECEIVER_RESOURCE_CAP')
        self.assertFalse(result['launched'])


class ActualBundleContracts(unittest.TestCase):
    def test_bounded_bundle_hashes_choices_intake_and_result_crosslinks(self):
        path = Path('/Users/dengmingshan/Downloads/settlement-natural-failure-20260929.tgz')
        self.assertEqual(path.stat().st_size, 10104)
        self.assertEqual(R.sha(path.read_bytes()), '35f5026e3a3b2b338fc1717ea3b3a793c6e62df586b995ce052139d58e3bbe36')
        names = ['0-event.json', '1-received.json', '2-completion.json', '3-submission.json',
                 '4-capture-binding.json', '5-intake.json', '6-request.draft.txt', '7-choices.json',
                 '8-receipt.json', '9-result.jsonl', '10-summary.json', 'source-manifest.json']
        with tarfile.open(path, 'r:gz') as archive:
            members = archive.getmembers()
            self.assertEqual(sorted(m.name for m in members), sorted(names))
            self.assertTrue(all(m.isfile() and 0 <= m.size <= 32768 for m in members))
            self.assertLess(sum(m.size for m in members), 65536)
            data = {m.name: archive.extractfile(m).read(m.size + 1) for m in members}
        manifest = R.decode(data['source-manifest.json'])
        self.assertEqual(len(manifest), 11)
        for entry in manifest:
            self.assertEqual(R.sha(data[entry['name']]), entry['sha256'])
            self.assertEqual(len(data[entry['name']]), entry['bytes'])
        choice = R.decode(data['7-choices.json'])
        self.assertEqual(choice, ACTUAL)
        self.assertEqual(data['7-choices.json'], json.dumps(ACTUAL).encode())
        actual_intake = R.decode(data['5-intake.json'])
        with self.assertRaisesRegex(ValueError, 'decision_id'):
            C.validate(actual_intake, choice)
        C.validate(actual_intake, choice, invalid_original_id=True)
        self.assertEqual(R.decode(data['2-completion.json'])['error'], 'ValueError:finite_allocation:decision_identity')
        binding = R.decode(data['4-capture-binding.json'])
        receipt = R.decode(data['8-receipt.json'])
        self.assertEqual(binding['receipt']['sha256'], R.sha(data['8-receipt.json']))
        self.assertEqual(binding['result_sha256'], R.sha(data['9-result.jsonl']))
        self.assertEqual(receipt['binding']['authorization_ref'], 'intake-sha256:' + R.sha(data['5-intake.json']))
        self.assertEqual(R.decode(data['9-result.jsonl'])['text'].encode(), data['7-choices.json'])
        self.assertEqual(actual_intake['predecessor_policy'], R.decode(data['0-event.json'])['policy'])
        # This small bundle omits raw streams/manifest/execution/config. It is
        # enough for the regression, not a replacement for runtime custody checks.
        self.assertNotIn('stdout.raw', data)


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite([loader.loadTestsFromTestCase(ChoiceContracts), loader.loadTestsFromTestCase(NativeContracts)])
    suite.addTests(loader.loadTestsFromTestCase(ActualBundleContracts))
    suite.addTests(RepairContracts(name) for name in sorted(RepairContracts.__dict__) if name.startswith('test_'))
    return suite


if __name__ == '__main__':
    unittest.main()
