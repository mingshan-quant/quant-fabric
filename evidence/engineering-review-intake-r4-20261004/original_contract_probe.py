"""Pinned original contract audit; synthetic files, no authorization/native call.

Full original invocation and epoch_roles run unchanged. Legacy role block is
compiled from ALL exact original statements from purposes through uniqueness.
No guard validate/reserve/submission_window/quiet replacement, no ROOT rewrite.
Catalog conservatively includes every local reachable require and external call,
including conditional non-qualification branches; unexecuted gates stay unknown.
"""
import ast
import copy
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from byte_graph_probe import Graph,GUARD,GUARD_SHA,forbidden

HERE=Path(__file__).resolve().parent
CAPTURE=Path(os.environ.get('QF_NATIVE_CAPTURE','/workspace/engineering-review-receiver-r1/inspection/native_run.py'))
CAPTURE_SHA='7172269e05a70c23d1ead8fc5458c0a4cc0628a9f837756c8f11100297da2975'
OBSERVATIONS=[]

def tracked(call):
    previous=sys.getprofile()
    def profile(frame,event,arg):
        if event=='call' and frame.f_code.co_name=='require' and 'reason' in frame.f_locals:
            caller=frame.f_back
            if 'bounded_receiver_resource34_r2.py' in caller.f_code.co_filename:
                OBSERVATIONS.append({'function':caller.f_code.co_name,'line':caller.f_lineno,
                    'reason':frame.f_locals['reason'],'passed':bool(frame.f_locals.get('ok'))})
    sys.setprofile(profile)
    try:return call()
    finally:sys.setprofile(previous)

def load_original(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

def legacy_roles(guard,root,revision,event,directory):
    source=GUARD.read_text();tree=ast.parse(source)
    body=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='validate').body
    start=next(i for i,n in enumerate(body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='purposes' for t in n.targets))
    stop=next(i for i,n in enumerate(body[start:],start) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='original_args' for t in n.targets))
    function=ast.parse('def _legacy_roles(root,revision,event,directory):\n    pass').body[0]
    function.body=copy.deepcopy(body[start:stop]);module=ast.fix_missing_locations(ast.Module(body=[function],type_ignores=[]))
    namespace=dict(vars(guard));exec(compile(module,str(GUARD),'exec'),namespace)
    return namespace[function.name](root,revision,event,directory)

