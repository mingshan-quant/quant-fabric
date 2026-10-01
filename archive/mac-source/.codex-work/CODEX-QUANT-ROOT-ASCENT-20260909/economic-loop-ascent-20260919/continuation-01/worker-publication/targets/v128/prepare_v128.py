"""Exact official-metadata pin successor: local staging only, no model or Hub writes."""
import argparse
import ast
from datetime import datetime, timezone
import fcntl
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent;PUB=HERE.parents[1];C=PUB.parent
sys.path.insert(0,str(PUB))
import prepare_publication as shared
NAME=shared.NAME
sha,enc,read,freeze,require=shared.sha,shared.enc,shared.read,shared.freeze,shared.require
BASE={'archive':'5eea60233463ef23d4956d18811b5971d15a9b60704ec5cc0ad45f9e9b7e8c06',
      'manifest':'8a5676ddd0ca6fa2afb8adbe71bf462ad2693f51619ea6ffe319bfe73ea5f34c',
      'source':'68a69138905689e2f034240d20336f24e3be31e204b0bde2d7790d052d00d2fe'}
PUBLISH127_SHA='381130a6d5faf67b2283240fa0ff42a6df320fc815cf8be9d71b8f1e224f78e7'
TEST127_SHA='d876acb55164b8f6b59acec18192e03aa30c9f61df539a9cf15c8ee78e7c471c'
REVIEW_SHA='12ae56caf356953f26e62907cd5c721ebfc03d4b3c5d813819e4160e81185b16'
NEW_PINS_SHA='930a4ea42fd5428ca78320580b50de48a7d09382f469e663ebe5617599085102'
AUDIT_CONTENT_SHA='86eb96f5df030ee0023a163104c5098fe09e5f581c14d6588b1d7bb994fa38b7'
CHANGED={'local_worker_client.py','qf_research_profile_pins.json'}


class Shift(ast.NodeTransformer):
    def __init__(self,versions):self.versions=versions
    def visit_Constant(self,node):
        if type(node.value) is int and node.value in self.versions:node.value=self.versions[node.value]
        elif isinstance(node.value,str):
            regex='|'.join(map(str,self.versions))
            node.value=''.join(part if re.fullmatch('[0-9a-f]{64}',part) else
                re.sub(regex,lambda m:str(self.versions[int(m.group())]),part)
                for part in re.split('([0-9a-f]{64})',node.value))
        return node


class ReleaseShift(Shift):
    def __init__(self):super().__init__({126:127,127:128})


def adapter():
    original=read(PUB/'targets/v126/prepare_v126.py')
    require(sha(original)=='bbda0991bba83470b7651e98eb2d1d5b28d94ab0b5bcf53b5e6bf24d72cf1169','retained_adapter_drift')
    tree=Shift({125:127,126:128}).visit(ast.parse(original));ast.fix_missing_locations(tree)
    text=ast.unparse(tree)
    text=text.replace('04478ba9c514ef708a893ebdfa5945f8c80120b778247dc5a4c2638d61884db3',PUBLISH127_SHA)
    text=text.replace('80edcc5a617a329442a96169318425fb997dadd8f8c3dfce44949a647cdb31d2',TEST127_SHA)
    text=text.replace('worker128-repair','worker128-diagnostic')
    text=text.replace('MODEL_TRANSPORT_REPAIR_PROOF_PENDING','EXPLICIT_OFFICIAL_METADATA_PIN_REVIEW_ACTUAL_PREFLIGHT_PENDING')
    ns={'__name__':'adapter128','__file__':str(HERE/'prepare_v128.py')}
    exec(compile(text,'<bounded-adapter128>','exec'),ns)
    ns.update(BASE=dict(BASE),CHANGED=set(CHANGED),Versions=ReleaseShift,closure_proof=closure_proof)
    original_publisher=ns['publisher_source']
    def publisher_source(pins,receipt_sha):
        raw=original_publisher(pins,receipt_sha).decode()
        old="== {CLIENT, 'deepseek_harness_canary.py', 'qf_research_profile_guard.mjs'}"
        require(raw.count(old)==1,'publisher_exact_member_check')
        raw=raw.replace(old,"== {CLIENT, 'qf_research_profile_pins.json'}")
        compile(raw,'publish_worker_v128.py','exec')
        return raw.encode()
    ns['publisher_source']=publisher_source
    return ns


