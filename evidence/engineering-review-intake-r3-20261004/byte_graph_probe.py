"""Offline raw-byte/projection proof, NOT original resource authorization.

Runs the unchanged pinned guard's checked/decode/physical helpers and selected
exact AST statements for original manifest/configuration projection + path.
Never calls validate/reserve/invocation/submission_window as a positive stub.
Authority/Root/expiry/inventory/source qualification is explicitly NOT proven.
Synthetic documents exist only in TemporaryDirectory; no signature is built.
"""
import ast
import contextlib
import copy
import hashlib
import importlib.util
import json
import os
import tempfile
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
GUARD=Path(os.environ.get('QF_ORIGINAL_GUARD','/workspace/engineering-review-receiver-r1/inspection/bounded_receiver_resource34_r2.py'))
GUARD_SHA='2c11c792979d84c1c0138cb508c16dbd897e1df00bfc754d99e99443ccccdbb3'


def forbidden(*a,**kw):
    raise AssertionError('BYTE_PROBE_NO_NATIVE_PROCESS_OR_NETWORK')


def load_guard():
    source=GUARD.read_bytes()
    assert hashlib.sha256(source).hexdigest()==GUARD_SHA
    spec=importlib.util.spec_from_file_location('_fixed_original_guard',GUARD)
    guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
    assert str(guard.ROOT)=='/opt/quant-fabric'  # Not patched to bypass actual_root.
    return guard


def load_receiver():
    p=HERE/'candidate/engineering_review_receiver.py'
    spec=importlib.util.spec_from_file_location('_acyclic_receiver',p)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def message(statement,value):
    return any(isinstance(n,ast.Constant) and n.value==value for n in ast.walk(statement))


def assignment(statement,name):
    return isinstance(statement,ast.Assign) and any(isinstance(x,ast.Name) and x.id==name for x in statement.targets)


def original_stage(guard,epoch=False):
    """Compile only exact pinned statements; no rewrite of their checks/bodies."""
    source=GUARD.read_text();tree=ast.parse(source)
    function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==('validate_epoch' if epoch else 'validate'))
    start=next(i for i,n in enumerate(function.body) if assignment(n,'manifest'))
    last=next(i for i,n in enumerate(function.body) if message(n,'epoch_manifest_body' if epoch else 'configuration_body_no_cycle'))
    path=next(n for n in function.body if message(n,'epoch_revision_scope' if epoch else 'revision_scope'))
    statements=[path]+function.body[start:last+1]
    returned=ast.parse('return manifest, '+('config' if epoch else 'configuration')).body[0]
    wrapper=ast.parse('def _selected_original_byte_stage(root,revision_ref,revision):\n    pass').body[0]
    wrapper.body=copy.deepcopy(statements)+[returned]
    module=ast.fix_missing_locations(ast.Module(body=[wrapper],type_ignores=[]))
    namespace=dict(vars(guard));exec(compile(module,str(GUARD),'exec'),namespace)
    ranges=[{'first_line':n.lineno,'last_line':n.end_lineno,'sha256':hashlib.sha256(ast.get_source_segment(source,n).encode()).hexdigest()} for n in statements]
    return namespace[wrapper.name],ranges


