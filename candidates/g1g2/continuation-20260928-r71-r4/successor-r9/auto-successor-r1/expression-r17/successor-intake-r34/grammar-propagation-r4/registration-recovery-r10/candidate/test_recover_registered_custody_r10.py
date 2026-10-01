"""Bounded data-only tests. No Root/HMAC/production authority is mocked as real."""
import ast
import copy
from contextlib import nullcontext
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

HERE=Path(__file__).resolve().parent
G=HERE.parents[1]
spec=importlib.util.spec_from_file_location('_r10',HERE/'recover_registered_custody_r10.py')
R=importlib.util.module_from_spec(spec);spec.loader.exec_module(R)
SNAP=G/'independent-review/r7-postdeploy'
before_path=SNAP/'snapshot/opt/quant-fabric'/R.FREEZE/'original-registry.preimage.json'
after_path=SNAP/'closure-snapshot/opt/quant-fabric'/R.LIVE


class Proof(unittest.TestCase):
    def setUp(self):
        self.before=before_path.read_bytes();self.after=after_path.read_bytes()
        assert R.digest(self.before)==R.BEFORE and R.digest(self.after)==R.AFTER
        pointer=R.decode(self.after)['development_supply']
        self.plan=dict(registry_before=self.before.decode(),registry_after=self.after.decode(),
            policy_reference={k:pointer[k] for k in ('path','sha256')},
            initial_material_reference=pointer['initial_material'],
            policy={'policy_id':'economic-loop-c01-finite-governed-successor-12'})
        self.result=dict(status='REGISTERED_READ_BACK_NOT_ACCEPTANCE',
            policy=self.plan['policy_reference'],initial_material=self.plan['initial_material_reference'],
            acceptance=False,economic_evidence=False)
        self.intent=R.decode((SNAP/'closure-snapshot/opt/quant-fabric'/R.CONTROL/'registration-intent.json').read_bytes())

    def check(self):
        R.transition_proof(self.plan,self.result,self.after,self.before,self.intent)

    def test_exact_actual_registry_pair_and_original_receiver_intent(self):
        self.check()

    def test_foreign_event_signature_and_manifest_reject(self):
        for key,value in (('event_id','foreign'),('registry_event_id','foreign'),
            ('signature',{}),('manifest',{}),('adapter',{})):
            with self.subTest(key=key):
                old=copy.deepcopy(self.intent);self.intent[key]=value
                with self.assertRaises(ValueError):self.check()
                self.intent=old

    def test_wrong_policy12_reference_reject(self):
        self.plan['policy_reference']['sha256']='f'*64
        with self.assertRaises(ValueError):self.check()

    def test_before_hash_and_later_writer_reject(self):
        with self.assertRaisesRegex(ValueError,'before_matches'):
            R.transition_proof(self.plan,self.result,self.after,b'foreign',self.intent)
        with self.assertRaisesRegex(ValueError,'later_registry'):
            R.transition_proof(self.plan,self.result,self.after+b' ',self.before,self.intent)

    def test_foreign_result_and_acceptance_claim_reject(self):
        for key,value in (('status','ACCEPTED'),('acceptance',True),('economic_evidence',True),
            ('policy',{}),('initial_material',{})):
            old=copy.deepcopy(self.result);self.result[key]=value
            with self.assertRaises(ValueError):self.check()
            self.result=old

    def test_nosig_original_authority_failure_no_receipt_or_register(self):
        with patch.object(R,'original_authority',side_effect=ValueError('original_signature_invalid')):
            with self.assertRaisesRegex(ValueError,'original_signature_invalid'):
                R.inspect(Path('/synthetic'),{})
        # No code path catches a verifier rejection and continues.
        tree=ast.parse((HERE/'recover_registered_custody_r10.py').read_bytes())
        inspect=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='inspect')
        self.assertFalse(any(isinstance(n,ast.Try) for n in ast.walk(inspect)))

    def graph_fixture(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root=Path(tmp.name).resolve()
        snapshot=root/'own/preimage.json';snapshot.parent.mkdir();snapshot.write_bytes(self.before)
        fixed=root/'own/input.json';fixed.write_bytes(b'fixed')
        before=R.reference(root,Path('own/preimage.json'))
        values=[{'files':[dict(path=R.LIVE,sha256=R.BEFORE),
            R.reference(root,Path('own/input.json')),before]}]
        return root,before,values

    def test_historical_ref_uses_exact_owned_snapshot_not_live_checked_override(self):
        root,before,values=self.graph_fixture()
        # No live Registry exists in this DATA-ONLY graph test. Production
        # inspect requires exact after/F proof BEFORE this classification.
        proof=R.immutable_graph(root,values,before)
        row=next(r for r in proof if r['path']==R.LIVE)
        self.assertEqual(row['semantics'],'HISTORICAL_F_REGISTRATION_PREIMAGE')
        self.assertEqual(row['immutable_snapshot'],before)

    def test_multiple_drift_wrong_live_hash_or_conflicting_ref_reject(self):
        root,before,values=self.graph_fixture()
        (root/'own/input.json').write_bytes(b'drift')
        with self.assertRaises(ValueError):R.immutable_graph(root,values,before)
        root,before,values=self.graph_fixture();values[0]['files'][0]['sha256']='f'*64
        with self.assertRaises(ValueError):R.immutable_graph(root,values,before)
        root,before,values=self.graph_fixture()
        values.append(dict(path=R.LIVE,sha256='f'*64))
        with self.assertRaisesRegex(ValueError,'conflicting'):R.immutable_graph(root,values,before)

    def test_missing_owned_preimage_or_foreign_ref_reject(self):
        root,before,values=self.graph_fixture();(root/before['path']).unlink()
        with self.assertRaises(ValueError):R.immutable_graph(root,values,before)
        root,before,values=self.graph_fixture()
        values.append(dict(path='../foreign',sha256='f'*64))
        with self.assertRaisesRegex(ValueError,'relative_scope'):R.immutable_graph(root,values,before)

    def phase_fixture(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root=Path(tmp.name).resolve()
        control=root/R.CONTROL;control.mkdir(parents=True)
        for name in ('config.json','event.json','provenance.json','registration-intent.json'):
            (control/name).write_bytes(b'{}')
        config=dict(runner={'path':'owned/runner','sha256':'r'},
            relay={'path':'owned/relay','sha256':'l'},receiving_epoch={'id':'synthetic'})
        parent=control/'fresh-phases/adapter-register/attempt-1';parent.mkdir(parents=True)
        req=dict(schema_version='runner_fresh_phase36_v1',root=str(root),directory=str(control),
            report=str(root/R.REPORT),operation='adapter-register',
            config=R.reference(root,R.CONTROL/'config.json'),event=R.reference(root,R.CONTROL/'event.json'),
            runner=config['runner'],relay=config['relay'],epoch=config['receiving_epoch'],
            provenance=R.reference(root,R.CONTROL/'provenance.json'),
            registration_intent=R.reference(root,R.CONTROL/'registration-intent.json'))
        (parent/'request.json').write_text(json.dumps(req))
        for name in ('stdout','stderr'):(parent/(name+'.raw')).write_bytes(b'')
        exit=dict(returncode=0,timed_out=False,error=None,no_automatic_retry=True,
            stdout=R.reference(root,(parent/'stdout.raw').relative_to(root)),
            stderr=R.reference(root,(parent/'stderr.raw').relative_to(root)))
        (parent/'exit.json').write_text(json.dumps(exit))
        result=dict(operation='adapter-register',request_sha256=R.digest((parent/'request.json').read_bytes()),
            result=self.result)
        (parent/'result.json').write_text(json.dumps(result))
        return root,parent,config,exit

    def test_exact_phase_request_result_exit_streams(self):
        root,_,config,_=self.phase_fixture()
        result,refs=R.phase_custody(root,config)
        self.assertEqual(result,self.result);self.assertEqual(len(refs),5)

    def test_nonzero_timeout_error_or_missing_result_reject(self):
        for key,value in (('returncode',1),('returncode',False),('timed_out',True),('error','OSError'),('no_automatic_retry',False)):
            root,parent,config,exit=self.phase_fixture();exit[key]=value
            (parent/'exit.json').write_text(json.dumps(exit))
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'success_exit'):
                R.phase_custody(root,config)
        root,parent,config,_=self.phase_fixture();(parent/'result.json').unlink()
        with self.assertRaises(ValueError):R.phase_custody(root,config)

    def test_multiple_phase_attempts_or_wrong_input_output_reject(self):
        root,parent,config,_=self.phase_fixture();parent.with_name('attempt-2').mkdir()
        with self.assertRaisesRegex(ValueError,'single_original'):R.phase_custody(root,config)
        root,parent,config,_=self.phase_fixture()
        result=R.decode((parent/'result.json').read_bytes());result['request_sha256']='f'*64
        (parent/'result.json').write_text(json.dumps(result))
        with self.assertRaisesRegex(ValueError,'result_binding'):R.phase_custody(root,config)
        root,parent,config,_=self.phase_fixture();(parent/'stdout.raw').write_bytes(b'foreign')
        with self.assertRaisesRegex(ValueError,'stream_identity'):R.phase_custody(root,config)

    def test_owned_receipt_exclusive_replay_rejects_no_live_completion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            with patch.multiple(R,HERE=root,EXPECTED=root):
                R.append_owned({'status':'SYNTHETIC_NOT_AUTHORITY'})
                before=(root/'recovery-readback.json').read_bytes()
                with self.assertRaisesRegex(ValueError,'receipt_reentry'):
                    R.append_owned({'changed':1})
                self.assertEqual((root/'recovery-readback.json').read_bytes(),before)
                self.assertFalse((root/'completion.json').exists())

    def test_original_epoch_guard_executes_before_existing_completion(self):
        path=G/'future-receiver-r7/candidate/research_settlement_relay_r37.py'
        self.assertEqual(R.digest(path.read_bytes()),'db40b2db3240dfd10f179ce8581ff7976a3b702fb42009feb36ae3b4b97eea22')
        tree=ast.parse(path.read_bytes())
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='epoch_pending')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();state=root/'state';state.mkdir(mode=0o700)
            directory=state/'event';directory.mkdir();(directory/'completion.json').write_bytes(b'{}')
            authority=Mock(side_effect=ValueError('receiver_resource34:reference_hash'))
            namespace=dict(STATE='state',physical=lambda r,p:r/p,require=R.require,
                locked=lambda _:nullcontext(),epoch_authority=authority)
            exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),namespace)
            with self.assertRaisesRegex(ValueError,'reference_hash'):
                namespace['epoch_pending'](root,{},Mock())
            authority.assert_called_once_with(root,{},observe=True)

    def test_production_verifier_no_register_sign_dispatch_or_oldcompletion_write(self):
        tree=ast.parse((HERE/'recover_registered_custody_r10.py').read_bytes())
        attrs={n.func.attr for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)}
        self.assertTrue(attrs.isdisjoint({'register','sign','enqueue','stop_owners','build_proposal_package','observer_candidate'}))
        calls=ast.unparse(tree)
        self.assertIn('f.validate_plan(root, plan, live=False)',calls)
        self.assertIn('f.durable_inputs(root, plan, native, limits)',calls)
        self.assertIn('f.receipt_for(plan)',calls)
        self.assertNotIn("'completion.json'",calls)
        self.assertIn('runtime_receiver_qualified=False',calls)

    def test_assembler_diff_only_removes_live_additional_ref(self):
        source=(G/'future-inputs-r8/assemble_main_inputs_r8.py').read_text()
        changed=source.replace('additional_files=[self_ref, request_ref, registry_ref, guard.NATIVE_TEMPLATE,',
            'additional_files=[self_ref, request_ref, guard.NATIVE_TEMPLATE,')
        self.assertNotEqual(source,changed)
        self.assertIn('registry_bytes = watch(registry_ref)',changed)
        self.assertIn("save('original-registry.preimage.json', registry_bytes)",changed)
        compile(changed,'<prospective-assembler-single-ref-removal>','exec')


if __name__=='__main__':
    unittest.main(verbosity=2)
