"""Receipt-gated local CAS123->124 staging. Never publish, enqueue or activate."""
import argparse
import ast
import base64
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PUB = HERE.parents[1]
C = PUB.parent
sys.path.insert(0, str(PUB))
import prepare_publication as shared

ROOT_SHA = shared.ROOT_SHA
OLD = PUB / 'targets/v123/publish_worker_v123.py'
OLD_SHA = '96a5eea6d3133838a21a418ad9254398ca1d4ec811a52cc10ba4692e3a3bd2e7'
BASE = {'archive':'b6f9766737aaa2c5c9326e98c770848fb4d48691cb78a08a4eb31f84761dd37d',
        'manifest':'96a02c41115390de771b742a12c5d33a9c45afb771b6936c6ccdc118767657e1',
        'source':'640c1e4cf5c6ee8d9f26f75647d9201db9fee0d6e617cb925270492a50efac5f'}
CHANGED = {'local_worker_client.py','deepseek_harness_canary.py'}
NAME = shared.NAME
sha, enc, read, freeze, require = shared.sha, shared.enc, shared.read, shared.freeze, shared.require


def decoder():
    require(sha(read(OLD)) == OLD_SHA, 'publisher123_source_drift')
    return shared.module(OLD)


def fetch_base():
    sys.path.insert(0, str(C))
    import context
    result = context.run(r'''
import base64,datetime,fcntl,hashlib,importlib.util,json,os,stat,sys
from pathlib import Path
R=Path('/opt/quant-fabric');P=R/'11_packages';N='local-worker-client_windows_v1'
S=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/worker-publication/targets/v123/publish_worker_v123.py'
assert hashlib.sha256(S.read_bytes()).hexdigest()=='96a5eea6d3133838a21a418ad9254398ca1d4ec811a52cc10ba4692e3a3bd2e7'
spec=importlib.util.spec_from_file_location('read_only_decoder123',S);m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
fd=os.open(P/m.LOCK,os.O_RDONLY|os.O_NOFOLLOW)
try:
 assert stat.S_ISREG(os.fstat(fd).st_mode)
 fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
 m.check_root(R,'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d')
 release=m.current_release(P,123)
 gate={'status':'NOT_REQUIRED_FOR_READ_ONLY_BASE_CUSTODY','runtime_eligibility_proved':False}
 before={k:hashlib.sha256(v).hexdigest() for k,v in release.files().items()}
 m.verify_tree(P,release)
 node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
 result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'coherent':True,'root_sha256':'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d','gate':gate,'worker':{k:node.get(k) for k in ['timestamp','worker_version','package_hash','runtime_source_hash','manifest_identity_hash','current_task']},'inventory':before,'files':{k:base64.b64encode(v).decode() for k,v in release.files().items()}}
finally:os.close(fd)
print(json.dumps(result))
''', 60)
    files = result.pop('files')
    for relative, body in files.items():
        require(relative in result['inventory'], 'unbound_download')
        raw = base64.b64decode(body, validate=True)
        require(sha(raw) == result['inventory'][relative], 'download_integrity')
        p = HERE / 'base-v123' / relative
        require(p.resolve().is_relative_to((HERE/'base-v123').resolve()), 'download_path')
        freeze(p, raw)
    old = decoder().current_release(HERE/'base-v123', 123)
    require(len(old.members) == 28, 'base_inventory')
    freeze(HERE/'base-readonly.json', enc(result)+b'\n')
    return {k:result[k] for k in ('at','coherent','worker','gate')}


class Versions(ast.NodeTransformer):
    def visit_Constant(self, node):
        if type(node.value) is int and node.value in (122,123):
            node.value = {122:123,123:124}[node.value]
        elif isinstance(node.value, str):
            node.value = re.sub('122|123',lambda m:{'122':'123','123':'124'}[m.group()],node.value)
        return node


def publisher_source(target_pins, cas_sha):
    raw = read(OLD)
    require(sha(raw) == OLD_SHA, 'publisher123_source_drift')
    tree = Versions().visit(ast.parse(raw))
    tree = shared.Pins({123:BASE,124:target_pins},cas_sha).visit(tree)
    ast.fix_missing_locations(tree)
    text = ast.unparse(tree)+'\n'
    require(text.count('set(new.members) == set(current.members)')==1, 'inventory_guard_source_drift')
    # Version mapping must never alter the externally supplied current Root pin.
    text = text.replace(Versions().visit(ast.Constant(ROOT_SHA)).value, ROOT_SHA)
    compile(text,'publish_worker_v124.py','exec')
    return text.encode()


def frozen_tests_source():
    original=PUB/'targets/v123/test_frozen123.py'
    require(sha(read(original))=='3b0cd70c8d58918e295c08ccf33cd20a1a4cc421a154b4acbe6c1a6b4099a963','upstream_tests_drift')
    raw=read(original).decode().replace('import publish_worker_v123 as pub','import publish_worker_v124 as pub')
    tree=Versions().visit(ast.parse(raw))
    for node in tree.body:
        if isinstance(node,ast.FunctionDef) and node.name=='read_base':
            node.body=ast.parse('return pub.current_release(BASE, 123)').body
        if isinstance(node,ast.ClassDef) and node.name=='PublicationTests':
            node.body=[n for n in node.body if not (isinstance(n,ast.FunctionDef) and n.name.startswith(('test_34_','test_35_')))]
    ast.fix_missing_locations(tree)
    text=ast.unparse(tree).replace('(BASE / pub.CLIENT)','(BASE / pub.NAME / pub.CLIENT)')
    compile(text,'test_frozen124.py','exec')
    return text.encode()


