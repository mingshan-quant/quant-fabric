"""Migration-only tests on isolated native-governance fixtures; not approval."""
import ast
import copy
import io
import json
import re
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import test_legacy_governance as T

C, S, G = T.C, T.S, T.G


class MigrationTests(T.GovernanceTests):
    def migration(self, *, first=2, version='1.1.23.132', mutate=None, native_mutate=None, activate=True):
        f = self.f
        serial = getattr(self, 'serial', 0)+1; self.serial = serial
        manifest = copy.deepcopy(f.manifest); manifest['worker_version'] = 'V'+version
        manifest['source_hash'] = str(serial%10)*64
        manifest['files'][0]['sha256'] = manifest['source_hash']
        mref = f.put('migration/m'+str(serial)+'/manifest.json', manifest)
        identity = G.manifest_worker_identity(manifest)
        prefix = [G.ref_at(f.root, G.child_path(f.root, f.value, i)) for i in range(1, first)]
        template = json.loads((T.N/'native-export-recovery/migration/request.json').read_bytes())
        template.update(original_envelope=f.ref, base_policy=f.value['base_policy'],
            original_governance_decision=f.value['governance_decision'], owner_source=f.value['owner_source'],
            preserved_child_prefix=prefix, first_eligible_child_index=first, last_eligible_child_index=3,
            source_worker_identity=f.base['worker_identity'], target_worker_identity=identity, target_manifest=mref,
            unchanged={k:f.value[k] for k in template['unchanged']},
            reservation_accounting={'existing_child_reservations_worker_seconds': (first-1)*2400,
                'remaining_child_reservations_worker_seconds': 7200-(first-1)*2400,
                'accounting_scope': 'FULL_CHILD_RESERVATIONS_NOT_ACTUAL_MODEL_CALLS_OR_REFUND'})
        if mutate: mutate(template)
        native = {'role': 'OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR', 'request_sha256': C.digest(template),
                  'verdict': 'KEEP', 'target_worker_identity': identity, 'fixture': 'SYNTHETIC_NOT_AUTHORITY'}
        if native_mutate: native_mutate(native)
        nref = f.put('migration/m'+str(serial)+'/decision.json', native)
        wrapper = {'request': template, 'request_sha256': C.digest(template), 'decision_reference': nref}
        ref = f.put('migration/m'+str(serial)+'/wrapper.json', wrapper)
        if activate:
            f.put(G.WORKER_MANIFEST, manifest)
            f.reload_registry(); f.registry['development_governance']['worker_binding_migration'] = ref
            f.save_registry()
        return ref, template, manifest

    def ready(self):
        self.f.advance(); child = self.f.selected(); self.f.exhaust(child)
        return child

    def no_child02(self):
        self.assertFalse(G.child_path(self.f.root, self.f.value, 2).exists())

    def test_m01_caps_history_original_make_child_unchanged(self):
        original = ast.parse((T.N/'candidate/research_development_governance.py').read_bytes())
        candidate = ast.parse((T.HERE/'research_development_governance.py').read_bytes())
        get = lambda tree: next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name=='make_child')
        self.assertEqual(ast.dump(get(original)), ast.dump(get(candidate)))
        old = self.ready(); raw = G.child_path(self.f.root,self.f.value,1).read_bytes()
        ref, req, manifest = self.migration(); self.f.advance(); new = self.f.selected()
        self.assertEqual(new['budget'], old['budget']); self.assertEqual(new['resource_bound'], old['resource_bound'])
        self.assertEqual(new['expires_at'], old['expires_at']); self.assertEqual(new['research_profile'], old['research_profile'])
        self.assertEqual(new['worker_identity'], req['target_worker_identity'])
        self.assertEqual(new['delegated_allocation']['worker_binding_migration'], ref)
        self.assertEqual(G.child_path(self.f.root,self.f.value,1).read_bytes(), raw)
        G.verify_child(self.f.root, new)

    def test_m02_missing_migration_fail_before_child_write(self):
        self.ready(); _, _, manifest = self.migration(activate=False)
        self.f.put(G.WORKER_MANIFEST, manifest)
        with self.assertRaisesRegex(ValueError, 'worker_migration_required'):
            self.f.advance()
        self.no_child02()

    def test_m03_desired_identity_mismatch_before_write(self):
        self.ready(); self.migration(); self.f.put(G.WORKER_MANIFEST, self.f.manifest)
        with self.assertRaisesRegex(ValueError, 'desired_identity_mismatch'):
            self.f.advance()
        self.no_child02()

    def test_m04_native_bad_role_verdict_digest_or_target(self):
        self.ready()
        for key, val in [('role','BUILDER'),('verdict','HOLD'),('request_sha256','a'*64),('target_worker_identity',{})]:
            self.migration(native_mutate=lambda n: n.update({key:val}))
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'operational_decision'):
                self.f.advance()
            self.no_child02()

    def test_m05_caps_expiry_oldcharges_cannot_change(self):
        self.ready()
        for key, val in [('caps',{'max_worker_seconds':9999}),('expires_at','2099-01-01T00:00:00Z'),('old_charges',{})]:
            self.migration(mutate=lambda r: r['unchanged'].update({key:val}))
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'limits_changed'):
                self.f.advance()
            self.no_child02()

    def test_m06_reserved_prefix_cannot_drop(self):
        self.ready(); self.migration(mutate=lambda r: r.update(preserved_child_prefix=[]))
        with self.assertRaisesRegex(ValueError, 'reserved_prefix'):
            self.f.advance()
        self.no_child02()

    def test_m07_no_refund_via_accounting(self):
        self.ready(); self.migration(mutate=lambda r: r['reservation_accounting'].update(existing_child_reservations_worker_seconds=0))
        with self.assertRaisesRegex(ValueError, 'reservation_change'):
            self.f.advance()
        self.no_child02()

    def test_m08_native_approval_does_not_override_inflight_or_failure(self):
        old = self.ready(); self.migration()
        for state in ('WAIT_RESULT_CUSTODY_OR_REPAIR','RUNNING','WAITING_RESULT'):
            self.f.status = state; self.f.advance(); self.no_child02()
        self.f.status = 'PROGRAM_COMPLETE'
        for status in ('EXECUTION_FAILURE','HONEST_ABSTAIN'):
            self.f.exhaust(old, status); self.f.advance(); self.no_child02()

    def test_m09_admission_revoked_history_still_verifiable(self):
        self.ready(); self.migration(); self.f.advance(); child = self.f.selected()
        context = G.bind_context(self.f.root,child,{'previous_proposals':[]})
        request = {'context':context}
        G.validate_context(self.f.root,child,request,self.f.reload_registry())
        self.f.registry['development_governance'].pop('worker_binding_migration'); self.f.save_registry()
        with self.assertRaisesRegex(ValueError, 'worker_migration_revoked'):
            G.validate_context(self.f.root,child,request,self.f.registry)
        G.validate_context(self.f.root,child,request,self.f.registry,for_admission=False)

    def test_m10_each_history_uses_own_pin_not_current_pointer(self):
        self.ready(); ref1, _, _ = self.migration(); self.f.advance(); child2=self.f.selected()
        self.f.exhaust(child2); ref2, _, _ = self.migration(first=3)
        self.assertNotEqual(ref1,ref2); self.f.advance(); child3=self.f.selected()
        G.verify_child(self.f.root,child3)
        self.assertEqual(child2['delegated_allocation']['worker_binding_migration'], ref1)
        self.assertEqual(child3['delegated_allocation']['worker_binding_migration'], ref2)

    def test_m11_receipt_loss_replay_no_new_child_or_quota(self):
        self.ready(); self.migration(); real=S.frozen
        def crash(path,raw):
            if path.name=='publication.json' and 'child-02' in str(path): raise RuntimeError('receipt_loss')
            return real(path,raw)
        with patch.object(S,'frozen',crash), self.assertRaisesRegex(RuntimeError,'receipt_loss'): self.f.advance()
        child2=self.f.selected(); self.f.advance()
        self.assertEqual(self.f.selected(),child2)
        self.assertTrue((G.child_path(self.f.root,self.f.value,2).parent/'publication.json').exists())
        self.assertFalse(G.child_path(self.f.root,self.f.value,3).exists())

    def test_m12_original_orphan_cannot_be_rebound(self):
        self.ready(); path=G.child_path(self.f.root,self.f.value,2)
        raw=C.encoded(self.f.child(2)); self.f.put(str(path.relative_to(self.f.root)),raw)
        self.migration()
        with self.assertRaisesRegex(ValueError,'immutable_conflict'): self.f.advance()
        self.assertEqual(path.read_bytes(),raw)

    def test_m13_manifest_change_before_cas_stops_and_replays_same_child(self):
        self.ready(); _,req,_=self.migration(); actual=G.desired_worker_identity; calls=[]
        def change(root):
            calls.append(1)
            return self.f.base['worker_identity'] if len(calls)==3 else actual(root)
        with patch.object(G,'desired_worker_identity',change), self.assertRaisesRegex(ValueError,'changed_before_cas'):
            self.f.advance()
        self.assertEqual(self.f.selected()['delegated_allocation']['child_index'],1)
        self.f.advance(); self.assertEqual(self.f.selected()['delegated_allocation']['child_index'],2)

    def test_m14_retained_manifest_and_exact_target_required(self):
        self.ready()
        self.migration(mutate=lambda r: r['target_manifest'].update(path=G.WORKER_MANIFEST))
        with self.assertRaisesRegex(ValueError,'requires_retained_manifest'): self.f.advance()
        self.no_child02()

    def test_m15_actual_main_request_canonical_hash_and_target(self):
        request=json.loads((T.N/'native-export-recovery/migration/request.json').read_bytes())
        self.assertEqual(C.digest(request),'e26559671baf752adb2abc0defeb9bf3d39a7b76f545309201579e3412404b5e')
        manifest=json.loads((T.N/'native-export-recovery/package132/stage-v132/local-worker-client_windows_v1_v132_manifest.json').read_bytes())
        self.assertEqual(G.manifest_worker_identity(manifest),request['target_worker_identity'])
        self.assertNotEqual(request['target_manifest']['path'],G.WORKER_MANIFEST)