def bind_review():
    review_raw=read(C/'runtime-pin-review/REVIEW.json')
    require(sha(review_raw)==REVIEW_SHA,'official_review_pin')
    review=json.loads(review_raw)
    require(review['all_audited_files_match_official_tarballs'] is True
            and review['behavior']['status']=='PASS' and len(review['behavior']['summary'])==7
            and review['paid_model_calls']==0,'official_review_incomplete')
    raw=read(C/'preflight127-raw-inspection.json');inspection=json.loads(raw)
    rows=inspection if isinstance(inspection,list) else inspection['rows']
    rows=[r for r in rows if r['index'].get('evidence_type')=='deepseek_harness_attestation'
          and r['index'].get('task_id')=='economic-loop-supply-c01-preflight-v127-001']
    require(len(rows)==1,'actual127_evidence_count')
    index=rows[0]['index'];a=index['producer_attestation']
    require(index['_v8_commit_seq']==4187 and index['content_sha256']==AUDIT_CONTENT_SHA
            and a['attestation_status']=='VERIFIED' and a['authenticated_scope']=='node_bound'
            and a['runtime_identity_match'] is True and not a.get('conflicts'),'actual127_identity')
    freeze(HERE/'actual127-audit.received.json',raw)
    freeze(HERE/'official-review.received.json',review_raw)
    return review


def clone_source():
    bind_review()
    old=adapter()['decoder']().current_release(HERE/'base-v127',127)
    for name,raw in old.members.items():freeze(C/'worker128-diagnostic'/name,raw)
    return {'status':'LOCAL_BASE127_CLONED_FOR_EXACT_VERSION_AND_PINS_EDIT','members':len(old.members)}


def behavior_tests():
    review=bind_review();source=C/'worker128-diagnostic'
    old=adapter()['decoder']().current_release(HERE/'base-v127',127)
    members={n:read(source/n) for n in old.members}
    require({n for n in members if members[n]!=old.members[n]}==CHANGED,'exact_two_member_diff')
    require(members['local_worker_client.py']==old.members['local_worker_client.py'].replace(
        b'VERSION = "1.1.23.127"',b'VERSION = "1.1.23.128"'),'client_version_only')
    require(sha(members['qf_research_profile_pins.json'])==NEW_PINS_SHA,'only_official_reviewed_pins')
    fixture=read(C/'runtime-pin-review/fixture/test_official_runtime.mjs')
    adapted=fixture.decode().replace('../guard/','../../../../worker128-diagnostic/').encode()
    require(fixture.decode().count('../guard/')==3,'fixture_derivation')
    freeze(HERE/'fixture/test_official_runtime.mjs',adapted)
    freeze(HERE/'fixture/deny_network.mjs',read(C/'runtime-pin-review/fixture/deny_network.mjs'))
    command=['node','--import',str(HERE/'fixture/deny_network.mjs'),str(HERE/'fixture/test_official_runtime.mjs'),
             str(C/'runtime-pin-review/isolated-runtime/package.json')]
    p=subprocess.run(command,cwd=HERE,capture_output=True,timeout=45)
    freeze(HERE/'behavior.stdout.txt',p.stdout);freeze(HERE/'behavior.stderr.txt',p.stderr)
    lines=[line for line in p.stderr.decode().splitlines() if line.startswith('QF_NATIVE_TEST_RESULT ')]
    require(p.returncode==0 and len(lines)==1,'exact128_behavior_failed:'+p.stderr.decode()[-1200:])
    result=json.loads(lines[0].split(' ',1)[1])
    require(result['status']=='PASS' and len(result['summary'])==7 and result['paid_model_calls']==0,'seven_behavior_cases')
    out={'tests':7,'failures':0,'errors':0,'paid_model_calls':0,'result':result,
         'member_hashes':{n:sha(b) for n,b in members.items()},'review_sha256':REVIEW_SHA,
         'stdout_sha256':sha(p.stdout),'stderr_sha256':sha(p.stderr),
         'code_policy_changes':False,'pin_changes':review['changed_pins'],
         'windows_execution_proved':False,'production_changes':False}
    freeze(HERE/'closure-results.json',enc(out)+b'\n')
    return out


