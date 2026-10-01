"""Offline helper wiring tests; canonical/native authentication is NOT proved."""
import copy
import json
import re
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch
import registration_preflight as P
import test_worker_migration_consumer as M

T, G, C = M.T, M.G, M.C


class RegistrationTests(M.MigrationTests):
    def setUp(self):
        super().setUp()
        self.ready()
        self.ref, request, _ = self.migration()
        f = self.f
        f.reload_registry()
        f.registry['development_governance'].pop('worker_binding_migration')
        f.save_registry()
        f.put('10_scripts/research_development_governance.py', Path(G.__file__).read_bytes())
        manifest = f.root / '04_reports/frozen.json'
        f.put(str(manifest.relative_to(f.root)), {'fixture': 'NOT_REAL_ACCEPTANCE'})
        self.identity = {'delivery_id': 'fixture', 'delivery_identity': 'a'*64,
                         'manifest_sha256': C.sha(manifest.read_bytes()), 'active_root_sha256': 'b'*64}
        acceptance = dict(self.identity, decision='ACCEPTED', manifest_path=str(manifest))
        aref = f.put('15_hub_acceptance/fixture.json', acceptance)
        self.event = dict(self.identity, event_id='synthetic-event', event_type='CANONICAL_ACCEPTED',
            canonical_accepted=True, canonical_decision='ACCEPTED',
            acceptance_evidence_sha256=aref['sha256'], acceptance_evidence_path=str(f.root / aref['path']),
            source='signed_hub_acceptance_v3', canonical_revalidation_required=False)
        self.rows = [self.event]
        self.canonical = types.ModuleType('canonical_delivery_registry')
        self.canonical.ROOT = f.root
        self.canonical.LEDGER = f.root / '14_ledgers/canonical_delivery_registry.jsonl'
        self.canonical.acceptance_contract_errors = lambda p: []
        self.canonical.manifest_identity = lambda *a, **k: self.identity
        self.canonical.root_sha256 = lambda: self.identity['active_root_sha256']
        self.canonical.v9_r2_review_control_errors = lambda *a: []
        self.canonical.read_jsonl = lambda p: copy.deepcopy(self.rows)
        self.canonical.acceptance_already_consumed = lambda a, h, rows: any(
            r.get('canonical_accepted') is True and r.get('acceptance_evidence_sha256') == h
            and r.get('delivery_identity') == a['delivery_identity'] for r in rows)
        self.patcher = patch.dict(sys.modules, {'canonical_delivery_registry': self.canonical})
        self.patcher.start(); self.addCleanup(self.patcher.stop)
        self.args = dict(wrapper_ref=self.ref, acceptance_ref=aref, expected_delivery=self.identity,
            expected_event_id=self.event['event_id'], expected_event_sha256=C.digest(self.event),
            expected_request_sha256=C.digest(request),
            expected_decision_sha256=G.read(f.root, self.ref)['decision_reference']['sha256'],
            now=T.NOW, verify_live_conditions=lambda r, target, req: target)

    def check(self):
        return P.inspect_locked(self.f.root, **self.args)

    def test_r01_pass_is_not_registration_no_writes(self):
        before = self.f.inventory()
        result = self.check()
        self.assertFalse(result['registered'])
        self.assertEqual(result['next_child_index'], 2)
        self.assertEqual(self.f.inventory(), before)

    def test_r02_native_existing_verifier_rejects(self):
        self.canonical.acceptance_contract_errors = lambda p: ['signature_mismatch']
        with self.assertRaisesRegex(ValueError, 'native_acceptance_contract'): self.check()

    def test_r03_exact_consumption_event_required(self):
        self.rows = []
        with self.assertRaisesRegex(ValueError, 'exact_registry_event'): self.check()

    def test_r04_event_mutation_rejected(self):
        self.event['canonical_accepted'] = False
        with self.assertRaisesRegex(ValueError, 'exact_registry_event'): self.check()

    def test_r05_later_revalidation_rejected(self):
        self.rows.append(dict(self.event, event_id='later', event_type='REVALIDATION_REQUIRED'))
        with self.assertRaisesRegex(ValueError, 'superseded_or_revalidation'): self.check()

    def test_r06_runtime_callback_mandatory(self):
        self.args['verify_live_conditions'] = None
        with self.assertRaisesRegex(ValueError, 'existing_live_verifier_required'): self.check()

    def test_r07_exact_authenticated_runtime(self):
        self.args['verify_live_conditions'] = lambda *a: {}
        with self.assertRaisesRegex(ValueError, 'authenticated_runtime_or_custody'): self.check()

    def test_r08_no_orphan_reuse(self):
        G.child_path(self.f.root, self.f.value, 2).parent.mkdir()
        with self.assertRaisesRegex(ValueError, 'future_child_or_orphan_exists'): self.check()

    def test_r09_no_active_pointer_overwrite(self):
        self.f.registry['development_governance']['worker_binding_migration'] = self.ref
        self.f.save_registry()
        with self.assertRaisesRegex(ValueError, 'migration_must_be_absent'): self.check()

    def test_r10_changed_registry_during_live_check(self):
        def changed(root, target, req):
            self.f.registry['foreign'] = True; self.f.save_registry()
            return target
        self.args['verify_live_conditions'] = changed
        with self.assertRaisesRegex(ValueError, 'registry_changed'): self.check()

    def test_r11_existing_lock_files_only(self):
        missing = self.f.root / 'missing-observer.lock'
        with self.assertRaises(FileNotFoundError):
            with P.registration_preflight(self.f.root, observer_lock=missing, **self.args): pass
        self.assertFalse(missing.exists())

    def test_r12_locked_context_returns_readonly_precheck(self):
        observer = self.f.root / 'observer.lock'
        for p in (observer, self.f.root / '14_ledgers/.research_program_admission.lock',
                  self.f.root / '14_ledgers/.research_development_supply.lock',
                  self.f.root / '14_ledgers/.canonical_delivery_registry.lock'):
            if not p.exists(): self.f.put(str(p.relative_to(self.f.root)), b'')
        before = self.f.inventory()
        with P.registration_preflight(self.f.root, observer_lock=observer, **self.args) as result:
            self.assertEqual(result['canonical_event_id'], 'synthetic-event')
        self.assertEqual(before, self.f.inventory())


if __name__ == '__main__':
    names = [n for n in unittest.defaultTestLoader.getTestCaseNames(RegistrationTests) if re.fullmatch(r'test_r[0-9]{2}_.*', n)]
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(RegistrationTests(n) for n in names))
    receipt = {'kind': 'BUILDER_OFFLINE_WIRING_NOT_ACCEPTANCE', 'passed': result.wasSuccessful(),
        'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'optimize': sys.flags.optimize, 'helper_sha256': C.sha(Path(P.__file__).read_bytes()),
        'test_sha256': C.sha(Path(__file__).read_bytes()), 'consumer_sha256': C.sha(Path(G.__file__).read_bytes()),
        'canonical_verifier': 'STUBBED_INTERFACE_ONLY', 'live_authentication': 'STUBBED_INTERFACE_ONLY',
        'network_calls': 0, 'model_calls': 0, 'production_writes': 0,
        'denied_boundary_attempts': T.DENIED}
    (T.RUN / 'registration-results.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps({'receipt': str(T.RUN / 'registration-results.json'), **receipt}))
    raise SystemExit(not result.wasSuccessful())
