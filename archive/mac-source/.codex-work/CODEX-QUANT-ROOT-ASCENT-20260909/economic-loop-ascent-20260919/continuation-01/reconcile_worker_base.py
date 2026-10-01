"""Preserve the stale extraction, restore exact published120 bytes, no new release."""
import json
from context import B,REMOTE,run,save,stage_files
folder=B/'worker-publication/base-divergence/20260919T204305.968877Z'
plan=json.loads((folder/'diagnosis-and-corrective-plan.json').read_bytes())
save('base-reconciliation-custody-stage.json',stage_files([p for p in folder.rglob('*') if p.is_file()]))
code='BASE='+repr(REMOTE)+'\nPLAN='+repr(plan)+r'''
import datetime,hashlib,importlib.util,json,os,stat
from pathlib import Path
R=Path('/opt/quant-fabric');BASE=Path(BASE);packages=R/'11_packages'
outdir=BASE/'base-source-reconciliation'
spec=importlib.util.spec_from_file_location('frozenpublisher',BASE/'worker-publication/targets/v122/publish_worker_v122.py')
pub=importlib.util.module_from_spec(spec);spec.loader.exec_module(pub)
assert pub.digest((R/pub.ROOT_POINTER).read_bytes())==PLAN['root_sha256']
assert not outdir.exists(),'reconcile existing transaction instead'
old=pub.decode_release(pub.regular(packages/(pub.NAME+'.zip')),pub.regular(packages/(pub.NAME+'_manifest.json')),120,pub.PINS[120])
with pub.publication_lock(packages):
    pub.idle(R,None)
    assert set(p.name for p in (packages/pub.NAME).iterdir() if p.is_file())==set(old.members)
    for name,raw in old.members.items():
        expect=PLAN['member_transitions'].get(name,{}).get('from_sha256',pub.digest(raw))
        assert pub.digest(pub.regular(packages/pub.NAME/name))==expect,name
    outdir.mkdir(mode=0o700);pre=outdir/'preimage';pre.mkdir()
    inventory={}
    for name,entry in PLAN['member_transitions'].items():
        target=packages/pub.NAME/name;st=target.stat();raw=target.read_bytes()
        pub.atomic(pre/name,raw,stat.S_IMODE(st.st_mode))
        inventory[name]={'sha256':pub.digest(raw),'uid':st.st_uid,'gid':st.st_gid,'mode':stat.S_IMODE(st.st_mode)}
    pub.atomic(outdir/'preimage-manifest.json',pub.encoded(inventory))
    changed=[]
    try:
        for name in sorted(inventory):
            path=packages/pub.NAME/name;entry=inventory[name]
            assert pub.digest(path.read_bytes())==entry['sha256']
            pub.atomic(path,old.members[name],entry['mode'],temp_dir=outdir)
            os.chown(path,entry['uid'],entry['gid']);changed.append(name)
        actual=pub.current_release(packages,120)
        pub.idle(R,None)
        out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
             'status':'PUBLISHED120_EXTRACTION_RECONCILED','changes':PLAN['member_transitions'],
             'archive_unchanged':pub.digest(actual.archive),'manifest_unchanged':pub.digest(actual.manifest),
             'native_worker_activation':False,'task_write':False,'root_changed':False,
             'preimage':str(pre),'historical_bad_bytes_preserved':True,
             'local_rollback_behavior':PLAN['local_tests'],'independent_acceptance':False}
        pub.atomic(outdir/'receipt.json',pub.encoded(out))
    except BaseException:
        for name in reversed(changed):
            target=packages/pub.NAME/name;entry=inventory[name]
            assert target.read_bytes()==old.members[name]
            pub.atomic(target,(pre/name).read_bytes(),entry['mode'],temp_dir=outdir)
            os.chown(target,entry['uid'],entry['gid'])
        raise
print(json.dumps(out))
'''
out=run(code,90);save('base-source-reconciliation.json',out);print(json.dumps(out))
