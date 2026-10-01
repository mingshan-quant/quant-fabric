"""Exact CAS129->130 local stage. Read-only base fetch; no publish/dispatch."""
import argparse
import ast
import base64
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent;PUB=HERE.parents[1];C=PUB.parent
sys.path.insert(0,str(PUB))
import prepare_publication as shared
sha,enc,read,freeze,require=shared.sha,shared.enc,shared.read,shared.freeze,shared.require
NAME=shared.NAME
OLD=PUB/'targets/v129/publish_worker_v129.py'
OLD_SHA='02092e070ab48b9b11532e3ef5cd219707511a39b7b5d8e6731de7117087d683'
TEST_SHA='dd03f23c423e28b5fc51806e6266c990210a6c71c2da7ebbbfabd9b11e57e917'
BASE={'archive':'f4a8042b804b54763fd67f84d6f728888835cd3e5ceec1641fa20ec9e5677ebc',
      'manifest':'c66a4b66f5d96e9ca545531d1419397d7e1e164a554a22aca1465e17822f5ee9',
      'source':'4783f62e86b59d5c6d6300e41d7caff5392458a9524afe6661706332ae2749d3'}
RECEIPT_SHA='b6c8e9b14dbaac894c8c296936aad9ff0e12a8fb8502459737fbc03b662e9c50'
CHANGED={'local_worker_client.py','deepseek_harness_canary.py','qf_research_profile_guard.mjs','qf_research_profile_pins.json'}
OWN=C/'completion-closure-r2';CANDIDATE=OWN/'release130'

def decoder():
    require(sha(read(OLD))==OLD_SHA,'prior_publisher_drift')
    return shared.module(OLD)

def fetch_base():
    sys.path.insert(0,str(C))
    import context
    code=r'''
import base64,datetime,fcntl,hashlib,importlib.util,json,os,stat,sys
from pathlib import Path
R=Path('/opt/quant-fabric');P=R/'11_packages';N='local-worker-client_windows_v1'
S=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/worker-publication/targets/v129/publish_worker_v129.py'
assert hashlib.sha256(S.read_bytes()).hexdigest()=='02092e070ab48b9b11532e3ef5cd219707511a39b7b5d8e6731de7117087d683'
spec=importlib.util.spec_from_file_location('read_only129',S);m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
fd=os.open(P/m.LOCK,os.O_RDONLY|os.O_NOFOLLOW)
try:
 assert stat.S_ISREG(os.fstat(fd).st_mode)
 fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
 m.check_root(R,'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d')
 release=m.current_release(P,129)
 api=hashlib.sha256((R/'06_services/cloud-hub-api/main.py').read_bytes()).hexdigest()
 assert api=='a97a5d15605b413637b4363f03fa562449ae22505aaa97b8ae810755acadb167'
 gate=m.native_gate(R)
 before={k:hashlib.sha256(v).hexdigest() for k,v in release.files().items()}
 m.verify_tree(P,release)
 node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
 result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'coherent':True,
  'root_sha256':'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d','api_sha256':api,
  'gate':gate,'worker':{k:node.get(k) for k in ['timestamp','worker_version','package_hash','runtime_source_hash','manifest_identity_hash','current_task']},
  'inventory':before,'files':{k:base64.b64encode(v).decode() for k,v in release.files().items()},'production_writes':0}
finally:os.close(fd)
print(json.dumps(result))
'''
    result=context.run(code,60);files=result.pop('files')
    for name,body in files.items():
        raw=base64.b64decode(body,validate=True)
        require(sha(raw)==result['inventory'][name],'download_hash')
        p=HERE/'base-v129'/name
        require(p.resolve().is_relative_to((HERE/'base-v129').resolve()),'download_path')
        freeze(p,raw)
    old=decoder().current_release(HERE/'base-v129',129)
    require(len(old.members)==28,'base_inventory')
    freeze(HERE/'base-readonly.json',enc(result)+b'\n')
    return {k:result[k] for k in ['at','coherent','worker','api_sha256']}

class Shift(ast.NodeTransformer):
    def visit_Constant(self,node):
        mapping={128:129,129:130}
        if type(node.value) is int and node.value in mapping:node.value=mapping[node.value]
        elif isinstance(node.value,str):
            node.value=''.join(s if re.fullmatch('[0-9a-f]{64}',s) else
                re.sub('128|129',lambda m:str(mapping[int(m.group())]),s)
                for s in re.split('([0-9a-f]{64})',node.value))
        return node