class Fixture(Graph):
    def build(self):
        super().build()
        # Physical source copy is byte-identical. __file__ can be referenced by
        # invocation in the isolated root; the guard ROOT constant is unchanged.
        gp=self.root/'04_reports/SYNTHETIC/bounded_receiver_resource34_r2.py'
        gp.write_bytes(GUARD.read_bytes());self.guard=load_original(gp,'_synthetic_original_guard')
        assert hashlib.sha256(gp.read_bytes()).hexdigest()==GUARD_SHA
        assert str(self.guard.ROOT)=='/opt/quant-fabric'
        assert hashlib.sha256(CAPTURE.read_bytes()).hexdigest()==CAPTURE_SHA
        cp=self.guard.physical(self.root,self.receiver.CAPTURE_PATH);cp.parent.mkdir(parents=True,exist_ok=True);cp.write_bytes(CAPTURE.read_bytes())
        self.capture=load_original(cp,'_synthetic_capture_parser')
        self.event={'schema_version':'research_settlement_event_v1','policy':{'path':'SYNTHETIC-policy','sha256':'0'*64},'decisions':[],
                    'allocation':{'SYNTHETIC_NOT_RESOURCE':True},'kind':'FINITE_ALLOCATION_SETTLED'}
        stable={k:self.event[k] for k in ('schema_version','policy','allocation','kind')}
        self.event['event_id']=hashlib.sha256(self.guard.encoded(stable)).hexdigest()
        self.epoch_doc={'schema_version':self.guard.EPOCH_SCHEMA,'epoch_id':'SYNTHETIC-byte-epoch','policy':self.event['policy'],
                        'event':{'path':'SYNTHETIC-event','sha256':'0'*64}}
        directory=self.guard.STATE/self.event['event_id']
        if not self.epoch:directory/=Path('repairs')/self.guard.CONTINUATION
        purposes={}
        for name in self.guard.ORDER:
            q=name=='qualification';role='governance' if name=='governance' else 'acceptor'
            if self.epoch:
                control=(self.guard.STATE/hashlib.sha256((self.epoch_doc['epoch_id']+':qualification').encode()).hexdigest()/'repairs'/(self.epoch_doc['epoch_id']+'-qualification')) if q else directory
                run=self.epoch_doc['epoch_id']+'-engineering-qual' if q else self.event['event_id'][:20]+('-gov' if role=='governance' else '-qual')
                unit='qf-source-qualification-'+self.epoch_doc['epoch_id']+'.service' if q else 'qf-settlement-'+self.event['event_id'][:24]+'.service'
            else:
                control=self.guard.QUALIFICATION_CONTROL if q else directory
                run='receiver-source-r34-qual' if q else self.event['event_id'][:20]+'-'+self.guard.CONTINUATION+('-gov' if role=='governance' else '-qual')
                unit=self.guard.QUALIFICATION_WRAPPER if q else 'qf-settlement-'+self.event['event_id'][:24]+'-'+self.guard.CONTINUATION+'.service'
            purposes[name]={'control':str(control),'role':role,'run_id':run,'wrapper_unit':unit,'max_turns':24,'seconds':240,'timeout':270}
        self.purposes=purposes;self.role_directory=self.root/directory
        self.folder=self.root/'04_reports/SYNTHETIC/reports/receiver-qualification';self.folder.mkdir(parents=True,exist_ok=True)
        request=self.folder/'request.txt';request.write_bytes(b'SYNTHETIC offline qualification request; never sent')
        self.prompt=self.full(self.guard.reference(self.root,request))
        prior=str(self.root/'04_reports/SYNTHETIC/template')
        child=[str(self.root/'04_reports/SYNTHETIC/inputs/native_cli.py'),'chat','--provider','SYNTHETIC-P','--model','SYNTHETIC-M',
               '--max-turns','24','--run-budget','240','--query-file',prior+'/request.txt']
        template=['systemd-run','--unit=SYNTHETIC-template','--property=ProtectSystem=strict','--property=ProtectHome=yes',
                  '--property=PrivateTmp=yes','--property=ReadWritePaths='+prior,'--property=CPUQuota=100%',
                  '--property=MemoryMax=128M','--property=RuntimeMaxSec=270','--property=TimeoutStopSec=5',
                  '/usr/bin/env','-u','HERMES_YOLO','-u','HERMES_ACCEPT_HOOKS','/usr/bin/python3',str(cp),'run',
                  '--state-dir',prior+'/capture','--task-id',self.guard.MISSION,'--source-id','existing-hermes-governance-acceptor',
                  '--run-id','SYNTHETIC-template-run','--attempt-id','SYNTHETIC-template-attempt','--authorization-ref','SYNTHETIC-template-auth',
                  '--max-bytes','4096','--max-line','1024','--max-events','10','--timeout','270','--grace','0.1','--input-timeout','0.1','--memory-mib','128','--']+child
        self.template_ref=self.freeze('INPUT_TEMPLATE','04_reports/SYNTHETIC/acceptor-invocation.json',{'args':template,'SYNTHETIC_OFFLINE':True})
        config=self.guard.decode(self.guard.checked(self.root,self.config_ref))
        config.update(pinned_inputs=[self.guard.reference(self.root,gp),self.template_ref],reports='04_reports/SYNTHETIC/reports',
                      operating_resource_guard=self.guard.reference(self.root,gp),acceptor_invocation=self.template_ref)
        args=[v.replace(prior,str(self.folder)).replace('SYNTHETIC-template', 'qf-native-'+purposes['qualification']['run_id']) for v in template]
        args.insert(args.index('/usr/bin/env'),'--property=ReadOnlyPaths='+str(self.root/self.guard.STATE))
        native=args[args.index('--')+1:]
        self.command=native;config['native_review_argv']=native
        self.config_ref=self.freeze('C','04_reports/SYNTHETIC/configuration.json',config)
        r=self.guard.decode(self.guard.checked(self.root,self.revision_ref));r.update(purposes=purposes,configuration=self.config_ref)
        if self.epoch:r['epoch']=self.epoch_doc
        manifest={'registry_role':'CURRENT_FROZEN_DELIVERY','candidate_deployed':False,'resource_grant':False,
                  'receiver_operating_resource':{k:v for k,v in r.items() if k not in ('schema_version','manifest')},
                  'receiver_operating_config':config,'SYNTHETIC_OFFLINE_NOT_ACCEPTED':True}
        if self.epoch:
            mr=self.freeze('INPUT_MAIN_REQUEST','04_reports/SYNTHETIC/main-input.json',{'qualification_request':self.guard.reference(self.root,request),'SYNTHETIC_OFFLINE':True})
            manifest['main_freeze_input']=mr
        self.manifest_ref=self.freeze('M',self.manifest_ref['path'],manifest);r['manifest']=self.manifest_ref
        self.revision_ref=self.freeze('R',self.revision_ref['path'],r)
        balance=self.receiver.strict(self.receiver.checked(self.root,self.balance_ref));balance['resource_revision']=self.revision_ref
        self.balance_ref=self.full(self.freeze('B',self.balance_ref['path'],balance))
        admission=self.receiver.strict(self.receiver.checked(self.root,self.admission_ref));d=admission['engineering_review_dispatch']
        self.directory=self.guard.physical(self.root,purposes['qualification']['control']);self.directory.mkdir(parents=True,exist_ok=True)
        self.intent=self.guard.physical(self.root,self.guard.purpose_intent(purposes['qualification']));self.intent.parent.mkdir(parents=True,exist_ok=True)
        self.value={'at':datetime.now(timezone.utc).isoformat(),'unit':'qf-native-'+purposes['qualification']['run_id'],
                    'authorization_ref':'manifest-sha256:'+self.manifest_ref['sha256'],'status':'ATTEMPT_MAY_HAVE_STARTED_NO_PAID_RETRY'}
        for flag,want in {'--run-id':purposes['qualification']['run_id'],'--attempt-id':'event-bound-first-attempt',
                          '--authorization-ref':self.value['authorization_ref'],'--max-turns':'24'}.items():args[args.index(flag)+1]=want
        self.argv=args
        d.update(target_manifest=self.full(self.manifest_ref),prompt=self.prompt,native_argv=native,cost_balance=self.balance_ref)
        d['limits']={**d['limits'],'timeout':270}
        d['native_resource'].update(revision_ref=self.revision_ref,resource_manifest=self.manifest_ref,guard=self.full(self.guard.reference(self.root,gp)),
            directory=purposes['qualification']['control'],intent=str(self.intent.relative_to(self.root)),value=self.value)
        self.admission_ref=self.full(self.freeze('A',self.admission_ref['path'],admission,original=False))
        self.request={'permission_manifest':self.admission_ref,'target_manifest':self.full(self.manifest_ref)}
        self.context=self.original_context();self.context['event']=self.event
        self.purposes=self.context['purposes']
        self.write(self.directory/'config.json',self.guard.actual_config(self.context,self.revision_ref))
        cr=(self.directory/'config.json').read_bytes()
        self.write(self.directory/'received.json',{'config_sha256':hashlib.sha256(cr).hexdigest(),'economic_allocation':False,'SYNTHETIC_OFFLINE':True})
        self.write(self.intent.parent/'invocation.json',{'args':args,'template':self.template_ref,'request_sha256':self.prompt['sha256'],'automatic_from_settlement':True})
    def write(self,path,body):path.write_bytes(self.guard.encoded(body))
    def roles(self):
        if self.epoch:return self.guard.epoch_roles(self.epoch_doc,self.event,self.purposes,{'authorization':{'per_native_seconds':240}})
        return legacy_roles(self.guard,self.root,self.context['revision'],self.event,self.role_directory)
    def original_invocation(self):return self.guard.invocation(self.root,self.directory,self.intent,self.value,self.revision_ref,self.context,'qualification')
    def combination(self):
        self.roles();self.candidate_stage(context=self.context)
        original=self.original_invocation()
        command,args,binding=self.receiver.qualified_invocation(self.root,self.guard,self.dispatch()['native_resource'],self.context,self.dispatch(),self.capture)
        assert original==binding and command==self.argv
        return {'mode':'epoch' if self.epoch else 'legacy','original_roles':'PASS_SYNTHETIC','full_original_invocation':'PASS_SYNTHETIC',
                'candidate_binding_and_full_invocation_parser':'PASS_SYNTHETIC','role':'acceptor','purpose_name':'qualification',
                'target_manifest':self.manifest_ref,'guard_ROOT_unchanged':str(self.guard.ROOT),'authority':'NOT_TESTED_NOT_GRANTED','native_calls':0}

