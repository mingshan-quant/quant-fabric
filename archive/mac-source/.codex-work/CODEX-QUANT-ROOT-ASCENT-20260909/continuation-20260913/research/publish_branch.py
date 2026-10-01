"""Publish this branch's report artifacts only; local candidates stay on Mac."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess

from run_challenge import B,SSH,PY,VERIFY,REMOTE_B

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    paths=list(B.glob('*.json'))+[B/'MAIN-NOTICE.md']
    for directory in B.glob('behavior-*'):
        paths.extend(p for p in directory.rglob('*.json') if p.is_file())
    paths=sorted(set(paths))
    paths=[p for p in paths if p.name not in ('hub-readback.json','branch-manifest.json')]
    manifest={'kind':'DISJOINT_RESEARCH_BRANCH_CONTENT_MANIFEST','formal_acceptance':False,
      'published_report_files':[{'path':str(p.relative_to(B)),'sha256':sha(p),'bytes':p.stat().st_size} for p in paths],
      'local_only_candidates':[{'path':str(p.relative_to(B)),'sha256':sha(p)} for parent in ('candidate','preimage') for p in sorted((B/parent).glob('*')) if p.is_file()],
      'scope':'local and Hub continuation-20260913/research only; no shared index or Drive',
      'candidate_code_uploaded':False}
    with (B/'branch-manifest.json').open('x') as f:json.dump(manifest,f,indent=2,sort_keys=True)
    paths.append(B/'branch-manifest.json')
    records=[{'path':str(p.relative_to(B)),'sha256':sha(p),'data':base64.b64encode(p.read_bytes()).decode()} for p in paths]
    remote=VERIFY+r'''
import base64,datetime,hashlib,json,pathlib,sqlite3
B=pathlib.Path(REMOTE_BASE);assert B.is_dir();refs=[]
for entry in RECORDS:
 p=B/entry['path'];assert p.resolve().is_relative_to(B.resolve())
 data=base64.b64decode(entry['data']);assert hashlib.sha256(data).hexdigest()==entry['sha256']
 p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():assert p.read_bytes()==data,('do_not_overwrite_different_artifact',str(p))
 else:
  with p.open('xb') as f:f.write(data)
 b=p.read_bytes();assert hashlib.sha256(b).hexdigest()==entry['sha256']
 refs.append({'path':str(p),'sha256':entry['sha256'],'bytes':len(b),'byte_equal':True})
R=pathlib.Path('/opt/quant-fabric')
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
head=c.execute('SELECT MAX(commit_seq) FROM commits').fetchone()[0];c.close()
subjects={rel:hashlib.sha256((R/rel).read_bytes()).hexdigest() for rel in ('10_scripts/v81_information_gain_controller.py','11_packages/local-worker-client_windows_v1/deepseek_harness_canary.py')}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'root':str(B),'report_readback':refs,'canonical_head_commit':head,'current_subject_hashes':subjects,'candidate_code_uploaded':False,'shared_index_written':False,'Drive_written':False}
with (B/'hub-readback.json').open('x') as f:json.dump(out,f,indent=2,sort_keys=True)
print(json.dumps(out))
'''.replace('REMOTE_BASE',repr(REMOTE_B)).replace('RECORDS',repr(records))
    r=subprocess.run(SSH+[PY+' -B -'],input=remote,text=True,capture_output=True,timeout=90)
    if r.returncode:print(r.stderr);r.check_returncode()
    data=json.loads(r.stdout)
    with (B/'hub-readback.json').open('x') as f:json.dump(data,f,indent=2,sort_keys=True)
    print(json.dumps({'files_verified':len(data['report_readback']),'manifest_sha256':sha(B/'branch-manifest.json'),
      'reference_sha256':sha(B/'research-reference.json'),'receipt_sha256':sha(B/'hub-readback.json'),
      'at':data['at'],'canonical_head_commit':data['canonical_head_commit'],'current_subject_hashes':data['current_subject_hashes']},indent=2))

if __name__=='__main__':main()
