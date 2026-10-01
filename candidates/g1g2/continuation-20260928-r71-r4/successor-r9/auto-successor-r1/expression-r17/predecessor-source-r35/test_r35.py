"""Synthetic unit counterexamples only. No root main, HMAC claim or production acceptance."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import contracts as C

HERE = Path(__file__).resolve().parent

def sha(body):
    return hashlib.sha256(body).hexdigest()

def enc(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()

def extract(name, namespace):
    tree = ast.parse((HERE / 'deploy.py').read_text())
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), 'synthetic-deploy-function', 'exec'), namespace)
    return namespace[name]

def old_scope():
    pins = {'research_supply_migration.py': C.MIGRATION_SHA, C.SOURCE: C.OLD_SOURCE_SHA}
    pins.update({'fixture_source_%02d.py' % i: sha(('source-%d' % i).encode()) for i in range(22)})
    return dict(schema_version='synthetic', policy={'path':'policy.json','sha256':'a'*64},
        policy_id='same-policy', original_descriptors={'historical':'same'},
        original_source_pins=dict(list(pins.items())[:17]), replacement_source_pins=pins,
        replacement_descriptors={'consumer_version':{'path':'old-descriptor.json','sha256':'b'*64}},
        effects={'new_allocation':False}, reviewed_terminal_transition={'max_trials':1},
        proposal_layout_resume={'path':'layout.json','sha256':'c'*64},
        historical_expression_migration={'path':'expression.json','sha256':'d'*64},
        expression_capability={'operators':['add','subtract','divide']}, renderer_revision={'same':True})

class ContractTests(unittest.TestCase):
    def setUp(self):
        self.old = old_scope()
        self.new = copy.deepcopy(self.old)
        self.new['replacement_source_pins'][C.SOURCE] = C.SOURCE_SHA
    def check(self):
        C.scope_delta(self.old, self.new, self.old['replacement_source_pins'])
    def test_exact_one_source_delta_and_historical17(self):
        self.check()
        self.assertEqual(len(self.new['original_source_pins']),17)
        self.assertEqual(self.new['original_source_pins'],self.old['original_source_pins'])
    def test_changed_M_refused(self):
        self.new['replacement_source_pins']['research_supply_migration.py']='f'*64
        with self.assertRaisesRegex(ValueError,'F_only_exact_delta'):self.check()
    def test_wrong_F_hash_refused(self):
        self.new['replacement_source_pins'][C.SOURCE]='f'*64
        with self.assertRaisesRegex(ValueError,'F_only_exact_delta'):self.check()
    def test_historical17_is_not_current24_CAS(self):
        with self.assertRaisesRegex(ValueError,'current24_CAS_not_historical'):
            C.scope_delta(self.old,self.new,self.old['original_source_pins'])
    def test_every_unchanged_scope_key(self):
        for key in self.old.keys()-{'replacement_source_pins','replacement_descriptors'}:
            with self.subTest(key=key):
                new=copy.deepcopy(self.new);new[key]={'unauthorized':True}
                with self.assertRaisesRegex(ValueError,'unchanged_scope_authority'):
                    C.scope_delta(self.old,new,self.old['replacement_source_pins'])
    def test_added_or_removed_scope_key(self):
        self.new['new_authority']=True
        with self.assertRaisesRegex(ValueError,'unchanged_scope_authority'):self.check()
    def test_descriptor_only_F_hash_changes(self):
        value={'rules':['unchanged'], 'sources':[{'path':'10_scripts/'+n,'sha256':p}
             for n,p in self.old['replacement_source_pins'].items()]}
        actual=C.descriptor_delta(value,self.old['replacement_source_pins'],self.new['replacement_source_pins'])
        expected=copy.deepcopy(value);expected['sources'][1]['sha256']=C.SOURCE_SHA
        self.assertEqual(actual,expected);self.assertEqual(value['sources'][1]['sha256'],C.OLD_SOURCE_SHA)
    def test_descriptor_stale_M_refused(self):
        value={'sources':[{'path':'10_scripts/research_supply_migration.py','sha256':'e'*64}]}
        with self.assertRaisesRegex(ValueError,'descriptor_current_source'):
            C.descriptor_delta(value,self.old['replacement_source_pins'],self.new['replacement_source_pins'])
    def test_max_refs_and_duplicates(self):
        rows=[{'path':str(i)} for i in range(C.MAX_REFS)]
        self.assertEqual(C.bounded_refs(rows),rows)
        for bad in ([],rows+[{'path':'extra'}],rows+[rows[0]], [rows[0],rows[0]]):
            with self.assertRaisesRegex(ValueError,'bounded_unique'):C.bounded_refs(bad)
    def test_candidate_exact_bytes_and_other_AST_unchanged(self):
        self.assertEqual(sha((HERE/C.SOURCE).read_bytes()),C.SOURCE_SHA)
        old=ast.parse((HERE.parent/'source/10_scripts'/C.SOURCE).read_text())
        new=ast.parse((HERE/C.SOURCE).read_text())
        for tree in (old,new):
            tree.body=[n for n in tree.body if not isinstance(n,ast.FunctionDef) or n.name!='settled_predecessor']
        self.assertEqual(ast.dump(old),ast.dump(new))

    def test_live_probe_actual_F_call_after_all24_checks(self):
        tree=ast.parse((HERE/'live_probe.py').read_text())
        main=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        calls=[n for n in ast.walk(main) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)
               and n.func.attr=='settled_predecessor']
        self.assertEqual(len(calls),1)
        call=calls[0]
        self.assertEqual(ast.unparse(call),"F.settled_predecessor(ROOT, scope['policy'], registry)")
        loop=next(n for n in main.body if isinstance(n,ast.For))
        self.assertGreater(call.lineno,loop.end_lineno)
        registry=next(n for n in main.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='registry' for t in n.targets))
        self.assertEqual(ast.unparse(registry.value),"S.load(ROOT / '09_configs/research_programs_v1.json')")
        marker=next(n for n in main.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Subscript)
              and isinstance(t.slice,ast.Constant) and t.slice.value=='predecessor_custody_verified' for t in n.targets))
        self.assertGreater(marker.lineno,call.lineno);self.assertIs(marker.value.value,True)

class TransitionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='synthetic-r35-',dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.base=self.root/'expression-r17'
        self.here=self.base/'predecessor-source-r35';self.old=self.base/'reviewed-terminal-r31'
        def put(path,value):
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(value if isinstance(value,bytes) else enc(value))
            return self.ref(path)
        self.put=put
        self.ref=lambda p:dict(path=str(p.relative_to(self.root)),sha256=sha(p.read_bytes()))
        self.scope=old_scope()
        for name in self.scope['replacement_source_pins']:
            if name==C.SOURCE:body=(HERE.parent/'source/10_scripts'/name).read_bytes()
            elif name=='research_supply_migration.py':body=(HERE.parent/'reviewed-terminal-r31'/name).read_bytes()
            else:body=('source-%d'%int(name.removeprefix('fixture_source_').removesuffix('.py'))).encode()
            self.assertEqual(sha(body),self.scope['replacement_source_pins'][name])
            put(self.root/'10_scripts'/name,body)
        self.descriptor={'sources':[{'path':'10_scripts/'+n,'sha256':pin} for n,pin in self.scope['replacement_source_pins'].items()], 'rules':['same']}
        self.scope['replacement_descriptors']['consumer_version']=put(self.old/'review/consumer_version.json',self.descriptor)
        old_scope_ref=put(self.old/'review/consumer_migration_scope.json',self.scope)
        self.owners={'schema_version':'research_consumer_owner_scope_v1','import_modules':{},'entrypoints':{str(self.old/'live_probe.py'):'1'*64}}
        old_owner_ref=put(self.old/'review/consumer_owner_scope.json',self.owners)
        prefix=' '.join([str(self.old/'review'/n)+' '+ref['sha256'] for n,ref in
                [('consumer_migration_scope.json',old_scope_ref),('consumer_owner_scope.json',old_owner_ref)]])
        self.acceptance=self.here/'synthetic-qualification.json';put(self.acceptance,{'synthetic_unit_input':True})
        prior_acceptance=put(self.old/'acceptance.json',{'synthetic_unit_input':True})
        migration=put(self.old/'accepted/consumer_migration.json',{'scope':self.scope,'acceptance':prior_acceptance})
        history=put(self.root/'history.json',{'unchanged':True})
        receiver=put(self.root/'receiver.json',{'unchanged':True})
        self.oldplan={'new_prefix':prefix,'old_prefix':'historic','launchers':[],
                      'receiver_config_unchanged':receiver,'unchanged_production_owner_pins':{}}
        for i in range(4):
            target=self.root/('launcher%d'%i);body=(prefix+'\nowner-code').encode();put(target,body)
            self.oldplan['launchers'].append(dict(target=str(target),after_sha256=sha(body)))
        self.prior={'consumer_migration_scope':self.scope,'consumer_owner_scope':self.owners,
                    'launcher_plan':self.oldplan,'history_unchanged':{history['path']:history['sha256']}}
        prior_ref=put(self.old/'review/manifest.json',self.prior)
        self.m={'registry_role':'CURRENT_FROZEN_DELIVERY','manifest_id':'synthetic-only','files':[],
                'changed_source_count':1,'prior_manifest':prior_ref,'prior_acceptance':prior_acceptance,
                'prior_migration':migration,'original_source_pins':copy.deepcopy(self.scope['replacement_source_pins']),
                'history_unchanged':copy.deepcopy(self.prior['history_unchanged'])}
        new=copy.deepcopy(self.scope);new['replacement_source_pins'][C.SOURCE]=C.SOURCE_SHA
        new['replacement_descriptors']['consumer_version']=put(self.here/'review/consumer_version.json',
             C.descriptor_delta(self.descriptor,self.scope['replacement_source_pins'],new['replacement_source_pins']))
        put(self.here/C.SOURCE,(HERE/C.SOURCE).read_bytes());self.m['candidate_source']=self.ref(self.here/C.SOURCE)
        new_scope_ref=put(self.here/'review/consumer_migration_scope.json',new)
        put(self.here/'live_probe.py',b'synthetic inert entry')
        owners=C.owner_delta(self.owners,str(self.old/'live_probe.py'),str(self.here/'live_probe.py'),sha((self.here/'live_probe.py').read_bytes()))
        new_owner_ref=put(self.here/'review/consumer_owner_scope.json',owners)
        newprefix=prefix.replace(str(self.old/'review/consumer_migration_scope.json'),str(self.here/'review/consumer_migration_scope.json')).replace(old_scope_ref['sha256'],new_scope_ref['sha256'])
        newprefix=newprefix.replace(str(self.old/'review/consumer_owner_scope.json'),str(self.here/'review/consumer_owner_scope.json')).replace(old_owner_ref['sha256'],new_owner_ref['sha256'])
        plan=copy.deepcopy(self.oldplan);plan.update(old_prefix=prefix,new_prefix=newprefix,launchers=[])
        for row in self.oldplan['launchers']:
            target=Path(row['target']);staged=self.here/'launchers'/target.name
            reference=put(staged,target.read_bytes().replace(prefix.encode(),newprefix.encode()))
            plan['launchers'].append(dict(target=str(target),before_sha256=row['after_sha256'],after_sha256=reference['sha256'],staged_path=reference['path']))
        self.m.update(consumer_migration_scope=new,consumer_owner_scope=owners,launcher_plan=plan)
        registry={'development_supply':{'consumer_migration':migration,'proposal_layout_resume':new['proposal_layout_resume']}}
        put(self.root/'09_configs/research_programs_v1.json',registry)
        put(self.here/'review/registry-before.json',enc(registry))
        self.m['files']=[dict(**self.ref(self.here/C.SOURCE),bytes=(self.here/C.SOURCE).stat().st_size)]
        def checked(ref):
            body=(self.root/ref['path']).read_bytes();C.require(sha(body)==ref['sha256'],'synthetic_reference_hash');return body
        self.U=SimpleNamespace(raw=lambda p:p.read_bytes(),sha=sha,encoded=enc,ref=self.ref,checked=checked,
                               require=C.require,verify_manifest_files=lambda m:None)
        self.auth_calls=[]
        def auth(*args):self.auth_calls.append(args[1:]);return {'synthetic_spy_only':True}
        self.ns=dict(ROOT=self.root,HERE=self.here,BASE=self.base,Path=Path,json=json,
            P=SimpleNamespace(accepted=auth),SOURCE=C.SOURCE,SOURCE_SHA=C.SOURCE_SHA,
            PRIOR_SHA=prior_ref['sha256'],scope_delta=C.scope_delta,descriptor_delta=C.descriptor_delta,
            owner_delta=C.owner_delta,bounded_refs=C.bounded_refs)
        self.transition=extract('transition',self.ns)
    def run_transition(self):
        self.put(self.here/'review/manifest.json',self.m)
        return self.transition(self.U,self.acceptance,self.ref(self.acceptance)['sha256'])
    def test_one_source_CAS_plus_four_launcher_refs(self):
        m,changed,before,after=self.run_transition()
        self.assertEqual([p.name for p in changed if p.parent==self.root/'10_scripts'],[C.SOURCE])
        self.assertEqual(len(changed),5);self.assertEqual(len(self.auth_calls),2)
        self.assertEqual(json.loads(before)['development_supply']['proposal_layout_resume'],json.loads(after)['development_supply']['proposal_layout_resume'])
        self.assertEqual((self.root/'09_configs/research_programs_v1.json').read_bytes(),before)
    def test_wrong_candidate_path(self):
        self.m['candidate_source']['path']='wrong.py'
        with self.assertRaisesRegex(ValueError,'exact_candidate_path_hash'):self.run_transition()
    def test_candidate_bytes_changed(self):
        (self.here/C.SOURCE).write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError,'candidate_pin'):self.run_transition()
    def test_live_M_drift(self):
        (self.root/'10_scripts/research_supply_migration.py').write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError,'source_CAS:research_supply_migration'):self.run_transition()
    def test_scope_terminal_tamper(self):
        self.m['consumer_migration_scope']['reviewed_terminal_transition']['max_trials']=2
        with self.assertRaisesRegex(ValueError,'unchanged_scope_authority'):self.run_transition()
    def test_history_map_replacement(self):
        self.m['history_unchanged']={}
        with self.assertRaisesRegex(ValueError,'same_original_history'):self.run_transition()
    def test_history_bytes_changed(self):
        (self.root/'history.json').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'original_history'):self.run_transition()
    def test_owner_code_replacement(self):
        self.m['consumer_owner_scope']['import_modules']['extra']={'path':'extra.py','sha256':'e'*64}
        with self.assertRaisesRegex(ValueError,'unchanged_owner_code'):self.run_transition()
    def test_manifest_ref_ceiling(self):
        self.m['files']=[{'path':str(i)} for i in range(C.MAX_REFS+1)]
        with self.assertRaisesRegex(ValueError,'bounded_unique'):self.run_transition()
    def test_wrong_prior_manifest(self):
        self.m['prior_manifest']['sha256']='e'*64
        with self.assertRaisesRegex(ValueError,'exact_R31_predecessor'):self.run_transition()
    def test_changed_M_in_signed_closure(self):
        self.m['consumer_migration_scope']['replacement_source_pins']['research_supply_migration.py']='e'*64
        with self.assertRaisesRegex(ValueError,'F_only_exact_delta'):self.run_transition()
    def test_runtime_receipt_count_bound_and_last_write(self):
        self.run_transition()
        helper=self.here/'deploy.py';self.put(helper,b'synthetic-helper')
        probe=self.here/'probe.json';self.put(probe,{'dispatch':False})
        target=self.here/'deployment.json';destination=self.here/'runtime/manifest.json'
        ns=dict(self.ns,__file__=str(helper));commit=extract('commit_runtime_receipt',ns)
        writes=[]
        def atomic(p,b):writes.append(p);self.put(p,b)
        receipt=dict(status='DEPLOYMENT_ATTEMPT_RUNTIME_CHECKS_PASSED',historical_observation_only=True,
                     requires_current_pointer_and_pins=True,changed_source_count=2)
        with self.assertRaisesRegex(ValueError,'truthful_one_source_receipt'):
            commit(self.U,SimpleNamespace(atomic=atomic),self.m,receipt,self.acceptance,probe,target,destination)
        self.assertEqual(writes,[])
        receipt['changed_source_count']=1
        self.m['files']=[dict(path='dummy%d'%i,sha256='d'*64,bytes=0) for i in range(C.MAX_REFS)]
        with self.assertRaisesRegex(ValueError,'bounded_unique'):
            commit(self.U,SimpleNamespace(atomic=atomic),self.m,receipt,self.acceptance,probe,target,destination)
        self.assertEqual(writes,[]);self.m['files']=[]
        result=commit(self.U,SimpleNamespace(atomic=atomic),self.m,receipt,self.acceptance,probe,target,destination)
        self.assertEqual(writes,[destination,target]);self.assertEqual(result['deployment'],self.ref(target))
        self.assertEqual(json.loads(target.read_bytes())['changed_source_count'],1)
        self.assertNotIn('candidate_deployed',json.loads(destination.read_bytes()))

if __name__=='__main__':
    unittest.main(verbosity=2)
