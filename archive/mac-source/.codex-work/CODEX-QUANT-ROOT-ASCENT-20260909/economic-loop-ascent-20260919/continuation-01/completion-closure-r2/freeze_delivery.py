"""Freeze local builder custody, no remote writes or execution."""
import difflib
import json
import os
from pathlib import Path
import subprocess
import sys
from build_candidate import BASE, CHANGED, HERE, enc, freeze, sha


def main():
    pub = HERE.parent/'worker-publication/targets/v130'
    prior = HERE.parent/'worker-publication/targets/v129'
    stable = {'publisher':(prior/'publish_worker_v129.py','02092e070ab48b9b11532e3ef5cd219707511a39b7b5d8e6731de7117087d683'),
              'manifest':(BASE/'local-worker-client_windows_v1_v129_manifest.json','c66a4b66f5d96e9ca545531d1419397d7e1e164a554a22aca1465e17822f5ee9'),
              'archive':(BASE/'local-worker-client_windows_v1_v129.zip','f4a8042b804b54763fd67f84d6f728888835cd3e5ceec1641fa20ec9e5677ebc')}
    for path, digest in stable.values():
        if sha(path.read_bytes()) != digest: raise ValueError('predecessor drift')
    for name in sorted(CHANGED):
        old = (BASE/name).read_bytes(); new = (HERE/'candidate'/name).read_bytes()
        freeze(HERE/'preimage'/name, old)
        diff = ''.join(difflib.unified_diff(old.decode().splitlines(True),new.decode().splitlines(True),
                                           fromfile='129/'+name,tofile='130/'+name))
        freeze(HERE/'diff'/(name+'.diff'), diff.encode())
    receipt_before = (HERE/'release130/RECEIPT.json').read_bytes()
    replay = subprocess.run([sys.executable,'-B','build_candidate.py','build'],cwd=HERE,
                            capture_output=True,timeout=30,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
    if replay.returncode or (HERE/'release130/RECEIPT.json').read_bytes() != receipt_before:
        raise ValueError('candidate replay differs')
    freeze(HERE/'production-proof/replay.stdout.txt',replay.stdout)
    freeze(HERE/'production-proof/replay.stderr.txt',replay.stderr)
    def ref(p):
        raw=p.read_bytes()
        return {'path':str(p.relative_to(HERE.parent)),'sha256':sha(raw),'bytes':len(raw)}
    files = [ref(p) for p in sorted(HERE.rglob('*')) if p.is_file()
             and p.name not in ('MANIFEST.json','DELIVERY.json') and '__pycache__' not in p.parts]
    manifest={'schema':'worker130_builder_custody_manifest_v1','files':files,
              'predecessor_pins':{k:{'path':str(p.relative_to(HERE.parent)),'sha256':h} for k,(p,h) in stable.items()},
              'publisher_delivery':ref(pub/'delivery-staged-v130.json'),
              'scope':'Local130 candidate and CAS stage only; no production deployment'}
    freeze(HERE/'MANIFEST.json',enc(manifest)+b'\n')
    staged=json.loads((pub/'delivery-staged-v130.json').read_bytes())
    policy={'contract':'qf_structured_completion_v130','reasoning_effort':'none',
            'response_format':'json_object','thinking':'disabled'}
    delivery={'schema':'worker130_completion_closure_r2_builder_delivery_v1',
              'status':'FROZEN_LOCAL_CANDIDATE_READY_FOR_MAIN_NATIVE_QUALIFICATION',
              'completion_policy':policy,
              'completion_policy_sha256':sha(json.dumps(policy,separators=(',',':')).encode()),
              'usage_accounting_contract':'official_session_attempt_accounting_v129',
              'manifest':ref(HERE/'MANIFEST.json'),'handoff':ref(HERE/'HANDOFF.md'),
              'candidate_receipt':ref(HERE/'release130/RECEIPT.json'),
              'qualification':ref(HERE/'closure-proof.json'),
              'production_artifact_qualification':ref(HERE/'production-proof/RESULT.json'),
              'stage_delivery':ref(pub/'delivery-staged-v130.json'),
              'publisher':ref(pub/'publish_worker_v130.py'),
              'preparation':staged['preparation'],
              'unique_tests':158,'optimized_repeat_tests':17,'candidate_replay':'EXACT_BYTES_MATCH',
              'production_writes':0,'paid_model_calls':0,'dispatch':False,
              'published_by_helper':False,'independent_acceptance':False,
              'scope_limits':['Actual130 Windows source/preflight not performed by helper',
                              'No paid130 completion or research quality proof',
                              'Original failed Windows raw session bytes unavailable',
                              '17-package selected-file pin coverage, not full transitive closure',
                              'Windows reverse activation not proven by isolated Hub rollback'],
              'next_receiver':'Main existing130 deployment/preflight and R5 consumer; existing independent acceptor'}
    freeze(HERE/'DELIVERY.json',enc(delivery)+b'\n')
    print(json.dumps({'delivery':str(HERE/'DELIVERY.json'),'sha256':sha(enc(delivery)+b'\n'),
                      'manifest_sha256':sha(enc(manifest)+b'\n'),'publisher':delivery['publisher'],
                      'target':delivery['preparation']['target'],'tests':158}))


if __name__=='__main__':main()
