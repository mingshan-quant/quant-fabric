"""Offline synthetic custody tests, never Hub/model/signing acceptance.

The unchanged adapter _accepted and original guard inventory run on disposable
files. Only signature cryptography/Root identity and source authority are mocked.
No executable invocation is submitted; subprocess.run is denied by default.
"""
import ast
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def load(path, name):
    value = types.ModuleType(name)
    value.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), 'exec'), value.__dict__)
    return value


G = load(HERE / 'bounded_receiver_resource34.py', 'guard_test')
AUTHORITY_IMPL = G.authority
OLD = load(HERE / 'runner-fresh-process-r36/operating_resource16.readonly.py', 'old_inventory')
ADAPTER = load(HERE / 'qualification_adapter34.py', 'original_acceptance')


class Fixture:
    def __init__(self, root):
        self.root = root
        self.now = datetime.now(timezone.utc)
        self.created = (self.now - timedelta(minutes=10)).isoformat()
        self.expires = (self.now + timedelta(hours=1)).isoformat()
        self.owner = self.write('04_reports/owner.txt', b'SYNTHETIC OWNER ONLY')
        self.guard_path = root / '04_reports/guard.py'
        self.guard_ref = self.write('04_reports/guard.py', (HERE / 'bounded_receiver_resource34.py').read_bytes())
        policy = self.write('04_reports/policy.json', {'policy_id': 'synthetic'})
        stable = dict(schema_version='research_settlement_event_v1', policy=policy,
                      allocation='synthetic-allocation', kind='FINITE_ALLOCATION_SETTLED')
        self.eid = hashlib.sha256(G.encoded(stable)).hexdigest()
        self.original = root / G.STATE / self.eid
        self.directory = self.original / 'repairs' / G.CONTINUATION
        self.event = dict(stable, event_id=self.eid, decisions=[])
        self.event_ref = self.write(str(self.original.relative_to(root) / 'event.json'), self.event)
        self.old_received = dict(event_id=self.eid, economic_allocation=False, trigger='NATURAL_OBSERVER',
                                 received_at=(self.now - timedelta(hours=1)).isoformat(), config_sha256='a' * 64)
        self.received_ref = self.write(str(self.original.relative_to(root) / 'received.json'), self.old_received)
        (root / G.STATE).chmod(0o700)
        self.mode = dict(schema_version=G.CONTINUATION_SCHEMA, context_name=G.CONTINUATION,
                         original_event=self.event_ref, original_received=self.received_ref)
        self.source_pins = dict(G.AUTHORITY, **{'research_development_finite_allocation.py': G.FINITE_SHA})
        self.source_pins.update({f'synthetic{i}.py': 'b' * 64 for i in range(21)})
        self.source_ref = self.write('04_reports/source35.json', dict(registry_role='CURRENT_FROZEN_DELIVERY',
            consumer_migration_scope=dict(replacement_source_pins=self.source_pins)))
        self.native_template = self.template()
        self.original_template_ref = self.write('04_reports/original-template.json', dict(args=self.native_template))
        for flag, value in (('--max-turns', '24'), ('--run-budget', '240'), ('--timeout', '270')):
            self.native_template[self.native_template.index(flag) + 1] = value
        template_ref = self.write('04_reports/bounded-template.json', dict(args=self.native_template))
        auth = dict(source=self.owner, mission=G.MISSION, parallel=1, automatic_paid_retries=0,
                    native_max_calls=6, scope='SYNTHETIC EXISTING DELEGATION')
        self.upper = dict(authorization=auth, expires_at=self.expires, max_events=3,
                          governance_invocation=self.original_template_ref, acceptor_invocation=self.original_template_ref)
        self.upper_ref = self.write('04_reports/upper.json', self.upper)
        self.snapshot = dict(schema_version='research_settlement_receiver_v1', enabled=True,
            expires_at=self.expires, authorization=copy.deepcopy(auth), max_events=3,
            receiving_continuation=self.mode, eligible_predecessors=[policy],
            include_registered_descendants=False, repair_instructions=[], reports='04_reports/output',
            native_query_transport='literal_argv_v1',
            release=self.source_ref, operating_resource_guard=self.guard_ref,
            governance_invocation=template_ref, acceptor_invocation=template_ref)
        for key in G.INTERFACES:
            if key not in self.snapshot:
                self.snapshot[key] = self.write('04_reports/' + key + '.py', b'# SYNTHETIC NEVER EXECUTED\n')
        self.snapshot['authorization']['native_max_calls'] = 55
        self.snapshot['pinned_inputs'] = list({r['path']: r for key, r in self.snapshot.items()
            if key in G.INTERFACES}.values())
        self.runtime = [self.snapshot[k] for k in ('runner', 'relay', 'choices_contract', 'operating_resource_guard')]
        self.history = []
        for i in range(52):
            self.history.append(self.write(str(G.STATE / ('history' + str(i)) / 'native-attempts/governance/launch-intent.json'),
                dict(unit='qf-native-history-' + str(i), status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY',
                     authorization_ref='historical-only', at=self.created)))
        self.history_ref = self.write('04_reports/history.json', self.history)
        qual_control = str(G.QUALIFICATION_CONTROL)
        wrapper = 'qf-settlement-' + self.eid[:24] + '-' + G.CONTINUATION + '.service'
        self.purposes = {}
        for name in G.ORDER:
            self.purposes[name] = dict(control=qual_control if name == 'qualification' else str(self.directory.relative_to(root)),
                role='governance' if name == 'governance' else 'acceptor',
                run_id='receiver-source-r34-qual' if name == 'qualification' else self.eid[:20] + '-' + G.CONTINUATION
                       + ('-gov' if name == 'governance' else '-qual'),
                wrapper_unit=G.QUALIFICATION_WRAPPER if name == 'qualification' else wrapper,
                max_turns=24, seconds=240, timeout=270)
        self.revision = dict(schema_version='receiver_source_continuation_resource_v1',
            created_at=self.created, expires_at=self.expires, owner_source=self.owner, upper_config=self.upper_ref,
            source_manifest=self.source_ref, historical_intents=self.history_ref, purposes=self.purposes,
            limits=dict(historical_debits=52, additional_calls=3, global_total=55, parallel=1, paid_retries=0),
            runtime_inputs=self.runtime, economic_allocation=False,
            quantity_basis='MAIN_SELECTED_WITHIN_CONTINUING_OWNER_DELEGATION_NOT_OWNER_LITERAL')
        self.source_interfaces = dict(source_manifest=self.source_ref, intake_helper=self.snapshot['intake_helper'],
            qualification_adapter=self.snapshot['qualification_adapter'], policy_template=self.snapshot['policy_template'],
            source_factory=self.write('04_reports/factory.py', b'# SYNTHETIC\n'),
            a1_qualification=self.write('04_reports/a1.json', {'synthetic': True}))
        self.h = types.SimpleNamespace(decode=G.decode, encoded=G.encoded, checked_ref=G.checked,
            reference=G.reference, read=lambda p: G.raw(Path(p)), datetime=datetime)
        self.registry = types.SimpleNamespace(root_sha256=lambda: 'c' * 64,
            acceptance_contract_errors=lambda sig: [] if sig.get('synthetic_valid') is True else ['invalid'],
            manifest_identity=self.identity)
        self.signatures = {}
        self.rebuild()

    def write(self, rel, value):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if type(value) is bytes else G.encoded(value))
        return G.reference(self.root, path)

    def identity(self, path, root_binding=None):
        return dict(manifest_path=str(path), manifest_sha256=hashlib.sha256(G.raw(path)).hexdigest(),
                    active_root_sha256=root_binding, delivery_identity=hashlib.sha256(str(path).encode()).hexdigest())

    def synthetic_signature(self, ref):
        path = self.root / ref['path']
        identity = self.identity(path, self.registry.root_sha256())
        sigpath = self.root / '15_hub_acceptance' / (identity['delivery_identity'] + '.test.json')
        sig = dict(identity, synthetic_valid=True, reviewed_by='cloud-hub-01 / Hermes',
                   reviewed_at=self.created, decision='SYNTHETIC_NOT_ACCEPTANCE',
                   p0_snapshot_sha256='d' * 64, p1_snapshot_sha256='d' * 64, p2_snapshot_sha256='d' * 64)
        sigref = self.write(str(sigpath.relative_to(self.root)), sig)
        row = dict(sig, event_id=identity['delivery_identity'], event_type='CANONICAL_ACCEPTED',
            status='CANONICAL_ACCEPTED', source='signed_hub_acceptance_v3', canonical_accepted=True,
            canonical_revalidation_required=False, acceptance_evidence_path=str(sigpath),
            acceptance_evidence_sha256=sigref['sha256'], canonical_decision=sig['decision'])
        self.signatures[ref['path']] = (sigref, row)
        self.write('14_ledgers/canonical_delivery_registry_state.json',
                   dict(deliveries=[r for _, r in self.signatures.values()]))
        self.write('14_ledgers/canonical_delivery_registry.jsonl',
                   b''.join(G.encoded(r).replace(b'\n', b'') + b'\n' for _, r in self.signatures.values()))
        return sigref

    def rebuild(self, manifest_change=None):
        self.revision['configuration'] = self.write('04_reports/snapshot.json', self.snapshot)
        body = {k: v for k, v in self.revision.items() if k not in ('manifest', 'schema_version')}
        refs = [self.owner, self.upper_ref, self.history_ref, self.revision['configuration'],
                self.source_ref, self.event_ref, self.received_ref, *self.snapshot['pinned_inputs'],
                *self.runtime, *self.source_interfaces.values(), self.original_template_ref]
        self.manifest = dict(registry_role='CURRENT_FROZEN_DELIVERY', receiver_operating_resource=body,
            receiver_operating_config=copy.deepcopy(self.snapshot),
            settlement_receiving_continuation_v1=dict(self.mode, receiver_config=self.revision['configuration']),
            finite_receiver_source_binding_v2=self.source_interfaces,
            files=list({r['path']: r for r in refs}.values()))
        if manifest_change:
            manifest_change(self.manifest)
        self.revision['manifest'] = self.write('04_reports/manifest.json', self.manifest)
        self.revision_ref = self.write(str(G.STATE / 'resource-revisions/receiver-source-r34/revision.json'), self.revision)
        self.synthetic_signature(self.source_ref)
        self.synthetic_signature(self.revision['manifest'])
        context = dict(revision=self.revision, configuration=self.snapshot)
        self.config = G.actual_config(context, self.revision_ref)
        sig, event = ADAPTER._accepted(self.h, self.registry, self.root, self.root / self.revision['manifest']['path'])
        source_sig, source_event = ADAPTER._accepted(self.h, self.registry, self.root, self.root / self.source_ref['path'])
        source = dict(schema_version='installed_source_closure34_readback_v1', source_manifest=self.source_ref,
            signature=source_sig, registry_event_id=G.decode(source_event)['event_id'],
            registry_event_sha256=hashlib.sha256(source_event).hexdigest(), active_root_sha256='c' * 64,
            source_pins=self.source_pins, policy_epoch_used_for_source_identity=False,
            candidate_independently_accepted=False, new_allocation=False, resource_reset=False, registered=False,
            remaining_gate='Candidate receiver/qualifier qualification and original F policy qualification remain mandatory.')
        self.proof = dict(self.mode, event_id=self.eid, historical_config_sha256='a' * 64,
            historical_config_present=False, received_at=self.now.isoformat(),
            receiving_time_semantics='NEW_RECEIVING_NOT_HISTORICAL',
            config_sha256=hashlib.sha256(G.encoded(self.config)).hexdigest(),
            receiver_config_snapshot=self.revision['configuration'],
            receiver_acceptance=dict(manifest=self.revision['manifest'], signature=sig,
                registry_event_id=G.decode(event)['event_id'], registry_event_sha256=hashlib.sha256(event).hexdigest()),
            source_acceptance=source, settled_predecessor=dict(schema_version='settled_predecessor37_readback_v1',
                policy=self.event['policy'], effective_rounds=[], source_manifest=self.source_ref,
                new_allocation=False, economic_acceptance=False),
            new_logical_event=False, automatic_paid_retry=False, resource_grant=False)

    def custody(self):
        rel = self.directory.relative_to(self.root)
        self.write(str(rel / 'config.json'), self.config)
        proof_ref = self.write(str(rel / 'provenance.json'), self.proof)
        self.write(str(rel / 'received.json'), dict(event_id=self.eid, received_at=self.proof['received_at'],
            receiver=G.CONTINUATION, trigger='NATURAL_OBSERVER', config_sha256=self.proof['config_sha256'],
            economic_allocation=False, provenance=proof_ref))

    def template(self):
        prior = str(self.root / '04_reports/original-native')
        return ['systemd-run', '--unit=qf-old', '--property=CPUQuota=40%', '--property=MemoryMax=768M',
            '--property=RuntimeMaxSec=300', '--property=ProtectSystem=strict', '--property=ProtectHome=yes',
            '--property=ReadWritePaths=' + prior, '--property=StandardOutput=append:' + prior + '/stdout',
            '/usr/bin/env', '-u', 'HERMES_YOLO', '-u', 'HERMES_ACCEPT_HOOKS', 'TMPDIR=/run/qf-old',
            '/usr/bin/python', '-B', '/original/native_run.py', 'run', '--state-dir', prior + '/capture',
            '--task-id', G.MISSION, '--source-id', 'existing-hermes-governance-acceptor', '--run-id', 'original',
            '--attempt-id', 'original', '--authorization-ref', 'original', '--timeout', '480',
            '--', '/original/hermes', 'chat', '--toolsets', 'file,terminal', '--max-turns', '48',
            '--run-budget', '450', '--query-file', prior + '/request.txt']

    def native(self, name):
        self.custody()
        p = self.purposes[name]
        directory = self.root / p['control']
        if name == 'qualification':
            rel = directory.relative_to(self.root)
            self.write(str(rel / 'config.json'), self.config)
            self.write(str(rel / 'received.json'), dict(config_sha256=self.proof['config_sha256'], economic_allocation=False))
            folder = self.root / self.config['reports'] / 'receiver-qualification'
            auth = 'manifest-sha256:' + self.revision['manifest']['sha256']
        else:
            report = self.root / self.config['reports'] / self.eid / G.CONTINUATION
            folder = report / p['role']
            src = report / ('intake/intake.json' if name == 'governance' else 'qualification/manifest.json')
            ref = self.write(str(src.relative_to(self.root)), {'synthetic': name})
            auth = ('intake-sha256:' if name == 'governance' else 'manifest-sha256:') + ref['sha256']
        request = self.write(str((folder / 'request.txt').relative_to(self.root)), b'SYNTHETIC DO NOT EXECUTE')
        unit = 'qf-native-' + p['run_id']
        template = self.native_template
        prior = str(Path(template[template.index('--query-file') + 1]).parent)
        args = [a.replace(prior, str(folder)).replace('qf-old', unit) for a in template]
        args.insert(args.index('/usr/bin/env'), '--property=ReadOnlyPaths=' + str(self.root / G.STATE))
        for flag, value in {'--query-file': str(folder / 'request.txt'), '--state-dir': str(folder / 'capture'),
            '--run-id': p['run_id'], '--attempt-id': 'event-bound-first-attempt',
            '--authorization-ref': auth, '--max-turns': str(p['max_turns']),
            '--run-budget': str(p['seconds']), '--timeout': str(p['timeout'])}.items():
            args[args.index(flag) + 1] = value
        if name != 'qualification':
            position = args.index('--query-file')
            args[position:position + 2] = ['--query', 'SYNTHETIC DO NOT EXECUTE']
        intent = self.root / G.purpose_intent(p)
        invocation = dict(args=args, template=self.snapshot[p['role'] + '_invocation'],
                          request_sha256=request['sha256'], automatic_from_settlement=True)
        self.write(str((intent.parent / 'invocation.json').relative_to(self.root)), invocation)
        value = dict(at=datetime.now(timezone.utc).isoformat(), unit=unit, authorization_ref=auth,
                     status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')
        return directory, intent, value, invocation


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='synthetic-guard34-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.f = Fixture(self.root)
        for mock in (patch.object(G, 'ROOT', self.root), patch.object(G, '__file__', str(self.f.guard_path)),
                     patch.object(G, 'UPPER_SHA', self.f.upper_ref['sha256']),
                     patch.object(G, 'OWNER_REF', self.f.owner),
                     patch.object(G, 'NATIVE_TEMPLATE', self.f.original_template_ref),
                     patch.object(G, 'authority', return_value=(OLD, self.f.h, ADAPTER, self.f.registry)),
                     patch.object(G.subprocess, 'run', side_effect=AssertionError('NO PROCESS/NETWORK/MODEL'))):
            mock.start()
            self.addCleanup(mock.stop)

    def validate(self):
        return G.validate(self.root, self.f.revision_ref)

    def window(self, observe=False):
        return G.receiving_window(self.root, self.f.directory, self.f.config, self.f.proof, observe=observe)

    def reserve(self, name):
        directory, intent, value, _ = self.f.native(name)
        with patch.object(G, 'quiet'):
            result = G.reserve(self.root, directory, intent, value, self.f.revision_ref)
        return result, directory, intent, value

    def test_valid_acyclic_snapshot_and_receiving(self):
        context = self.validate()
        self.assertEqual(len(context['inventory']), 52)
        self.assertEqual(self.f.config['pinned_inputs'][-2:], [self.f.revision['manifest'], self.f.revision_ref])
        self.window()
        self.f.custody()
        self.window()

    def test_fixed_counts_economic_parallel_retry_and_owner(self):
        mutations = [(('limits', 'historical_debits'), 51), (('limits', 'additional_calls'), 4),
                     (('limits', 'global_total'), 56), (('limits', 'parallel'), 2),
                     (('limits', 'paid_retries'), 1), (('limits', 'historical_debits'), True),
                     (('economic_allocation',), True), (('owner_source',), self.f.source_ref)]
        baseline = copy.deepcopy(self.f.revision)
        for keys, value in mutations:
            with self.subTest(keys=keys, value=value):
                self.f.revision = copy.deepcopy(baseline)
                target = self.f.revision
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                self.f.rebuild()
                with self.assertRaises(ValueError):
                    self.validate()

    def test_snapshot_forbids_both_top_level_cycle_refs(self):
        for key, ref in [('engineering_manifest', self.f.revision['manifest']),
                         ('operating_resource_revision', self.f.revision_ref)]:
            with self.subTest(key=key):
                self.f.snapshot[key] = ref
                self.f.rebuild()
                with self.assertRaisesRegex(ValueError, 'configuration_body_no_cycle'):
                    self.validate()
                del self.f.snapshot[key]

    def test_snapshot_forbids_both_cycle_pin_paths(self):
        for ref in (self.f.revision['manifest'], self.f.revision_ref):
            with self.subTest(path=ref['path']):
                self.f.snapshot['pinned_inputs'].append(ref)
                self.f.rebuild()
                with self.assertRaises(ValueError):
                    self.validate()
                self.f.snapshot['pinned_inputs'].pop()

    def test_actual_config_only_two_exact_refs_and_order(self):
        baseline = copy.deepcopy(self.f.config)
        for mutation in (lambda c: c.update(max_events=4), lambda c: c.pop('engineering_manifest'),
                         lambda c: c['pinned_inputs'].reverse(),
                         lambda c: c['pinned_inputs'].append(self.f.owner),
                         lambda c: c['operating_resource_guard'].update(sha256='0' * 64)):
            self.f.config = copy.deepcopy(baseline)
            mutation(self.f.config)
            with self.assertRaises(ValueError):
                self.window()

    def test_manifest_body_and_snapshot_bound(self):
        for mutate in (lambda m: m['receiver_operating_resource'].update(economic_allocation=True),
                       lambda m: m['receiver_operating_config'].update(max_events=4),
                       lambda m: m['settlement_receiving_continuation_v1'].update(receiver_config=self.f.owner)):
            self.f.rebuild(mutate)
            with self.assertRaises(ValueError):
                self.validate()

    def test_duplicate_missing_or_bad_signed_files(self):
        for mutate in (lambda m: m['files'].append(m['files'][0]),
                       lambda m: m['files'].pop(0),
                       lambda m: m['files'][0].update(bytes=True),
                       lambda m: m['files'].append(self.f.revision_ref)):
            self.f.rebuild(mutate)
            with self.assertRaises(ValueError):
                self.validate()

    def test_runtime_self_and_role_auth_binding(self):
        mutations = [lambda: self.f.snapshot.update(operating_resource_guard=self.f.snapshot['runner']),
                     lambda: self.f.runtime.pop(),
                     lambda: self.f.snapshot['authorization'].update(scope='NEW OWNER AUTHORITY'),
                     lambda: self.f.snapshot.update(max_events=4)]
        for mutation in mutations:
            snap, runtime = copy.deepcopy(self.f.snapshot), copy.deepcopy(self.f.runtime)
            mutation()
            self.f.rebuild()
            with self.assertRaises(ValueError):
                self.validate()
            self.f.snapshot, self.f.runtime = snap, runtime
            self.f.revision['runtime_inputs'] = self.f.runtime

    def test_only_three_exact_role_scopes(self):
        baseline = copy.deepcopy(self.f.purposes)
        for change in (lambda p: p.update(economic=p['governance']),
                       lambda p: p['governance'].update(role='acceptor'),
                       lambda p: p['governance'].update(control=str(G.STATE / 'elsewhere')),
                       lambda p: p['acceptor'].update(run_id='some-other-qual'),
                       lambda p: p['acceptor'].update(wrapper_unit='qf-settlement-other.service'),
                       lambda p: p['qualification'].update(control=baseline['acceptor']['control']),
                       lambda p: p['governance'].update(max_turns=True)):
            self.f.purposes = copy.deepcopy(baseline)
            self.f.revision['purposes'] = self.f.purposes
            change(self.f.purposes)
            self.f.rebuild()
            with self.assertRaises(ValueError):
                self.validate()

    def test_history_missing_unknown_changed_duplicate_and_no_refund(self):
        path = self.root / self.f.history[0]['path']
        original = path.read_bytes()
        path.unlink()
        with self.assertRaises(ValueError):
            self.validate()
        path.write_bytes(original)
        path.write_bytes(original + b' ')
        with self.assertRaises(ValueError):
            self.validate()
        path.write_bytes(original)
        unknown = self.f.write(str(G.STATE / 'unknown/native-attempts/acceptor/launch-intent.json'),
                               dict(unit='qf-native-unknown'))
        with self.assertRaisesRegex(ValueError, 'monotonic_inventory'):
            self.validate()
        (self.root / unknown['path']).unlink()
        rows = self.f.history.copy()
        rows[-1] = rows[0]
        self.f.revision['historical_intents'] = self.f.write('04_reports/history.json', rows)
        self.f.history_ref = self.f.revision['historical_intents']
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'no_refund_or_reuse'):
            self.validate()

    def test_original_event_provenance_and_no_paid_retry(self):
        baseline = copy.deepcopy(self.f.proof)
        for key, value in [('event_id', '0' * 64), ('original_event', self.f.owner),
            ('original_received', self.f.owner), ('historical_config_sha256', '0' * 64),
            ('historical_config_present', True), ('new_logical_event', True), ('automatic_paid_retry', True),
            ('resource_grant', True), ('receiver_config_snapshot', self.f.owner),
            ('receiving_time_semantics', 'HISTORICAL'), ('config_sha256', '0' * 64)]:
            self.f.proof = copy.deepcopy(baseline)
            self.f.proof[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.window()

    def test_original_custody_not_backfilled_and_event_must_match(self):
        for name in ('config.json', 'launch-intent.json', 'completion.json', 'registration-intent.json'):
            path = self.f.original / name
            path.write_bytes(b'{}')
            with self.assertRaisesRegex(ValueError, 'original_prelaunch_only'):
                self.validate()
            path.unlink()
        bad = dict(self.f.event, event_id='0' * 64)
        self.f.snapshot['receiving_continuation']['original_event'] = self.f.write(
            str((self.f.original / 'event.json').relative_to(self.root)), bad)
        self.f.mode = self.f.snapshot['receiving_continuation']
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'original_event_identity'):
            self.validate()

    def test_receiving_time_expiry_and_event_upper(self):
        for at in ((self.f.now + timedelta(days=1)).isoformat(),
                   (self.f.now - timedelta(minutes=11)).isoformat(), '2020-01-01T00:00:00'):
            self.f.proof['received_at'] = at
            with self.assertRaises(ValueError):
                self.window()
        self.f.proof['received_at'] = self.f.now.isoformat()
        self.f.snapshot['max_events'] = 1
        self.f.rebuild()
        self.f.write(str(G.STATE / 'other/received.json'), dict(economic_allocation=False))
        self.f.write(str(G.STATE / 'another/received.json'), dict(economic_allocation=False))
        with self.assertRaisesRegex(ValueError, 'existing_event_upper'):
            self.window()

    def test_source_proof_and_settlement_cannot_grant_resources(self):
        for key, value in [('resource_reset', True), ('new_allocation', True), ('registered', True),
                           ('active_root_sha256', '0' * 64), ('source_pins', {}), ('signature', self.f.owner)]:
            prior = copy.deepcopy(self.f.proof['source_acceptance'])
            self.f.proof['source_acceptance'][key] = value
            with self.assertRaisesRegex(ValueError, 'receiving_source35'):
                self.window()
            self.f.proof['source_acceptance'] = prior
        self.f.proof['settled_predecessor']['economic_acceptance'] = True
        with self.assertRaisesRegex(ValueError, 'receiving_settlement_scope'):
            self.window()

    def test_real_accepted_reader_rejects_unsigned_and_newer_events(self):
        sigref, row = self.f.signatures[self.f.revision['manifest']['path']]
        path = self.root / sigref['path']
        original = path.read_bytes()
        path.write_bytes(G.encoded(dict(G.decode(original), synthetic_valid=False)))
        with self.assertRaisesRegex(ValueError, 'original_signature_invalid'):
            self.window()
        path.write_bytes(original)
        ledger = self.root / '14_ledgers/canonical_delivery_registry.jsonl'
        ledger.write_bytes(ledger.read_bytes() + G.encoded(dict(row, event_id='newer')).replace(b'\n', b'') + b'\n')
        with self.assertRaisesRegex(ValueError, 'exact_latest_event'):
            self.window()

    def test_signature_exact_manifest_and_active_root(self):
        for key, value in [('manifest_sha256', '0' * 64), ('active_root_sha256', '0' * 64)]:
            self.f.rebuild()
            sigref, _ = self.f.signatures[self.f.revision['manifest']['path']]
            sigpath = self.root / sigref['path']
            sigpath.write_bytes(G.encoded(dict(G.decode(sigpath.read_bytes()), **{key: value})))
            with self.assertRaises(ValueError):
                self.window()

    def test_byte_exact_custody_on_receiving(self):
        self.f.custody()
        for name in ('config.json', 'provenance.json', 'received.json'):
            path = self.f.directory / name
            old = path.read_bytes()
            path.write_bytes(json.dumps(G.decode(old)).encode())
            with self.assertRaisesRegex(ValueError, 'receiving_'):
                self.window()
            path.write_bytes(old)

    def test_ordered_three_calls_existing_intent_never_retry(self):
        with self.assertRaisesRegex(ValueError, 'ordered_remaining_purpose'):
            self.reserve('governance')
        for name in G.ORDER:
            result, directory, intent, value = self.reserve(name)
            self.assertTrue(result)
            with patch.object(G, 'quiet') as quiet:
                self.assertFalse(G.reserve(self.root, directory, intent, dict(value, at=datetime.now(timezone.utc).isoformat()),
                                           self.f.revision_ref))
                quiet.assert_not_called()
                G.submission_window(self.root, directory, intent, value, self.f.revision_ref)
        self.assertEqual(len(self.validate()['inventory']), 55)

    def test_full_argv_rejects_every_edited_token_extra_permissions_and_duplicates(self):
        directory, intent, value, invocation = self.f.native('qualification')
        context = self.validate()
        path = intent.parent / 'invocation.json'
        G.invocation(self.root, directory, intent, value, self.f.revision_ref, context, 'qualification')
        for i in range(len(invocation['args'])):
            mutated = copy.deepcopy(invocation)
            mutated['args'][i] += '-MUTATION'
            path.write_bytes(G.encoded(mutated))
            with self.subTest(token=i), self.assertRaises((ValueError, KeyError)):
                G.invocation(self.root, directory, intent, value, self.f.revision_ref, context, 'qualification')
        for extras in (['--property=ProtectSystem=no'], ['--property=ReadWritePaths=/'],
                       ['--max-turns', '32'], ['--toolsets', 'all'], ['HERMES_YOLO=1'], ['--unit=other']):
            mutated = copy.deepcopy(invocation)
            mutated['args'] += extras
            path.write_bytes(G.encoded(mutated))
            with self.subTest(extras=extras), self.assertRaises(ValueError):
                G.invocation(self.root, directory, intent, value, self.f.revision_ref, context, 'qualification')

    def test_invocation_target_request_and_template_identity(self):
        directory, intent, value, invocation = self.f.native('qualification')
        context = self.validate()
        path = intent.parent / 'invocation.json'
        for changes in ({'request_sha256': '0' * 64}, {'template': self.f.owner},
                        {'automatic_from_settlement': False}, {'extra': True}):
            path.write_bytes(G.encoded(dict(invocation, **changes)))
            with self.assertRaises(ValueError):
                G.invocation(self.root, directory, intent, value, self.f.revision_ref, context, 'qualification')
        path.write_bytes(G.encoded(invocation))
        with self.assertRaisesRegex(ValueError, 'fixed_native_identity'):
            G.invocation(self.root, directory.parent, intent, value, self.f.revision_ref, context, 'qualification')

    def test_governance_wrong_subject_and_context_provenance(self):
        self.reserve('qualification')
        directory, intent, value, invocation = self.f.native('governance')
        context = self.validate()
        value['authorization_ref'] = 'intake-sha256:' + '0' * 64
        invocation['args'][invocation['args'].index('--authorization-ref') + 1] = value['authorization_ref']
        (intent.parent / 'invocation.json').write_bytes(G.encoded(invocation))
        with self.assertRaisesRegex(ValueError, 'exact_native_target'):
            G.invocation(self.root, directory, intent, value, self.f.revision_ref, context, 'governance')

    def test_partial_binding_conflict_and_fsync_failure_no_new_intent(self):
        directory, intent, value, _ = self.f.native('qualification')
        binding = intent.parent / 'reservation-binding.json'
        binding.write_bytes(b'{}')
        with patch.object(G, 'quiet'), self.assertRaisesRegex(ValueError, 'freeze_byte_conflict'):
            G.reserve(self.root, directory, intent, value, self.f.revision_ref)
        self.assertFalse(intent.exists())
        binding.unlink()
        with patch.object(G, 'quiet'), patch.object(G.os, 'fsync', side_effect=OSError('synthetic fsync')):
            with self.assertRaises(OSError):
                G.reserve(self.root, directory, intent, value, self.f.revision_ref)
        self.assertFalse(intent.exists())
        with patch.object(G, 'quiet'):
            self.assertTrue(G.reserve(self.root, directory, intent, value, self.f.revision_ref))

    def test_submission_rechecks_mutated_intent_or_custody(self):
        _, directory, intent, value = self.reserve('qualification')
        old = intent.read_bytes()
        intent.write_bytes(G.encoded(dict(G.decode(old), unit='qf-native-other')))
        with self.assertRaises(ValueError):
            G.submission_window(self.root, directory, intent, value, self.f.revision_ref)
        intent.write_bytes(old)
        (directory / 'config.json').write_bytes(b'{}')
        with self.assertRaises(ValueError):
            G.submission_window(self.root, directory, intent, value, self.f.revision_ref)

    def test_expired_old_intent_observation_no_new_reservation(self):
        self.f.expires = (self.f.now - timedelta(minutes=1)).isoformat()
        self.f.upper['expires_at'] = self.f.expires
        self.f.upper_ref = self.f.write('04_reports/upper.json', self.f.upper)
        G.UPPER_SHA = self.f.upper_ref['sha256']
        self.f.revision.update(expires_at=self.f.expires, upper_config=self.f.upper_ref)
        self.f.snapshot['expires_at'] = self.f.expires
        self.f.rebuild()
        self.f.proof['received_at'] = (self.f.now - timedelta(minutes=2)).isoformat()
        self.f.custody()
        q_directory, q_intent, q_value, _ = self.f.native('qualification')
        q_value['at'] = self.f.proof['received_at']
        q_context = G.validate(self.root, self.f.revision_ref, observe=True)
        q_binding = G.invocation(self.root, q_directory, q_intent, q_value, self.f.revision_ref, q_context, 'qualification')
        self.f.write(str((q_intent.parent / 'reservation-binding.json').relative_to(self.root)), q_binding)
        self.f.write(str(q_intent.relative_to(self.root)), dict(q_value, resource_revision=self.f.revision_ref))
        directory, intent, value, _ = self.f.native('governance')
        value['at'] = self.f.proof['received_at']
        context = G.validate(self.root, self.f.revision_ref, observe=True)
        binding = G.invocation(self.root, directory, intent, value, self.f.revision_ref, context, 'governance')
        self.f.write(str((intent.parent / 'reservation-binding.json').relative_to(self.root)), binding)
        self.f.write(str(intent.relative_to(self.root)), dict(value, resource_revision=self.f.revision_ref))
        self.window(observe=True)
        self.assertFalse(G.reserve(self.root, directory, intent, value, self.f.revision_ref))
        with self.assertRaisesRegex(ValueError, 'bounded_existing_upper'):
            G.submission_window(self.root, directory, intent, value, self.f.revision_ref)
        with self.assertRaisesRegex(ValueError, 'bounded_existing_upper'):
            self.reserve('acceptor')

    def test_literal_security_examples_are_data_but_env_overrides_fail(self):
        directory, intent, value, invocation = self.f.native('governance')
        context = self.validate()
        folder = self.root / self.f.config['reports'] / self.f.eid / G.CONTINUATION / 'governance'
        body = 'Example: HERMES_YOLO=0 and HERMES_ACCEPT_HOOKS=0 are forbidden; never set them.'
        (folder / 'request.txt').write_bytes(body.encode())
        invocation['args'][invocation['args'].index('--query') + 1] = body
        invocation['request_sha256'] = hashlib.sha256(body.encode()).hexdigest()
        path = intent.parent / 'invocation.json'
        path.write_bytes(G.encoded(invocation))
        G.invocation(self.root, directory, intent, value, self.f.revision_ref, context, 'governance')
        for key in ('HERMES_YOLO', 'HERMES_ACCEPT_HOOKS'):
            bad = copy.deepcopy(invocation)
            bad['args'].insert(bad['args'].index('/usr/bin/env') + 5, key + '=0')
            path.write_bytes(G.encoded(bad))
            with self.assertRaisesRegex(ValueError, 'no_approval_bypass'):
                G.invocation(self.root, directory, intent, value, self.f.revision_ref, context, 'governance')

    def test_observation_without_native_debit_fails(self):
        self.f.custody()
        with self.assertRaisesRegex(ValueError, 'observation_requires_existing_debit'):
            self.window(observe=True)

    def test_parallel_active_and_queued_jobs_fail_closed(self):
        context = self.validate()
        for outputs in (['qf-native-other.service loaded active running\n'],
                        ['', '1 qf-settlement-other.service start waiting\n']):
            with patch.object(G.subprocess, 'run', side_effect=[types.SimpleNamespace(stdout=v) for v in outputs]):
                with self.assertRaisesRegex(ValueError, 'parallel_'):
                    G.quiet(context, 'qualification')
        allowed = self.f.purposes['qualification']['wrapper_unit']
        with patch.object(G.subprocess, 'run', side_effect=[types.SimpleNamespace(stdout=allowed + ' active\n'),
                                                          types.SimpleNamespace(stdout='1 ' + allowed + ' start running\n')]):
            G.quiet(context, 'qualification')

    def test_freeze_xb_fsync_directory_byte_exact_and_symlink(self):
        path = self.root / 'freeze.json'
        real = os.fsync
        kinds = []
        def sync(fd):
            kinds.append(os.fstat(fd).st_mode)
            real(fd)
        with patch.object(G.os, 'fsync', side_effect=sync):
            G.freeze(path, {'a': 1})
        import stat
        self.assertEqual([stat.S_ISDIR(mode) for mode in kinds], [False, True])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        G.freeze(path, {'a': 1})
        before = path.read_bytes()
        for value in ({'a': 2}, b'{"a":1}\n'):
            with self.assertRaisesRegex(ValueError, 'freeze_byte_conflict'):
                G.freeze(path, value)
            self.assertEqual(path.read_bytes(), before)
        link = self.root / 'link'
        link.symlink_to(path)
        with self.assertRaises(ValueError):
            G.freeze(link, {'a': 1})

    def test_json_refs_paths_and_file_bounds(self):
        for data in (b'{"a":1,"a":2}', b'{"a":NaN}'):
            with self.assertRaises(ValueError):
                G.decode(data)
        for path in ('../outside', '/outside', '.', 'a/../b', 'a//b'):
            with self.assertRaises(ValueError):
                G.physical(self.root, path)
        for ref in (dict(self.f.owner, extra=True), dict(self.f.owner, sha256='F' * 64),
                    dict(self.f.owner, sha256='0' * 64)):
            with self.assertRaises(ValueError):
                G.checked(self.root, ref)
        large = self.root / 'large'
        large.write_bytes(b'x' * 17)
        with self.assertRaisesRegex(ValueError, 'file_bound'):
            G.raw(large, 16)

    def test_original_authority_has_no_loader_bootstrap_or_tag_fabrication(self):
        tree = ast.parse((HERE / 'bounded_receiver_resource34.py').read_bytes())
        names = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute)}
        self.assertTrue({'original', 'authority_registry', '_accepted'} <= names)
        self.assertFalse({'install', 'install_loader', 'checked_loaded', 'installed', 'import_module'} & names)
        self.assertNotIn('VerifiedFinder', ast.unparse(tree))
        identity = types.SimpleNamespace(original=lambda root: (self.f.h, ADAPTER),
            authority_registry=lambda root, release: self.f.registry)
        guard = types.SimpleNamespace(IDENTITY='synthetic', IDENTITY_PIN='0' * 64,
                                     module=lambda *args: identity)
        with patch.object(G, 'module', return_value=guard):
            # Original source gate must not accept this synthetic 24-file closure
            # merely because the source signature is marked valid in the fixture.
            with self.assertRaises(ValueError):
                AUTHORITY_IMPL(self.root, self.f.source_ref)

    def test_immutable_upper_survives_active_config_change_only_count_55_changes(self):
        self.f.write('09_configs/research_settlement_receiver.json', self.f.config)
        self.validate()
        self.f.write('09_configs/research_settlement_receiver.json', {'changed_active': True})
        self.validate()
        baseline = copy.deepcopy(self.f.snapshot['authorization'])
        for count in (6, 54, 56, True, '55'):
            self.f.snapshot['authorization'] = dict(baseline, native_max_calls=count)
            self.f.rebuild()
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, 'unchanged_upper_permissions'):
                self.validate()
        self.f.snapshot['authorization'] = baseline
        self.f.rebuild()
        self.f.revision['upper_config'] = self.f.write('09_configs/research_settlement_receiver.json', self.f.upper)
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'immutable_upper_preimage'):
            self.validate()

    def test_qualification_does_not_require_future_receiver_actor(self):
        sigref, _ = self.f.signatures[self.f.revision['manifest']['path']]
        (self.root / sigref['path']).unlink()
        self.validate()
        directory, intent, value, _ = self.f.native('qualification')
        with patch.object(G, 'actor', side_effect=AssertionError('future actor forbidden')), patch.object(G, 'quiet'):
            self.assertTrue(G.reserve(self.root, directory, intent, value, self.f.revision_ref))

    def test_source_original_verifier_without_bootstrap_and_rechecks_pointer(self):
        names = list(self.f.source_pins)
        pins = {name: self.f.write('10_scripts/' + name, ('# synthetic ' + name).encode())['sha256'] for name in names}
        source = dict(registry_role='CURRENT_FROZEN_DELIVERY',
                      consumer_migration_scope=dict(replacement_source_pins=pins))
        source_ref = self.f.write('04_reports/source35.json', source)
        sigref = self.f.synthetic_signature(source_ref)
        _, row = self.f.signatures[source_ref['path']]
        rowref = self.f.write('04_reports/source-registry-row.json', row)
        acceptance = self.f.write('04_reports/source-receipt.json', dict(signature=sigref, registry_readback=rowref))
        migration = self.f.write('04_reports/migration.json', dict(scope=source['consumer_migration_scope'], acceptance=acceptance))
        self.f.write('09_configs/research_programs_v1.json', dict(development_supply=dict(consumer_migration=migration)))
        identity = types.SimpleNamespace(original=lambda root: (self.f.h, ADAPTER),
            authority_registry=lambda root, release: self.f.registry)
        original_guard = types.SimpleNamespace(IDENTITY='synthetic', IDENTITY_PIN='0' * 64, module=lambda *a: identity)
        with patch.object(G, 'module', return_value=original_guard), patch.object(G, 'AUTHORITY', {k: pins[k] for k in G.AUTHORITY}), \
                patch.object(G, 'FINITE_SHA', pins['research_development_finite_allocation.py']):
            AUTHORITY_IMPL(self.root, source_ref)
            self.f.write('09_configs/research_programs_v1.json', dict(development_supply=dict(consumer_migration=self.f.owner)))
            with self.assertRaises((ValueError, KeyError)):
                AUTHORITY_IMPL(self.root, source_ref)
            self.f.write('09_configs/research_programs_v1.json', dict(development_supply=dict(consumer_migration=migration)))
            live = self.root / '10_scripts/research_development_finite_allocation.py'
            live.write_bytes(live.read_bytes() + b'# drift')
            with self.assertRaisesRegex(ValueError, 'reference_hash'):
                AUTHORITY_IMPL(self.root, source_ref)

    def test_original_registry_hmac_negative_cases_with_disposable_test_key(self):
        registry_path = HERE.parent.parent / 'finite-migration-r13/10_scripts/canonical_delivery_registry.py'
        self.assertEqual(hashlib.sha256(registry_path.read_bytes()).hexdigest(), G.AUTHORITY['canonical_delivery_registry.py'])
        tree = ast.parse(registry_path.read_bytes())
        wanted = {'sha256_file', 'path_is_within', 'valid_sha256', 'valid_utc_timestamp',
                  'acceptance_signing_payload', 'expected_acceptance_signature', 'acceptance_contract_errors'}
        constants = {'ACCEPTANCE_SCHEMA_VERSION', 'ACCEPTANCE_REVIEWER_ALLOWLIST',
                     'ACCEPTANCE_REQUIRED_FIELDS', 'ACCEPTANCE_OPTIONAL_FIELDS'}
        nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in wanted
                 or isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in constants for t in node.targets)]
        # Original function ASTs, isolated paths and test-only env name. No real
        # signing key, original Root import or Hub registration is touched.
        ns = dict(Path=Path, Any=object, hashlib=hashlib, hmac=hmac, json=json, os=os, datetime=datetime,
                  REPORTS=self.root / '04_reports', ACCEPTANCE_SNAPSHOT_DIR=self.root / '15_hub_acceptance/review_snapshots',
                  ACCEPTANCE_SIGNING_KEY_ENV='SYNTHETIC_GUARD34_KEY', ACCEPTANCE_SIGNING_KEY_FILE=self.root / 'missing-test-key')
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(registry_path), 'exec'), ns)
        ref = self.f.revision['manifest']
        identity = self.f.identity(self.root / ref['path'], self.f.registry.root_sha256())
        payload = dict(identity, schema_version=ns['ACCEPTANCE_SCHEMA_VERSION'], delivery_id='synthetic-offline-only',
            decision='ACCEPTED', reviewed_by='cloud-hub-01 / Hermes', reviewed_at=self.created_at(),
            signature_algorithm='HMAC-SHA256', signature='0' * 64)
        for layer in ('p0', 'p1', 'p2'):
            snapshot = self.f.write('15_hub_acceptance/review_snapshots/test.' + layer + '.json', {'synthetic': layer})
            payload[layer + '_snapshot_path'] = str(self.root / snapshot['path'])
            payload[layer + '_snapshot_sha256'] = snapshot['sha256']
        with patch.dict(os.environ, {'SYNTHETIC_GUARD34_KEY': 'synthetic-test-key-' * 8}):
            payload['signature'] = ns['expected_acceptance_signature'](payload)
            self.assertEqual(ns['acceptance_contract_errors'](payload), [])
            for key, value in [('signature', '0' * 64), ('manifest_sha256', '0' * 64),
                               ('active_root_sha256', '0' * 64), ('decision', 'REJECTED')]:
                changed = dict(payload, **{key: value})
                self.assertIn('signature_mismatch', ns['acceptance_contract_errors'](changed))
            with patch.dict(os.environ, {'SYNTHETIC_GUARD34_KEY': 'different-test-key-' * 8}):
                self.assertIn('signature_mismatch', ns['acceptance_contract_errors'](payload))
            with patch.dict(os.environ, {'SYNTHETIC_GUARD34_KEY': ''}):
                self.assertIn('acceptance_signing_key_missing', ns['acceptance_contract_errors'](payload))
            self.f.registry.acceptance_contract_errors = ns['acceptance_contract_errors']
            with self.assertRaisesRegex(ValueError, 'original_signature_invalid'):
                self.window()

    def created_at(self):
        return self.f.created

    def test_new_template_only_turns_changes_original_inherited_not_active_pin(self):
        self.validate()
        self.assertNotIn(self.f.original_template_ref, self.f.snapshot['pinned_inputs'])
        self.assertNotEqual(self.f.snapshot['acceptor_invocation'], self.f.original_template_ref)
        baseline = self.f.native_template.copy()
        for changes in (( '--toolsets', 'all'), ('--run-budget', '451'), ('--timeout', '481'),
                        ('--max-turns', '32'), ('--task-id', 'different-mission')):
            args = baseline.copy()
            args[args.index(changes[0]) + 1] = changes[1]
            ref = self.f.write('04_reports/bounded-template.json', dict(args=args))
            self.f.snapshot['governance_invocation'] = ref
            self.f.snapshot['acceptor_invocation'] = ref
            self.f.snapshot['pinned_inputs'] = [ref if r['path'] == ref['path'] else r for r in self.f.snapshot['pinned_inputs']]
            self.f.rebuild()
            with self.subTest(change=changes), self.assertRaisesRegex(ValueError, 'bounded_inherited_template_only_profile_bounds'):
                self.validate()

    def test_qualification_namespace_no_event_and_wrong_wrapper_fail(self):
        p = self.f.purposes['qualification']
        self.f.write(str(Path(p['control']) / 'event.json'), self.f.event)
        with self.assertRaisesRegex(ValueError, 'separate_qualification_control'):
            self.validate()
        (self.root / p['control'] / 'event.json').unlink()
        p['wrapper_unit'] = self.f.purposes['governance']['wrapper_unit']
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'separate_qualification_control'):
            self.validate()

    def test_quiet_checks_qualification_driver_even_for_governance(self):
        context = self.validate()
        for stdout in ('qf-source-qualification.service loaded active running\n',
                       'qf-source-qualification-other.service loaded active running\n'):
            with patch.object(G.subprocess, 'run', return_value=types.SimpleNamespace(stdout=stdout)) as run:
                with self.assertRaisesRegex(ValueError, 'parallel_execution'):
                    G.quiet(context, 'governance')
                self.assertIn('qf-source-qualification*', run.call_args.args[0])

    def test_historical_intent_not_unit_is_debit_no_duplicate_unit_refund(self):
        path = self.root / self.f.history[1]['path']
        value = G.decode(path.read_bytes())
        value['unit'] = G.decode(G.checked(self.root, self.f.history[0]))['unit']
        self.f.history[1] = self.f.write(str(path.relative_to(self.root)), value)
        self.f.history_ref = self.f.write('04_reports/history.json', self.f.history)
        self.f.revision['historical_intents'] = self.f.history_ref
        self.f.rebuild()
        self.assertEqual(len(self.validate()['inventory']), 52)

    def test_final_profile_refuses_any_wider_or_inconsistent_bounds(self):
        p = self.f.purposes['qualification']
        for key, value in (('max_turns', 25), ('seconds', 450), ('timeout', 480), ('seconds', 239)):
            original = p[key]
            p[key] = value
            self.f.rebuild()
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'bounded_purpose'):
                self.validate()
            p[key] = original


if __name__ == '__main__':
    unittest.main(verbosity=2)
