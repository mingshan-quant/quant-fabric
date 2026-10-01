"""Freeze checked sub-builder output into a bounded deployment plan, locally."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
def sha(raw):return hashlib.sha256(raw).hexdigest()
def main():
    p=argparse.ArgumentParser();p.add_argument('group',choices=['attention','reporting']);a=p.parse_args();base=HERE/a.group
    patch=base/('attention.patch' if a.group=='attention' else 'integration.patch')
    if a.group=='attention':
        receipt=base/'manifest.json';r=json.loads(receipt.read_bytes());assert r['patch_sha256']==sha(patch.read_bytes())
        targets={x['target'].removeprefix('/opt/quant-fabric/'):{'preimage_sha256':x['preimage_sha256'],'candidate_sha256':x['candidate_sha256']} for x in r['changed_files']}
        old=base/'preimage'
        proofs=[receipt,base/'evidence/candidate-tests.txt',base/'evidence/reader-tests.txt']
    else:
        receipt=base/'builder_receipt.json';r=json.loads(receipt.read_bytes());assert r['integration_patch_sha256']==sha(patch.read_bytes()) and r['test_exit_code']==0
        targets=r['targets'];old=base/'preimages';proofs=[receipt,base/'legacy_recovery_fixture_receipt.json']
    stage=HERE/('staged-'+a.group+'-'+sha(patch.read_bytes())[:16]);stage.mkdir(exist_ok=False)
    for target,item in targets.items():
        source=old/target
        if not source.exists() and a.group=='attention':source=old/Path(target).name
        if item['preimage_sha256']:
            assert sha(source.read_bytes())==item['preimage_sha256']
            out=stage/target;out.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,out)
    subprocess.run(['git','apply','--check',str(patch)],cwd=stage,check=True)
    subprocess.run(['git','apply',str(patch)],cwd=stage,check=True)
    priority={'owner_attention_gate.py':0,'reporting_snapshot.py':0,'operating_report.py':1,'daily_report_v6.py':2}
    rows=[]
    for target,item in sorted(targets.items(),key=lambda x:(priority.get(Path(x[0]).name,3),x[0])):
        out=stage/target;assert sha(out.read_bytes())==item['candidate_sha256']
        rows.append({'target':target,'candidate':str(out.relative_to(HERE)),'before_sha256':item['preimage_sha256'],'after_sha256':item['candidate_sha256']})
    plan={'scope':'R3_OPERATING_CONTINUATION_NOT_NEW_MISSION','files':rows,'proofs':[{'path':str(q.relative_to(HERE)),'sha256':sha(q.read_bytes())} for q in proofs]}
    raw=(json.dumps(plan,sort_keys=True,indent=2)+'\n').encode();directory=HERE/'deployment-plans';directory.mkdir(exist_ok=True)
    out=directory/(a.group+'-'+sha(raw)[:16]+'.json');out.write_bytes(raw)
    print(json.dumps({'plan':str(out.relative_to(HERE)),'sha256':sha(raw),'stage':str(stage.relative_to(HERE))}))
if __name__=='__main__':main()