def derive(pins,cas_sha):
    raw=read(OLD);require(sha(raw)==OLD_SHA,'prior_publisher_drift')
    tree=Shift().visit(ast.parse(raw));tree=shared.Pins({129:BASE,130:pins},cas_sha).visit(tree)
    ast.fix_missing_locations(tree);text=ast.unparse(tree)+'\n'
    needle="== {CLIENT, 'deepseek_harness_canary.py', 'qf_research_profile_guard.mjs'}"
    require(text.count(needle)==1,'inventory_check_derivation')
    text=text.replace(needle,"== {CLIENT, 'deepseek_harness_canary.py', 'qf_research_profile_guard.mjs', 'qf_research_profile_pins.json'}")
    compile(text,'publish_worker_v130.py','exec')
    previous=read(PUB/'targets/v129/test_frozen129.py')
    require(sha(previous)==TEST_SHA,'prior_tests_drift')
    previous=previous.decode().replace('import publish_worker_v129 as pub','import publish_worker_v130 as pub')
    tree=Shift().visit(ast.parse(previous));ast.fix_missing_locations(tree)
    tests=ast.unparse(tree)+'\n';compile(tests,'test_frozen130.py','exec')
    return text.encode(),tests.encode()

def prepare():
    receipt_raw=read(CANDIDATE/'RECEIPT.json');require(sha(receipt_raw)==RECEIPT_SHA,'receipt_CAS')
    receipt=json.loads(receipt_raw)
    require(receipt['schema']=='worker130_repair_frozen_receipt_v1' and receipt['base']==BASE,'receipt_contract')
    require(receipt['status']=='LOCAL_CANDIDATE_READY_FOR_MAIN_CAS129_TO_130','receipt_status')
    for flag in ['published','activated','independent_acceptance']:require(receipt[flag] is False,'false_claim:'+flag)
    require(receipt['production_writes']==receipt['model_calls']==0,'receipt_boundary')
    require(receipt['changed_members']==sorted(CHANGED) and receipt['added_members']==[],'receipt_members')
    d=decoder();old=d.current_release(HERE/'base-v129',129)
    archive=read(CANDIDATE/(NAME+'_v130.zip'));manifest=read(CANDIDATE/(NAME+'_v130_manifest.json'))
    candidate=d.decode_release(archive,manifest,130,receipt['target'])
    require(sha(enc(json.loads(manifest)))==receipt['manifest_identity_sha256'],'manifest_identity')
    require(set(candidate.members)==set(old.members) and len(candidate.members)==28,'candidate_inventory')
    require({n for n in old.members if old.members[n]!=candidate.members[n]}==CHANGED,'exact_four_changes')
    require(candidate.members['local_worker_client.py']==old.members['local_worker_client.py'].replace(b'VERSION = "1.1.23.129"',b'VERSION = "1.1.23.130"'),'version_only_client')
    proof_raw=read(OWN/'closure-proof.json');proof=json.loads(proof_raw)
    require(sha(proof_raw)==receipt['closure_proof_sha256'] and proof['status']=='PASS' and proof['unique_test_cases']==118,'closure_binding')
    require(proof['paid_model_calls']==proof['production_writes']==0,'closure_boundary')
    for n,raw in candidate.members.items():
        require(receipt['members'][n]=={'sha256':sha(raw),'bytes':len(raw)},'receipt_member:'+n)
        require(proof['files']['candidate/'+n]['sha256']==sha(raw),'tested_member:'+n)
    formal=json.loads(manifest)
    require(formal.pop('published') is False and formal.pop('candidate_status').startswith('LOCAL'),'candidate_flags')
    formal['publication_artifact_provenance']={'role':'FORMAL_IMMUTABLE_RELEASE_SPECIFICATION',
       'candidate_manifest_sha256':sha(manifest),'candidate_receipt_sha256':RECEIPT_SHA,
       'package_bytes_unchanged':True,'publication_and_activation_state_is_external':True,
       'scope':'SESSION_SCOPED_COMPLETION_AND_USAGE_REPAIR_NATIVE_QUALIFICATION_PENDING',
       'closure_proof_sha256':sha(proof_raw)}
    formal_raw=enc(formal)+b'\n';pins={'archive':sha(archive),'manifest':sha(formal_raw),'source':formal['source_hash']}
    d.decode_release(archive,formal_raw,130,pins)
    cas={'schema_version':'worker_publication_stage_receipt_v1','target_version':'1.1.23.130','base_pins':BASE,
         'package_members':28,'source_sha256':pins['source'],'package_sha256':pins['archive'],'manifest_sha256':pins['manifest'],
         'manifest_identity_sha256':sha(enc(formal)),'candidate_receipt_sha256':RECEIPT_SHA,
         'runtime_transport_proved':False,'closure_proof_sha256':sha(proof_raw)}
    cas_raw=enc(cas)+b'\n';publisher,tests=derive(pins,sha(cas_raw))
    require(read(CANDIDATE/'RECEIPT.json')==receipt_raw and read(OWN/'closure-proof.json')==proof_raw,'source_changed')
    for name,raw in [('RECEIPT.json',receipt_raw),('manifest.json',manifest),('closure-proof.json',proof_raw)]:freeze(HERE/'candidate-custody'/name,raw)
    for n,raw in candidate.members.items():freeze(HERE/'stage-v130'/n,raw)
    for n,raw in [(NAME+'_v130.zip',archive),(NAME+'_v130_manifest.json',formal_raw),('CAS_RECEIPT.json',cas_raw)]:freeze(HERE/'stage-v130'/n,raw)
    freeze(HERE/'publish_worker_v130.py',publisher);freeze(HERE/'test_frozen130.py',tests)
    gate=read(PUB/'targets/v129/test-fixture/worker_dispatch_gate.py')
    require(sha(gate)=='e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87','gate_fixture_pin')
    freeze(HERE/'test-fixture/worker_dispatch_gate.py',gate)
    result={'status':'FORMAL_STAGE_READY_NOT_PUBLISHED','base':BASE,'target':pins,
            'manifest_identity_sha256':sha(enc(formal)),'cas_receipt_sha256':sha(cas_raw),
            'candidate_receipt_sha256':RECEIPT_SHA,'closure_proof_sha256':sha(proof_raw),
            'runtime_transport_proved':False,'no_new_task':True,'independent_acceptance':False}
    freeze(HERE/'preparation-receipt.json',enc(result)+b'\n');return result