class Graph:
    def __init__(self,root,epoch=False):
        self.root=Path(root);self.guard=load_guard();self.receiver=load_receiver();self.epoch=epoch
        self.stage,self.stage_ranges=original_stage(self.guard,epoch)
        self.order=[]
        self.inputs=[]
        self.now=datetime(2026,10,4,tzinfo=timezone.utc)
        self.build()
    def freeze(self,name,path,body,original=True):
        p=self.guard.physical(self.root,path);p.parent.mkdir(parents=True,exist_ok=True)
        data=self.guard.encoded(body) if original else self.receiver.encoded(body)
        p.write_bytes(data)
        (self.inputs if name.startswith('INPUT_') else self.order).append(name)
        return {'path':path,'sha256':hashlib.sha256(data).hexdigest()}
    def full(self,ref):
        return dict(ref,size_bytes=len(self.guard.checked(self.root,ref)))
    def build(self):
        # Complete supplemental dispatch syntax, with source/request inputs
        # fixed before C/M/R. No acceptance/signature fixture is constructed.
        sources={}
        bodies={'receiver':(HERE/'candidate/engineering_review_receiver.py').read_bytes(),
                'capture':b'SYNTHETIC capture source NOT a runtime capture',
                'notifier':b'SYNTHETIC notifier source NOT a runtime notifier',
                'native_cli':b'SYNTHETIC CLI NEVER executed'}
        for name,body in bodies.items():
            path='04_reports/SYNTHETIC/inputs/'+name+'.py'
            target=self.guard.physical(self.root,path);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(body)
            sources[name]={'path':path,'sha256':hashlib.sha256(body).hexdigest(),'size_bytes':len(body)}
        self.prompt=self.full(self.freeze('INPUT_PROMPT','04_reports/SYNTHETIC/request.txt',
            {'SYNTHETIC_OFFLINE':True,'target_path':'04_reports/SYNTHETIC/original-resource-manifest.json'},original=False))
        self.upper=self.freeze('U','04_reports/SYNTHETIC/upper.json',{'SYNTHETIC_OFFLINE_NOT_A_GRANT':True,'authorization':{'native_review_cost_bound':{'provider':'SYNTHETIC-P','model':'SYNTHETIC-M','currency':'SYNTHETIC-CNY','maximum_cost':1}}})
        self.quote=self.full(self.freeze('Q','04_reports/SYNTHETIC/price.json',{'SYNTHETIC_OFFLINE_NOT_PROVIDER_PROOF':True,'provider':'SYNTHETIC-P','model':'SYNTHETIC-M','currency':'SYNTHETIC-CNY','bounded_worst_case_cost':1,'cost_basis':'BOUNDED_PROVIDER_PRICE_NOT_ESTIMATE','observed_at':'2026-10-04T00:00:00Z','valid_until':'2026-10-05T00:00:00Z'}))
        self.command=[str(self.root/sources['native_cli']['path']),'chat','--provider','SYNTHETIC-P','--model','SYNTHETIC-M']
        config={'SYNTHETIC_OFFLINE':True,'expires_at':'2026-10-05T00:00:00Z','native_review_argv':self.command,
                'native_review_cost_bound':{'provider':'SYNTHETIC-P','model':'SYNTHETIC-M','currency':'SYNTHETIC-CNY','maximum_cost':1,'quote':self.quote}}
        self.config_ref=self.freeze('C','04_reports/SYNTHETIC/configuration.json',config)
        revision={k:{} for k in self.guard.FIELDS}
        revision.update(schema_version='receiver_source_continuation_resource_v1',created_at='2026-10-04T00:00:00Z',expires_at=config['expires_at'],configuration=self.config_ref,upper_config=self.upper,
            quantity_basis='MAIN_SELECTED_WITHIN_CONTINUING_OWNER_DELEGATION_NOT_OWNER_LITERAL',economic_allocation=False,
            limits={'historical_debits':52,'additional_calls':3,'global_total':55,'parallel':1,'paid_retries':0},
            purposes={'qualification':{'role':'qualification','run_id':'SYNTHETIC-native-review','control':'09_configs/SYNTHETIC/control'}})
        rpath='09_configs/research_settlement_receiver_state/resource-revisions/receiver-source-r34-r2/revision.json'
        if self.epoch:
            revision.update(schema_version=self.guard.EPOCH_RESOURCE,epoch={'epoch_id':'SYNTHETIC-byte-epoch'},main_selected_upper={})
            rpath='09_configs/research_settlement_receiver_state/resource-revisions/SYNTHETIC-byte-epoch/revision.json'
        # The exact existing guard projection excludes schema_version/manifest.
        manifest={'registry_role':'CURRENT_FROZEN_DELIVERY','candidate_deployed':False,'resource_grant':False,
                  'receiver_operating_resource':{k:v for k,v in revision.items() if k not in ('schema_version','manifest')},
                  'receiver_operating_config':config,'SYNTHETIC_OFFLINE_NOT_ACCEPTED':True}
        self.manifest_ref=self.freeze('M','04_reports/SYNTHETIC/original-resource-manifest.json',manifest)
        revision['manifest']=self.manifest_ref
        self.revision_ref=self.freeze('R',rpath,revision)
        self.balance_ref=self.full(self.freeze('B','04_reports/SYNTHETIC/balance.json',{'SYNTHETIC_OFFLINE_NOT_A_BALANCE':True,'provider':'SYNTHETIC-P','model':'SYNTHETIC-M','currency':'SYNTHETIC-CNY','available_for_resource':1,'resource_revision':self.revision_ref,'observed_at':'2026-10-04T00:00:00Z','valid_until':'2026-10-05T00:00:00Z'}))
        dispatch={'issuer':'BUILDER_DISPATCH_CONFIGURATION_NOT_HERMES_GOVERNANCE_GRANT',
                  'purpose':'ENGINEERING_REVIEW_ONLY','actor':'cloud-hub-01 / Hermes',
                  'not_before':'2026-10-04T00:00:00Z','expires_at':'2026-10-05T00:00:00Z',
                  'maximum_native_calls':1,'automatic_retry':False,'economic_execution':False,
                  'target_manifest':self.full(self.manifest_ref),'prompt':self.prompt,'sources':sources,
                  'limits':{'max_bytes':4096,'max_line':1024,'max_events':10,'timeout':1,'grace':0.1,'input_timeout':0.1,'memory_mib':128},
                  'trigger_job_id':'d786d873fc34','native_argv':self.command,'cost_balance':self.balance_ref,
                  'native_resource':{'guard':{'path':'SYNTHETIC-unused-stage-source','sha256':GUARD_SHA,'size_bytes':len(GUARD.read_bytes())},
                    'revision_ref':self.revision_ref,'resource_manifest':self.manifest_ref,
                    'directory':'09_configs/SYNTHETIC/control','intent':'09_configs/SYNTHETIC/control/intent.json',
                    'purpose_name':'qualification','value':{'authorization_ref':'manifest-sha256:'+self.manifest_ref['sha256']}}}
        self.admission_ref=self.full(self.freeze('A','04_reports/SYNTHETIC/late-technical-admission.json',{'SYNTHETIC_OFFLINE_NOT_ACCEPTED':True,'engineering_review_dispatch':dispatch},original=False))
        self.request={'permission_manifest':self.admission_ref,'target_manifest':self.full(self.manifest_ref)}
        assert set(dispatch)==self.receiver.PERMISSION_FIELDS
    def original_context(self):
        revision=self.guard.decode(self.guard.checked(self.root,self.revision_ref))
        manifest,configuration=self.stage(self.root,self.revision_ref,revision)
        return {'revision':revision,'manifest':manifest,'configuration':configuration,'purposes':revision['purposes']}
    def dispatch(self):
        return self.receiver.strict(self.receiver.checked(self.root,self.admission_ref))['engineering_review_dispatch']
    def candidate_stage(self,dispatch=None,context=None,request=None):
        return self.receiver.original_resource_bindings(self.root,request or self.request,dispatch or self.dispatch(),self.now,
            self.guard,context or self.original_context())
    def summary(self):
        context=self.original_context();self.candidate_stage(context=context)
        assert self.order==['U','Q','C','M','R','B','A']
        assert self.admission_ref['sha256']!=self.manifest_ref['sha256']
        assert 'balance' not in context['configuration']['native_review_cost_bound']
        return {'mode':'epoch' if self.epoch else 'legacy','construction_order':self.order,
                'original_guard_source_sha256':GUARD_SHA,'original_selected_statement_ranges':self.stage_ranges,
                'pins':{'C':self.config_ref,'M':self.manifest_ref,'R':self.revision_ref,'B':self.balance_ref,'A':self.admission_ref},
                'original_checked_and_projection_stage':'PASS','candidate_original_resource_and_cost_binding_stage':'PASS',
                'authority_scope':'NOT_TESTED_NOT_GRANTED','guard_ROOT_unchanged':str(self.guard.ROOT),
                'guard_validate_positive_stub':False,'native_or_signature_calls':0,'production_execution':False}


def probe():
    out=[]
    with patch('subprocess.run',forbidden),patch('subprocess.Popen',forbidden):
        for epoch in (False,True):
            with tempfile.TemporaryDirectory() as directory:
                out.append(Graph(directory,epoch).summary())
    return {'scope':'REAL_PINNED_BYTES_AND_SELECTED_ORIGINAL_CHECKS_ONLY_WITH_SYNTHETIC_DOCUMENTS',
            'original_source_reference':{'commit':'ebe9c588e5f11a709602c637306358fb1bc654ae','blob_id':'ea6112931c4fd8af6cbcf7a2284121aa3c6aee24'},'cases':out}

if __name__=='__main__':print(json.dumps(probe(),indent=2))