def build_candidate():
    result=behavior_tests();ns=adapter();old=ns['decoder']().current_release(HERE/'base-v127',127)
    source=C/'worker128-diagnostic';target=source/'release128'
    members={n:read(source/n) for n in old.members}
    for n,b in members.items():
        if n.endswith('.py'):compile(b,n,'exec')
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for n,b in sorted(members.items()):
            item=zipfile.ZipInfo(n,(2026,9,19,0,0,0));item.compress_type=zipfile.ZIP_DEFLATED
            item.external_attr=0o100644<<16;z.writestr(item,b)
    archive=buf.getvalue();mp=target/(NAME+'_v128_manifest.json')
    stamp=json.loads(read(mp))['generated_at'] if mp.exists() else datetime.now(timezone.utc).isoformat()
    manifest=json.loads(old.manifest)
    manifest.update(worker_version='V1.1.23.128',current_worker_version='V1.1.23.128',manifest_id=NAME+'_V1.1.23.128',
        generated_at=stamp,updated_at=stamp,source_hash=sha(members['local_worker_client.py']),
        package_hash=sha(archive),zip_sha256=sha(archive),package_size_bytes=len(archive),
        files=[{'path':n,'sha256':sha(b)} for n,b in sorted(members.items())],
        based_on_local_release=dict(BASE,version='1.1.23.127'),candidate_status='LOCAL_FROZEN_REPAIR_CANDIDATE',published=False,
        rollback={'scope':'formal127 Hub package recovery; Windows reverse activation unproven','base':dict(BASE,version='1.1.23.127')})
    manifest.pop('publication_artifact_provenance',None)
    manifest['real_research_profile_guard']['pins_sha256']=NEW_PINS_SHA
    manifest['notes']+='\nV1.1.23.128: exact four official rc.2 package metadata pins reviewed against canonical4187 and integrity-verified npm tarballs; seven isolated behavior cases pass. Guard, helper, one-request/tool-ban policy unchanged. Actual Windows preflight remains required.'
    raw=enc(manifest)+b'\n'
    proof={'passed':True,'tests':7,'model_calls':0,'review_sha256':REVIEW_SHA,
           'helper_sha256':sha(members['deepseek_harness_canary.py']),
           'client_sha256':sha(members['local_worker_client.py']),
           'guard_sha256':sha(members['qf_research_profile_guard.mjs']),
           'pins_sha256':NEW_PINS_SHA,'result_sha256':sha(read(HERE/'closure-results.json'))}
    freeze(HERE/'worker128-closure-proof.json',enc(proof)+b'\n')
    receipt={'schema_version':'worker128_repair_frozen_receipt_v1','status':'LOCAL_FROZEN_REPAIR_CANDIDATE',
        'base':dict(BASE,version='1.1.23.127'),'target_version':'1.1.23.128',
        'target':{'archive':sha(archive),'manifest':sha(raw),'source':manifest['source_hash']},
        'manifest_identity_sha256':sha(enc(manifest)),'changed_members':sorted(CHANGED),'added_members':[],
        'member_hashes':{n:sha(members[n]) for n in sorted(CHANGED)},'published':False,'dispatched':False,
        'runtime_transport_proved':False,'builder_tests':proof,'review_sha256':REVIEW_SHA,
        'actual127_evidence_content_sha256':AUDIT_CONTENT_SHA}
    require(all(read(source/n)==b for n,b in members.items()),'source_changed_during_freeze')
    freeze(mp,raw);freeze(target/(NAME+'_v128.zip'),archive);freeze(target/'RECEIPT.json',enc(receipt)+b'\n')
    return {'candidate':str(target),'receipt_sha256':sha(enc(receipt)+b'\n'),'target':receipt['target']}


def closure_proof(root,receipt,members):
    p=HERE/'worker128-closure-proof.json';r=HERE/'closure-results.json';proof_raw=read(p);result_raw=read(r)
    proof=json.loads(proof_raw);result=json.loads(result_raw)
    require(receipt['builder_tests']==proof and proof['passed'] is True and proof['tests']==7,'proof_receipt_binding')
    require(proof['result_sha256']==sha(result_raw) and result['tests']==7 and result['failures']==result['errors']==0,'behavior_binding')
    require(result['member_hashes']=={n:sha(b) for n,b in members.items()},'behavior_member_binding')
    require(proof['review_sha256']==REVIEW_SHA and sha(read(C/'runtime-pin-review/REVIEW.json'))==REVIEW_SHA,'review_binding')
    return p,proof_raw,r,result_raw