def prepare(candidate_dir, receipt_sha):
    require(re.fullmatch('[a-f0-9]{64}',receipt_sha or ''), 'frozen_receipt_pin_required')
    candidate_dir=Path(candidate_dir).absolute()
    require(candidate_dir == C/'worker124-repair/release124', 'candidate_scope')
    receipt_raw=read(candidate_dir/'RECEIPT.json')
    require(sha(receipt_raw)==receipt_sha, 'candidate_receipt_CAS')
    receipt=json.loads(receipt_raw)
    require(receipt.get('schema_version')=='worker124_repair_frozen_receipt_v1','receipt_schema')
    require(receipt.get('status')=='LOCAL_FROZEN_REPAIR_CANDIDATE','receipt_status')
    require(receipt.get('base')==dict(BASE,version='1.1.23.123'),'receipt_base')
    require(receipt.get('target_version')=='1.1.23.124','receipt_version')
    for field in ('published','dispatched','runtime_transport_proved'):
        require(receipt.get(field) is False,'receipt_boundary:'+field)
    require(receipt.get('changed_members')==sorted(CHANGED) and receipt.get('added_members')==[], 'receipt_inventory')
    d=decoder();old=d.current_release(HERE/'base-v123',123)
    archive=read(candidate_dir/(NAME+'_v124.zip'))
    manifest=read(candidate_dir/(NAME+'_v124_manifest.json'))
    candidate=d.decode_release(archive,manifest,124,receipt['target'])
    require(sha(enc(json.loads(manifest)))==receipt['manifest_identity_sha256'],'candidate_manifest_identity')
    require(set(candidate.members)==set(old.members) and len(candidate.members)==28,'candidate_inventory')
    require({n for n in old.members if old.members[n]!=candidate.members[n]}==CHANGED,'unexpected_member_changes')
    require(receipt.get('member_hashes')=={n:sha(candidate.members[n]) for n in sorted(CHANGED)},'member_receipt_binding')
    formal=json.loads(manifest)
    require(formal.pop('published') is False,'candidate_publication_flag')
    require(str(formal.pop('candidate_status')).startswith('LOCAL'),'candidate_status')
    formal['publication_artifact_provenance']={'role':'FORMAL_IMMUTABLE_RELEASE_SPECIFICATION','candidate_manifest_sha256':sha(manifest),
       'candidate_receipt_sha256':receipt_sha,'package_bytes_unchanged':True,'publication_and_activation_state_is_external':True,
       'scope':'MODEL_TRANSPORT_REPAIR_PROOF_PENDING'}
    formal_raw=enc(formal)+b'\n'
    pins={'archive':sha(archive),'manifest':sha(formal_raw),'source':formal['source_hash']}
    d.decode_release(archive,formal_raw,124,pins)
    cas={'schema_version':'worker_publication_stage_receipt_v1','target_version':'1.1.23.124','base_pins':BASE,
         'package_members':28,'source_sha256':pins['source'],'package_sha256':pins['archive'],'manifest_sha256':pins['manifest'],
         'manifest_identity_sha256':sha(enc(formal)),'candidate_receipt_sha256':receipt_sha,'runtime_transport_proved':False}
    cas_raw=enc(cas)+b'\n'
    for p,raw in ((candidate_dir/'RECEIPT.json',receipt_raw),(candidate_dir/(NAME+'_v124.zip'),archive),(candidate_dir/(NAME+'_v124_manifest.json'),manifest)):
        require(read(p)==raw,'input_changed_during_collection')
    freeze(HERE/'candidate-custody/RECEIPT.json',receipt_raw)
    freeze(HERE/'candidate-custody/manifest.json',manifest)
    for n,raw in candidate.members.items():freeze(HERE/'stage-v124'/n,raw)
    freeze(HERE/'stage-v124'/(NAME+'_v124.zip'),archive)
    freeze(HERE/'stage-v124'/(NAME+'_v124_manifest.json'),formal_raw)
    freeze(HERE/'stage-v124/CAS_RECEIPT.json',cas_raw)
    freeze(HERE/'publish_worker_v124.py',publisher_source(pins,sha(cas_raw)))
    freeze(HERE/'test_frozen124.py',frozen_tests_source())
    freeze(HERE/'test-fixture/worker_dispatch_gate.py',read(PUB/'targets/v123/test-fixture/worker_dispatch_gate.py'))
    result={'status':'FORMAL_STAGE_READY_NOT_PUBLISHED','base':BASE,'target':pins,'candidate_receipt_sha256':receipt_sha,
            'manifest_identity_sha256':sha(enc(formal)),'cas_receipt_sha256':sha(cas_raw),'runtime_transport_proved':False,
            'no_new_task':True,'independent_acceptance':False}
    freeze(HERE/'preparation-receipt.json',enc(result)+b'\n')
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch-base',action='store_true')
    parser.add_argument('--candidate-dir',type=Path)
    parser.add_argument('--receipt-sha256')
    args=parser.parse_args()
    fd=os.open(HERE/'.input-collection.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        require(os.fstat(fd).st_uid==os.getuid() and os.fstat(fd).st_nlink==1,'foreign_collection_lock')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.fetch_base:result=fetch_base()
        else:
            require(args.candidate_dir is not None,'candidate_dir_required')
            result=prepare(args.candidate_dir,args.receipt_sha256)
        print(json.dumps(result,sort_keys=True))
    finally:os.close(fd)
