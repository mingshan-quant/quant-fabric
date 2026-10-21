"""Actual R2 file/readiness boundaries on newly owned local tempFS.

UID/protected-path/preflight and child outputs are explicit local fixtures.
The readiness parser/file hashing is actual Source; no original business call,
Root/IMDS/systemd or real Registry is accessed.
"""
from pathlib import Path
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

D=Path(__file__).resolve().parents[1]
_ci_values=__import__('runpy').run_path(str(Path(__file__).resolve().parents[1]/'tests/source_fixtures/owned_v2/gen13_m/synthetic_support.py'))
class _Support:
 def __getattr__(self,k):return _ci_values[k]
_ci=_Support()

P=D/'tools/root_ops/original_cron/R4/Main_original_cron_budgeted_bridge_R2.Source.py'
spec=importlib.util.spec_from_file_location('R2_actual_readiness',P)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class ReadinessFiles(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.folder='11_packages/research_supply/economic-loop-c01-finite-det-local-fixture-e1'
        self.policy_path=self.folder+'/policy.json'
        self.program_path=self.folder+'/requests/001/active-program.json'
        self.registry_path='09_configs/research_programs_v1.json'
        self.policy={'schema_version':'deterministic_research_allocation_v1','epoch':1}
        self.policy_ref=self.write(self.policy_path,self.policy)
        self.program={'schema_version':'governed_research_program_v1','program_id':'local-fixed',
                      'deterministic_grant':self.policy_ref}
        self.program_ref=self.write(self.program_path,self.program)
        self.registry={'schema_version':'governed_research_program_registry_v1',
            'development_supply':dict(self.policy_ref,enabled=True),
            'programs':[dict(self.program_ref,enabled=True)]}
        self.write(self.registry_path,self.registry)
        def protected(relative,directory=False):
            p=self.root/relative
            if p.resolve()!=p or not p.is_relative_to(self.root):raise ValueError('local_fixture_path')
            if not p.exists():raise FileNotFoundError(p)
            return p
        for name,value in [('ROOT',self.root),('protected_path',protected)]:
            active=patch.object(m,name,value);active.start();self.addCleanup(active.stop)
    def write(self,relative,value):
        path=self.root/relative;path.parent.mkdir(parents=True,exist_ok=True)
        raw=(json.dumps(value,sort_keys=True)+'\n').encode();path.write_bytes(raw)
        return {'path':relative,'sha256':hashlib.sha256(raw).hexdigest()}
    def sync_registry(self):self.write(self.registry_path,self.registry)
    def sync_program(self):
        self.program_ref=self.write(self.program_path,self.program)
        self.registry['programs']=[dict(self.program_ref,enabled=True)];self.sync_registry()
    def test_matching_actual_files_are_hint_only(self):
        r=m.current_registry_readiness()
        self.assertTrue(r['ready']);self.assertIn('HINT_ONLY',r['status'])
        self.assertEqual(r['policy'],self.policy_ref);self.assertEqual(r['program'],self.program_ref)
        self.assertNotIn('authorized',r);self.assertNotIn('task_id',r)
    def test_disabled_no_program_and_old_bound_program_are_known_waits(self):
        for change,status in [
            (lambda r:r['development_supply'].update(enabled=False),'WAIT_CURRENT_SUPPLY_DISABLED_NO_CHILD'),
            (lambda r:r.update(programs=[]),'WAIT_CURRENT_PROGRAM_NOT_MATERIALIZED_NO_CHILD')]:
            with self.subTest(status=status):
                original=copy.deepcopy(self.registry);change(self.registry);self.sync_registry()
                self.assertEqual(m.current_registry_readiness(),{'ready':False,'status':status})
                self.registry=original
        self.program['deterministic_grant']=dict(self.policy_ref,sha256='0'*64);self.sync_program()
        self.assertEqual(m.current_registry_readiness(),{'ready':False,
            'status':'WAIT_CURRENT_POLICY_PROGRAM_UNBOUND_NO_CHILD'})
    def test_registry_malformed_types_schema_and_ambiguous_active_are_unknown(self):
        cases=[lambda r:r.update(schema_version='other'),
            lambda r:r['development_supply'].update(enabled=1),
            lambda r:r['programs'][0].pop('enabled'),
            lambda r:r['programs'][0].update(enabled='yes'),
            lambda r:r['programs'].append(copy.deepcopy(r['programs'][0]))]
        for change in cases:
            with self.subTest(change=change):
                original=copy.deepcopy(self.registry);change(self.registry);self.sync_registry()
                with self.assertRaises(ValueError):m.current_registry_readiness()
                self.registry=original
    def test_strict_json_duplicate_and_nonfinite_at_all_three_objects(self):
        for relative in [self.registry_path,self.policy_path,self.program_path]:
            path=self.root/relative;original=path.read_bytes()
            for raw in [b'{"enabled":false,"enabled":true}',b'{"x":NaN}',b'[]',b'{']:
                with self.subTest(relative=relative,raw=raw):
                    path.write_bytes(raw)
                    with self.assertRaises(ValueError):m.current_registry_readiness()
            path.write_bytes(original)
    def test_policy_and_program_wrong_hash_or_missing_file_never_wait(self):
        for ref_location,relative in [('development_supply',self.policy_path),('programs',self.program_path)]:
            original=copy.deepcopy(self.registry)
            row=self.registry[ref_location] if ref_location=='development_supply'else self.registry['programs'][0]
            row['sha256']='0'*64;self.sync_registry()
            with self.assertRaisesRegex(ValueError,'WHOLE'):m.current_registry_readiness()
            self.registry=original;self.sync_registry()
            path=self.root/relative;raw=path.read_bytes();path.unlink()
            with self.assertRaises(FileNotFoundError):m.current_registry_readiness()
            path.write_bytes(raw)
    def test_fixed_namespace_path_and_sha_shape_rejected_before_read(self):
        for bad in ['/tmp/policy.json','../policy.json','09_configs/private.json',
                    self.policy_path.replace('/policy','//policy'),
                    self.policy_path.replace('/policy','/./policy')]:
            with self.subTest(bad=bad):
                self.registry['development_supply']['path']=bad;self.sync_registry()
                with self.assertRaisesRegex(ValueError,'READINESS_REF'):m.current_registry_readiness()
        self.registry['development_supply']=dict(self.policy_ref,enabled=True,sha256='X'*64);self.sync_registry()
        with self.assertRaisesRegex(ValueError,'READINESS_REF'):m.current_registry_readiness()
    def test_changed_final_registry_is_unknown(self):
        actual=m.read_dynamic_object;reads=0
        def read(relative,cap):
            nonlocal reads
            if relative==self.registry_path:
                reads+=1
                if reads==2:self.registry['local_change']=True;self.sync_registry()
            return actual(relative,cap)
        with patch.object(m,'read_dynamic_object',read):
            with self.assertRaisesRegex(ValueError,'READINESS_REGISTRY_CHANGED'):m.current_registry_readiness()
        self.assertEqual(reads,2)
    def test_object_cap_and_valid_policy_program_shapes(self):
        with self.assertRaisesRegex(ValueError,'READINESS_OBJECT_SHAPE'):m.read_dynamic_object(self.registry_path,1)
        for change in [lambda p:p.update(epoch=True),lambda p:p.update(epoch=4),
                       lambda p:p.update(schema_version='other')]:
            original=copy.deepcopy(self.policy);change(self.policy)
            self.policy_ref=self.write(self.policy_path,self.policy)
            self.registry['development_supply']=dict(self.policy_ref,enabled=True);self.sync_registry()
            with self.assertRaisesRegex(ValueError,'READINESS_POLICY_SHAPE'):m.current_registry_readiness()
            self.policy=original


class WrapperOrdering(ReadinessFiles):
    # Each inherited file check remains real; wrapper process/UID/preflight use
    # only explicit local fixtures. This class runs only its own state methods.
    def setUp(self):
        super().setUp();self.calls=0;self.preflight_calls=0
        (self.root/Path(m.PRIVATE_REL).parent).mkdir(parents=True)
        self.value={'status':'WAIT_CURRENT_QUALIFIED_SCOPE_OR_POLICY','reason':'fixture','task_write':False}
        self.rc=0
        original_fstat=os.fstat
        def fstat(fd):
            s=original_fstat(fd);fields={n:getattr(s,n)for n in dir(s)if n.startswith('st_')};fields['st_uid']=0
            return types.SimpleNamespace(**fields)
        def preflight():self.preflight_calls+=1;return {'explicit_fixture':True}
        def spawn(args,limits):
            self.calls+=1;self.assertEqual(args,m.fixed_argv())
            return {'status':'CHILD_RETURNED','returncode':self.rc,
                'stdout':json.dumps(self.value).encode()if self.rc==0 else b'',
                'stderr':b''if self.rc==0 else b'local unknown fixture',
                'owned_pid':99999,'terminated_own_session':False}
        for active in [patch.object(m,'preflight',preflight),patch.object(m,'_r9_spawn_bounded',spawn),
            patch.object(os,'geteuid',return_value=0),patch.object(os,'fstat',side_effect=fstat),
            patch.object(sys,'argv',[str(P)])]:
            active.start();self.addCleanup(active.stop)
    def call(self):
        out=io.StringIO()
        with contextlib.redirect_stdout(out):rc=m.main()
        return rc,json.loads(out.getvalue())
    def test_state_readiness_wait_no_child_or_intent_then_ready_one_child(self):
        self.registry['programs']=[];self.sync_registry()
        rc,value=self.call();self.assertEqual(rc,0);self.assertIn('WAIT_',value['status'])
        self.assertEqual(self.calls,0);self.assertFalse((self.root/m.PRIVATE_REL/'HEAD.json').exists())
        self.assertEqual(list((self.root/m.PRIVATE_REL).glob('attempt-*')),[])
        self.registry['programs']=[dict(self.program_ref,enabled=True)];self.sync_registry()
        self.assertEqual(self.call()[0],0);self.assertEqual(self.calls,1)
        intent=json.loads((self.root/m.PRIVATE_REL/'attempt-00000001/INTENT.json').read_bytes())
        self.assertTrue(intent['readiness_hint']['ready']);self.assertTrue(intent['one_owned_child'])
    def test_state_unknown_head_precedes_preflight_and_readiness(self):
        self.rc=1;self.assertEqual(self.call()[0],2);self.assertEqual(self.calls,1)
        prior=(self.root/m.PRIVATE_REL/'HEAD.json').read_bytes();before=self.preflight_calls
        with patch.object(m,'current_registry_readiness',side_effect=AssertionError('must not run')):
            rc,value=self.call()
        self.assertEqual(rc,2);self.assertEqual(value['status'],'HOLD_UNRESOLVED_PRIOR_STATUS_FIRST_NO_CHILD')
        self.assertEqual(self.preflight_calls,before);self.assertEqual(self.calls,1)
        self.assertEqual((self.root/m.PRIVATE_REL/'HEAD.json').read_bytes(),prior)
    def test_state_bad_registry_hold_does_not_replace_prior_known_head(self):
        self.assertEqual(self.call()[0],0);prior=(self.root/m.PRIVATE_REL/'HEAD.json').read_bytes()
        (self.root/self.registry_path).write_bytes(b'{"x":')
        rc,value=self.call();self.assertEqual(rc,2);self.assertEqual(self.calls,1)
        self.assertEqual(value['status'],'HOLD_READINESS_UNKNOWN_NO_CHILD')
        self.assertEqual((self.root/m.PRIVATE_REL/'HEAD.json').read_bytes(),prior)
    def test_state_preflight_fail_precedes_readiness_and_no_child(self):
        with (patch.object(m,'preflight',side_effect=ValueError('local budget/source preflight rejection')),
             patch.object(m,'current_registry_readiness',side_effect=AssertionError('must not run'))):
            with self.assertRaises(ValueError):self.call()
        self.assertEqual(self.calls,0);self.assertFalse((self.root/m.PRIVATE_REL/'HEAD.json').exists())


if __name__=='__main__':
    suite=unittest.TestSuite()
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ReadinessFiles))
    for name in sorted(WrapperOrdering.__dict__):
        if name.startswith('test_state_'):suite.addTest(WrapperOrdering(name))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
