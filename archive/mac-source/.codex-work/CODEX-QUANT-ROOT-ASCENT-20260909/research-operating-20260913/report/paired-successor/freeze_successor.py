"""Freeze report-only successor with CAS inputs and untouched parent custody."""
import datetime
import difflib
import hashlib
import json
from pathlib import Path

B=Path(__file__).resolve().parent


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(name,value):
    raw=(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
    with (B/name).open('xb') as stream:stream.write(raw)


def main():
    old_manifest=B.parent/'manifest.json'
    assert sha(old_manifest)=='4133fa1c0c0b1a59011d2b336b64e3c795a52d0b94e7eb7c485b9868c761f774'
    parent=json.loads(old_manifest.read_bytes())
    for item in parent['files']:assert sha(B.parent/item['path'])==item['sha256'],item['path']
    tests=json.loads((B/'tests-result.json').read_bytes())
    assert tests['errors']==tests['failures']==0
    for dep in tests['dependencies']:assert sha(Path(dep['path']))==dep['sha256'],dep['path']
    runtime=json.loads((B/'runtime-proof.json').read_bytes())
    live={x['path']:x for x in runtime['preimages']}
    changes=[];patch=[]
    for name in ('reporting_snapshot.py','reporting_dimensions.py','operating_report.py'):
        target='/opt/quant-fabric/10_scripts/'+name
        before=B.parent/name;after=B/name
        patch.extend(difflib.unified_diff(before.read_text().splitlines(True),after.read_text().splitlines(True),
            fromfile='parent-stage/'+name,tofile='paired-successor/'+name))
        changes.append({'target':target,'staged':str(after),'live_preimage_sha256':live[target]['sha256'],
            'parent_stage_sha256':sha(before),'successor_sha256':sha(after),'bytes':after.stat().st_size,
            'changed_from_parent':sha(before)!=sha(after)})
    with (B/'CHANGESET.patch').open('x') as stream:stream.write(''.join(patch))
    manifest={'schema':'scoped_builder_report_successor_v1','mission':parent['mission'],
        'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'STAGED_FOR_MAIN_INTEGRATION',
        'parent_manifest':str(old_manifest),'parent_manifest_sha256':sha(old_manifest),
        'parent_delivery_sha256':sha(B.parent/'STAGED-DELIVERY.json'),'changes':changes,
        'consumer_dependencies_at_test':tests['dependencies'],'tests':tests['run'],
        'hub_runtime_ms':runtime['hub_runtime_ms'],'production_writes':False,'independent_acceptance':False,
        'files':[{'path':p.name,'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(B.iterdir()) if p.is_file() and p.name not in ('manifest.json','STAGED-DELIVERY.json')]}
    write('manifest.json',manifest)
    write('STAGED-DELIVERY.json',{'status':'READY_FOR_MAIN_REVIEW_AND_CAS_INTEGRATION',
        'manifest':str(B/'manifest.json'),'manifest_sha256':sha(B/'manifest.json'),
        'parent_unchanged':True,'changes':changes,'tests':tests['run'],
        'runtime_proof':str(B/'runtime-proof.json'),'delivery':str(B/'DELTA.md'),
        'live_deployment':False,'actual_paired_economic_result':False,'independent_acceptance':False})
    print((B/'STAGED-DELIVERY.json').read_text())


if __name__=='__main__':main()
