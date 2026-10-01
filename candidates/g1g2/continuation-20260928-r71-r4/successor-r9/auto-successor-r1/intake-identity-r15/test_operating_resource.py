"""Isolated R15 regressions, reusing the pinned R14 technical fixture.

All state/capture writes are disposable temporary fixtures. Parent R14 actor,
source21 identity and HMAC primitives are mocks, NOT genuine acceptance.
Original _accepted logic still checks fixture signature/Registry custody.
No subprocess, network, model, signing, production state or F.register calls.
"""
import hashlib
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
GUARD_SHA = '4db685ccdd84af3d96dae966dc98a1af666e3618fe934cba205388bc6473b173'
FIXTURE_SHA = 'f878ce4c65a3dc5685210449f137e8cd7e5b4fa3c6c43d2c848677c8e047c7f8'


def load_checked(name, path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise AssertionError('reviewed input changed: ' + str(path))
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    exec(compile(data, str(path), 'exec'), value.__dict__)
    return value


G = load_checked('r15_guard_tested', HERE / 'operating_resource.py', GUARD_SHA)
R14 = load_checked('r14_fixture_reused', HERE.parent / 'receiver-operation-r14' /
                   'test_operating_resource.py', FIXTURE_SHA)
R14.G = G
R14.HERE = HERE


class OperatingResourceR15Tests(R14.OperatingResourceTests):
    # Replaced below with correctly named R15 counts/parent assertions.
    test_validate_preserves_thirteen_actual_debits_and_returns_contract = None
    test_qualification_single_debit_then_exact_existing_intent_observe_false = None
    test_limits_exact_16_single_parallel_no_paid_retry = None
    test_parent_history_cannot_be_reselected_or_refunded = None
    test_known_timeout_is_failure_and_running_witness_rejected = None
    test_three_fixed_purposes_global16_with_original_acceptance_no_allocation = None

    def put(self, rel, value):
        rel = Path(str(rel).replace('/review-r14/', '/review-r15/'))
        return super().put(rel, value)

    def setUp(self):
        super().setUp()
        control = G.STATE / G.OLD_EVENT / 'repairs/receiver-r14'
        binding = dict(run_id='consumer-receiver-r14-qual', authorization_ref='original-r14-auth',
                       task_id='CODEX-QUANT-ROOT-ASCENT-20260909',
                       source_id='existing-hermes-governance-acceptor')
        intent = self.put(control / 'native-attempts/acceptor/launch-intent.json',
                          dict(unit='qf-native-' + binding['run_id'],
                               authorization_ref=binding['authorization_ref'],
                               status='ORIGINAL_FAILURE_OR_TERMINAL_PRESERVED'))
        folder = G.BASE / 'fixture-captures/13'
        capture = self.put(folder / 'manifest.json', dict(schema='native-run/v1', binding=binding))
        execution = dict(origin='observed_process', raw_complete=True, reason='exited',
                         native_exit_code=0, error=None, wrapper_signal=None)
        self.put(folder / 'execution.json', execution)
        stdout = self.put(folder / 'stdout.jsonl', b'{"fixture":"R14 raw stdout"}\n')
        stderr = self.put(folder / 'stderr.txt', b'R14 original stderr\n')
        streams = {name: dict(file=Path(ref['path']).name, sha256=ref['sha256'])
                   for name, ref in (('stdout', stdout), ('stderr', stderr))}
        receipt = self.put(folder / 'receipt.json', dict(schema='native-run/v1',
                           authority='capture_only_not_acceptance', binding=binding,
                           execution=execution, manifest_sha256=capture['sha256'],
                           raw=streams, result_available=False))
        self.history.append(dict(intent=intent, receipt=receipt))
        parent = self.put(G.PARENT, dict(historical_debits=self.history[:13]))
        self.value['source_references'][0] = parent
        item = patch.object(G, 'PARENT_PIN', parent['sha256'])
        item.start()
        self.addCleanup(item.stop)
        self.parent_actor = Mock()

        def parent_module(root, rel, pin):
            self.assertEqual(root, self.root)
            self.assertEqual(rel, G.BASE / 'receiver-operation-r14/operating_resource.py')
            self.assertEqual(pin, 'a7baa96134acd43a022d55d4cc3ba2b929bbd89f8822054875762b843801be0c')
            return SimpleNamespace(actor=self.parent_actor)

        item = patch.object(G, 'module', side_effect=parent_module)
        item.start()
        self.addCleanup(item.stop)
        self.refresh()

    def prepare(self, name):
        p = self.value['purposes'][name]
        directory, intent = self.root / p['control'], self.root / G.intent_rel(p)
        config = dict(self.config_payload, operating_resource_revision=self.rev_ref)
        config_ref = self.put(Path(p['control']) / 'config.json', config)
        self.put(Path(p['control']) / 'received.json', dict(config_sha256=config_ref['sha256']))
        if name == 'qualification':
            auth = 'manifest-sha256:' + self.value['manifest']['sha256']
        else:
            self.put(Path(p['control']) / 'event.json', self.event)
            rel = Path(config['reports']) / self.event['event_id'] / (
                'intake/intake.json' if name == 'governance' else 'qualification/manifest.json')
            self.put(rel, {'fixture_original_protocol': name})
            auth = ('intake-sha256:' if name == 'governance' else 'manifest-sha256:') + self.ref(rel)['sha256']
        value = dict(at=self.now.isoformat(), unit='qf-native-' + p['run_id'],
                     authorization_ref=auth, status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')
        folder = (self.root / G.BASE / 'independent-intake-review-r15' if name == 'qualification'
                  else self.root / Path(config['reports']) / self.event['event_id'] / p['role'])
        request = self.put(folder.relative_to(self.root) / 'request.txt', b'Fixed complete request fixture\n')
        template = G.decode(G.checked(self.root, self.template_ref))['args']
        args = [a.replace(str(self.root / 'fixture-prior'), str(folder)).replace('qf-fixture-original', value['unit'])
                for a in template]
        args.insert(args.index('/usr/bin/env'), '--property=ReadOnlyPaths=' + str(self.root / G.STATE))
        for key, val in {'--run-id': p['run_id'], '--attempt-id': 'event-bound-first-attempt',
                         '--authorization-ref': auth, '--task-id': 'CODEX-QUANT-ROOT-ASCENT-20260909',
                         '--source-id': 'existing-hermes-governance-acceptor', '--max-turns': '48',
                         '--run-budget': '450', '--timeout': '480'}.items():
            args[args.index(key) + 1] = val
        self.put(intent.parent.relative_to(self.root) / 'invocation.json',
                 dict(args=args, template=self.template_ref, request_sha256=request['sha256'],
                      automatic_from_settlement=True))
        return directory, intent, value

    def test_validate_preserves_fourteen_debits_without_writes(self):
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result = G.validate(self.root, self.rev_ref)
        self.assertEqual(set(result), {'revision', 'inventory', 'event', 'baseline', 'trust'})
        self.assertEqual(len(result['inventory']), 14)
        self.parent_actor.assert_called_once()
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_qualification_fifteenth_debit_replay_observes_without_quiet_or_write(self):
        directory, intent, value = self.prepare('qualification')
        self.assertTrue(G.reserve(self.root, directory, intent, value, self.rev_ref))
        original = intent.read_bytes()
        value['at'] = (self.now + R14.timedelta(seconds=1)).isoformat()
        self.quiet.reset_mock()
        self.assertFalse(G.reserve(self.root, directory, intent, value, self.rev_ref))
        self.assertEqual(original, intent.read_bytes())
        self.quiet.assert_not_called()
        self.assertEqual(len(G.validate(self.root, self.rev_ref)['inventory']), 15)

    def test_limits_exact_global17_three_extra_single_parallel_no_retry(self):
        for key, val in (('global_total', 18), ('additional_calls', 4), ('historical_debits', 13),
                         ('parallel', 2), ('paid_retries', 1), ('max_turns', 49), ('per_native_seconds', 451)):
            with self.subTest(key=key):
                self.value['limits'] = dict(G.LIMITS, **{key: val})
                self.refresh()
                with self.assertRaisesRegex(ValueError, 'bounded_revision'):
                    G.validate(self.root, self.rev_ref)

    def test_original_thirteen_history_order_not_reselected_or_refunded(self):
        self.value['historical_debits'] = [self.history[1], self.history[0], *self.history[2:]]
        self.refresh()
        with self.assertRaisesRegex(ValueError, 'original_thirteen_history_exact'):
            G.validate(self.root, self.rev_ref)

    def test_timeout_failure_retained_running_witness_rejected(self):
        G.validate(self.root, self.rev_ref)
        receipt = G.decode(G.checked(self.root, self.history[9]['receipt']))
        self.assertEqual(receipt['execution']['native_exit_code'], -9)
        self.assertEqual(receipt['execution']['reason'], 'timeout')
        witness = G.decode(G.checked(self.root, self.witness_ref))
        witness['systemd']['ActiveState'] = 'active'
        ref = self.put(self.witness_ref['path'], witness)
        self.history[9]['terminal_reconciliation'] = ref
        parent = self.put(G.PARENT, dict(historical_debits=self.history[:13]))
        G.PARENT_PIN = parent['sha256']
        self.value['source_references'][0] = parent
        self.manifest['files'][-1] = dict(ref, bytes=len((self.root / ref['path']).read_bytes()))
        self.refresh()
        with self.assertRaisesRegex(ValueError, 'timeout_not_terminal'):
            G.validate(self.root, self.rev_ref)

    def test_three_ordered_purposes_global17_no_allocation(self):
        self.assertTrue(self.reserve('qualification'))
        self.approve_fixture()
        self.assertTrue(self.reserve('governance'))
        self.assertTrue(self.reserve('acceptor'))
        self.assertEqual(len(G.validate(self.root, self.rev_ref)['inventory']), 17)
        self.assertFalse(self.reserve('acceptor'))
        self.assertGreaterEqual(self.accepted.call_count, 3)
        self.assertFalse((self.root / '11_packages/research_supply/.finite-consumed').exists())

    def test_parent_r14_acceptance_rejection_blocks_initial_reservation(self):
        self.parent_actor.side_effect = ValueError('MOCK_R14_ACCEPTANCE_REVOKED')
        directory, intent, value = self.prepare('qualification')
        with self.assertRaisesRegex(ValueError, 'MOCK_R14_ACCEPTANCE_REVOKED'):
            G.reserve(self.root, directory, intent, value, self.rev_ref)
        self.assertFalse(intent.exists())

    def test_fourteenth_debit_missing_or_duplicate_never_refunded(self):
        self.value['historical_debits'] = self.history[:13]
        self.refresh()
        with self.assertRaisesRegex(ValueError, 'fourteen_historical_debits'):
            G.validate(self.root, self.rev_ref)
        self.value['historical_debits'] = [*self.history[:13], self.history[0]]
        self.refresh()
        with self.assertRaisesRegex(ValueError, 'fourteen_historical_debits'):
            G.validate(self.root, self.rev_ref)

    def test_r14_intent_wrong_path_cannot_replace_consumed_debit(self):
        row = dict(self.history[13])
        row['intent'] = self.put(G.STATE / 'wrong/native-attempts/acceptor/launch-intent.json',
                                 G.decode(G.checked(self.root, row['intent'])))
        self.value['historical_debits'] = [*self.history[:13], row]
        self.refresh()
        with self.assertRaisesRegex(ValueError, 'r14_qualification_history_exact'):
            G.validate(self.root, self.rev_ref)

    def test_duplicate_historical_unit_and_receipt_are_rejected(self):
        row = self.history[13]
        value = G.decode(G.checked(self.root, row['intent']))
        old = G.decode(G.checked(self.root, self.history[0]['intent']))
        row['intent'] = self.put(row['intent']['path'], old)
        row['receipt'] = self.history[0]['receipt']
        self.refresh()
        with self.assertRaisesRegex(ValueError, 'unique_actual_historical_debits'):
            G.validate(self.root, self.rev_ref)
        self.assertNotEqual(value['unit'], old['unit'])

    def test_old_unused_r14_governance_and_acceptor_do_not_become_spare_calls(self):
        for role in ('governance', 'acceptor'):
            with self.subTest(role=role):
                rel = G.STATE / self.event['event_id'] / 'native-attempts' / role / 'launch-intent.json'
                self.put(rel, dict(unit='qf-native-' + G.EVENT_PREFIX + ('-gov' if role == 'governance' else '-qual')))
                with self.assertRaisesRegex(ValueError, 'exact_global_inventory'):
                    G.validate(self.root, self.rev_ref)
                (self.root / rel).unlink()

    def mutate_signed_input(self, kind):
        if kind == 'helper':
            rel = G.HERE / 'operating_entry.py'
            ref = self.put(rel, b'# unsigned changed entry fixture\n')
            self.value['runtime_inputs'] = [ref if r['path'] == str(rel) else r for r in self.value['runtime_inputs']]
            self.manifest['files'] = [dict(ref, bytes=len((self.root / rel).read_bytes()))
                                      if r['path'] == str(rel) else r for r in self.manifest['files']]
        else:
            self.config_payload = dict(self.config_payload, max_events=3)
            self.manifest['receiver_operating_config'] = self.config_payload
        self.refresh()

    def test_rehashed_helper_cannot_reuse_old_signed_manifest(self):
        self.reserve('qualification')
        self.approve_fixture()
        self.mutate_signed_input('helper')
        with self.assertRaisesRegex(ValueError, 'actor_frozen_manifest'):
            G.actor(self.root, self.value, self.trust)
        directory, intent, value = self.prepare('governance')
        with self.assertRaises(ValueError):
            G.reserve(self.root, directory, intent, value, self.rev_ref)
        self.assertFalse(intent.exists())

    def test_rehashed_config_cannot_reuse_old_signed_manifest(self):
        self.reserve('qualification')
        self.approve_fixture()
        self.mutate_signed_input('config')
        with self.assertRaisesRegex(ValueError, 'actor_frozen_manifest'):
            G.actor(self.root, self.value, self.trust)
        directory, intent, value = self.prepare('governance')
        with self.assertRaises(ValueError):
            G.reserve(self.root, directory, intent, value, self.rev_ref)
        self.assertFalse(intent.exists())

    def test_config_permission_change_with_matching_received_hash_still_rejected(self):
        directory, intent, value = self.prepare('qualification')
        config = G.decode(G.raw(directory / 'config.json'))
        config['authorization'] = dict(config['authorization'], native_max_calls=17)
        ref = self.put(directory.relative_to(self.root) / 'config.json', config)
        self.put(directory.relative_to(self.root) / 'received.json', dict(config_sha256=ref['sha256']))
        with self.assertRaisesRegex(ValueError, 'exact_frozen_config_payload'):
            G.reserve(self.root, directory, intent, value, self.rev_ref)
        self.assertFalse(intent.exists())

    def test_wrong_intake_helper_rejected_before_governance_reservation(self):
        self.reserve('qualification')
        self.approve_fixture()
        directory, intent, value = self.prepare('governance')
        config = G.decode(G.raw(directory / 'config.json'))
        config['intake_helper'] = dict(path='fixture/unsigned-intake.py', sha256='0' * 64)
        ref = self.put(directory.relative_to(self.root) / 'config.json', config)
        self.put(directory.relative_to(self.root) / 'received.json', dict(config_sha256=ref['sha256']))
        self.quiet.reset_mock()
        with self.assertRaisesRegex(ValueError, 'exact_frozen_config_payload'):
            G.reserve(self.root, directory, intent, value, self.rev_ref)
        self.quiet.assert_not_called()
        self.assertFalse(intent.exists())


if __name__ == '__main__':
    unittest.main()
