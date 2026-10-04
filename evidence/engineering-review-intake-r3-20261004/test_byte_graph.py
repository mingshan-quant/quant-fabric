"""Original byte checks and candidate binding stage, never full auth positive."""
import ast
import copy
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from byte_graph_probe import Graph,GUARD,GUARD_SHA,forbidden,probe
R2=Path(os.environ.get('QF_INTAKE_R2','/workspace/engineering-review-intake-r2'))
R2_SHA='3fdf56d4c72ea6ba8d93d3225523b44fcb268056b949848bdee6592357c804f7'
HERE=Path(__file__).resolve().parent

class ByteGraph(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.addCleanup(patch.stopall)
        patch('subprocess.run',forbidden).start();patch('subprocess.Popen',forbidden).start()
    def graph(self,epoch=False):return Graph(self.root,epoch)
    def old(self):
        path=R2/'candidate/engineering_review_receiver.py'
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),R2_SHA)
        spec=importlib.util.spec_from_file_location('_old_intake_r2',path)
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        return m
    def assert_original(self,g):
        self.assertEqual(hashlib.sha256(GUARD.read_bytes()).hexdigest(),GUARD_SHA)
        self.assertEqual(str(g.guard.ROOT),'/opt/quant-fabric')
    def test_legacy_and_epoch_construct_and_parse_once_in_finite_order(self):
        for epoch in (False,True):
            with tempfile.TemporaryDirectory() as directory:
                g=Graph(directory,epoch);summary=g.summary();self.assert_original(g)
                self.assertEqual(summary['construction_order'],['U','Q','C','M','R','B','A'])
                context=g.original_context()
                self.assertNotEqual(g.admission_ref['sha256'],g.manifest_ref['sha256'])
                self.assertEqual(context['revision']['manifest'],g.manifest_ref)
                self.assertEqual(g.dispatch()['native_resource']['revision_ref'],g.revision_ref)
                self.assertEqual(g.receiver.strict(g.receiver.checked(g.root,g.balance_ref))['resource_revision'],g.revision_ref)
    def test_r2_mutual_admission_resource_pin_cycle_reproduced_with_actual_reads(self):
        g=self.graph();original_revision=g.guard.decode(g.guard.checked(g.root,g.revision_ref))
        m=g.guard.decode(g.guard.checked(g.root,g.manifest_ref))
        m['engineering_review_dispatch']={'native_resource':{'revision_ref':g.revision_ref}}
        m1=g.freeze('SYNTHETIC_R2_P1',g.manifest_ref['path'],m)
        # R0 still points to P0, which has changed to P1.
        with self.assertRaisesRegex(ValueError,'reference_hash'):g.original_context()
        r=copy.deepcopy(original_revision);r['manifest']=m1
        r1=g.freeze('SYNTHETIC_R2_R1',g.revision_ref['path'],r)
        # Original projection is valid again, but P1's R0 SHA is stale.
        checked_r=g.guard.decode(g.guard.checked(g.root,r1));g.stage(g.root,r1,checked_r)
        with self.assertRaisesRegex(ValueError,'reference_hash'):
            g.guard.checked(g.root,m['engineering_review_dispatch']['native_resource']['revision_ref'])
        m['engineering_review_dispatch']['native_resource']['revision_ref']=r1
        g.freeze('SYNTHETIC_R2_P2',m1['path'],m)
        with self.assertRaisesRegex(ValueError,'reference_hash'):
            g.stage(g.root,r1,g.guard.decode(g.guard.checked(g.root,r1)))
    def test_r2_balance_cycle_reproduced_with_original_projection_and_old_exact_cost_guard(self):
        g=self.graph();r=g.guard.decode(g.guard.checked(g.root,g.revision_ref))
        c=g.guard.decode(g.guard.checked(g.root,g.config_ref));b=g.receiver.strict(g.receiver.checked(g.root,g.balance_ref))
        c['native_review_cost_bound']['balance']=g.balance_ref
        c1=g.freeze('SYNTHETIC_R2_C1',g.config_ref['path'],c)
        r['configuration']=c1
        m=g.guard.decode(g.guard.checked(g.root,g.manifest_ref))
        m.update(receiver_operating_config=c,receiver_operating_resource={k:v for k,v in r.items() if k not in ('schema_version','manifest')})
        m1=g.freeze('SYNTHETIC_R2_M1',g.manifest_ref['path'],m);r['manifest']=m1
        r1=g.freeze('SYNTHETIC_R2_R1',g.revision_ref['path'],r)
        g.stage(g.root,r1,g.guard.decode(g.guard.checked(g.root,r1)))
        old=self.old();tree=ast.parse((R2/'candidate/engineering_review_receiver.py').read_text())
        body=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='native_resource').body
        gate=next(n for n in body if any(isinstance(x,ast.Constant) and x.value=='remaining_balance_or_cost_cap' for x in ast.walk(n)))
        fn=ast.parse('def _old_real_cost_gate(n,quote,balance,maximum):\n    pass').body[0];fn.body=[copy.deepcopy(gate)]
        ns=dict(vars(old));exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),str(R2/'candidate/engineering_review_receiver.py'),'exec'),ns)
        quote=g.receiver.strict(g.receiver.checked(g.root,g.quote))
        with self.assertRaisesRegex(ValueError,'remaining_balance_or_cost_cap'):
            ns[fn.name]({'revision_ref':r1},quote,b,1)
        b['resource_revision']=r1;g.freeze('SYNTHETIC_R2_B1',g.balance_ref['path'],b)
        with self.assertRaisesRegex(ValueError,'reference_pin'):
            old.checked(g.root,c['native_review_cost_bound']['balance'])
    def test_original_projection_rejects_modified_manifest_body_without_disabling_pin(self):
        g=self.graph();r=g.guard.decode(g.guard.checked(g.root,g.revision_ref))
        m=g.guard.decode(g.guard.checked(g.root,g.manifest_ref));m['receiver_operating_resource']['limits']['global_total']=999
        mr=g.freeze('BAD_M',g.manifest_ref['path'],m);r['manifest']=mr;rr=g.freeze('BAD_R',g.revision_ref['path'],r)
        with self.assertRaisesRegex(ValueError,'signed_revision_body'):
            g.stage(g.root,rr,g.guard.decode(g.guard.checked(g.root,rr)))
    def test_original_config_self_reference_and_wrong_resource_path_still_reject(self):
        g=self.graph();r=g.guard.decode(g.guard.checked(g.root,g.revision_ref));c=g.guard.decode(g.guard.checked(g.root,g.config_ref))
        c['engineering_manifest']=g.admission_ref
        cr=g.freeze('BAD_C',g.config_ref['path'],c);r['configuration']=cr
        m=g.guard.decode(g.guard.checked(g.root,g.manifest_ref));m['receiver_operating_resource']={k:v for k,v in r.items() if k not in ('schema_version','manifest')};m['receiver_operating_config']=c
        mr=g.freeze('BAD_M',g.manifest_ref['path'],m);r['manifest']=mr;rr=g.freeze('BAD_R',g.revision_ref['path'],r)
        with self.assertRaisesRegex(ValueError,'configuration_body_no_cycle'):
            g.stage(g.root,rr,g.guard.decode(g.guard.checked(g.root,rr)))
        with self.assertRaisesRegex(ValueError,'revision_scope'):
            g.stage(g.root,dict(rr,path='04_reports/SYNTHETIC/pretend-resource.json'),r)
    def test_late_admission_or_balance_pin_drift_does_not_mutate_original_resource(self):
        g=self.graph();before=[g.guard.checked(g.root,ref) for ref in (g.config_ref,g.manifest_ref,g.revision_ref)]
        p=g.guard.physical(g.root,g.admission_ref['path']);p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'reference_pin'):g.dispatch()
        p=g.guard.physical(g.root,g.balance_ref['path']);p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'reference_pin'):
            g.receiver.checked(g.root,g.balance_ref)
        self.assertEqual(before,[g.guard.checked(g.root,ref) for ref in (g.config_ref,g.manifest_ref,g.revision_ref)])
    def test_admission_cannot_impersonate_original_manifest_or_retarget_role(self):
        g=self.graph();d=g.dispatch();d['native_resource']['resource_manifest']={k:g.admission_ref[k] for k in ('path','sha256')}
        with self.assertRaisesRegex(ValueError,'original_resource_manifest_distinct'):g.candidate_stage(d)
        request=copy.deepcopy(g.request);request['target_manifest']=g.admission_ref
        with self.assertRaisesRegex(ValueError,'original_qualification_target'):g.candidate_stage(request=request)
        d=g.dispatch();d['native_resource']['purpose_name']='governance'
        with self.assertRaisesRegex(ValueError,'original_qualification_only'):g.candidate_stage(d)
    def test_old_balance_in_configuration_shape_rejected(self):
        g=self.graph();context=g.original_context();context['configuration']['native_review_cost_bound']['balance']=g.balance_ref
        with self.assertRaisesRegex(ValueError,'acyclic_cost_specification_required'):g.candidate_stage(context=context)
    def test_balance_wrong_revision_no_upper_cap_insufficient_or_expired_fail_closed(self):
        for case in ('wrong_revision','no_cap','insufficient','expired','wrong_provider'):
            with tempfile.TemporaryDirectory() as directory:
                g=Graph(directory);context=g.original_context();d=g.dispatch()
                if case=='no_cap':
                    upper=g.guard.decode(g.guard.checked(g.root,g.upper));upper['authorization']={}
                    u=g.freeze('BAD_UPPER',g.upper['path'],upper);context['revision']['upper_config']=u
                    error='original_upper_cost_permission_missing'
                else:
                    b=g.receiver.strict(g.receiver.checked(g.root,g.balance_ref))
                    if case=='wrong_revision':b['resource_revision']=dict(g.revision_ref,sha256='0'*64);error='remaining_balance_or_cost_cap'
                    elif case=='insufficient':b['available_for_resource']=0;error='remaining_balance_or_cost_cap'
                    elif case=='expired':b['valid_until']='2026-10-03T00:00:00Z';error='cost_quote_or_balance_expired'
                    else:b['provider']='SYNTHETIC_WRONG';error='provider_quote_balance_identity'
                    ref=g.freeze('BAD_BALANCE',g.balance_ref['path'],b);d['cost_balance']=g.full(ref)
                with self.assertRaisesRegex(ValueError,error):g.candidate_stage(d,context)
    def test_actual_guard_root_gate_not_claimed_as_later_contract_verification(self):
        g=self.graph()
        with self.assertRaisesRegex(ValueError,'actual_root'):g.guard.validate(g.root,g.revision_ref)
        self.assert_original(g)
        # Production native_resource STILL calls that exact unmodified validator.
        d=g.dispatch();ref=g.freeze('REAL_SOURCE','04_reports/SYNTHETIC/guard.py',{},original=False)
        path=g.guard.physical(g.root,ref['path']);path.write_bytes(GUARD.read_bytes())
        d['native_resource']['guard']=g.full(g.guard.reference(g.root,path))
        with self.assertRaisesRegex(ValueError,'actual_root'):
            g.receiver.native_resource(g.root,g.request,d,g.now)
    def test_only_binding_protocol_changed_not_native_claim_capture_or_result_stages(self):
        fn=lambda p:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef)}
        a,b=fn(R2/'candidate/engineering_review_receiver.py'),fn(HERE/'candidate/engineering_review_receiver.py')
        self.assertEqual(set(b)-set(a),{'original_resource_bindings'})
        self.assertEqual({k for k in a if a[k]!=b[k]},{'native_resource'})

if __name__=='__main__':unittest.main()
