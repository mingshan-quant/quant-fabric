"""Local state fixtures; original _accepted and F.verify_policy, crypto doubles."""
import ast
import copy
import hashlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0,str(BASE))
import qualification_adapter as A
import test_qualification_adapter as B
import committed_reconcile as K
import integration as I

def load(name,path):
    spec = importlib.util.spec_from_file_location(name,path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

R = load('offline_reconciliation_relay',BASE/'settlement_relay.py')

class ReconcileTests(unittest.TestCase):
    def setUp(self):
        factory = tempfile.TemporaryDirectory
        self.f = B.AdapterTests(methodName='runTest')
        with patch.object(tempfile,'TemporaryDirectory',side_effect=lambda:factory(dir=HERE)):
            self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        f = self.f
        self.root = f.root
        self.put = f.put
        self.signature,self.accepted_id = f.ready()
        self.manifest = f.out/'manifest.json'
        self.scope = f.obj(f.h.reference(f.root,self.manifest))['qualification_bindings']
        native = f.obj(self.scope['decision'])
        policy = native['policy']
        resource = f.obj(native['resource_evidence'])
        self.control = self.root/R.STATE/('e'*64)
        self.control.mkdir(mode=0o700,parents=True)
        (self.root/R.STATE).chmod(0o700)
        self.attempt = self.control/'native-attempts/acceptor'
        self.event_ref = self.put(self.control/'event.json',dict(event_id=self.control.name,policy=native['predecessor_policy']))
        self.adapter_ref = self.put(self.root/'inputs/original-adapter.py',Path(A.__file__).read_bytes())
        self.helper_ref = self.put(self.root/'inputs/committed-reconcile.py',(HERE/'committed_reconcile.py').read_bytes())
        self.config = dict(qualification_adapter=self.adapter_ref,committed_reconcile=self.helper_ref,
                           pinned_inputs=[self.adapter_ref,self.helper_ref])
        self.put(self.control/'config.json',self.config)
        self.put(self.control/'received.json',dict(config_sha256=R.sha(R.raw(self.control/'config.json'))))
        manifest_ref = f.h.reference(self.root,self.manifest)
        authorization = 'manifest-sha256:'+manifest_ref['sha256']
        self.put(self.attempt/'launch-intent.json',dict(unit='qf-native-TEST-qual',authorization_ref=authorization,
                     status='ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'))
        self.put(self.attempt/'invocation.json',dict(args=['systemd-run','--unit=qf-native-TEST-qual',
                  '--run-id','TEST-qual','--authorization-ref',authorization,'--','TEST-NOT-RUN',
                  '--query-file',str(f.event/'acceptor/request.txt')]))
        self.failure_ref = self.put(self.control/'completion.json',dict(
            status='FAILURE_PRESERVED_NO_MODEL_RETRY',error=K.ERROR))
        reg = f.out/'registration'
        q = dict(schema_version='versioned_finite_registration_qualification_v1',
                 policy_id=policy['policy_id'],**self.scope,adapter_qualification=self.event_ref)
        qref = self.put(reg/'registration-qualification.json',q)
        self.bindings = dict(decision=self.scope['decision'],receiving=self.scope['receiving'],qualification=qref)
        self.put(reg/'registration-attempt.json',dict(bindings=self.bindings,manifest=manifest_ref,
                  signature=f.h.reference(self.root,self.signature),event_id=self.accepted_id))
        self.base = self.root/f.F.directory(policy)
        policy_ref = self.put(self.base/'policy.json',policy)
        material_ref = self.put(self.base/'initial-material.json',{'TEST_ONLY':True})
        self.plan = dict(policy=policy,bindings=self.bindings,policy_reference=policy_ref,
                         initial_material_reference=material_ref,registered_at='2026-09-29T01:00:00+00:00')
        self.put(self.base/'registration-intent.json',self.plan)
        # Execute the original read-only verifier and claim/receipt routines.
        source = BASE.parent/'allocation-integration-r1/10_scripts/research_development_finite_allocation.py'
        selected = {'physical','reference','claims','claim_value','receipt_for','durable_inputs','verify_policy'}
        tree = ast.parse(source.read_bytes())
        namespace = dict(Path=Path,SCHEMA=f.F.SCHEMA,encoded=f.h.encoded,sha=f.h.digest,
                         require=A.require,directory=f.F.directory,
                         legacy=types.SimpleNamespace(decode=R.decode),
                         versions=types.SimpleNamespace(raw_file=lambda p,limit=2097152:R.raw(p,limit)),
                         read_reference=lambda root,ref:f.h.checked_ref(root,ref),
                         validate_plan=lambda root,plan:(f.obj(plan['bindings']['decision']),
                                                       f.obj(f.obj(plan['bindings']['decision'])['resource_evidence'])))
        exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in selected],
                                type_ignores=[]),str(source),'exec'),namespace)
        for name in selected:
            setattr(f.F,name,namespace[name])
        f.F.encoded = f.h.encoded
        self.enterContext(patch.dict(sys.modules,research_development_material_reopen=types.SimpleNamespace(
            initial_material=lambda *a:{'TEST_ONLY':'AUTHORITY_DOUBLE'})))
        self.publication = f.F.receipt_for(self.plan)
        self.put(self.base/'publication.json',self.publication)
        self.registered_ref = self.put(reg/'registered-receipt.json',self.publication)
        for path in f.F.claims(native,resource):
            self.put(self.root/path,f.F.claim_value(self.plan))
        self.claim_paths = [self.root/p for p in f.F.claims(native,resource)]
        self.put(self.root/'09_configs/research_programs_v1.json',dict(development_supply=dict(
            enabled=True,**policy_ref,initial_material=material_ref)))
        self.request = dict(schema_version='committed_side_effect_request_v1',event=self.event_ref,
                attempt=str(self.attempt.relative_to(self.root)),manifest=manifest_ref,
                signature=f.h.reference(self.root,self.signature),registry_event_id=self.accepted_id,
                failure=self.failure_ref,registered_receipt=self.registered_ref)
        self.request_path = self.control/'committed-reconciliation-request.json'
        self.put(self.request_path,self.request)

    def snapshot(self):
        return {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def discover(self):
        return K.discover(R,A,self.root,self.control,self.adapter_ref)

    def denied(self,reason=None):
        before = self.snapshot()
        with self.assertRaises((ValueError,OSError,KeyError,TypeError)) as caught:
            self.discover()
        if reason:
            self.assertIn(reason,str(caught.exception))
        self.assertEqual(before,self.snapshot())
        self.f.F.register.assert_not_called()

    def test_discover_existing_signed_commit_readonly_not_native_provenance(self):
        before = self.snapshot()
        receipt = self.discover()
        self.assertEqual(receipt,self.discover())
        self.assertEqual(before,self.snapshot())
        self.assertEqual(receipt['status'],K.STATUS)
        self.assertFalse(receipt['native_provenance_repaired'])
        self.assertFalse(receipt['new_allocation'])
        self.f.F.register.assert_not_called()

    def test_append_successor_replay_preserves_old_failure_claims_and_final(self):
        before = self.snapshot()
        first = K.append(R,A,self.root,self.control,self.adapter_ref)
        self.assertEqual(first,K.append(R,A,self.root,self.control,self.adapter_ref))
        after = self.snapshot()
        self.assertEqual(set(after)-set(before),{str((self.control/'committed-reconciliation.json').relative_to(self.root))})
        self.assertEqual(before,{k:after[k] for k in before})
        self.assertFalse(list(self.root.rglob('independent-final.txt')))
        self.f.F.register.assert_not_called()

    def test_unsigned_original_rejected(self):
        self.f.R.acceptance_contract_errors.return_value = ['BAD_HMAC']
        self.denied('original_signature_invalid')

    def test_wrong_signature_event_or_manifest(self):
        original = copy.deepcopy(self.request)
        for key,val in [('registry_event_id','OTHER'),('manifest',self.event_ref),('signature',self.event_ref)]:
            self.request = dict(original,**{key:val})
            self.put(self.request_path,self.request)
            self.denied()

    def test_newer_competing_signature_not_reconciled(self):
        sig = R.decode(R.raw(self.signature))
        sig['reviewed_at'] = '2026-09-30T01:00:00+00:00'
        self.put(self.signature.with_name(sig['delivery_identity']+'.newer.json'),sig)
        self.denied('newer_or_ambiguous_signature')

    def test_latest_append_only_registry_event_required(self):
        rows = R.decode(R.raw(self.f.state))['deliveries']
        row = dict(next(r for r in rows if r['event_id']==self.accepted_id),event_id='OTHER')
        self.put(self.f.ledger,self.f.ledger.read_bytes()+B.line(row))
        self.denied('exact_latest_event')

    def test_uncommitted_signed_effect_missing_registered_publication_or_claim(self):
        for path in [self.f.out/'registration/registered-receipt.json',self.base/'publication.json',*self.claim_paths]:
            with self.subTest(path=path):
                raw = path.read_bytes()
                path.unlink()
                self.denied()
                self.put(path,raw)

    def test_spent_claim_changed_not_refunded_or_replaced(self):
        self.put(self.claim_paths[0],dict(no_refund=False))
        self.denied('unchanged_durable_consumed_claim')

    def test_current_09_different_or_disabled(self):
        path = self.root/'09_configs/research_programs_v1.json'
        for pointer in ({'enabled':False},{'enabled':True,'path':'OTHER','sha256':'0'*64}):
            self.put(path,dict(development_supply=pointer))
            self.denied('same_current_09_policy')

    def test_different_decision_resource_plan_or_registered_receipt(self):
        path = self.base/'registration-intent.json'
        for key,val in [('bindings',dict(self.bindings,decision=self.event_ref)),('policy',{'policy_id':'OTHER'})]:
            self.put(path,dict(self.plan,**{key:val}))
            self.denied('same_committed_plan')
        self.put(path,self.plan)
        receipt = dict(self.publication,registered_at='OTHER')
        self.request['registered_receipt'] = self.put(self.f.out/'registration/registered-receipt.json',receipt)
        self.put(self.request_path,self.request)
        self.denied('already_registered_and_published')

    def test_unknown_identity_permission_errors_never_trigger(self):
        for error in ('ValueError:settlement_receiver:native_template_identity',
                      'ValueError:settlement_receiver:original_native_permissions','PermissionError:denied',
                      'ValueError:settlement_receiver:native_capture_binding'):
            self.request['failure'] = self.put(self.control/'completion.json',dict(
                status='EXISTING_NATIVE_CUSTODY_PENDING',error=error))
            self.put(self.request_path,self.request)
            self.denied('only_terminal_native_failure')

    def test_wrong_attempt_event_or_protected_authorization(self):
        path = self.attempt/'launch-intent.json'
        intent = R.decode(R.raw(path))
        self.put(path,dict(intent,authorization_ref='manifest-sha256:'+'0'*64))
        self.denied('protected_manifest_authorization')

    def test_no_raw_stdout_or_session_is_needed_or_trusted(self):
        self.put(self.f.event/'acceptor/capture/stdout.raw',b'UNATTESTED OR FORGED NATIVE TEXT')
        self.assertEqual(self.discover()['status'],K.STATUS)
        self.f.F.register.assert_not_called()

    def test_original_readonly_verify_policy_called_no_admission_or_registration(self):
        original = self.f.F.verify_policy
        with patch.object(self.f.F,'verify_policy',wraps=original) as verify:
            self.discover()
        self.assertEqual(verify.call_count,1)
        self.assertEqual(verify.call_args.kwargs,dict(for_admission=False))
        self.f.F.register.assert_not_called()

    def test_state_change_during_verify_prevents_append(self):
        original = self.f.F.verify_policy
        def changing(*args,**kwargs):
            result = original(*args,**kwargs)
            self.put(self.claim_paths[0],{'CHANGED_AFTER_VERIFY':True})
            return result
        with patch.object(self.f.F,'verify_policy',side_effect=changing):
            with self.assertRaisesRegex(ValueError,'state_changed_during_reconciliation'):
                K.append(R,A,self.root,self.control,self.adapter_ref)
        self.assertFalse((self.control/'committed-reconciliation.json').exists())

    def test_runner_early_completion_no_process_register_or_native(self):
        runner = types.ModuleType('in_memory_committed_runner')
        runner.__file__ = 'not-installed-runner.py'
        with patch.dict(sys.modules,research_settlement_relay=R):
            exec(compile(I.proposed('settlement_runner')[1],runner.__file__,'exec'),runner.__dict__)
        with patch.object(runner,'module',side_effect=lambda root,ref,name:K if ref==self.helper_ref else A), \
                patch.object(runner,'native',side_effect=AssertionError('NO_NATIVE')), \
                patch.object(runner,'finish_registration',side_effect=AssertionError('NO_REGISTER')):
            self.assertEqual(runner.committed_completion(self.root,self.control,self.config)['status'],K.STATUS)
        self.f.F.register.assert_not_called()

    def test_proposals_leave_paid_native_and_registration_paths_unchanged(self):
        for kind in I.PINS:
            before,after = map(ast.parse,I.proposed(kind))
            fn = lambda tree:{n.name:ast.dump(n) for n in tree.body if isinstance(n,ast.FunctionDef)}
            original,candidate = fn(before),fn(after)
            changed = {'main'} if kind=='settlement_runner' else {'recover_wrapper','reconcile'}
            for name in original.keys()-changed:
                self.assertEqual(original[name],candidate[name],(kind,name))

    def test_relay_recovery_recognizes_successor_without_launch_or_overwrite(self):
        # The adapter loader is a test shim delegating to the original verifier.
        self.adapter_ref = self.put(self.root/'inputs/original-adapter.py',
            b'import qualification_adapter as A\n_runtime=A._runtime\n_accepted=A._accepted\n')
        self.config['qualification_adapter'] = self.adapter_ref
        self.config['pinned_inputs'] = [self.adapter_ref,self.helper_ref]
        self.put(self.control/'config.json',self.config)
        self.put(self.control/'received.json',dict(config_sha256=R.sha(R.raw(self.control/'config.json'))))
        relay = types.ModuleType('in_memory_committed_relay')
        relay.__file__ = 'not-installed-relay.py'
        self.enterContext(patch.dict(sys.modules,in_memory_committed_relay=relay))
        exec(compile(I.proposed('settlement_relay')[1],relay.__file__,'exec'),relay.__dict__)
        launch = Mock(side_effect=AssertionError('NO_SUBPROCESS_OR_DISPATCH'))
        before = R.raw(self.control/'completion.json')
        result = relay.recover_wrapper(self.root,self.control,launch)
        self.assertEqual(result['status'],K.STATUS)
        self.assertFalse(result['launched'])
        self.assertEqual(before,R.raw(self.control/'completion.json'))
        launch.assert_not_called()
        self.f.F.register.assert_not_called()

    def test_invalid_request_cannot_reach_relay_launch(self):
        self.request['failure'] = self.put(self.control/'completion.json',dict(
            status='EXISTING_NATIVE_CUSTODY_PENDING',error='PermissionError:unknown'))
        self.put(self.request_path,self.request)
        runner = types.ModuleType('in_memory_committed_runner_negative')
        runner.__file__ = 'not-installed-runner.py'
        with patch.dict(sys.modules,research_settlement_relay=R):
            exec(compile(I.proposed('settlement_runner')[1],runner.__file__,'exec'),runner.__dict__)
        with patch.object(runner,'module',side_effect=lambda root,ref,name:K if ref==self.helper_ref else A):
            with self.assertRaisesRegex(ValueError,'only_terminal_native_failure'):
                runner.committed_completion(self.root,self.control,self.config)
        self.assertFalse((self.control/'committed-reconciliation.json').exists())

    def test_relay_active_opt_in_handles_old_frozen_config_without_rewriting_it(self):
        self.config.pop('committed_reconcile')
        self.config['pinned_inputs'] = [self.adapter_ref]
        self.put(self.control/'config.json',self.config)
        self.put(self.control/'received.json',dict(config_sha256=R.sha(R.raw(self.control/'config.json'))))
        active = dict(self.config, schema_version='research_settlement_receiver_v1', enabled=True,
                      committed_reconcile=self.helper_ref, pinned_inputs=[self.adapter_ref,self.helper_ref])
        self.put(self.root/R.CONFIG,active)
        relay = types.ModuleType('in_memory_active_relay')
        relay.__file__ = 'not-installed-relay.py'
        self.enterContext(patch.dict(sys.modules,in_memory_active_relay=relay))
        exec(compile(I.proposed('settlement_relay')[1],relay.__file__,'exec'),relay.__dict__)
        before = R.raw(self.control/'config.json')
        launch = Mock(side_effect=AssertionError('NO_SUBPROCESS_OR_DISPATCH'))
        # Only the dynamic adapter loading is doubled; original verifier remains in A.
        with patch.object(relay,'checked',side_effect=lambda root,ref:
                b'import qualification_adapter as A\n_runtime=A._runtime\n_accepted=A._accepted\n'
                if ref==self.adapter_ref else R.checked(root,ref)):
            result = relay.reconcile(self.root,launch)
        self.assertEqual(result['status'],K.STATUS)
        self.assertEqual(before,R.raw(self.control/'config.json'))
        launch.assert_not_called()
        self.f.F.register.assert_not_called()

    def test_unknown_control_permissions_fail_closed(self):
        self.control.chmod(0o755)
        self.denied('protected_event_directory')

    def test_different_resource_identity_rejected(self):
        original = self.f.F.resource
        with patch.object(self.f.F,'resource',side_effect=lambda *args:
                dict(original(*args),resource_id='OTHER')):
            self.denied('same_decision_resource')

    def test_missing_opt_in_never_calls_helper_or_register(self):
        runner = types.ModuleType('in_memory_no_opt_in')
        with patch.dict(sys.modules,research_settlement_relay=R):
            exec(compile(I.proposed('settlement_runner')[1],'not-installed','exec'),runner.__dict__)
        with patch.object(runner,'module',side_effect=AssertionError('NO_HELPER')):
            self.assertIsNone(runner.committed_completion(self.root,self.control,{}))

if __name__ == '__main__':
    unittest.main(verbosity=2)
