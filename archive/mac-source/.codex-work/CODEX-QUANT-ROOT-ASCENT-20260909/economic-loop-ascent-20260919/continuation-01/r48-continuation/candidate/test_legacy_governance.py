"""Builder adversarial tests; no production/runtime/model adapters are imported."""
import copy
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import uuid


HERE = Path(__file__).resolve().parent
N = HERE.parents[1] / 'resume-governance-r9'
FRESH = N / 'fresh/20260920T041628901830Z/10_scripts'
RUN = HERE / 'runs' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + uuid.uuid4().hex[:6])
RUN.mkdir(parents=True)
ALLOWED = HERE.resolve()
DENIED = []


def audit(event, args):
    if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.fork'}:
        DENIED.append(event)
        raise PermissionError('test boundary:' + event)
    paths = []
    if event == 'open':
        name, mode, flags = args
        if isinstance(name, (str, bytes, os.PathLike)):
            p = Path(os.fsdecode(name)).resolve()
            if str(p).startswith('/opt/quant-fabric') or p.name.startswith('.env'):
                raise PermissionError('production/credential read forbidden')
            if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
                paths = [p]
    elif event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.chmod', 'os.chown', 'os.truncate'}:
        if isinstance(args[0], (str, bytes, os.PathLike)):
            # TemporaryDirectory cleanup may use relative names plus a dir fd.
            if len(args) > 1 and isinstance(args[-1], int) and args[-1] not in (-1, 0) and not Path(os.fsdecode(args[0])).is_absolute():
                return
            paths = [Path(os.fsdecode(args[0])).resolve()]
    elif event in {'os.rename', 'os.link', 'os.symlink'}:
        paths = [Path(os.fsdecode(x)).resolve() for x in args[:2]]
    if any(not p.is_relative_to(ALLOWED) for p in paths):
        DENIED.append(event)
        raise PermissionError('write outside Builder test directory:' + event)


sys.addaudithook(audit)
sys.dont_write_bytecode = True
os.environ['QF_ROOT'] = str(HERE / 'unused-default-root')
SOURCES = []


def source_module(name, path):
    raw = path.read_bytes()
    identity = hashlib.sha256(raw).hexdigest()
    snapshot = RUN / (name + '.py')
    snapshot.write_bytes(raw)
    SOURCES.append({'module': name, 'source': str(path), 'snapshot': str(snapshot), 'sha256': identity})
    mod = types.ModuleType(name)
    mod.__file__ = str(snapshot)
    sys.modules[name] = mod
    exec(compile(raw, str(snapshot), 'exec'), mod.__dict__)
    return mod


C = source_module('research_development_supply_contract', N / 'candidate/research_development_supply_contract.py')
S = source_module('research_development_supply', N / 'candidate/research_development_supply.py')
M = source_module('research_development_material_reopen', FRESH / 'research_development_material_reopen.py')
G = source_module('research_development_governance', HERE / 'research_development_governance.py')
RUNTIME = types.ModuleType('research_program_controller')
RUNTIME.program_runtime = lambda *a, **k: (_ for _ in ()).throw(AssertionError('unbound stub'))
sys.modules['research_program_controller'] = RUNTIME
NOW = C.timestamp('2026-09-20T12:00:00Z')
EXPIRY = '2026-09-22T12:00:00Z'


