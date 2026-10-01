"""Temporary custody only. Mock HMAC/root/source21 primitives are NOT signatures.

Original _accepted's actual body checks the fixture Registry/unique signature.
No production reads, subprocess, network, model, signing or F.register calls.
Fixture event prefix and file pins are redirected to this temporary root only.
"""
import ast
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('operating_guard_tested', HERE / 'operating_resource.py')
G = importlib.util.module_from_spec(spec)
spec.loader.exec_module(G)


class OperatingResourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / G.STATE).mkdir(parents=True, mode=0o700)
        self.now = datetime.now(timezone.utc)
        self.owner_ref = self.put(G.OWNER, b'Fixture of existing continuing Owner delegation; not literal global16.\n')
        self.basis_ref = self.put(G.HERE / 'continuing-delegation.json', {'main_selected_quantity': True})
        baseline = dict(schema_version='research_settlement_receiver_v1', enabled=True,
            authorization=dict(native_max_calls=6, automatic_paid_retries=0, parallel=1),
            expires_at=(self.now + timedelta(days=2)).isoformat(), reports=str(G.BASE / 'events'),
            max_events=2, repair_instructions=[{'historical_only': True}], eligible_predecessors=[])
        config_ref = self.put(G.HERE / 'config-before.json', baseline)
        policy_ref = self.put('11_packages/research_supply/fixture09/policy.json', {'policy_id': 'fixture09'})
        allocation = self.put('fixture/consumed09.json', {'spent': True, 'refund': False})
        stable = dict(schema_version='research_settlement_event_v1', policy=policy_ref,
                      allocation=allocation, kind='FINITE_ALLOCATION_SETTLED')
        eid = hashlib.sha256(G.encoded(stable)).hexdigest()
        self.event = dict(stable, event_id=eid, decisions=[])
        event_ref = self.put(G.HERE / 'new09-event.json', self.event)
        self.history = []
        self.witness_ref = None
        for index in range(13):
            run = {9: 'consumer-migration-r11-qual', 11: 'consumer-migration-r13-qual',
                   12: 'consumer-migration-r13-runtime-qual'}.get(index, 'historical-' + str(index))
            control = (G.STATE / G.OLD_EVENT / 'repairs' / run.removesuffix('-qual')
                       if index in {9, 11, 12} else G.STATE / ('old-' + str(index)))
            intent_ref = self.put(control / 'native-attempts/acceptor/launch-intent.json',
                dict(unit='qf-native-' + run, authorization_ref='original-auth-' + str(index),
                     status='ORIGINAL_FAILURE_OR_TERMINAL_PRESERVED'))
            folder = G.BASE / 'fixture-captures' / str(index)
            binding = dict(run_id=run, authorization_ref='original-auth-' + str(index),
                task_id='CODEX-QUANT-ROOT-ASCENT-20260909', source_id='existing-hermes-governance-acceptor')
            capture_manifest = self.put(folder / 'manifest.json', dict(schema='native-run/v1', binding=binding))
            execution = dict(origin='observed_process', raw_complete=True, reason='exited',
                             native_exit_code=0 if index == 12 else 1, error=None, wrapper_signal=None)
            if index == 9:
                execution.update(reason='timeout', native_exit_code=-9)
            self.put(folder / 'execution.json', execution)
            stdout = self.put(folder / 'stdout.jsonl', b'{"fixture":"raw native stdout"}\n')
            stderr = self.put(folder / 'stderr.txt', b'original retained stderr\n')
            streams = {name: dict(file=Path(ref['path']).name, sha256=ref['sha256'])
                       for name, ref in (('stdout', stdout), ('stderr', stderr))}
            receipt_ref = self.put(folder / 'receipt.json', dict(schema='native-run/v1',
                authority='capture_only_not_acceptance', binding=binding, execution=execution,
                manifest_sha256=capture_manifest['sha256'], raw=streams, result_available=False))
            row = dict(intent=intent_ref, receipt=receipt_ref)
            if index == 9:
                witness = dict(schema_version='native_terminal_reconciliation_v1', intent=intent_ref,
                    receipt=receipt_ref, native_unit='qf-native-' + run + '.service',
                    systemd=dict(ActiveState='failed', ExecMainStatus=124, ExecMainCode=1), active_jobs=[],
                    native_deadline_at=(self.now - timedelta(hours=2)).isoformat(),
                    observed_at=(self.now - timedelta(hours=1)).isoformat(),
                    terminal_status='TIMEOUT_FAILURE_PRESERVED_NOT_ACCEPTANCE', acceptance=False,
                    native_retry_allowed=False)
                self.witness_ref = self.put(G.BASE / 'fixture-terminal.json', witness)
                row['terminal_reconciliation'] = self.witness_ref
            self.history.append(row)
        parent_ref = self.put(G.PARENT, dict(historical_debits=self.history[:11]))
        inputs = []
        for rel, data in ((G.HERE / 'operating_resource.py', (HERE / 'operating_resource.py').read_bytes()),
                          (G.HERE / 'operating_entry.py', b'# unchanged entry fixture\n'),
                          (G.RUNNER, b'# immutable runner fixture; never executed\n')):
            inputs.append(self.put(rel, data))
        self.value = dict(schema_version='receiver_operating_resource_revision_v1',
            at=(self.now - timedelta(minutes=1)).isoformat(), expires_at=(self.now + timedelta(hours=1)).isoformat(),
            source=self.owner_ref, quantity_basis=G.QUANTITY_BASIS, source_references=[parent_ref, self.basis_ref],
            original_config=config_ref, manifest={}, event=event_ref, historical_debits=self.history,
            limits=dict(G.LIMITS), runtime_inputs=inputs, research_allocation=False)
        patches = [patch.object(G, key, val) for key, val in dict(ROOT=self.root,
            EVENT_PREFIX=eid[:20], OWNER_PIN=self.owner_ref['sha256'], PARENT_PIN=parent_ref['sha256'],
            RUNNER_PIN=inputs[-1]['sha256'],BASELINE_PIN=config_ref['sha256']).items()]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.value['purposes'] = G.purpose_map(self.event)
        template=['systemd-run','--unit=qf-fixture-original','--property=ProtectSystem=strict',
            '--property=ProtectHome=yes','--property=RuntimeMaxSec=510','/usr/bin/env',
            '-u','HERMES_YOLO','-u','HERMES_ACCEPT_HOOKS','fixture-native-capture',
            '--run-id','old-run','--attempt-id','old-attempt','--authorization-ref','old-auth',
            '--task-id','CODEX-QUANT-ROOT-ASCENT-20260909','--source-id','existing-hermes-governance-acceptor',
            '--max-turns','48','--run-budget','450','--timeout','480',
            '--query-file',str(self.root/'fixture-prior/request.txt'),
            '--state-dir',str(self.root/'fixture-prior/capture'),'--']
        self.template_ref=self.put(G.HERE/'native-invocation.json',dict(args=template))
        self.config_payload = dict(baseline, repair_instructions=[], enabled=True, runner=inputs[1],
            governance_invocation=self.template_ref,acceptor_invocation=self.template_ref)
        self.qual_payload = self.config_payload
        self.manifest = dict(status='CURRENT_FROZEN', files=[
            dict(ref, bytes=len((self.root / ref['path']).read_bytes())) for ref in [*inputs,self.template_ref, self.witness_ref]],
            receiver_operating_config=self.config_payload)
        self.refresh()
        self.signature_errors = Mock(return_value=[])
        self.h = SimpleNamespace(read=G.raw, decode=G.decode, datetime=datetime,
            reference=lambda root, path: self.ref(path.relative_to(root)))
        source = HERE.parent / 'qualification_adapter.py'
        tree = ast.parse(source.read_bytes())
        selected = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in {'require', '_accepted'}]
        namespace = {'Path': Path}
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(source), 'exec'), namespace)
        self.accepted = Mock(side_effect=namespace['_accepted'])
        registry = SimpleNamespace(ROOT=self.root, acceptance_contract_errors=self.signature_errors,
            root_sha256=lambda: 'c' * 64, manifest_identity=lambda *args, **kwargs: self.identity)
        self.trust = (self.h, SimpleNamespace(_accepted=self.accepted), registry, {'fixture-source-' + str(i): 'a'*64 for i in range(21)})
        self.qualified = Mock(return_value=self.trust)
        self.quiet = Mock()
        for item in (patch.object(G, 'qualified', self.qualified), patch.object(G, 'quiet', self.quiet),
                     patch('subprocess.run', side_effect=AssertionError('NO_REAL_PROCESS_OR_PAID_CALL'))):
            item.start()
            self.addCleanup(item.stop)

    def put(self, rel, value):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else G.encoded(value))
        return self.ref(rel)

    def ref(self, rel):
        return dict(path=str(rel), sha256=hashlib.sha256((self.root / rel).read_bytes()).hexdigest())

    def refresh(self):
        self.manifest['receiver_operating_resource'] = {k: v for k, v in self.value.items()
                                                       if k not in {'schema_version', 'manifest'}}
        self.value['manifest'] = self.put(G.HERE / 'review-r14/manifest.json', self.manifest)
        self.rev_ref = self.put(G.REVISION, self.value)

    def prepare(self, name):
        p = self.value['purposes'][name]
        directory = self.root / p['control']
        intent = self.root / G.intent_rel(p)
        payload = self.qual_payload if name == 'qualification' else self.config_payload
        config = dict(payload, operating_resource_revision=self.rev_ref)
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
        self.call_value = dict(at=self.now.isoformat(), unit='qf-native-' + p['run_id'],
                              authorization_ref=auth, status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')
        folder=(self.root/G.BASE/'independent-receiver-review-r14' if name=='qualification'
                else self.root/Path(config['reports'])/self.event['event_id']/p['role'])
        request_ref=self.put(folder.relative_to(self.root)/'request.txt',b'Fixed complete request fixture\n')
        template=G.decode(G.checked(self.root,self.template_ref))['args']
        args=[a.replace(str(self.root/'fixture-prior'),str(folder)).replace('qf-fixture-original',self.call_value['unit'])
            for a in template]
        args.insert(args.index('/usr/bin/env'),'--property=ReadOnlyPaths='+str(self.root/G.STATE))
        flags = {'--run-id': p['run_id'], '--attempt-id': 'event-bound-first-attempt',
            '--authorization-ref': auth, '--task-id': 'CODEX-QUANT-ROOT-ASCENT-20260909',
            '--source-id': 'existing-hermes-governance-acceptor', '--max-turns': '48', '--run-budget': '450', '--timeout': '480'}
        for key, val in flags.items():
            args[args.index(key)+1]=val
        self.put(intent.parent.relative_to(self.root) / 'invocation.json',
            dict(args=args,template=self.template_ref,request_sha256=request_ref['sha256'],automatic_from_settlement=True))
        return directory, intent, dict(self.call_value)

    def reserve(self, name):
        directory, intent, value = self.prepare(name)
        return G.reserve(self.root, directory, intent, value, self.rev_ref)

    def approve_fixture(self):
        delivery = 'b' * 64
        sig = dict(delivery_identity=delivery, manifest_path=str(self.root / self.value['manifest']['path']),
            manifest_sha256=self.value['manifest']['sha256'], active_root_sha256='c' * 64,
            reviewed_by='cloud-hub-01 / Hermes', reviewed_at=self.now.isoformat(), decision='ACCEPTED')
        for label in ('p0', 'p1', 'p2'):
            ref = self.put(Path('15_hub_acceptance/review_snapshots') / (delivery + '.' + label + '.json'), {'fixture': label})
            sig[label + '_snapshot_sha256'] = ref['sha256']
        sig_ref = self.put(Path('15_hub_acceptance') / (delivery + '.fixture.json'), sig)
        self.identity = {k: sig[k] for k in ('delivery_identity', 'manifest_path', 'manifest_sha256', 'active_root_sha256')}
        self.row = dict(sig, event_id='fixture-acceptance', event_type='CANONICAL_ACCEPTED', status='CANONICAL_ACCEPTED',
            canonical_accepted=True, canonical_revalidation_required=False, source='signed_hub_acceptance_v3',
            canonical_decision='ACCEPTED', acceptance_evidence_path=str(self.root / sig_ref['path']),
            acceptance_evidence_sha256=sig_ref['sha256'])
        row_ref = self.put(G.HERE / 'review-r14/fixture-registry-readback.json', self.row)
        self.put('14_ledgers/canonical_delivery_registry_state.json', dict(deliveries=[self.row]))
        self.put('14_ledgers/canonical_delivery_registry.jsonl', G.encoded(self.row).replace(b'\n', b'') + b'\n')
        self.put(G.HERE / 'review-r14/actor-receipt.json', dict(signature=sig_ref, registry_readback=row_ref))

    def test_validate_preserves_thirteen_actual_debits_and_returns_contract(self):
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result = G.validate(self.root, self.rev_ref)
        self.assertEqual(set(result), {'revision', 'inventory', 'event', 'baseline', 'trust'})
        self.assertEqual(len(result['inventory']), 13)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_qualification_single_debit_then_exact_existing_intent_observe_false(self):
        directory, intent, value = self.prepare('qualification')
        self.assertTrue(G.reserve(self.root, directory, intent, value, self.rev_ref))
        original = intent.read_bytes()
        value['at'] = (self.now + timedelta(seconds=1)).isoformat()
        self.quiet.reset_mock()
        self.assertFalse(G.reserve(self.root, directory, intent, value, self.rev_ref))
        self.assertEqual(original, intent.read_bytes())
        self.quiet.assert_not_called()
        self.assertEqual(len(G.validate(self.root, self.rev_ref)['inventory']), 14)

    def test_fixed_root_and_revision_path_no_selector(self):
        with self.assertRaisesRegex(ValueError, 'fixed_root'):
            G.validate(self.root / 'other', self.rev_ref)
        bad = dict(self.rev_ref, path=str(G.HERE / 'revision.json'))
        with self.assertRaisesRegex(ValueError, 'fixed_revision_path'):
            G.validate(self.root, bad)

    def test_owner_source_and_nonliteral_quantity_basis(self):
        self.put(G.OWNER, b'mutated Owner record')
        with self.assertRaises(ValueError):
            G.validate(self.root, self.rev_ref)
        self.value['quantity_basis'] = 'OWNER_LITERAL_16'
        self.refresh()
        with self.assertRaisesRegex(ValueError, 'bounded_revision'):
            G.validate(self.root, self.rev_ref)

    def test_expiry_cannot_extend_six_hours_or_original_window(self):
        for extension in (timedelta(hours=7), timedelta(days=3)):
            self.value['expires_at'] = (self.now + extension).isoformat()
            self.refresh()
            with self.assertRaisesRegex(ValueError, 'resource_window'):
                G.validate(self.root, self.rev_ref)

    def test_limits_exact_16_single_parallel_no_paid_retry(self):
        for key, val in (('global_total', 17), ('additional_calls', 4), ('parallel', 2), ('paid_retries', 1), ('max_turns', 49)):
            self.value['limits'] = dict(G.LIMITS, **{key: val})
            self.refresh()
            with self.assertRaisesRegex(ValueError, 'bounded_revision'):
                G.validate(self.root, self.rev_ref)

    def test_missing_old_debit_and_mutated_raw_fail_closed(self):
        path = self.root / self.history[0]['intent']['path']
        original = path.read_bytes()
        path.unlink()
        with self.assertRaises(ValueError):
            G.validate(self.root, self.rev_ref)
        path.write_bytes(original)
        self.put(G.BASE / 'fixture-captures/12/stdout.jsonl', b'mutated original stdout')
        with self.assertRaisesRegex(ValueError, 'raw_capture_hash'):
            G.validate(self.root, self.rev_ref)

    def test_parent_history_cannot_be_reselected_or_refunded(self):
        self.value['historical_debits'] = [self.history[1], self.history[0], *self.history[2:]]
        self.refresh()
        with self.assertRaisesRegex(ValueError, 'original_eleven_history_exact'):
            G.validate(self.root, self.rev_ref)

    def test_known_timeout_is_failure_and_running_witness_rejected(self):
        G.validate(self.root, self.rev_ref)
        receipt = G.decode(G.checked(self.root, self.history[9]['receipt']))
        self.assertEqual(receipt['execution']['native_exit_code'], -9)
        self.assertEqual(receipt['execution']['reason'], 'timeout')
        witness = G.decode(G.checked(self.root, self.witness_ref))
        witness['systemd']['ActiveState'] = 'active'
        ref = self.put(self.witness_ref['path'], witness)
        self.history[9]['terminal_reconciliation'] = ref
        parent = self.put(G.PARENT, dict(historical_debits=self.history[:11]))
        G.PARENT_PIN = parent['sha256']
        self.value['source_references'][0] = parent
        self.manifest['files'][-1] = dict(ref, bytes=len((self.root / ref['path']).read_bytes()))
        self.refresh()
        with self.assertRaisesRegex(ValueError, 'timeout_not_terminal'):
            G.validate(self.root, self.rev_ref)

    def test_unknown_native_intent_never_disappears(self):
        self.put(G.STATE / 'unknown/native-attempts/acceptor/launch-intent.json', {'unit': 'qf-native-unknown'})
        with self.assertRaisesRegex(ValueError, 'exact_global_inventory'):
            G.validate(self.root, self.rev_ref)

    def test_wrong_control_runid_and_identity_do_not_reserve(self):
        directory, intent, value = self.prepare('qualification')
        for bad in (dict(value, unit='qf-native-other'), dict(value, authorization_ref='manifest-sha256:' + '0'*64)):
            with self.assertRaises(ValueError):
                G.reserve(self.root, directory, intent, bad, self.rev_ref)
        self.assertFalse(intent.exists())

    def test_signed_full_config_not_only_same_auth_and_expiry(self):
        directory, intent, value = self.prepare('qualification')
        config = G.decode(G.raw(directory / 'config.json'))
        config['max_events'] = 6
        ref = self.put(directory.relative_to(self.root) / 'config.json', config)
        self.put(directory.relative_to(self.root) / 'received.json', dict(config_sha256=ref['sha256']))
        with self.assertRaisesRegex(ValueError, 'exact_frozen_config_payload'):
            G.reserve(self.root, directory, intent, value, self.rev_ref)

    def test_invocation_budget_and_permissions_enforced(self):
        directory, intent, value = self.prepare('qualification')
        invocation = G.decode(G.raw(intent.parent / 'invocation.json'))
        invocation['args'][invocation['args'].index('--run-budget') + 1] = '451'
        self.put(intent.parent.relative_to(self.root) / 'invocation.json', invocation)
        with self.assertRaisesRegex(ValueError, 'bounded_native_invocation'):
            G.reserve(self.root, directory, intent, value, self.rev_ref)

    def test_future_governance_requires_original_actor_hmac_registry(self):
        self.reserve('qualification')
        directory, intent, value = self.prepare('governance')
        with self.assertRaises(ValueError):
            G.reserve(self.root, directory, intent, value, self.rev_ref)
        self.assertFalse(intent.exists())
        self.approve_fixture()
        self.signature_errors.return_value = ['MOCK_INVALID_HMAC']
        with self.assertRaisesRegex(ValueError, 'original_signature_invalid'):
            G.reserve(self.root, directory, intent, value, self.rev_ref)
        self.assertFalse(intent.exists())

    def test_three_fixed_purposes_global16_with_original_acceptance_no_allocation(self):
        self.assertTrue(self.reserve('qualification'))
        self.approve_fixture()
        self.assertTrue(self.reserve('governance'))
        self.assertTrue(self.reserve('acceptor'))
        self.assertEqual(len(G.validate(self.root, self.rev_ref)['inventory']), 16)
        self.assertFalse(self.reserve('acceptor'))
        self.assertGreaterEqual(self.accepted.call_count, 3)
        self.assertFalse((self.root / '11_packages/research_supply/.finite-consumed').exists())

    def test_qualification_before_gov_and_gov_before_acceptor(self):
        self.approve_fixture()
        with self.assertRaisesRegex(ValueError, 'single_ordered_remaining_purpose'):
            self.reserve('governance')
        self.reserve('qualification')
        with self.assertRaisesRegex(ValueError, 'single_ordered_remaining_purpose'):
            self.reserve('acceptor')

    def test_newer_registry_event_blocks_future_reservation(self):
        self.reserve('qualification')
        self.approve_fixture()
        newer = dict(self.row, event_id='newer', canonical_accepted=False)
        self.put('14_ledgers/canonical_delivery_registry.jsonl',
                 json.dumps(self.row).encode() + b'\n' + json.dumps(newer).encode() + b'\n')
        with self.assertRaisesRegex(ValueError, 'exact_latest_event'):
            self.reserve('governance')

    def test_phase_race_after_quiescence_prevents_new_debit(self):
        directory, intent, value = self.prepare('qualification')
        self.quiet.side_effect = lambda *args: self.put(G.OWNER, b'owner mutation after preflight')
        with self.assertRaises(ValueError):
            G.reserve(self.root, directory, intent, value, self.rev_ref)
        self.assertFalse(intent.exists())

    def test_manifest_cannot_contain_revisionref_in_config(self):
        self.manifest['receiver_operating_config']['operating_resource_revision'] = self.rev_ref
        self.refresh()
        with self.assertRaisesRegex(ValueError, 'config_revision_hash_cycle'):
            G.validate(self.root, self.rev_ref)

    def test_sandbox_additional_write_property_rejected(self):
        directory,intent,value=self.prepare('qualification')
        path=intent.parent/'invocation.json'
        args=G.decode(G.raw(path));args['args'].insert(1,'--property=ReadWritePaths='+str(self.root/G.STATE))
        self.put(path.relative_to(self.root),args)
        with self.assertRaisesRegex(ValueError,'exact_original_invocation_transform'):
            G.reserve(self.root,directory,intent,value,self.rev_ref)
        self.assertFalse(intent.exists())

    def test_same_config_bytes_race_not_rebaselined(self):
        directory,intent,value=self.prepare('qualification')
        def reorder(*args):
            path=directory/'received.json'
            path.write_bytes(path.read_bytes()+b' ')
        self.quiet.side_effect=reorder
        with self.assertRaisesRegex(ValueError,'reservation_same_validated_bytes'):
            G.reserve(self.root,directory,intent,value,self.rev_ref)
        self.assertFalse(intent.exists())

    def test_submission_window_refuses_post_intent_request_mutation(self):
        directory,intent,value=self.prepare('qualification')
        G.reserve(self.root,directory,intent,value,self.rev_ref)
        G.submission_window(self.root,directory,intent,value,self.rev_ref)
        binding=G.decode(G.raw(intent.parent/'reservation-binding.json'))
        request=next(r for r in binding['files'] if r['path'].endswith('/request.txt'))
        self.put(request['path'],b'Changed request after intent')
        with self.assertRaisesRegex(ValueError,'reference_hash|request_identity'):
            G.submission_window(self.root,directory,intent,value,self.rev_ref)

    def test_self_declared_baseline_pin_cannot_extend_authority(self):
        config=G.decode(G.checked(self.root,self.value['original_config']))
        config['expires_at']=(self.now+timedelta(days=3)).isoformat()
        self.value['original_config']=self.put(self.value['original_config']['path'],config)
        self.refresh()
        with self.assertRaisesRegex(ValueError,'original_config_path'):
            G.validate(self.root,self.rev_ref)


if __name__ == '__main__':
    unittest.main()