def stage_and_test():
    candidate=C/'worker128-diagnostic/release128'
    prepared=adapter()['prepare'](candidate,sha(read(candidate/'RECEIPT.json')))
    runs=[]
    for name,args in [('stage',['publish_worker_v128.py','--action','validate-stage','--stage',str(HERE/'stage-v128')]),
                      ('publication',['test_frozen128.py'])]:
        p=subprocess.run([sys.executable,'-B']+args,cwd=HERE,capture_output=True,timeout=180,
                         env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        freeze(HERE/(name+'-tests.stdout.txt'),p.stdout);freeze(HERE/(name+'-tests.stderr.txt'),p.stderr)
        runs.append({'name':name,'exit_code':p.returncode,'stdout_sha256':sha(p.stdout),'stderr_sha256':sha(p.stderr)})
        require(p.returncode==0,'local_publication_test_failed:'+p.stderr.decode()[-1800:])
    def ref(p):return {'path':str(p.relative_to(C)),'sha256':sha(read(p)),'bytes':len(read(p))}
    custody=review_custody()
    delivery={'schema_version':'worker128_staged_successor_delivery_v1','status':'FROZEN128_STAGE_TESTED_READY_FOR_MAIN_DRYRUN',
        'preparation':prepared,'publisher':ref(HERE/'publish_worker_v128.py'),'tests':runs,
        'stage':[ref(p) for p in sorted((HERE/'stage-v128').iterdir())],
        'support':[ref(HERE/n) for n in ('prepare_v128.py','test_frozen128.py','base-readonly.json',
            'official-review.received.json','actual127-audit.received.json','closure-results.json','worker128-closure-proof.json')],
        'candidate':ref(candidate/'RECEIPT.json'),'production_writes':0,'dispatch':False,'paid_calls':0,
        'official_recompute_bundle':ref(custody),
        'runtime_transport_proved':False,'independent_acceptance':False,
        'next_consumer':'Main native publication followed by exact128 model-free preflight; allocation remains held',
        'rollback_scope':'isolated Hub package recovery, not Windows rollback proof'}
    raw=enc(delivery)+b'\n';freeze(HERE/'delivery-staged-v128.json',raw)
    return {'delivery':str(HERE/'delivery-staged-v128.json'),'sha256':sha(raw),'publisher':delivery['publisher'],'preparation':prepared}


def review_custody():
    root=C/'runtime-pin-review'
    names=['REVIEW.json','actual127-audit.received.json','actual-official-verification.json',
           'cached-runtime.json','cached-official-verification.json','official-cli-rc1.json',
           'fixture-preparation.json','dependency-ranges.json','tarball-comparison.json',
           'behavior.stdout.txt','behavior.stderr.txt','verify_official_npm.py',
           'fixture/test_official_runtime.mjs','fixture/deny_network.mjs',
           'guard/qf_research_profile_guard.mjs','guard/qf_research_profile_pins.json']
    files={n:read(root/n) for n in names}
    files.update({str(p.relative_to(root)):read(p) for p in (root/'official').rglob('*') if p.is_file()})
    require(sum(len(raw) for raw in files.values())<8*1024*1024,'bounded_official_custody')
    index={'schema':'official_npm_review_custody_v1','review_sha256':REVIEW_SHA,
           'files':{n:{'sha256':sha(raw),'bytes':len(raw)} for n,raw in sorted(files.items())},
           'no_node_modules':True,'no_credentials':True,'production_writes':0}
    files['CUSTODY_MANIFEST.json']=enc(index)+b'\n'
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as archive:
        for n,raw in sorted(files.items()):
            item=zipfile.ZipInfo(n,(2026,9,19,0,0,0));item.compress_type=zipfile.ZIP_DEFLATED
            item.external_attr=0o100644<<16;archive.writestr(item,raw)
    target=HERE/'official-review-custody.zip';freeze(target,buf.getvalue())
    freeze(HERE/'official-review-custody.manifest.json',enc(index)+b'\n')
    return target


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=['fetch-base','clone-source','build','stage-test'])
    args=parser.parse_args();fd=os.open(HERE/'.input-collection.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        require(os.fstat(fd).st_uid==os.getuid() and os.fstat(fd).st_nlink==1,'foreign_lock')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.operation=='fetch-base':result=adapter()['fetch_base']()
        elif args.operation=='clone-source':result=clone_source()
        elif args.operation=='build':result=build_candidate()
        else:result=stage_and_test()
        print(json.dumps(result,sort_keys=True))
    finally:os.close(fd)