class Fixture:
    def __init__(self, root):
        self.root = root.resolve()
        self.status = 'PROGRAM_COMPLETE'
        self.runtime_calls = 0
        self.resolve_calls = 0
        self.owner = self.put('authority/owner.txt', b'SYNTHETIC bounded Owner source; NOT AUTHORITY\n')
        self.native = {
            'role': 'OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR', 'owner_source_hash': self.owner['sha256'],
            'decision': {'verdict': 'KEEP', 'successor': {
                'max_new_proposals': 6, 'max_new_economic_runs': 3, 'total_cap_worker_seconds': 7200,
                'max_model_seconds_per_proposal': 300, 'max_task_seconds_per_economic_run': 1800,
                'concurrency': 1, 'expires_at': EXPIRY,
                'child_allocations': {'max_children': 3, 'max_proposals_per_child': 2, 'max_economic_runs_per_child': 1}}}}
        self.native_ref = self.put('authority/native.json', self.native)
        self.template = self.put('fixture/template.json', {'model_observations': []})
        self.base = {
            'schema_version': C.SCHEMA, 'enabled': True, 'policy_id': 'fixture-base',
            'not_before': '2026-09-19T12:00:00Z', 'expires_at': EXPIRY, 'sample_class': C.SAMPLE,
            'research_only': True, 'no_real_funds': True, 'no_automatic_promotion': True,
            'no_automatic_economic_retry': True, 'mission_source': self.owner, 'sop_source': self.owner,
            'template': self.template, 'review_consumer': 'SYNTHETIC_EXISTING_GOVERNANCE',
            'asset': 'BTC/USDT:USDT', 'worker_version': '1.1.23.130',
            'canonical_floor': 1,
            'budget': {'max_proposals': 6, 'max_economic_executions': 4, 'max_model_seconds': 300,
                       'max_task_seconds': 1800, 'max_concurrent_executions': 1},
            'resource_bound': {'maximum_reserved_worker_seconds': 9000},
        }
        completion = {'contract': 'qf_structured_completion_v130', 'reasoning_effort': 'none',
                      'response_format': 'json_object', 'thinking': 'disabled'}
        self.base['research_profile'] = {
            'completion_policy': completion,
            'completion_policy_sha256': C.sha(json.dumps(completion, separators=(',', ':')).encode()),
            'route_selection_basis': 'CURRENT_REGISTERED_DEFAULT_FROZEN_PER_RUN',
            'policy': {'contract': 'qf_research_only_profile_v122', 'max_requests': 1, 'max_tokens': 8192,
                       'max_output_bytes': 131072, 'timeout_seconds': 240, 'tools': [], 'retries': 0}}
        self.base['research_profile']['guard_sha256'] = 'a' * 64
        self.base['research_profile']['pins_sha256'] = 'b' * 64
        self.manifest = {'worker_version': 'V1.1.23.130', 'source_hash': 'c'*64,
                         'package_hash': 'd'*64, 'zip_sha256': 'd'*64,
                         'files': [{'path': 'local_worker_client.py', 'sha256': 'c'*64},
                                   {'path': 'qf_research_profile_guard.mjs', 'sha256': 'a'*64},
                                   {'path': 'qf_research_profile_pins.json', 'sha256': 'b'*64}]}
        self.put(G.WORKER_MANIFEST, self.manifest)
        self.base['worker_identity'] = G.manifest_worker_identity(self.manifest)
        self.base_ref = self.put('11_packages/research_supply/fixture-base/policy.json', self.base)
        self.value = {
            'schema_version': G.SCHEMA, 'delegation_id': 'fixture-delegation', 'owner_source': self.owner,
            'governance_decision': self.native_ref, 'base_policy': self.base_ref,
            'caps': {'max_proposals': 6, 'max_economic_runs': 3, 'max_worker_seconds': 7200},
            'child_caps': {'max_proposals': 2, 'max_economic_runs': 1}, 'max_children': 3,
            'expires_at': EXPIRY, 'no_refund': True, 'no_refill': True,
            'old_charges': {'proposals': 6, 'economic_runs': 0, 'worker_seconds': 1800},
            'history_policies': [self.base_ref], 'material_descriptor': self.template,
        }
        self.ref = self.put('authority/envelope.json', self.value)
        contract = self.put('fixture/strategy.json', {'economic_mechanism': 'synthetic', 'fresh_reason': 'fixture'})
        params = self.put('fixture/params.json', {'params': {'parent_lineage': 'synthetic-parent'}})
        self.program = self.put('fixture/program.json', {'program_id': 'fixture-program', 'trials': [
            {'trial_id': 'synthetic-trial', 'strategy_contract_path': contract['path'],
             'strategy_contract_sha256': contract['sha256'], 'task_payload_path': params['path'],
             'task_payload_sha256': params['sha256']}]})
        self.registry = {'development_governance': {'enabled': True, **self.ref},
                         'development_supply': {'enabled': True, **self.base_ref},
                         'programs': [{'enabled': True, **self.program}], 'foreign_owner': {'preserve': 1}}
        self.save_registry()
        self.exhaust()

    def put(self, name, value):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(value if isinstance(value, bytes) else C.encoded(value))
        return G.ref_at(self.root, p)

    def save_registry(self):
        self.put(str(S.REGISTRY), self.registry)

    def reload_registry(self):
        self.registry = S.load(self.root / S.REGISTRY)
        return self.registry

    def update_envelope(self):
        self.ref = self.put('authority/envelope.json', self.value)
        self.registry['development_governance'] = {'enabled': True, **self.ref}
        self.save_registry()

    def row(self, policy, seq, status='PROPOSAL_REJECTED', **fields):
        directory = S.round_root(self.root, policy) / f'{seq:03d}'
        request = {'sequence': seq, 'policy_sha256': C.digest(policy),
                   'task': {'task_id': policy['policy_id'] + '-idea-' + f'{seq:02d}'},
                   'budget_reservation': 'counts_even_if_never_executed'}
        self.put(str(directory.relative_to(self.root) / 'request.json'), request)
        if status is not None:
            d = {'status': status, 'reason': 'SYNTHETIC rejection', 'reopen_if': ['material'], **fields}
            self.put(str(directory.relative_to(self.root) / 'decision.json'), d)
        return directory

    def exhaust(self, policy=None, status='PROPOSAL_REJECTED'):
        policy = policy or self.base
        for seq in range(1, policy['budget']['max_proposals'] + 1):
            self.row(policy, seq, status)

    def selected(self):
        ref = self.reload_registry()['development_supply']
        return S.load(S.checked(self.root, ref))

    def runtime(self, program, root):
        assert root == self.root
        self.runtime_calls += 1
        return {'status': self.status}, {'synthetic-trial': {
            'sha256': 'e'*64, 'development_interpretation': {'classification': C.SAMPLE,
            'cashflow': {'count': 1, 'totals': {'net_after_slippage': '-12.5', 'fees': '0.5'}}}}}

    def resolve(self, root, policy, ref):
        assert root == self.root
        self.resolve_calls += 1
        return {'context': {'projection_reference': self.template, 'authority_reference': self.owner,
                            'material_fingerprint': 'a' * 64},
                'projection': {'sample_class': C.SAMPLE, 'synthetic_fixture': True}}

    def child(self, i=1):
        history = list(self.value['history_policies'])
        for j in range(1, i):
            history.append(G.ref_at(self.root, G.child_path(self.root, self.value, j)))
        return G.make_child(self.value, self.base, self.ref, i, history)

    def advance(self, now=NOW):
        with S.lock(self.root / '14_ledgers/.research_development_supply.lock'):
            return G.maybe_advance(self.root, now)

    def inventory(self):
        return {str(p.relative_to(self.root)): C.sha(p.read_bytes()) for p in self.root.rglob('*') if p.is_file()}


