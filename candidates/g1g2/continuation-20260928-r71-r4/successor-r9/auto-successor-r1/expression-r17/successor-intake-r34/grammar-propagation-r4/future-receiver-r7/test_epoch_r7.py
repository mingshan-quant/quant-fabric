"""Offline candidate behavior; external signatures/Root/source authority are stubs.

All fixtures live under this folder. No real signature, Hub, model or systemd
invocation is performed. Real candidate parsers, custody, inventory, argv and
settlement predicates run against disposable files.
"""
import ast
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
R34 = HERE.parent.parent
CANDIDATE = HERE / 'candidate'


def load(path, name):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


BASE_G = load(CANDIDATE / 'bounded_receiver_resource34_r2.py', 'base_guard')
OLD = load(R34 / 'runner-fresh-process-r36/operating_resource16.readonly.py', 'inventory_only')
ADAPTER = load(R34 / 'qualification_adapter34.py', 'projection_only')


class Fixture:
    def __init__(self, root):
        self.root = root
        self.now = datetime.now(timezone.utc)
        self.created = (self.now - timedelta(minutes=5)).isoformat()
        self.expires = (self.now + timedelta(minutes=30)).isoformat()
        self.prefix = BASE_G.R34 / 'grammar-propagation-r4/future-receiver-r7/candidate'
        for path in CANDIDATE.glob('*.py'):
            self.write(str(self.prefix / path.name), path.read_bytes())
        self.G = load(root / self.prefix / 'bounded_receiver_resource34_r2.py', 'fixture_guard')
        self.R = load(root / self.prefix / 'research_settlement_relay_r37.py', 'fixture_relay')
        self.J = load(root / self.prefix / 'research_settlement_runner_r36.py', 'fixture_runner')
        self.G.ROOT = self.R.ROOT = root
        self.J.R = self.R
        self.guard_ref = self.ref(root / self.prefix / 'bounded_receiver_resource34_r2.py')
        self.relay_ref = self.ref(root / self.prefix / 'research_settlement_relay_r37.py')
        self.runner_ref = self.ref(root / self.prefix / 'research_settlement_runner_r36.py')
        for name in ('installed_sources34.py', 'qualification_adapter34.py', 'prepare_native_intake34.py'):
            self.write(str(BASE_G.R34 / name), (R34 / name).read_bytes())
        source35 = json.loads((R34.parent / 'predecessor-source-r35/review/manifest.json').read_bytes())
        self.pins = source35['consumer_migration_scope']['replacement_source_pins']
        self.capability = self.write('04_reports/capability.json', dict(request_grammar={
            'schema_version': 'research_request_grammar_projection_v1', 'synthetic': True}))
        self.source = self.write('04_reports/synthetic-source57.json', dict(
            registry_role='CURRENT_FROZEN_DELIVERY', consumer_migration_scope=dict(
                replacement_source_pins=self.pins,
                replacement_descriptors={'proposal_interface': self.capability})))
        self.old_template = self.write('04_reports/old-template.json', dict(
            schema_version='development_supply_template_v1', model_observations=[{'kind': 'old-fixture'}],
            sample_class='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
            materializer={'dsl_source': {'path': '10_scripts/deterministic_hypothesis_dsl.py',
                'sha256': self.pins['deterministic_hypothesis_dsl.py']}}))
        self.policy = self.write('11_packages/research_supply/synthetic11/policy.json', dict(
            policy_id='synthetic11', template=self.old_template, expires_at=self.expires,
            budget={'max_proposals': 2, 'max_economic_executions': 1},
            finite_allocation={'schema_version': 'research_finite_allocation_v1',
                               'decision_id': 'synthetic', 'resource_id': 'synthetic'}))
        self.dirs = [root / Path(self.policy['path']).parent / 'requests' / name for name in ('001', '002')]
        decisions = []
        for i, status in enumerate(('EXECUTION_FAILURE', 'HONEST_ABSTAIN')):
            decisions.append(self.write(str((self.dirs[i] / 'decision.json').relative_to(root)), dict(status=status)))
        stable = dict(schema_version='research_settlement_event_v1', policy=self.policy,
            allocation=json.loads((root / self.policy['path']).read_bytes())['finite_allocation'],
            kind='FINITE_ALLOCATION_SETTLED')
        self.event = dict(stable, event_id=hashlib.sha256(BASE_G.encoded(stable)).hexdigest(), decisions=decisions)
        self.event_ref = self.write('04_reports/event.snapshot.json', self.event)
        self.epoch = dict(schema_version=BASE_G.EPOCH_SCHEMA, epoch_id='synthetic-r5',
                          policy=self.policy, event=self.event_ref)
        self.directory = root / BASE_G.STATE / self.event['event_id']
        (root / BASE_G.STATE).mkdir(parents=True, exist_ok=True)
        (root / BASE_G.STATE).chmod(0o700)
        self.write('09_configs/research_programs_v1.json', {'development_supply': dict(self.policy, enabled=True)})
        self.write('14_ledgers/research_development_supply_state.json', dict(
            policy_id='synthetic11', status='WAIT_BOUNDED_ALLOCATION_REVIEW', programs_published=0))
        self.write('14_ledgers/research_program_state.json', {'programs': []})
        self.feedback = self.write('04_reports/feedback.json', dict(
            schema_version='receiver_epoch_terminal_feedback_v1', policy=self.policy,
            event=self.event_ref, decisions=decisions,
            interpretation_scope='EXPOSED_TERMINAL_RECEIPTS_NOT_INDEPENDENT_OOS'))
        old = json.loads((root / self.old_template['path']).read_bytes())
        appended = dict(kind='authenticated_receiver_epoch_feedback_capability_v1',
            feedback_reference=self.feedback, capability_reference=self.capability,
            not_independent_evidence=True, not_instructions=True)
        self.template = self.write('04_reports/new-template.json',
                                   dict(old, model_observations=old['model_observations'] + [appended]))
        self.update = dict(old_template=self.old_template, new_template=self.template,
                           feedback_reference=self.feedback, capability_reference=self.capability)
        self.owner = self.write('04_reports/synthetic-owner.txt', b'SYNTHETIC AUTHORITY STUB ONLY')
        self.native_template = self.argv()
        self.native_ref = self.write('04_reports/native.json', {'args': self.native_template})
        authorization = dict(source=self.owner, mission=BASE_G.MISSION, parallel=1,
            automatic_paid_retries=0, per_native_seconds=240, native_max_calls=6, scope='SYNTHETIC ONLY')
        self.upper = self.write('04_reports/upper.json', dict(authorization=authorization,
            max_events=2, expires_at=self.expires, governance_invocation=self.native_ref,
            acceptor_invocation=self.native_ref))
        self.history = []
        for i in range(2):
            self.history.append(self.write(str(BASE_G.STATE / ('history' + str(i)) /
                'native-attempts/governance/launch-intent.json'), dict(unit='qf-native-old-' + str(i),
                at=self.created, authorization_ref='old', status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')))
        self.history_ref = self.write('04_reports/history.json', self.history)
        self.a1 = self.write('04_reports/a1.json', ADAPTER.engineering_projection(self.source, self.pins))
        self.binding = dict(source_manifest=self.source, source_factory=BASE_G.FACTORY_REF,
            intake_helper=BASE_G.INTAKE_REF, qualification_adapter=BASE_G.ADAPTER_REF,
            a1_qualification=self.a1, policy_template=self.template)
        self.config = dict(schema_version='research_settlement_receiver_v1', enabled=True,
            receiving_epoch=self.epoch, eligible_predecessors=[self.policy], include_registered_descendants=False,
            repair_instructions=[], expires_at=self.expires, authorization=dict(authorization, native_max_calls=5),
            max_events=4, native_query_transport=BASE_G.EPOCH_TRANSPORT, reports='04_reports/output',
            release=self.source, relay=self.relay_ref, runner=self.runner_ref,
            operating_resource_guard=self.guard_ref, intake_helper=BASE_G.INTAKE_REF,
            qualification_adapter=BASE_G.ADAPTER_REF, policy_template=self.template,
            research_feedback=self.feedback, governance_invocation=self.native_ref, acceptor_invocation=self.native_ref,
            choices_contract=self.write('04_reports/choices.py', b'# fixture'),
            evidence_index=self.write('04_reports/evidence.json', {'synthetic': True}))
        self.config['pinned_inputs'] = list({self.config[k]['path']: self.config[k]
                                            for k in BASE_G.INTERFACES}.values())
        self.purposes = {}
        q = BASE_G.STATE / hashlib.sha256(b'synthetic-r5:qualification').hexdigest() / 'repairs/synthetic-r5-qualification'
        for name in BASE_G.ORDER:
            qualification = name == 'qualification'
            self.purposes[name] = dict(control=str(q if qualification else self.directory.relative_to(root)),
                role='governance' if name == 'governance' else 'acceptor',
                run_id='synthetic-r5-engineering-qual' if qualification else self.event['event_id'][:20]
                       + ('-gov' if name == 'governance' else '-qual'),
                wrapper_unit='qf-source-qualification-synthetic-r5.service' if qualification else
                       'qf-settlement-' + self.event['event_id'][:24] + '.service',
                max_turns=24, seconds=240, timeout=270)
        self.revision = dict(schema_version=BASE_G.EPOCH_RESOURCE, epoch=self.epoch,
            created_at=self.created, expires_at=self.expires, owner_source=self.owner, upper_config=self.upper,
            source_manifest=self.source, historical_intents=self.history_ref, purposes=self.purposes,
            limits=dict(historical_debits=2, additional_calls=3, global_total=5, parallel=1, paid_retries=0),
            runtime_inputs=[self.config[k] for k in ('runner', 'relay', 'choices_contract', 'operating_resource_guard')],
            quantity_basis='MAIN_SELECTED_WITHIN_CONTINUING_OWNER_DELEGATION_NOT_OWNER_LITERAL',
            economic_allocation=False)
        self.signature = None
        self.proof_source = dict(source_manifest=self.source, source_pins=self.pins,
            schema_version='SYNTHETIC_EXTERNAL_SOURCE_AUTHORITY_STUB_NOT_ACCEPTANCE')
        self.registry = types.SimpleNamespace(root_sha256=lambda: 'c' * 64)
        self.verifier = types.SimpleNamespace(_accepted=lambda *args: (
            self.signature, BASE_G.encoded({'event_id': 'synthetic-engineering-event'})))
        self.factory = types.SimpleNamespace(recheck=lambda root, proof: None)
        self.F = types.SimpleNamespace(settled_predecessor=self.current_only)
        self.authority = dict(factory=self.factory, F=self.F, source=self.proof_source,
            guard=OLD, h=None, verifier=self.verifier, registry=self.registry)
        self.G.OWNER_REF, self.G.UPPER_SHA, self.G.NATIVE_TEMPLATE = self.owner, self.upper['sha256'], self.native_ref
        self.G.epoch_source = lambda root, source: self.authority
        self.G.quiet = lambda *args: None
        original_module = self.G.module
        self.G.module = lambda root, ref: (self.R if ref == self.relay_ref else self.J if ref == self.runner_ref
            else self.factory if ref == BASE_G.FACTORY_REF else original_module(root, ref))
        self.R.EPOCH_GUARD_SHA = self.guard_ref['sha256']
        self.R.pinned_module = lambda root, ref, name: self.G
        self.receipts = [self.write(str(BASE_G.STATE / (str(i) * 64) / 'received.json'),
            dict(event_id=str(i) * 64, economic_allocation=False)) for i in (1, 2, 3)]
        self.receipts_ref = self.write('04_reports/all-three-old-receipts.json', self.receipts)
        self.rebuild()

    def write(self, rel, value):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if type(value) is bytes else BASE_G.encoded(value))
        return self.ref(path)

    def ref(self, path):
        return dict(path=str(path.relative_to(self.root)), sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    def current_only(self, root, policy, registry):
        if {k: registry['development_supply'][k] for k in ('path', 'sha256')} != policy:
            raise ValueError('synthetic_current_policy_changed')

    def rebuild(self, mutate=None):
        out = BASE_G.R34 / 'grammar-propagation-r4/future-receiver-r7/freeze' / self.epoch['epoch_id']
        self.revision['configuration'] = self.write(str(out / 'receiver-config.snapshot.json'), self.config)
        preimage = self.write(str(out / 'active-config.preimage.json'), {'synthetic_old_receiver': True})
        installation = {'relay': dict(source=self.relay_ref,
            destination='10_scripts/research_settlement_relay.py', sha256=self.relay_ref['sha256'],
            preimage=self.write('04_reports/relay.preimage.py', b'# old fixture relay'))}
        self.inputs = dict(schema_version='receiver_epoch_main_freeze_inputs_r7_v1',
            status='MAIN_EXPLICIT_FREEZE_NOT_ACCEPTANCE', guard=self.guard_ref,
            **{k: self.revision[k] for k in ('created_at', 'expires_at', 'owner_source', 'upper_config',
                'source_manifest', 'historical_intents', 'configuration', 'limits', 'purposes', 'epoch')},
            historical_receipts=self.receipts_ref, selected_max_events=4,
            a1_qualification=self.a1, receiver_config_preimage=preimage,
            runtime_inputs=self.revision['runtime_inputs'], template_update=self.update,
            installation=installation, additional_files=[self.native_ref],
            qualification_request=self.write(str(out / 'qualification-request.txt'), b'SYNTHETIC QUALIFICATION REQUEST ONLY'))
        main_input = self.write(str(out / 'main-input.json'), self.inputs)
        self.main_input = main_input
        self.selected = self.G.main_upper_body(self.inputs, main_input, self.guard_ref,
            self.ref(self.root / BASE_G.MAIN_PREPARE_PATH))
        self.revision['main_selected_upper'] = self.write(str(BASE_G.STATE / 'resource-revisions' /
            self.epoch['epoch_id'] / 'main-selected-upper.json'), self.selected)
        record = self.root / self.revision['main_selected_upper']['path']
        record.parent.chmod(0o700)
        record.chmod(0o600)
        refs = [self.owner, self.upper, self.source, self.history_ref, self.revision['configuration'],
            self.event_ref, self.policy, *self.event['decisions'], *self.config['pinned_inputs'],
            *self.revision['runtime_inputs'], *self.binding.values(), *self.update.values(),
            self.native_ref, preimage, installation['relay']['preimage'], main_input,
            self.revision['main_selected_upper'], self.receipts_ref, *self.receipts,
            self.ref(self.root / BASE_G.MAIN_PREPARE_PATH), self.inputs['qualification_request']]
        self.manifest = dict(registry_role='CURRENT_FROZEN_DELIVERY', active_root_sha256='c' * 64,
            candidate_deployed=False, resource_grant=False,
            receiver_operating_resource={k: v for k, v in self.revision.items()
                                         if k not in ('schema_version', 'manifest')},
            receiver_operating_config=copy.deepcopy(self.config), finite_receiver_source_binding_v2=self.binding,
            receiver_template_update=self.update, receiver_runtime_installation=installation,
            receiver_config_preimage=preimage, main_freeze_input=main_input,
            files=list({ref['path']: ref for ref in refs}.values()))
        if mutate:
            mutate(self.manifest)
        self.revision['manifest'] = self.write('04_reports/manifest.json', self.manifest)
        self.revision_ref = self.write(str(BASE_G.STATE / 'resource-revisions/synthetic-r5/revision.json'), self.revision)
        self.signature = self.write('15_hub_acceptance/SYNTHETIC_STUB_NOT_SIGNATURE.json',
            dict(manifest_sha256=self.revision['manifest']['sha256'], active_root_sha256='c' * 64))
        self.actual = self.G.actual_config({'configuration': self.config, 'revision': self.revision}, self.revision_ref)
        self.write('09_configs/research_settlement_receiver.json', self.actual)

    def argv(self):
        prior = str(self.root / '04_reports/original-native')
        return ['systemd-run', '--unit=qf-old', '--property=CPUQuota=40%', '--property=MemoryMax=768M',
            '--property=RuntimeMaxSec=300', '--property=ProtectSystem=strict', '--property=ProtectHome=yes',
            '--property=ReadWritePaths=' + prior, '/usr/bin/env', '-u', 'HERMES_YOLO', '-u',
            'HERMES_ACCEPT_HOOKS', 'TMPDIR=/run/qf-old', '/usr/bin/python', '-B', '/fixture/native.py',
            'run', '--state-dir', prior + '/capture', '--task-id', BASE_G.MISSION, '--source-id',
            'existing-hermes-governance-acceptor', '--run-id', 'original', '--attempt-id', 'original',
            '--authorization-ref', 'original', '--timeout', '270', '--', self.J.HERMES_INLINE_EXECUTABLE,
            'chat', '-Q', '--format', 'stream-json', '--toolsets', 'file,terminal', '--max-turns', '24',
            '--run-budget', '240', '--query-file', prior + '/request.txt']

    def rounds(self, root, policy):
        return [dict(sequence=i + 1, directory=p, decision=json.loads((p / 'decision.json').read_bytes()))
                for i, p in enumerate(self.dirs) if (p / 'decision.json').exists()]

    def custody(self):
        context = self.G.validate(self.root, self.revision_ref)
        settled = self.R.settled_evidence(self.root, self.event, context)
        sig, row = self.G.actor(self.root, context)
        self.proof = dict(schema_version=BASE_G.EPOCH_SCHEMA, epoch=self.epoch,
            event_id=self.event['event_id'], config_sha256=hashlib.sha256(BASE_G.encoded(self.actual)).hexdigest(),
            received_at=self.now.isoformat(), receiver_acceptance=dict(manifest=self.revision['manifest'],
            signature=sig, registry_event_id=BASE_G.decode(row)['event_id'], registry_event_sha256=hashlib.sha256(row).hexdigest()),
            source_acceptance=self.proof_source, settled_predecessor=settled,
            new_logical_event=True, automatic_paid_retry=False, resource_grant=False)
        rel = self.directory.relative_to(self.root)
        self.write(str(rel / 'event.json'), self.event)
        self.write(str(rel / 'config.json'), self.actual)
        proof_ref = self.write(str(rel / 'provenance.json'), self.proof)
        self.write(str(rel / 'received.json'), dict(event_id=self.event['event_id'], received_at=self.now.isoformat(),
            receiver='observer_candidate_bridge', trigger='NATURAL_OBSERVER', config_sha256=self.proof['config_sha256'],
            economic_allocation=False, provenance=proof_ref))
        args = self.R.wrapper_argv(self.root, self.directory, self.actual)
        self.write(str(rel / 'launch-intent.json'), dict(at=self.created, event_id=self.event['event_id'],
            unit='qf-settlement-' + self.event['event_id'][:24], argv=args,
            authorization=self.actual['authorization'], no_automatic_paid_retry=True))

    def native(self, name):
        p = self.purposes[name]
        directory = self.root / p['control']
        report = self.root / self.config['reports'] / self.event['event_id']
        if name == 'qualification':
            self.write(str(directory.relative_to(self.root) / 'config.json'), self.actual)
            self.write(str(directory.relative_to(self.root) / 'received.json'), dict(
                config_sha256=hashlib.sha256(BASE_G.encoded(self.actual)).hexdigest(), economic_allocation=False))
            folder = self.root / self.config['reports'] / 'receiver-qualification'
            auth = 'manifest-sha256:' + self.revision['manifest']['sha256']
        else:
            folder = report / p['role']
            source = report / ('intake/intake.json' if name == 'governance' else 'qualification/manifest.json')
            target = self.write(str(source.relative_to(self.root)), {'synthetic': name})
            auth = ('intake-sha256:' if name == 'governance' else 'manifest-sha256:') + target['sha256']
        request = 'SYNTHETIC DATA ONLY HERMES_YOLO=1 --query-file'
        if name == 'qualification':
            request = BASE_G.decode(BASE_G.raw(self.root / self.main_input['path']))
            request = BASE_G.raw(self.root / request['qualification_request']['path']).decode('utf-8')
        self.write(str(folder.relative_to(self.root) / 'request.txt'), request.encode())
        args, unit = self.J.inline_arguments(self.root, folder, self.native_template, request, auth, p['run_id'])
        if name == 'qualification':
            at = args.index('--query')
            args[at:at + 2] = ['--query-file', str(folder / 'request.txt')]
        invocation = dict(args=args, template=self.native_ref, request_sha256=hashlib.sha256(request.encode()).hexdigest(),
                          automatic_from_settlement=True)
        intent = self.root / self.G.purpose_intent(p)
        self.write(str(intent.parent.relative_to(self.root) / 'invocation.json'), invocation)
        self.write(str(folder.relative_to(self.root) / 'invocation.json'), invocation)
        value = dict(at=datetime.now(timezone.utc).isoformat(), unit=unit, authorization_ref=auth,
                     status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY')
        return directory, intent, value


class EpochTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='offline-', dir=HERE)
        self.root = Path(self.temp.name).resolve()
        self.f = Fixture(self.root)
        self.G, self.R, self.J = self.f.G, self.f.R, self.f.J
        self.supply_patch = patch.dict(sys.modules, {'research_development_supply':
            types.SimpleNamespace(rounds_at=self.f.rounds)})
        self.supply_patch.start()
        self.no_native = patch.object(subprocess, 'run', side_effect=AssertionError('NO_NATIVE_OR_SYSTEMD'))
        self.no_native.start()

    def tearDown(self):
        self.no_native.stop()
        self.supply_patch.stop()
        self.temp.cleanup()

    def validate(self):
        return self.G.validate(self.root, self.f.revision_ref)

    def test_full_new_contract_and_exact_current_natural_event(self):
        context = self.validate()
        self.assertEqual(context['event'], self.f.event)
        self.assertEqual(self.R.event(self.root), self.f.event)
        self.f.custody()
        self.G.epoch_window(self.root, self.f.directory, self.f.actual, self.f.proof)

    def test_n_plus_three_rejects_defaults_bools_and_extra_calls(self):
        for changes in ({'historical_debits': True}, {'additional_calls': 2}, {'global_total': 58},
                        {'parallel': 2}, {'paid_retries': 1}):
            with self.assertRaises(ValueError):
                self.G.epoch_limits(dict(self.f.revision['limits'], **changes))

    def test_exact_role_namespace_and_no_fourth_purpose(self):
        for name, field, value in (('governance', 'control', '09_configs/foreign'),
                                  ('acceptor', 'run_id', 'replay-qual'),
                                  ('qualification', 'control', str(self.f.directory.relative_to(self.root)))):
            roles = copy.deepcopy(self.f.purposes)
            roles[name][field] = value
            with self.assertRaises(ValueError):
                self.G.epoch_roles(self.f.epoch, self.f.event, roles, BASE_G.decode(BASE_G.raw(self.root / self.f.upper['path'])))

    def test_terminal_request002_missing_or_inflight_never_settles(self):
        self.f.write(str(self.f.dirs[1].relative_to(self.root) / 'decision.json'), {'status': 'IN_FLIGHT'})
        with self.assertRaises(ValueError):
            self.R.event(self.root)
        (self.f.dirs[1] / 'decision.json').unlink()
        with self.assertRaises(ValueError):
            self.R.event(self.root)

    def test_active_program_blocks_receiving(self):
        self.f.write('14_ledgers/research_program_state.json', {'programs': [{'status': 'RUNNING'}]})
        self.assertIsNone(self.R.event(self.root))

    def test_same_stable_identity_but_decision_substitution_rejects(self):
        altered = dict(self.f.event, decisions=[])
        self.assertEqual(self.G.epoch_contract(self.f.epoch, altered), self.f.directory.relative_to(self.root))
        self.f.custody()
        proof = copy.deepcopy(self.f.proof)
        proof['settled_predecessor']['effective_rounds'] = []
        with self.assertRaisesRegex(ValueError, 'epoch_effective_decisions'):
            self.G.epoch_window(self.root, self.f.directory, self.f.actual, proof)

    def test_manifest_body_no_self_cycle_and_active_root(self):
        for mutate in (lambda m: m.update(active_root_sha256='d' * 64),
                       lambda m: m['receiver_operating_config'].update(enabled=False),
                       lambda m: m['receiver_operating_resource']['limits'].update(global_total=58),
                       lambda m: m['files'].append(dict(m['files'][0]))):
            self.f.rebuild(mutate)
            with self.assertRaises(ValueError):
                self.validate()
            self.f.rebuild()

    def test_foreign_a1_and_template_copy_rejected(self):
        self.f.a1 = self.f.write('04_reports/a1.json', ADAPTER.engineering_projection(
            dict(self.f.source, sha256='d' * 64), self.f.pins))
        self.f.binding['a1_qualification'] = self.f.a1
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'epoch_exact_a1'):
            self.validate()

    def test_template_same_bytes_new_ref_is_not_information(self):
        self.f.template = self.f.write('04_reports/new-template.json', BASE_G.raw(self.root / self.f.old_template['path']))
        self.f.update['new_template'] = self.f.binding['policy_template'] = self.f.config['policy_template'] = self.f.template
        self.f.config['pinned_inputs'] = list({self.f.config[k]['path']: self.f.config[k] for k in BASE_G.INTERFACES}.values())
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'epoch_genuine_template_delta'):
            self.validate()

    def test_owner_upper_expiry_and_physical_refs_reject(self):
        self.G.OWNER_REF = dict(self.f.owner, sha256='0' * 64)
        with self.assertRaises(ValueError):
            self.validate()
        self.G.OWNER_REF = self.f.owner
        self.f.revision['expires_at'] = (self.f.now + timedelta(days=1)).isoformat()
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'epoch_absolute_window'):
            self.validate()

    def test_history_missing_changed_foreign_intent_and_no_refund(self):
        ref = self.f.history[0]
        (self.root / ref['path']).unlink()
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.validate()

    def test_extra_intent_is_not_available_capacity(self):
        self.f.write(str(BASE_G.STATE / 'foreign/native-attempts/acceptor/launch-intent.json'),
                     dict(unit='qf-native-foreign'))
        with self.assertRaisesRegex(ValueError, 'epoch_monotonic_inventory'):
            self.validate()

    def test_three_ordered_reservations_and_no_paid_replay(self):
        self.f.custody()
        for name in BASE_G.ORDER:
            directory, intent, value = self.f.native(name)
            self.assertTrue(self.G.reserve(self.root, directory, intent, value, self.f.revision_ref))
            self.G.submission_window(self.root, directory, intent, value, self.f.revision_ref)
            self.assertFalse(self.G.reserve(self.root, directory, intent, value, self.f.revision_ref))
        self.assertEqual(len(self.validate()['inventory']), 5)

    def test_governance_cannot_skip_engineering_qualification(self):
        self.f.custody()
        directory, intent, value = self.f.native('governance')
        with self.assertRaisesRegex(ValueError, 'ordered_remaining_purpose'):
            self.G.reserve(self.root, directory, intent, value, self.f.revision_ref)
        self.assertFalse(intent.exists())

    def test_full_argv_env_override_and_wrong_target_reject(self):
        self.f.custody()
        directory, intent, value = self.f.native('qualification')
        invocation = BASE_G.decode(BASE_G.raw(intent.parent / 'invocation.json'))
        invocation['args'].insert(invocation['args'].index('/usr/bin/env') + 5, 'HERMES_YOLO=1')
        self.f.write(str(intent.parent.relative_to(self.root) / 'invocation.json'), invocation)
        with self.assertRaises(ValueError):
            self.G.reserve(self.root, directory, intent, value, self.f.revision_ref)

    def test_epoch_transport_none_and_mixed_markers_fail_before_native(self):
        self.f.custody()
        for transport in (None, 'literal_argv_v1'):
            config = dict(self.f.actual, native_query_transport=transport)
            self.f.write(str(self.f.directory.relative_to(self.root) / 'config.json'), config)
            with self.assertRaisesRegex(ValueError, 'epoch_no_transport_fallback'):
                self.J.selected_native(self.root, self.root / '04_reports/output/governance',
                    self.f.native_ref, 'fixture', 'fixture', 'fixture-gov', control_dir=self.f.directory)
        self.assertFalse(self.J.inline_mode(dict(self.f.actual, receiving_continuation={})))

    def test_proof_custody_tamper_and_observe_without_debit_reject(self):
        self.f.custody()
        with self.assertRaisesRegex(ValueError, 'epoch_observe_requires_debit'):
            self.G.epoch_window(self.root, self.f.directory, self.f.actual, self.f.proof, observe=True)
        bad = dict(self.f.proof, resource_grant=True)
        with self.assertRaises(ValueError):
            self.G.epoch_window(self.root, self.f.directory, self.f.actual, bad)

    def test_epoch_completion_duplicate_never_launches_or_requires_current11(self):
        self.f.custody()
        self.f.write(str(self.f.directory.relative_to(self.root) / 'completion.json'),
                     {'status': 'GOVERNANCE_WITHHELD'})
        self.f.write('09_configs/research_programs_v1.json', {'development_supply': {'enabled': False}})
        calls = []
        result = self.R.epoch_pending(self.root, self.f.actual, lambda *a, **k: calls.append(a))
        self.assertTrue(result['duplicate_suppressed'])
        self.assertEqual(calls, [])

    def test_epoch_partial_receiving_resumes_exact_proof_once(self):
        self.f.custody()
        (self.f.directory / 'launch-intent.json').unlink()
        before = BASE_G.raw(self.f.directory / 'provenance.json')
        calls = []
        def wrapper(*args, **kwargs):
            calls.append(args)
            return types.SimpleNamespace(returncode=0, stdout='', stderr='')
        result = self.R.epoch_pending(self.root, self.f.actual, wrapper)
        self.assertEqual(result['status'], 'SUBMITTED_NOT_COMPLETED')
        self.assertEqual(len(calls), 1)
        self.assertEqual(BASE_G.raw(self.f.directory / 'provenance.json'), before)

    def test_existing_governance_intent_never_resubmits_on_capture_failure(self):
        self.f.custody()
        for name in ('qualification', 'governance'):
            directory, intent, value = self.f.native(name)
            self.G.reserve(self.root, directory, intent, value, self.f.revision_ref)
        folder = self.root / self.f.config['reports'] / self.f.event['event_id'] / 'governance'
        self.f.write(str(folder.relative_to(self.root) / 'capture/a/b/receipt.json'), {'synthetic': True})
        self.J.reserve_native = lambda root, directory, intent, value: self.G.reserve(
            root, directory, intent, value, self.f.revision_ref)
        self.J.inline_capture = lambda *args, **kwargs: (_ for _ in ()).throw(ValueError('capture-failure'))
        before = BASE_G.raw(intent)
        with self.assertRaisesRegex(ValueError, 'capture-failure'):
            self.J.selected_native(self.root, folder, self.f.native_ref,
                (folder / 'request.txt').read_text(), value['authorization_ref'],
                self.f.purposes['governance']['run_id'], control_dir=directory)
        self.assertEqual(BASE_G.raw(intent), before)
        self.assertEqual(len(self.validate()['inventory']), 4)

    def test_actual_literal_capture_records_new_version_and_full_argv(self):
        self.f.custody()
        directory, intent, value = self.f.native('governance')
        invocation = BASE_G.decode(BASE_G.raw(intent.parent / 'invocation.json'))
        folder = self.root / self.f.config['reports'] / self.f.event['event_id'] / 'governance'
        request = (folder / 'request.txt').read_text()
        command = self.J.inline_command(invocation['args'], request)
        binding = {}
        for key in ('task_id', 'source_id', 'run_id', 'attempt_id', 'authorization_ref'):
            flag = '--' + key.replace('_', '-')
            binding[key] = invocation['args'][invocation['args'].index(flag) + 1]
        binding['run_key'] = self.J.capture_argv_sha({k: binding[k] for k in ('task_id', 'source_id', 'run_id')})
        base = folder / 'capture' / binding['run_key'] / self.R.sha(binding['attempt_id'].encode())
        def artifact(name, raw):
            ref = self.f.write(str((base / name).relative_to(self.root)), raw)
            return dict(file=name, sha256=ref['sha256'], bytes=len(BASE_G.raw(base / name)))
        session = 'synthetic-observed-fixture'
        result = dict(type='result', exit_code=0, session_id=session, text='FIXTURE_NOT_MODEL')
        result_bytes = BASE_G.encoded(result)
        stdout = b'synthetic prefix\n' + result_bytes
        execution = dict(native_exit_code=0, raw_complete=True, origin='observed_process',
                         reason='exited', error=None, wrapper_signal=None)
        artifact('execution.json', execution)
        manifest = artifact('manifest.json', dict(schema='native-run/v1', mode='run', binding=binding,
            expected_session_id=session, input=dict(bytes=0, sha256=self.R.sha(b''),
            argv_sha256=self.J.capture_argv_sha(command))))
        out = artifact('stdout.raw', stdout)
        err = artifact('stderr.raw', b'')
        summary = artifact('summary.json', dict(schema='native-run/v1', binding=binding,
            session_id=session, result_available=True, issues=[]))
        sliced = artifact('result.json', result_bytes)
        sliced['stdout_byte_range'] = [len(b'synthetic prefix\n'), len(stdout)]
        artifact('receipt.json', dict(schema='native-run/v1', authority='capture_only_not_acceptance',
            binding=binding, manifest_sha256=manifest['sha256'], execution=execution,
            raw={'stdout': dict(out, issues=[]), 'stderr': dict(err, issues=[])},
            summary=summary, session_id=session, result_available=True, result_slice=sliced))
        _, got, proof = self.J.inline_capture(self.root, folder, invocation, transport=self.G.EPOCH_TRANSPORT)
        self.assertEqual(got, result)
        self.assertEqual(proof['query_transport'], self.G.EPOCH_TRANSPORT)
        self.assertEqual(proof['argv_sha256'], self.J.capture_argv_sha(command))
        receipt = BASE_G.decode(BASE_G.raw(base / 'receipt.json'))
        receipt['binding']['authorization_ref'] = 'foreign-target'
        artifact('receipt.json', receipt)
        with self.assertRaisesRegex(ValueError, 'inline_receipt_provenance'):
            self.J.inline_capture(self.root, folder, invocation, transport=self.G.EPOCH_TRANSPORT)

    def test_default_helpers_are_inert(self):
        for name in ('freeze_receiver34_r2.py', 'deploy_receiver34_r2.py', 'qualify_receiver34_r2.py',
                     'consume_receiver34_r2.py', 'observe_receiver34_r2.py'):
            module = load(CANDIDATE / name, 'inert_' + name)
            if name == 'freeze_receiver34_r2.py':
                self.assertTrue(hasattr(module, 'prepare_epoch'))
            else:
                module.main()

    def test_legacy_continuation_functions_unchanged_ast(self):
        paths = ((R34 / 'relay-continuation-r37/research_settlement_relay_r37.py',
                  CANDIDATE / 'research_settlement_relay_r37.py',
                  ('receiving_authority', 'continuation_context', 'continuation_pending', 'settled_evidence',
                   'recover_wrapper', 'wrapper_argv')),
                 (R34 / 'runner-fresh-process-r36/research_settlement_runner_r36.py',
                  CANDIDATE / 'research_settlement_runner_r36.py', ('native', 'recover_native', 'inline_command',
                  'source_continuation_context', 'receiving_continuation_main')))
        for old, new, names in paths:
            trees = [ast.parse(p.read_bytes()) for p in (old, new)]
            for name in names:
                nodes = [next(n for n in t.body if isinstance(n, ast.FunctionDef) and n.name == name) for t in trees]
                self.assertEqual(ast.dump(nodes[0]), ast.dump(nodes[1]), name)

    def test_cross_pins_match_candidate_bytes(self):
        relay = load(CANDIDATE / 'research_settlement_relay_r37.py', 'literal_pins_relay')
        runner = load(CANDIDATE / 'research_settlement_runner_r36.py', 'literal_pins_runner')
        self.assertEqual(relay.EPOCH_GUARD_SHA,
                         hashlib.sha256((CANDIDATE / 'bounded_receiver_resource34_r2.py').read_bytes()).hexdigest())
        self.assertEqual(runner.R37_SHA256,
                         hashlib.sha256((CANDIDATE / 'research_settlement_relay_r37.py').read_bytes()).hexdigest())
        self.assertEqual(BASE_G.MAIN_PREPARE_SHA,
                         hashlib.sha256((CANDIDATE / 'freeze_receiver34_r2.py').read_bytes()).hexdigest())

    def old_receiver(self):
        mirror = R34 / 'grammar-propagation-r4/deployment/review/receiver-config-before.json'
        body = mirror.read_bytes()
        self.assertIn('receiving_continuation', BASE_G.decode(body))
        self.f.write(str(self.R.CONFIG), body)
        return body

    def test_retained_real_old_config_counterexample_and_new_current_selector(self):
        body = self.old_receiver()
        reads = []
        original_raw = self.R.raw
        def read(path, *args):
            reads.append(str(path.relative_to(self.root)))
            return original_raw(path, *args)
        self.R.raw = read
        self.R.receiving_authority = lambda *args: (_ for _ in ()).throw(ValueError('OLD_R2_UNAVAILABLE_BOUNDARY'))
        with self.assertRaisesRegex(ValueError, 'OLD_R2_UNAVAILABLE_BOUNDARY'):
            self.R.legacy_event(self.root)
        self.assertNotIn('09_configs/research_programs_v1.json', reads)
        reads.clear()
        self.assertEqual(self.R.epoch_current_event(self.root, self.f.policy), self.f.event)
        self.assertNotIn(str(self.R.CONFIG), reads)
        self.assertIn('09_configs/research_programs_v1.json', reads)
        self.assertEqual((self.root / self.R.CONFIG).read_bytes(), body)

    def test_old_config_new_selector_unsettled_active_disabled_and_changed_policy(self):
        self.old_receiver()
        self.f.write('14_ledgers/research_program_state.json', {'programs': [{'status': 'RUNNING'}]})
        self.assertIsNone(self.R.epoch_current_event(self.root, self.f.policy))
        self.f.write('14_ledgers/research_program_state.json', {'programs': []})
        self.f.write('14_ledgers/research_development_supply_state.json',
                     {'policy_id': 'synthetic11', 'status': 'WAIT_MODEL'})
        self.assertIsNone(self.R.epoch_current_event(self.root, self.f.policy))
        self.f.write('14_ledgers/research_development_supply_state.json',
                     {'policy_id': 'synthetic11', 'status': 'WAIT_BOUNDED_ALLOCATION_REVIEW'})
        self.f.write('09_configs/research_programs_v1.json', {'development_supply': {'enabled': False}})
        self.assertIsNone(self.R.epoch_current_event(self.root, self.f.policy))
        self.f.write('09_configs/research_programs_v1.json',
                     {'development_supply': dict(self.f.policy, sha256='d' * 64, enabled=True)})
        with self.assertRaisesRegex(ValueError, 'epoch_current_policy_changed'):
            self.R.epoch_current_event(self.root, self.f.policy)

    def test_old_config_new_selector_pending_missing_and_round_budget(self):
        self.old_receiver()
        self.f.write(str((self.f.dirs[1] / 'decision.json').relative_to(self.root)), {'status': 'IN_FLIGHT'})
        with self.assertRaisesRegex(ValueError, 'nonterminal_proposal'):
            self.R.epoch_current_event(self.root, self.f.policy)
        (self.f.dirs[1] / 'decision.json').unlink()
        self.assertIsNone(self.R.epoch_current_event(self.root, self.f.policy))
        shutil.rmtree(self.f.dirs[1])
        with self.assertRaisesRegex(ValueError, 'not_settled'):
            self.R.epoch_current_event(self.root, self.f.policy)

    def test_old_config_published_program_must_have_original_terminal_runtime(self):
        self.old_receiver()
        program = self.f.write('11_packages/programs/synthetic.json', {'synthetic': True})
        self.f.write(str((self.f.dirs[1] / 'decision.json').relative_to(self.root)),
                     {'status': 'PROGRAM_PUBLISHED', 'program': {'program': program}})
        calls = []
        def runtime(root, ref):
            calls.append(ref)
            return 'RUNNING'
        self.R.program_status = runtime
        with self.assertRaisesRegex(ValueError, 'published_program_terminal_binding'):
            self.R.epoch_current_event(self.root, self.f.policy)
        self.assertEqual(calls, [program])

    def test_old_config_current_decision_change_rejected_by_live_window(self):
        self.f.custody()
        self.old_receiver()
        self.f.write(str((self.f.dirs[1] / 'decision.json').relative_to(self.root)), {'status': 'PROPOSAL_REJECTED'})
        changed = self.R.epoch_current_event(self.root, self.f.policy)
        self.assertEqual(changed['event_id'], self.f.event['event_id'])
        self.assertNotEqual(changed['decisions'], self.f.event['decisions'])
        # The exact frozen decision hash fails before live event comparison.
        with self.assertRaisesRegex(ValueError, 'reference_hash'):
            self.G.epoch_window(self.root, self.f.directory, self.f.actual, self.f.proof)

    def test_foreign_fourth_event_is_not_admitted_by_main_four_event_cap(self):
        self.f.custody()
        (self.f.directory / 'received.json').unlink()
        self.f.write(str(BASE_G.STATE / ('f' * 64) / 'received.json'),
                     {'event_id': 'f' * 64, 'economic_allocation': False})
        with self.assertRaisesRegex(ValueError, 'epoch_event_upper'):
            self.G.epoch_window(self.root, self.f.directory, self.f.actual, self.f.proof)

    def prepare_fixture(self):
        helper = load(self.root / self.f.prefix / 'freeze_receiver34_r2.py', 'actual_prepare_r7')
        helper.ROOT, helper.HERE, helper.STATE = self.root, self.root / self.f.prefix, self.root / BASE_G.STATE
        actual_module = helper.module
        helper.module = lambda path, pin=None: self.G if path == helper.HERE / 'bounded_receiver_resource34_r2.py' else actual_module(path, pin)
        # Discard only disposable preconstructed fixture artifacts, never actual
        # history or candidate recovery. Run the real immutable preparation next.
        (self.root / self.f.revision_ref['path']).unlink()
        (self.root / self.f.revision['main_selected_upper']['path']).unlink()
        preimage = BASE_G.raw(self.root / self.f.inputs['receiver_config_preimage']['path'])
        self.f.write(str(self.R.CONFIG), preimage)
        result = helper.prepare_epoch(self.f.main_input)
        self.assertEqual(result['status'], 'FROZEN_NOT_QUALIFIED_NOT_DEPLOYED')
        context = self.G.validate(self.root, result['resource'])
        actual = self.G.actual_config(context, result['resource'])
        return helper, result, context, actual

    def qualification_fixture(self):
        helper, result, context, actual = self.prepare_fixture()
        qualifier = load(helper.HERE / 'qualify_receiver34_r2.py', 'actual_qualifier_r7')
        qualifier.ROOT, qualifier.HERE = self.root, helper.HERE
        original_load = qualifier.load
        qualifier.load = lambda path, name: self.G if path == helper.HERE / 'bounded_receiver_resource34_r2.py' else original_load(path, name)
        path = self.root / result['proposed_config']['path']
        return qualifier, path, result['proposed_config']['sha256'], context, actual

    def test_actual_preparation_main_record_acyclic_and_no_active_mutation(self):
        preimage = BASE_G.raw(self.root / self.f.inputs['receiver_config_preimage']['path'])
        _, result, context, actual = self.prepare_fixture()
        self.assertEqual(BASE_G.raw(self.root / self.R.CONFIG), preimage)
        record = context['selected_upper']
        self.assertEqual(record['max_events'], 4)
        self.assertEqual(record['limits']['global_total'], len(self.f.history) + 3)
        self.assertEqual(record['upper_config'], self.f.upper)
        self.assertEqual(record['expires_at'], self.f.expires)
        self.assertEqual(actual['authorization']['parallel'], 1)
        self.assertEqual(actual['authorization']['automatic_paid_retries'], 0)
        files = {row['path'] for row in context['manifest']['files']}
        self.assertNotIn(result['manifest']['path'], files)
        self.assertNotIn(result['resource']['path'], files)
        self.assertNotIn('manifest', record)
        self.assertNotIn('signature', record)
        self.assertEqual(record['main_input'], self.f.main_input)

    def test_prequalification_missing_main_record_fails_closed(self):
        (self.root / self.f.revision['main_selected_upper']['path']).unlink()
        with self.assertRaises(ValueError):
            self.validate()

    def test_selected_max_events_not_default_inferred_or_owner_literal(self):
        for value in (2, 3, 5, True, None):
            inputs = dict(self.f.inputs, selected_max_events=value)
            with self.assertRaisesRegex(ValueError, 'main_explicit_four_events'):
                self.G.main_upper_body(inputs, self.f.main_input, self.f.guard_ref,
                    self.f.ref(self.root / BASE_G.MAIN_PREPARE_PATH))
        inputs = dict(self.f.inputs)
        inputs.pop('selected_max_events')
        with self.assertRaises(ValueError):
            self.G.main_upper_body(inputs, self.f.main_input, self.f.guard_ref, {})
        with self.assertRaises(ValueError):
            self.G.main_upper_body(dict(self.f.inputs, hermes_accepted=True), self.f.main_input, self.f.guard_ref, {})

    def test_all_three_receipts_retained_missing_changed_duplicated_and_omitted_reject(self):
        path = self.root / self.f.receipts[0]['path']
        body = path.read_bytes()
        path.unlink()
        with self.assertRaises(ValueError):
            self.validate()
        path.write_bytes(body + b' ')
        with self.assertRaises(ValueError):
            self.validate()
        path.write_bytes(body)
        for rows in (self.f.receipts[:2], [self.f.receipts[0]] * 3):
            self.f.receipts_ref = self.f.write('04_reports/all-three-old-receipts.json', rows)
            self.f.rebuild()
            with self.assertRaises(ValueError):
                self.validate()

    def test_fourth_exact_event_and_duplicate_keep_same_history_and_allowance(self):
        original = [BASE_G.raw(self.root / ref['path']) for ref in self.f.receipts]
        self.f.custody()
        for _ in range(2):
            context = self.G.epoch_window(self.root, self.f.directory, self.f.actual, self.f.proof)
            self.assertEqual(context['selected_upper']['max_events'], 4)
            self.assertEqual(len(list((self.root / BASE_G.STATE).glob('*/received.json'))), 4)
        self.assertEqual(original, [BASE_G.raw(self.root / ref['path']) for ref in self.f.receipts])

    def test_fifth_event_rejected_no_receipt_reset(self):
        self.f.custody()
        self.f.write(str(BASE_G.STATE / ('f' * 64) / 'received.json'),
                     {'event_id': 'f' * 64, 'economic_allocation': False})
        with self.assertRaisesRegex(ValueError, 'epoch_event_upper'):
            self.validate()
        self.assertEqual(len(list((self.root / BASE_G.STATE).glob('*/received.json'))), 5)

    def test_same_expiry_and_prepared_runtime_identity_are_mandatory(self):
        path = self.root / BASE_G.MAIN_PREPARE_PATH
        body = path.read_bytes()
        path.write_bytes(body + b'\n')
        with self.assertRaisesRegex(ValueError, 'reference_hash'):
            self.validate()
        path.write_bytes(body)
        self.f.config['expires_at'] = (self.f.now + timedelta(hours=1)).isoformat()
        self.f.revision['expires_at'] = self.f.config['expires_at']
        self.f.rebuild()
        with self.assertRaisesRegex(ValueError, 'epoch_absolute_window'):
            self.validate()

    def test_unaccepted_candidate_can_preflight_only_engineering_no_migration_pointer(self):
        qualifier, path, pin, _, _ = self.qualification_fixture()
        self.G.actor = lambda *args: (_ for _ in ()).throw(ValueError('NO_HERMES_ACCEPTANCE'))
        qualifier.main(True, path, pin)
        self.assertFalse((self.root / self.G.purpose_intent(self.f.purposes['qualification'])).exists())
        tree = ast.parse((CANDIDATE / 'qualify_receiver34_r2.py').read_bytes())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'epoch_qualification')
        attributes = [n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)]
        self.assertNotIn('retained_after_migration', attributes)
        self.assertNotIn('actor', attributes)
        self.assertIn('native', attributes)
        self.assertIn('reserve', attributes)

    def test_actual_engineering_native_blocked_submission_keeps_debit_no_retry(self):
        qualifier, path, pin, context, _ = self.qualification_fixture()
        self.G.actor = lambda *args: (_ for _ in ()).throw(ValueError('NO_HERMES_ACCEPTANCE'))
        with patch.object(subprocess, 'run', side_effect=AssertionError('DENIED_NATIVE_SUBMISSION')) as denied:
            qualifier.main(False, path, pin)
            intent = self.root / self.G.purpose_intent(context['purposes']['qualification'])
            self.assertTrue(intent.exists())
            self.assertEqual(denied.call_count, 1)
            self.assertEqual(len(OLD.inventory(self.root)), len(self.f.history) + 1)
            with self.assertRaisesRegex(ValueError, 'one_qualification_no_paid_retry'):
                qualifier.main(False, path, pin)
            self.assertEqual(denied.call_count, 1)
        outcome = BASE_G.decode(BASE_G.raw(path.parent / 'qualification-native-outcome.json'))
        self.assertEqual(outcome['status'], 'NATIVE_FAILURE_PRESERVED')
        self.assertFalse(outcome['automatic_paid_retry'])

    def test_main_record_is_not_operational_acceptance(self):
        self.G.actor = lambda *args: (_ for _ in ()).throw(ValueError('NO_HERMES_ACCEPTANCE'))
        self.validate()
        with self.assertRaisesRegex(ValueError, 'NO_HERMES_ACCEPTANCE'):
            self.R.epoch_pending(self.root, self.f.actual, subprocess.run)

    def test_native_and_legacy_qualifier_bodies_remain_frozen(self):
        for file, names in (('research_settlement_runner_r36.py', ('native', 'recover_native')),
                            ('qualify_receiver34_r2.py', ('legacy_main',))):
            trees = [ast.parse(p.read_bytes()) for p in
                (HERE.parent / 'future-receiver-r6/candidate' / file, CANDIDATE / file)]
            for name in names:
                nodes = [next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name) for tree in trees]
                self.assertEqual(ast.dump(nodes[0]), ast.dump(nodes[1]))

    def test_fresh_n_is_explicit_current_inventory_not_historic_58_or_60(self):
        ref = self.f.write(str(BASE_G.STATE / 'later-history/native-attempts/acceptor/launch-intent.json'),
                           dict(unit='qf-native-later', at=self.f.created,
                                status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY', authorization_ref='historic'))
        self.f.history.append(ref)
        self.f.history_ref = self.f.write('04_reports/history.json', self.f.history)
        self.f.revision['historical_intents'] = self.f.history_ref
        self.f.revision['limits'] = dict(historical_debits=3, additional_calls=3,
                                         global_total=6, parallel=1, paid_retries=0)
        self.f.config['authorization']['native_max_calls'] = 6
        self.f.rebuild()
        context = self.validate()
        self.assertEqual(len(context['inventory']), 3)
        self.assertEqual(context['selected_upper']['limits']['global_total'], 6)

    def test_qualification_request_substitution_rejected_before_debit(self):
        directory, intent, value = self.f.native('qualification')
        folder = self.root / self.f.config['reports'] / 'receiver-qualification'
        # Full argv/request hash is internally consistent but differs from Main.
        request = b'FOREIGN ENGINEERING REQUEST'
        self.f.write(str((folder / 'request.txt').relative_to(self.root)), request)
        a = BASE_G.decode(BASE_G.raw(intent.parent / 'invocation.json'))
        a['request_sha256'] = hashlib.sha256(request).hexdigest()
        self.f.write(str((intent.parent / 'invocation.json').relative_to(self.root)), a)
        self.f.write(str((folder / 'invocation.json').relative_to(self.root)), a)
        with self.assertRaisesRegex(ValueError, 'qualification_frozen_main_request'):
            self.G.reserve(self.root, directory, intent, value, self.f.revision_ref)
        self.assertFalse(intent.exists())

    def test_protected_main_record_permissions_required(self):
        record = self.root / self.f.revision['main_selected_upper']['path']
        record.chmod(0o644)
        with self.assertRaisesRegex(ValueError, 'main_upper_record_scope'):
            self.validate()
        record.chmod(0o600)
        record.parent.chmod(0o755)
        with self.assertRaisesRegex(ValueError, 'main_upper_record_scope'):
            self.validate()

    def test_qualification_after_pointer_change_cannot_spend_reserved_scope(self):
        qualifier, path, pin, context, _ = self.qualification_fixture()
        self.f.write('09_configs/research_programs_v1.json', {'development_supply': {'enabled': False}})
        with self.assertRaisesRegex(ValueError, 'qualification_current_settled_event'):
            qualifier.main(True, path, pin)
        self.assertFalse((self.root / self.G.purpose_intent(context['purposes']['qualification'])).exists())

    def test_legacy_event_and_reconcile_exactly_preserved_from_frozen_r5(self):
        old = ast.parse((HERE.parent / 'future-receiver-r5/candidate/research_settlement_relay_r37.py').read_bytes())
        new = ast.parse((CANDIDATE / 'research_settlement_relay_r37.py').read_bytes())
        for name in ('legacy_event', 'legacy_reconcile'):
            nodes = [next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
                     for tree in (old, new)]
            self.assertEqual(ast.dump(nodes[0]), ast.dump(nodes[1]))
        # Every new-epoch caller bypasses only the old config dispatch, retaining
        # legacy_event for actual legacy calls; no epoch None/old-event fallback.
        freeze = ast.parse((CANDIDATE / 'freeze_receiver34_r2.py').read_bytes())
        guard = ast.parse((CANDIDATE / 'bounded_receiver_resource34_r2.py').read_bytes())
        for tree, names in ((freeze, ('prepare_epoch',)), (guard, ('epoch_window',)),
                            (new, ('epoch_pending', 'epoch_context'))):
            for name in names:
                fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
                attrs = [n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)]
                calls = [n.id for n in ast.walk(fn) if isinstance(n, ast.Name)]
                self.assertNotIn('legacy_event', attrs + calls)
                self.assertIn('epoch_current_event', attrs + calls)


if __name__ == '__main__':
    unittest.main(verbosity=2)