if __name__=='__main__':
    # Legacy 43 run separately; this run selects only the 15 migration cases.
    suite=unittest.TestSuite(MigrationTests(name) for name in unittest.defaultTestLoader.getTestCaseNames(MigrationTests) if re.fullmatch(r'test_m[0-9]{2}_.*',name))
    log=io.StringIO(); result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
    value={'kind':'BUILDER_MIGRATION_FIXTURES_NOT_ACCEPTANCE','tests_run':result.testsRun,
        'failures':len(result.failures),'errors':len(result.errors),'passed':result.wasSuccessful(),
        'optimize':sys.flags.optimize,'sources':T.SOURCES,'harness_sha256':C.sha(Path(__file__).read_bytes()),
        'source_changed_during_run':[x['module'] for x in T.SOURCES if C.sha(Path(x['source']).read_bytes())!=x['sha256']],
        'failed_cases':[{'test':str(t),'traceback':s} for t,s in result.failures+result.errors],
        'denied_boundary_attempts':T.DENIED,'network_calls':0,'model_calls':0,'economic_attempts':0,'production_writes':0}
    (T.RUN/'migration-results.json').write_text(json.dumps(value,indent=2)+'\n')
    (T.RUN/'migration-tests.log').write_text(log.getvalue())
    print(log.getvalue());print(json.dumps({'run':str(T.RUN),'passed':result.wasSuccessful()}))
    raise SystemExit(not result.wasSuccessful())