class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=RUN, prefix='fixture-')
        self.addCleanup(self.temp.cleanup)
        self.f = Fixture(Path(self.temp.name))
        self.rp = patch.object(RUNTIME, 'program_runtime', self.f.runtime)
        self.mp = patch.object(M, 'resolve', self.f.resolve)
        self.rp.start(); self.mp.start()
        self.addCleanup(self.rp.stop); self.addCleanup(self.mp.stop)

    def assert_no_child(self):
        self.assertEqual(self.f.selected(), self.f.base)
        self.assertFalse(G.child_path(self.f.root, self.f.value, 1).exists())

    def test_exact_finite_keep_and_reservations(self):
        G.envelope(self.f.root, self.f.ref, NOW)
        child = self.f.child()
        self.assertEqual(child['budget']['max_proposals'], 2)
        self.assertEqual(child['budget']['max_economic_executions'], 1)
        self.assertEqual(child['resource_bound']['maximum_reserved_worker_seconds'], 2400)
        self.assertEqual(3 * 2400, self.f.value['caps']['max_worker_seconds'])

    def test_oversized_and_noninteger_caps_rejected(self):
        for key, bads in [('max_proposals', [7, True, 0, -1, 6.0]),
                          ('max_economic_runs', [4, True, 0, 3.0]),
                          ('max_worker_seconds', [7201, True, 0, 7200.0])]:
            original = self.f.value['caps'][key]
            for bad in bads:
                with self.subTest(key=key, bad=bad):
                    self.f.value['caps'][key] = bad; self.f.update_envelope()
                    with self.assertRaises(ValueError): G.envelope(self.f.root, self.f.ref, NOW)
            self.f.value['caps'][key] = original

    def test_child_caps_and_aggregate_overcommit_rejected(self):
        for key, value in [('max_proposals', 3), ('max_economic_runs', 2), ('max_proposals', True)]:
            old = self.f.value['child_caps'][key]
            self.f.value['child_caps'][key] = value; self.f.update_envelope()
            with self.assertRaises(ValueError): G.envelope(self.f.root, self.f.ref, NOW)
            self.f.value['child_caps'][key] = old
        self.f.value['max_children'] = 4; self.f.update_envelope()
        with self.assertRaises(ValueError): G.envelope(self.f.root, self.f.ref, NOW)

    def test_expiry_and_not_before_rejected_without_publication(self):
        self.f.exhaust()
        for at in [C.timestamp(EXPIRY), C.timestamp('2026-09-23T00:00:00Z'), C.timestamp('2026-09-18T00:00:00Z')]:
            with self.subTest(at=at), self.assertRaises(ValueError): self.f.advance(at)
        self.assert_no_child()

    def test_expiry_extension_and_refund_refill_rejected(self):
        self.f.value['expires_at'] = '2026-09-23T12:00:00Z'; self.f.update_envelope()
        with self.assertRaises(ValueError): G.envelope(self.f.root, self.f.ref, NOW)
        self.f.value['expires_at'] = EXPIRY
        for key in ['no_refund', 'no_refill']:
            self.f.value[key] = False; self.f.update_envelope()
            with self.assertRaises(ValueError): G.envelope(self.f.root, self.f.ref, NOW)
            self.f.value[key] = True

    def test_wrong_native_role_verdict_and_owner_hash_rejected(self):
        for where, key, bad in [('root', 'role', 'ACCEPTOR'), ('root', 'owner_source_hash', 'f'*64),
                                ('decision', 'verdict', 'REJECT')]:
            target = self.f.native if where == 'root' else self.f.native['decision']
            old = target[key]; target[key] = bad
            self.f.value['governance_decision'] = self.f.put('authority/native.json', self.f.native)
            self.f.update_envelope()
            with self.assertRaises(ValueError): G.envelope(self.f.root, self.f.ref, NOW)
            target[key] = old

    def test_revoked_gate_does_not_advance(self):
        self.f.exhaust(); self.f.registry['development_governance']['enabled'] = False; self.f.save_registry()
        self.f.advance(); self.assert_no_child()
        self.assertEqual(self.f.runtime_calls, 0)

    def test_context_admission_revoked_but_settlement_reconstruction_allowed(self):
        child = self.f.child()
        context = G.bind_context(self.f.root, child, {'previous_proposals': []})
        registry = copy.deepcopy(self.f.registry); registry['development_governance']['enabled'] = False
        with self.assertRaisesRegex(ValueError, 'revoked'):
            G.validate_context(self.f.root, child, {'context': context}, registry)
        G.validate_context(self.f.root, child, {'context': context}, registry, for_admission=False)

    def test_inflight_and_failed_programs_never_advance(self):
        self.f.exhaust()
        for status in ['READY', 'WAIT_IN_FLIGHT', 'IN_FLIGHT', 'RUNNING', 'WAIT_RESULT_CUSTODY',
                       'WAIT_RESULT_CUSTODY_OR_REPAIR', 'EXECUTION_FAILURE', 'PROGRAM_FAILED',
                       'WAIT_SAME_CONTRACT_REPAIR', 'UNKNOWN']:
            with self.subTest(status=status):
                self.f.status = status; self.f.advance(); self.assert_no_child()

    def test_unresolved_reserved_request_blocks_without_refund(self):
        for seq in range(1, 6): self.f.row(self.f.base, seq)
        directory = self.f.row(self.f.base, 6, None)
        (directory / 'decision.json').unlink()
        before = (directory / 'request.json').read_bytes()
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, 'unresolved_old_reservation'): self.f.advance()
        self.assert_no_child()
        self.assertEqual(len(S.rounds_at(self.f.root, self.f.base)), 6)
        self.assertEqual((directory / 'request.json').read_bytes(), before)

    def test_abstention_and_failure_below_cap_wait(self):
        self.f.advance(); child = self.f.selected()
        self.f.row(child, 1, 'HONEST_ABSTAIN'); self.f.advance()
        self.assertEqual(self.f.selected(), child)
        self.f.row(child, 1, 'EXECUTION_FAILURE'); self.f.advance()
        self.assertEqual(self.f.selected(), child)

    def test_rejections_and_failures_consume_all_old_reservations(self):
        self.f.exhaust(status='EXECUTION_FAILURE')
        before = self.f.inventory()
        self.f.advance()
        self.assert_no_child()
        for p, digest in before.items():
            if '/requests/' in p: self.assertEqual(C.sha((self.f.root/p).read_bytes()), digest)
        self.assertEqual(len(S.rounds_at(self.f.root, self.f.base)), 6)

    def test_second_proposal_failure_or_abstain_at_cap_does_not_rotate(self):
        self.f.advance(); child = self.f.selected()
        self.f.row(child, 1)
        for status in ['EXECUTION_FAILURE', 'HONEST_ABSTAIN']:
            self.f.row(child, 2, status)
            before = self.f.inventory()
            for _ in range(2): self.f.advance()
            self.assertEqual(self.f.inventory(), before)
            self.assertEqual(self.f.selected(), child)
            with self.observer_stubs(): self.assertIsNone(S.observer_candidate(self.f.root))
            self.assertEqual(len(S.rounds_at(self.f.root, child)), 2)
            self.assertFalse(G.child_path(self.f.root, self.f.value, 2).exists())

    def test_three_children_exhaustion_never_refills_or_creates_attempts(self):
        self.f.exhaust()
        for i in range(1, 4):
            self.f.advance(); child = self.f.selected()
            self.assertEqual(child['delegated_allocation']['child_index'], i)
            self.assertEqual(S.rounds_at(self.f.root, child), [])
            self.f.exhaust(child)
        before = self.f.inventory()
        for _ in range(5): self.f.advance()
        after = self.f.inventory()
        self.assertEqual(before, after)
        allocations = list(self.f.root.glob('11_packages/research_supply/*/allocation.json'))
        self.assertEqual(len(allocations), 3)
        self.assertEqual(sum(S.load(p)['reserved_worker_seconds'] for p in allocations), 7200)
        self.assertEqual(len(list(self.f.root.rglob('request.json'))), 12)
        self.assertFalse(G.child_path(self.f.root, self.f.value, 4).exists())

    def test_published_economic_child_consumes_full_child_without_refund(self):
        self.f.exhaust(); self.f.advance(); child = self.f.selected()
        self.f.row(child, 1, 'PROGRAM_PUBLISHED', program={'program_id': 'synthetic'}, execution_key='e'*64)
        self.f.status = 'WAIT_IN_FLIGHT'; self.f.advance()
        self.assertEqual(self.f.selected()['delegated_allocation']['child_index'], 1)
        self.f.status = 'PROGRAM_COMPLETE'; self.f.advance()
        self.assertEqual(self.f.selected()['delegated_allocation']['child_index'], 2)
        allocation = S.load(G.child_path(self.f.root, self.f.value, 1).parent/'allocation.json')
        self.assertEqual(allocation['reserved_worker_seconds'], 2400)
        self.assertEqual(len(S.rounds_at(self.f.root, child)), 1)

    def test_cross_policy_feedback_preserves_rejections_and_custody(self):
        old = copy.deepcopy(self.f.base); old['policy_id'] = 'older-policy'
        old['resource_bound']['maximum_reserved_worker_seconds'] = 9300
        oldref = self.f.put('11_packages/research_supply/older-policy/policy.json', old)
        self.f.row(old, 1, hypothesis='old hypothesis', execution_key='1'*64)
        self.f.value['history_policies'] = [oldref, self.f.base_ref]; self.f.update_envelope()
        self.f.value['old_charges'] = {'proposals': 7, 'economic_runs': 0, 'worker_seconds': 2100}
        self.f.update_envelope()
        self.f.exhaust(); self.f.advance(); child = self.f.selected()
        context = G.bind_context(self.f.root, child, {'previous_proposals': [{'status': 'local'}],
                                  'development_results': [{'net_after_slippage': '-12.5'}]})
        self.assertEqual(len(context['previous_proposals']), 8)
        self.assertEqual(context['previous_proposals'][0]['hypothesis'], 'old hypothesis')
        self.assertEqual(context['development_results'], [{'net_after_slippage': '-12.5'}])
        for item in context['previous_proposals'][:-1]:
            M.read_reference(self.f.root, item['request_reference'])
            M.read_reference(self.f.root, item['decision_reference'])
        G.validate_context(self.f.root, child, {'context': context}, self.f.registry)
        context['previous_proposals'].pop(0)
        with self.assertRaisesRegex(ValueError, 'feedback_not_carried'):
            G.validate_context(self.f.root, child, {'context': context}, self.f.registry)

    def test_unresolved_older_policy_blocks_and_no_attempt_written(self):
        old = copy.deepcopy(self.f.base); old['policy_id'] = 'older-policy'
        oldref = self.f.put('11_packages/research_supply/older-policy/policy.json', old)
        self.f.row(old, 1, None)
        self.f.value['history_policies'] = [oldref, self.f.base_ref]; self.f.update_envelope()
        self.f.exhaust()
        with self.assertRaisesRegex(ValueError, 'unresolved_old_reservation'): self.f.advance()
        self.assert_no_child()

    def test_child_mutation_and_prior_child_mutation_fail(self):
        self.f.exhaust(); self.f.advance(); first = self.f.selected()
        altered = copy.deepcopy(first); altered['budget']['max_proposals'] = 3
        with self.assertRaises(ValueError): G.verify_child(self.f.root, altered)
        self.f.exhaust(first); self.f.advance(); second = self.f.selected()
        path = G.child_path(self.f.root, self.f.value, 1)
        self.f.put(str(path.relative_to(self.f.root)), altered)
        with self.assertRaises(ValueError): G.verify_child(self.f.root, second)

    def test_material_or_envelope_context_tamper_fails(self):
        child = self.f.child(); ctx = G.bind_context(self.f.root, child, {'previous_proposals': []})
        for key in ['governed_material', 'material_projection']:
            bad = copy.deepcopy(ctx); bad[key]['tamper'] = True
            with self.assertRaises(ValueError): G.validate_context(self.f.root, child, {'context': bad}, self.f.registry)
        registry = copy.deepcopy(self.f.registry); registry['development_governance']['sha256'] = 'f'*64
        with self.assertRaises(ValueError): G.validate_context(self.f.root, child, {'context': ctx}, registry)

    def test_program_owner_ambiguity_blocks(self):
        self.f.exhaust(); self.f.registry['programs'].append(copy.deepcopy(self.f.registry['programs'][0])); self.f.save_registry()
        with self.assertRaises(ValueError): self.f.advance()
        self.assert_no_child()

    def test_registry_cas_race_preserves_foreign_owner(self):
        self.f.exhaust(); real = S.replace_checked
        def race(path, before, after):
            if path == self.f.root / S.REGISTRY:
                value = json.loads(before); value['foreign_owner']['preserve'] = 2
                path.write_bytes(C.encoded(value))
            return real(path, before, after)
        with patch.object(S, 'replace_checked', race), self.assertRaises(ValueError): self.f.advance()
        self.assertEqual(self.f.reload_registry()['foreign_owner']['preserve'], 2)
        self.assertEqual(self.f.selected(), self.f.base)
        self.assertEqual(len(list(self.f.root.rglob('request.json'))), 6)

    def test_governance_revocation_during_lock_acquisition_refuses(self):
        self.f.exhaust(); real = S.lock
        @contextmanager
        def revoke(path):
            if path.name == '.research_program_admission.lock':
                self.f.registry['development_governance']['enabled'] = False; self.f.save_registry()
            with real(path): yield
        with patch.object(S, 'lock', revoke), self.assertRaises(ValueError): self.f.advance()
        self.assert_no_child()

    def test_restart_after_cas_before_receipt_recovers_without_new_child(self):
        self.f.exhaust(); real = S.frozen
        def crash(path, raw):
            if path.name == 'publication.json': raise RuntimeError('fixture crash after registry CAS')
            return real(path, raw)
        with patch.object(S, 'frozen', crash), self.assertRaises(RuntimeError): self.f.advance()
        child = self.f.selected()
        self.assertEqual(child['delegated_allocation']['child_index'], 1)
        self.f.advance()
        directory = G.child_path(self.f.root, self.f.value, 1).parent
        self.assertTrue((directory/'publication.json').exists(), 'visible child must regain its missing receipt')
        self.assertEqual(self.f.selected()['delegated_allocation']['child_index'], 1)
        self.assertEqual(len(list(self.f.root.rglob('request.json'))), 6)

    def test_crash_before_each_immutable_step_replays_same_child(self):
        self.f.exhaust(); real = S.frozen
        for name in ['policy.json', 'registry-before.json', 'registry-after.json', 'allocation.json']:
            def crash(path, raw, target=name):
                if path.name == target: raise RuntimeError('fixture crash before ' + target)
                return real(path, raw)
            with self.subTest(step=name), patch.object(S, 'frozen', crash), self.assertRaises(RuntimeError): self.f.advance()
        self.f.advance()
        self.assertEqual(self.f.selected()['delegated_allocation']['child_index'], 1)
        self.assertEqual(len(list(self.f.root.rglob('allocation.json'))), 1)
        self.assertEqual(len(list(self.f.root.rglob('request.json'))), 6)

    def test_pre_cas_orphan_after_foreign_registry_edit_is_recoverable(self):
        self.f.exhaust()
        with patch.object(S, 'replace_checked', side_effect=RuntimeError('fixture crash before CAS')), self.assertRaises(RuntimeError):
            self.f.advance()
        self.f.registry['foreign_owner']['preserve'] = 2; self.f.save_registry()
        directory = G.child_path(self.f.root, self.f.value, 1).parent
        original = (directory/'allocation.json').read_bytes()
        self.f.advance()
        self.assertEqual(self.f.selected()['delegated_allocation']['child_index'], 1)
        self.assertEqual(self.f.reload_registry()['foreign_owner']['preserve'], 2)
        self.assertEqual((directory/'allocation.json').read_bytes(), original)
        self.assertTrue(S.load(directory/'publication.json')['transaction'].startswith('transactions/'))

    def test_pre_cas_foreign_predecessor_change_fails(self):
        with patch.object(S, 'replace_checked', side_effect=RuntimeError('before CAS')), self.assertRaises(RuntimeError):
            self.f.advance()
        other = copy.deepcopy(self.f.base); other['policy_id'] = 'foreign-policy'
        otherref = self.f.put('11_packages/research_supply/foreign-policy/policy.json', other)
        self.f.exhaust(other)
        self.f.registry['development_supply'] = {'enabled': True, **otherref}; self.f.save_registry()
        before = self.f.inventory()
        with self.assertRaisesRegex(ValueError, 'wrong_predecessor'): self.f.advance()
        self.assertEqual(self.f.inventory(), before)
        self.assertEqual(self.f.selected(), other)

    def test_transaction_retry_bound_keeps_same_child_and_all_intents(self):
        directory = G.child_path(self.f.root, self.f.value, 1).parent
        with patch.object(S, 'replace_checked', side_effect=RuntimeError('before CAS')):
            for i in range(8):
                self.f.registry['foreign_owner']['preserve'] = i; self.f.save_registry()
                with self.assertRaises(RuntimeError): self.f.advance()
            self.f.registry['foreign_owner']['preserve'] = 8; self.f.save_registry()
            before = self.f.inventory()
            with self.assertRaisesRegex(ValueError, 'transaction_retry_bound'): self.f.advance()
            self.assertEqual(self.f.inventory(), before)
        self.assertEqual(len(list((directory/'transactions').glob('*'))), 7)
        self.assertEqual(len(list(self.f.root.rglob('request.json'))), 6)
        self.assertFalse(G.child_path(self.f.root, self.f.value, 2).exists())
        # Replaying an already retained exact transaction remains possible at the bound.
        self.f.registry['foreign_owner']['preserve'] = 7; self.f.save_registry()
        self.f.advance()
        self.assertEqual(self.f.selected()['delegated_allocation']['child_index'], 1)

    def test_versioned_transaction_receipt_loss_recovers_unique_exact_after(self):
        with patch.object(S, 'replace_checked', side_effect=RuntimeError('before CAS')), self.assertRaises(RuntimeError):
            self.f.advance()
        self.f.registry['foreign_owner']['preserve'] = 2; self.f.save_registry()
        real = S.frozen
        def crash(path, raw):
            if path.name == 'publication.json': raise RuntimeError('after CAS')
            return real(path, raw)
        with patch.object(S, 'frozen', crash), self.assertRaises(RuntimeError): self.f.advance()
        self.f.advance()
        directory = G.child_path(self.f.root, self.f.value, 1).parent
        receipt = S.load(directory/'publication.json')
        self.assertTrue(receipt['transaction'].startswith('transactions/'))
        self.assertEqual(len(list(self.f.root.rglob('request.json'))), 6)

    def test_duplicate_receipt_recovery_matches_fail_closed(self):
        self.f.advance(); directory = G.child_path(self.f.root, self.f.value, 1).parent
        (directory/'publication.json').unlink()
        duplicate = directory/'transactions'/'duplicate'; duplicate.mkdir(parents=True)
        for name in ['registry-before.json', 'registry-after.json', 'allocation.json']:
            (duplicate/name).write_bytes((directory/name).read_bytes())
        with self.assertRaisesRegex(ValueError, 'child_receipt_recovery_foreign_registry'): self.f.advance()
        self.assertFalse((directory/'publication.json').exists())

    def test_receipt_conflict_never_authorizes_next_child(self):
        self.f.exhaust(); self.f.advance(); child = self.f.selected(); self.f.exhaust(child)
        receipt = G.child_path(self.f.root, self.f.value, 1).parent / 'publication.json'
        value = S.load(receipt); value['envelope']['sha256'] = 'f'*64
        receipt.write_bytes(C.encoded(value))
        with self.assertRaises(ValueError): self.f.advance()
        self.assertEqual(self.f.selected()['delegated_allocation']['child_index'], 1)

    def test_old_charge_count_and_seconds_cannot_be_refunded(self):
        for key, bad in [('proposals', 5), ('economic_runs', 1), ('worker_seconds', 0)]:
            original = self.f.value['old_charges'][key]
            self.f.value['old_charges'][key] = bad; self.f.update_envelope()
            with self.subTest(key=key), self.assertRaises(ValueError): self.f.advance()
            self.assert_no_child()
            self.f.value['old_charges'][key] = original

    def test_original_resource_ceiling_cannot_be_exceeded(self):
        self.f.base['resource_bound']['maximum_reserved_worker_seconds'] = 8999
        self.f.base_ref = self.f.put('11_packages/research_supply/fixture-base/policy.json', self.f.base)
        self.f.value['base_policy'] = self.f.base_ref
        self.f.value['history_policies'] = [self.f.base_ref]
        self.f.registry['development_supply'] = {'enabled': True, **self.f.base_ref}
        self.f.exhaust(); self.f.update_envelope()
        with self.assertRaisesRegex(ValueError, 'original_resource_ceiling'): self.f.advance()
        self.assert_no_child()

    def test_deleting_consumed_old_request_cannot_refund(self):
        directory = S.round_root(self.f.root, self.f.base)/'006'
        (directory/'request.json').unlink(); (directory/'decision.json').unlink(); directory.rmdir()
        with self.assertRaisesRegex(ValueError, 'old_charge_binding'): self.f.advance()
        self.assert_no_child()

    def test_economic_failed_at_child_cap_waits_for_existing_repair_owner(self):
        self.f.advance(); child = self.f.selected()
        self.f.row(child, 1, 'PROGRAM_PUBLISHED', program={'program_id': 'synthetic-failed'})
        self.f.status = 'WAIT_RESULT_CUSTODY_OR_REPAIR'
        before = self.f.inventory()
        for _ in range(3): self.f.advance()
        self.assertEqual(self.f.inventory(), before)
        self.assertEqual(self.f.selected(), child)
        self.assertFalse(G.child_path(self.f.root, self.f.value, 2).exists())
        # Only the existing runtime owner declaring terminal permits progression.
        self.f.status = 'BUDGET_COMPLETE'; self.f.advance()
        self.assertEqual(self.f.selected()['delegated_allocation']['child_index'], 2)

    def test_missing_receipt_foreign_registry_fails_without_overwrite(self):
        self.f.advance(); child = self.f.selected()
        directory = G.child_path(self.f.root, self.f.value, 1).parent
        (directory/'publication.json').unlink()
        self.f.registry['foreign_owner']['preserve'] = 2; self.f.save_registry()
        before = self.f.inventory()
        with self.assertRaisesRegex(ValueError, 'child_receipt_recovery_foreign_registry'): self.f.advance()
        self.assertEqual(self.f.inventory(), before)
        self.assertEqual(self.f.selected(), child)

    def test_receipt_recovery_rejects_intent_resource_tamper(self):
        self.f.advance()
        directory = G.child_path(self.f.root, self.f.value, 1).parent
        (directory/'publication.json').unlink()
        intent = S.load(directory/'allocation.json'); intent['reserved_worker_seconds'] = 0
        (directory/'allocation.json').write_bytes(C.encoded(intent))
        with self.assertRaises(ValueError): self.f.advance()
        self.assertFalse((directory/'publication.json').exists())

    def test_receipt_recovery_rejects_predecessor_tamper(self):
        self.f.advance()
        directory = G.child_path(self.f.root, self.f.value, 1).parent
        (directory/'publication.json').unlink()
        intent = S.load(directory/'allocation.json'); intent['predecessor']['sha256'] = 'f'*64
        (directory/'allocation.json').write_bytes(C.encoded(intent))
        with self.assertRaises(ValueError): self.f.advance()
        self.assertFalse((directory/'publication.json').exists())

    def test_receipt_recovery_rejects_snapshot_hash_change(self):
        self.f.advance()
        directory = G.child_path(self.f.root, self.f.value, 1).parent
        (directory/'publication.json').unlink()
        old = S.load(directory/'registry-before.json'); old['foreign_owner']['preserve'] = 2
        (directory/'registry-before.json').write_bytes(C.encoded(old))
        with self.assertRaisesRegex(ValueError, 'child_publication_unrelated_mutation'): self.f.advance()

    def test_after_receipt_failure_to_publish_state_does_not_duplicate_child(self):
        with patch.object(S, 'publish_state', side_effect=RuntimeError('state output interrupted')), self.assertRaises(RuntimeError):
            self.f.advance()
        self.f.advance()
        self.assertEqual(self.f.selected()['delegated_allocation']['child_index'], 1)
        self.assertEqual(len(list(self.f.root.rglob('allocation.json'))), 1)
        self.assertEqual(len(list(self.f.root.rglob('request.json'))), 6)

    @contextmanager
    def observer_stubs(self):
        def task(policy, sequence, context, observations):
            return {'task_id': policy['policy_id']+'-idea-'+f'{sequence:02d}',
                    'source_metric': 'research_development_supply', 'task_type': 'SYNTHETIC_NO_MODEL',
                    'params': {'supply_policy_sha256': C.digest(policy), 'supply_sequence': sequence,
                               'timeout_seconds': policy['budget']['max_model_seconds']}}
        with patch.object(S, 'model_request', task), patch.object(S, 'canonical_request',
                    return_value={'tasks': [], 'evidence_index': []}):
            yield

    def test_observer_revocation_does_not_create_new_reservation(self):
        self.f.advance(); child = self.f.selected()
        self.f.registry['development_governance']['enabled'] = False; self.f.save_registry()
        with self.observer_stubs():
            try: outcome = S.observer_candidate(self.f.root)
            except ValueError as exc:
                self.assertIn('revoked', str(exc)); outcome = None
        self.assertIsNone(outcome)
        self.assertEqual(S.rounds_at(self.f.root, child), [], 'revocation must be checked before immutable attempt reservation')

    def test_observer_repeated_candidate_reuses_same_reservation(self):
        self.f.advance(); child = self.f.selected()
        with self.observer_stubs():
            first = S.observer_candidate(self.f.root)
            second = S.observer_candidate(self.f.root)
        self.assertEqual(first['planned_task'], second['planned_task'])
        self.assertEqual(len(S.rounds_at(self.f.root, child)), 1)
        request = S.rounds_at(self.f.root, child)[0]['request']
        self.assertEqual(len(request['context']['previous_proposals']), 6)
        self.assertEqual(request['context']['development_results'][0]['cashflow']['net_after_slippage'], '-12.5')

    def test_observer_failed_economic_path_creates_no_request(self):
        self.f.advance(); child = self.f.selected()
        self.f.row(child, 1, 'PROGRAM_PUBLISHED')
        self.f.status = 'WAIT_RESULT_CUSTODY_OR_REPAIR'
        with self.observer_stubs():
            for _ in range(3): self.assertIsNone(S.observer_candidate(self.f.root))
        self.assertEqual(len(S.rounds_at(self.f.root, child)), 1)
        self.assertEqual(self.f.selected(), child)

    def test_observer_existing_reservation_survives_revocation(self):
        self.f.advance(); child = self.f.selected()
        with self.observer_stubs():
            result = S.observer_candidate(self.f.root)
            req = S.rounds_at(self.f.root, child)[0]['request']
            before = self.f.inventory()
            self.f.registry['development_governance']['enabled'] = False; self.f.save_registry()
            with self.assertRaisesRegex(ValueError, 'revoked'): S.observer_candidate(self.f.root)
            S.validate_request(result['planned_task'], self.f.root, for_admission=False)
        self.assertEqual(S.rounds_at(self.f.root, child)[0]['request'], req)
        self.assertEqual(len(S.rounds_at(self.f.root, child)), 1)