def test_and_deliver():
    prepared=prepare();runs=[]
    for name,args in [('stage',['publish_worker_v130.py','--action','validate-stage','--stage',str(HERE/'stage-v130')]),('publication',['test_frozen130.py'])]:
        p=subprocess.run([sys.executable,'-B']+args,cwd=HERE,capture_output=True,timeout=180,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        freeze(HERE/(name+'-tests.stdout.txt'),p.stdout);freeze(HERE/(name+'-tests.stderr.txt'),p.stderr)
        runs.append({'name':name,'exit_code':p.returncode,'stdout_sha256':sha(p.stdout),'stderr_sha256':sha(p.stderr)})
        require(p.returncode==0,'local_test_failed:'+p.stderr.decode()[-1800:])
    def ref(p):return {'path':str(p.relative_to(C)),'sha256':sha(read(p)),'bytes':len(read(p))}
    delivery={'schema_version':'worker130_staged_successor_delivery_v1','status':'FROZEN130_STAGE_TESTED_READY_FOR_MAIN_DRYRUN',
       'preparation':prepared,'publisher':ref(HERE/'publish_worker_v130.py'),'tests':runs,
       'stage':[ref(p) for p in sorted((HERE/'stage-v130').iterdir())],
       'support':[ref(HERE/n) for n in ['prepare_v130.py','test_frozen130.py','base-readonly.json','preparation-receipt.json']],
       'candidate':ref(CANDIDATE/'RECEIPT.json'),'production_writes':0,'dispatch':False,'paid_calls':0,
       'rollback_scope':'Isolated Hub CAS and original updater filesystem behavior only; Windows reverse activation not proved',
       'independent_acceptance':False,'completion_guaranteed':False}
    freeze(HERE/'delivery-staged-v130.json',enc(delivery)+b'\n')
    return {'delivery':str(HERE/'delivery-staged-v130.json'),'sha256':sha(enc(delivery)+b'\n'),'preparation':prepared}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('operation',choices=['fetch-base','stage-test']);args=p.parse_args()
    fd=os.open(HERE/'.input-collection.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        require(os.fstat(fd).st_uid==os.getuid() and os.fstat(fd).st_nlink==1,'foreign_collection_lock')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        print(json.dumps(fetch_base() if args.operation=='fetch-base' else test_and_deliver(),sort_keys=True))
    finally:os.close(fd)