def contract_catalog():
    source=GUARD.read_text();assert hashlib.sha256(source.encode()).hexdigest()==GUARD_SHA
    tree=ast.parse(source);functions={n.name:n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
    edges={k:sorted({n.func.id for n in ast.walk(f) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in functions}) for k,f in functions.items()}
    roots=['validate','validate_epoch','invocation','reserve','submission_window']
    reachable=set(roots);todo=list(roots)
    while todo:
        for k in edges[todo.pop()]:
            if k not in reachable:reachable.add(k);todo.append(k)
    checks=[];external=[]
    for name in sorted(reachable):
        if name=='require':continue
        for n in ast.walk(functions[name]):
            if not isinstance(n,ast.Call):continue
            text=ast.get_source_segment(source,n)
            if isinstance(n.func,ast.Name) and n.func.id=='require':
                observed=[x for x in OBSERVATIONS if x['function']==name and n.lineno<=x['line']<=n.end_lineno]
                # Compiled legacy block retains original line numbers but a new
                # function name; match this separately without claiming validate.
                if name=='validate':observed += [x for x in OBSERVATIONS if x['function']=='_legacy_roles' and n.lineno<=x['line']<=n.end_lineno]
                checks.append({'function':name,'line':n.lineno,'end_line':n.end_lineno,'original_call':text,
                    'sha256':hashlib.sha256(text.encode()).hexdigest(),'scope':'CONSERVATIVE_LOCAL_CALL_GRAPH_INCLUDES_CONDITIONAL_BRANCHES',
                    'synthetic_pass_observed':any(x['passed'] for x in observed),'synthetic_reject_observed':any(not x['passed'] for x in observed),
                    'authority_status':'NOT_VERIFIED','not_executed_reason':None if observed else 'No isolated proof for this original predicate; source/Root/acceptance/inventory/state prerequisites remain required'})
            elif isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name) and n.func.value.id not in ('json','hashlib','Path','datetime','os','sys','subprocess'):
                external.append({'function':name,'line':n.lineno,'call':ast.unparse(n.func),'status':'NOT_PROVED_FROM_THIS_LOCAL_CALL_GRAPH'})
    return {'guard_sha256':GUARD_SHA,'root_entrypoints':roots,'local_reachable_functions':sorted(reachable),'local_edges':{k:edges[k] for k in sorted(reachable)},
            'checks':checks,'external_calls':external,'source_assertions':len(checks),'synthetic_pass_checks':sum(x['synthetic_pass_observed'] for x in checks),
            'synthetic_reject_checks':sum(x['synthetic_reject_observed'] for x in checks),'full_live_authorization':'NOT_VERIFIED','call_graph_is_overapproximation':True}

def probe():
    cases=[]
    with patch('subprocess.run',forbidden),patch('subprocess.Popen',forbidden):
        for epoch in (False,True):
            with tempfile.TemporaryDirectory() as directory:
                f=Fixture(directory,epoch);cases.append(tracked(f.combination))
    return {'cases':cases,'original_contract_catalog':contract_catalog(),'production_execution':False,'native_or_signature_calls':0}

if __name__=='__main__':print(json.dumps(probe(),ensure_ascii=False,indent=2))
