"""One role literal repair; actual original invocation/role checks in isolation."""
import ast
import copy
import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from original_contract_probe import Fixture,tracked,contract_catalog,load_original,HERE
from byte_graph_probe import GUARD,GUARD_SHA,forbidden

R3=Path(os.environ.get('QF_INTAKE_R3','/workspace/engineering-review-intake-r3'))
R3_SHA='2f89e57acbe1969c9d4f122756d1370d8a7e0f303e18a3ee48d8c5cb7d8e5a05'
OUTCOMES=[]

class Contracts(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch('subprocess.run',forbidden).start();patch('subprocess.Popen',forbidden).start()
    def run_case(self,epoch,fn):
        with tempfile.TemporaryDirectory() as directory:
            f=Fixture(directory,epoch);return tracked(lambda:fn(f))
    def reject(self,epoch,name,mutate,check,pattern=None):
        def run(f):
            mutate(f)
            try:check(f)
            except (ValueError,KeyError,TypeError) as e:
                if pattern:self.assertRegex(str(e),pattern)
                OUTCOMES.append({'branch':'epoch' if epoch else 'legacy','mutation':name,'rejected':True,'condition':str(e),'production_execution':False})
            else:self.fail('unexpected acceptance: '+name)
        self.run_case(epoch,run)
    @classmethod
    def tearDownClass(cls):
        (HERE/'counterexample-outcomes.json').write_text(json.dumps(OUTCOMES,indent=2)+'\n')
        (HERE/'original-contract-audit.json').write_text(json.dumps(contract_catalog(),indent=2)+'\n')
    def test_r3_role_conjunction_is_unsatisfiable_and_preserved(self):
        path=R3/'candidate/engineering_review_receiver.py';self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),R3_SHA)
        old=load_original(path,'_old_receiver_role_conflict')
        for epoch in (False,True):
            self.run_case(epoch,lambda f:self.assertRaisesRegex(ValueError,'original_qualification_only',old.original_resource_bindings,
                f.root,f.request,f.dispatch(),f.now,f.guard,f.context))
            self.reject(epoch,'r3 qualification role rejected by original guard',lambda f:f.purposes['qualification'].update(role='qualification'),
                lambda f:f.roles(),'bounded_purpose|epoch_exact_role_control')
        OUTCOMES.append({'mutation':'r3 requires role qualification; original two branches require role acceptor','rejected':True,'old_candidate_sha256':R3_SHA,'scope':'exact original whole role block + old candidate binding stage'})
    def test_legacy_and_epoch_full_original_invocation_and_candidate_parser(self):
        for epoch in (False,True):
            result=self.run_case(epoch,lambda f:f.combination())
            self.assertEqual(result['role'],'acceptor');self.assertEqual(result['purpose_name'],'qualification')
            OUTCOMES.append(dict(result,positive=True))
    def test_role_control_run_wrapper_bounds_and_unique_roles(self):
        mutations=[('role_governance',lambda f:f.purposes['qualification'].update(role='governance')),
          ('role_arbitrary',lambda f:f.purposes['qualification'].update(role='other')),
          ('run',lambda f:f.purposes['qualification'].update(run_id='SYNTHETIC-wrong-qual')),
          ('control',lambda f:f.purposes['qualification'].update(control=str(f.guard.STATE/'SYNTHETIC-wrong'))),
          ('wrapper',lambda f:f.purposes['qualification'].update(wrapper_unit='qf-source-qualification-wrong.service')),
          ('max_turns',lambda f:f.purposes['qualification'].update(max_turns=25)),
          ('seconds',lambda f:f.purposes['qualification'].update(seconds=241)),
          ('timeout',lambda f:f.purposes['qualification'].update(timeout=271)),
          ('bool_bound',lambda f:f.purposes['qualification'].update(max_turns=True)),
          ('extra_field',lambda f:f.purposes['qualification'].update(extra=0)),
          ('missing_governance',lambda f:f.purposes.pop('governance')),
          ('wrong_other_role',lambda f:f.purposes['governance'].update(role='acceptor'))]
        for epoch in (False,True):
            for name,mutate in mutations:self.reject(epoch,name,mutate,lambda f:f.roles())
    def test_fixed_intent_identity_configuration_and_time(self):
        def config(f,key,val):
            body=f.guard.decode((f.directory/'config.json').read_bytes());body[key]=val;f.write(f.directory/'config.json',body)
        def received(f,key,val):
            body=f.guard.decode((f.directory/'received.json').read_bytes());body[key]=val;f.write(f.directory/'received.json',body)
        mutants=[('directory',lambda f:setattr(f,'directory',f.directory.parent)),
          ('intent',lambda f:setattr(f,'intent',f.intent.parent/'wrong.json')),
          ('unit',lambda f:f.value.update(unit='qf-native-wrong')),
          ('status',lambda f:f.value.update(status='UNKNOWN')),
          ('value_fields',lambda f:f.value.update(extra=0)),
          ('configuration_body',lambda f:config(f,'enabled',False)),
          ('configuration_bytes',lambda f:(f.directory/'config.json').write_bytes((f.directory/'config.json').read_bytes()+b'\n')),
          ('received_pin',lambda f:received(f,'config_sha256','0'*64)),
          ('economic_allocation',lambda f:received(f,'economic_allocation',True)),
          ('intent_future',lambda f:f.value.update(at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat())),
          ('intent_naive',lambda f:f.value.update(at='2026-10-04T00:00:00'))]
        for epoch in (False,True):
            for name,mutate in mutants:self.reject(epoch,name,mutate,lambda f:f.original_invocation())
    def test_complete_original_argv_template_query_and_authorization(self):
        def document(f,mutate):
            body=f.guard.decode((f.intent.parent/'invocation.json').read_bytes());mutate(body);f.write(f.intent.parent/'invocation.json',body)
        def argv(flag,value):
            return lambda f:document(f,lambda a:a['args'].__setitem__(a['args'].index(flag)+1,value))
        def bad_auth(f):
            f.value['authorization_ref']='manifest-sha256:'+'0'*64
            document(f,lambda a:a['args'].__setitem__(a['args'].index('--authorization-ref')+1,f.value['authorization_ref']))
        mutants=[('extra_invocation_field',lambda f:document(f,lambda a:a.update(extra=0))),
          ('automatic_false',lambda f:document(f,lambda a:a.update(automatic_from_settlement=False))),
          ('template_ref',lambda f:document(f,lambda a:a.update(template=dict(f.template_ref,sha256='0'*64)))),
          ('run_id',argv('--run-id','SYNTHETIC-wrong-run')),
          ('attempt_id',argv('--attempt-id','SYNTHETIC-wrong-attempt')),
          ('argv_authorization',argv('--authorization-ref','manifest-sha256:'+'0'*64)),
          ('exact_target',bad_auth),
          ('query_input',argv('--query-file','/tmp/SYNTHETIC-wrong-request')),
          ('query_both',lambda f:document(f,lambda a:a['args'].extend(['--query','SYNTHETIC']))),
          ('duplicate_flag',lambda f:document(f,lambda a:a['args'].extend(['--run-id','SYNTHETIC']))),
          ('duplicate_property',lambda f:document(f,lambda a:a['args'].insert(2,'--property=ProtectSystem=strict'))),
          ('approval_bypass',lambda f:document(f,lambda a:a['args'].insert(a['args'].index('/usr/bin/env')+1,'HERMES_YOLO=1'))),
          ('request_pin',lambda f:document(f,lambda a:a.update(request_sha256='0'*64))),
          ('request_empty',lambda f:(f.folder/'request.txt').write_bytes(b'')),
          ('request_nul',lambda f:(f.folder/'request.txt').write_bytes(b'a\0b')),
          ('request_oversize',lambda f:(f.folder/'request.txt').write_bytes(b'a'*65537)),
          ('task_id',argv('--task-id','SYNTHETIC-other-mission')),
          ('source_id',argv('--source-id','SYNTHETIC-other-source')),
          ('state_dir',argv('--state-dir','/tmp/SYNTHETIC-other-state'))]
        for epoch in (False,True):
            for name,mutate in mutants:self.reject(epoch,name,mutate,lambda f:f.original_invocation())
        self.reject(True,'frozen_main_request',lambda f:(f.folder/'request.txt').write_bytes(b'SYNTHETIC different request'),lambda f:f.original_invocation())
    def test_candidate_rejects_other_purpose_names_and_roles(self):
        for epoch in (False,True):
            def changed_name(f):
                d=f.dispatch();d['native_resource']['purpose_name']='governance';f.changed=d
            self.reject(epoch,'candidate_other_purpose',changed_name,lambda f:f.candidate_stage(f.changed,f.context),'original_qualification_only')
            def changed_role(f):f.context['purposes']['qualification']['role']='qualification'
            self.reject(epoch,'candidate_role_qualification',changed_role,lambda f:f.candidate_stage(context=f.context),'original_qualification_only')
    def test_synthetic_upper_cannot_satisfy_real_immutable_original_permission(self):
        source=GUARD.read_text();tree=ast.parse(source)
        for epoch in (False,True):
            name='validate_epoch' if epoch else 'validate'
            label='epoch_original_owner_upper' if epoch else 'immutable_upper_preimage'
            body=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
            gate=next(n for n in ast.walk(body) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call)
                      and isinstance(n.value.func,ast.Name) and n.value.func.id=='require'
                      and any(isinstance(x,ast.Constant) and x.value==label for x in ast.walk(n)))
            def run(f):
                fn=ast.parse('def _original_upper_gate(root,revision,upper):\n    pass').body[0];fn.body=[copy.deepcopy(gate)]
                ns=dict(vars(f.guard));exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),str(GUARD),'exec'),ns)
                upper=f.guard.decode(f.guard.checked(f.root,f.context['revision']['upper_config']))
                with self.assertRaisesRegex(ValueError,label):ns[fn.name](f.root,f.context['revision'],upper)
                OUTCOMES.append({'branch':'epoch' if epoch else 'legacy','mutation':'synthetic cost upper fails exact immutable original upper SHA','rejected':True,'condition':label,'authority':'NOT_GRANTED'})
            self.run_case(epoch,run)
        self.reject(False,'qualification control already has event',lambda f:(f.directory/'event.json').write_text('{}'),lambda f:f.roles(),'separate_qualification_control')
    def test_pure_epoch_limits_event_and_main_freeze_contracts(self):
        def run(f):
            limits={'historical_debits':0,'additional_calls':3,'global_total':3,'parallel':1,'paid_retries':0}
            f.guard.epoch_limits(limits);f.guard.epoch_contract(f.epoch_doc,f.event)
            for key,value in [('historical_debits',126),('additional_calls',4),('global_total',4),('parallel',2),('paid_retries',1)]:
                with self.assertRaises(ValueError):f.guard.epoch_limits(dict(limits,**{key:value}))
            for key,value in [('event_id','0'*64),('kind','OTHER'),('schema_version','OTHER')]:
                with self.assertRaises(ValueError):f.guard.epoch_contract(f.epoch_doc,dict(f.event,**{key:value}))
            with self.assertRaises(ValueError):f.guard.epoch_contract(dict(f.epoch_doc,epoch_id='../escape'),f.event)
            keys={'schema_version','status','guard','created_at','expires_at','owner_source','upper_config','source_manifest','historical_intents',
                 'historical_receipts','configuration','limits','purposes','epoch','a1_qualification','receiver_config_preimage','runtime_inputs',
                 'template_update','installation','additional_files','selected_max_events','qualification_request'}
            inputs={k:{} for k in keys};inputs.update(schema_version='receiver_epoch_main_freeze_inputs_r7_v1',status='MAIN_EXPLICIT_FREEZE_NOT_ACCEPTANCE',selected_max_events=4)
            result=f.guard.main_upper_body(inputs,{}, {}, {});self.assertFalse(result['economic_allocation'])
            for value in (True,3,5):
                with self.assertRaises(ValueError):f.guard.main_upper_body(dict(inputs,selected_max_events=value),{},{},{})
        self.run_case(True,run)
    def test_only_one_receiver_role_literal_changed_and_real_root_still_refuses(self):
        old=ast.parse((R3/'candidate/engineering_review_receiver.py').read_text());new=ast.parse((HERE/'candidate/engineering_review_receiver.py').read_text())
        a={n.name:ast.dump(n,include_attributes=False) for n in old.body if isinstance(n,ast.FunctionDef)}
        b={n.name:ast.dump(n,include_attributes=False) for n in new.body if isinstance(n,ast.FunctionDef)}
        self.assertEqual(set(a),set(b));self.assertEqual({k for k in a if a[k]!=b[k]},{'original_resource_bindings'})
        for n in ast.walk(new):
            if isinstance(n,ast.Constant) and n.value=='acceptor':n.value='qualification'
        self.assertEqual(ast.dump(old,include_attributes=False),ast.dump(new,include_attributes=False))
        for epoch in (False,True):
            def actual_root(f):
                self.assertEqual(str(f.guard.ROOT),'/opt/quant-fabric')
                with self.assertRaisesRegex(ValueError,'actual_root'):f.guard.validate(f.root,f.revision_ref)
            self.run_case(epoch,actual_root)
    def test_complete_local_catalog_uses_original_source_bytes_and_does_not_claim_authority(self):
        catalog=contract_catalog();self.assertEqual(catalog['guard_sha256'],GUARD_SHA)
        self.assertEqual(catalog['full_live_authorization'],'NOT_VERIFIED')
        self.assertEqual(catalog['source_assertions'],len(catalog['checks']))
        self.assertGreater(catalog['source_assertions'],150)
        source=GUARD.read_text()
        for row in catalog['checks']:
            self.assertEqual(hashlib.sha256(row['original_call'].encode()).hexdigest(),row['sha256'])
            self.assertIn(row['original_call'],source)

if __name__=='__main__':unittest.main()