if __name__ == '__main__':
    harness = Path(__file__).read_bytes()
    (RUN/'test_governance.py').write_bytes(harness)
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(GovernanceTests))
    (RUN/'tests.log').write_text(log.getvalue())
    value = {'kind': 'BUILDER_SYNTHETIC_ADVERSARIAL_TESTS_NOT_ACCEPTANCE',
             'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
             'skipped': len(result.skipped), 'passed': result.wasSuccessful(), 'sources': SOURCES,
             'harness_sha256': C.sha(harness),
             'source_changed_during_run': [x['module'] for x in SOURCES if C.sha(Path(x['source']).read_bytes()) != x['sha256']],
             'failed_cases': [{'test': str(t), 'traceback': s} for t, s in result.failures + result.errors],
             'stubs': ['program_runtime', 'material_reopen.resolve (material cryptography not covered)',
                       'observer-only: model_request data construction and canonical_request empty fixture lookup'],
             'real_helpers': ['validate_policy', 'decision', 'rounds_at', 'read_reference', 'frozen', 'replace_checked', 'lock'],
             'network_calls': 0, 'model_calls': 0, 'economic_attempts': 0, 'production_writes': 0,
             'denied_boundary_attempts': DENIED, 'independent_acceptance': False}
    (RUN/'results.json').write_text(json.dumps(value, indent=2)+'\n')
    print(log.getvalue())
    print(json.dumps({'run': str(RUN), 'tests_run': result.testsRun, 'failures': len(result.failures),
                      'errors': len(result.errors), 'sources': SOURCES}, indent=2))
    raise SystemExit(not result.wasSuccessful())
