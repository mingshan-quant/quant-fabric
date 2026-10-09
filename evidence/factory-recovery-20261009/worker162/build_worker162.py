"""Exact local162 build. No publication, SSH, ingestion or reviewer signature."""
import ast
import copy
from datetime import datetime, timezone
import difflib
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import zipfile

OUT = Path(__file__).resolve().parent
BASE = OUT.parent / 'worker161-candidate'
REPO = OUT.parent.parent / 'r72-research-continuation-20261002/main-docs'
REF = '82455e415b75dcf80c86e4a3dda5fdbf0f87fea7'
PAYLOAD = '9b5e573867a98059056daa336943650c3f998ad0'
NS = 'evidence/windows-cryptsvc-catroot-r7-20261009'
DEFINITION_SHA = 'fc377dc7063b918baa710d2ea51d08636b1a12418b195638653c893c0bfa2f8f'
OLD_ZIP = '473f0f7e1ee3248a996969c773cefc17ee1817ff238c082e7829c760b3e19da3'
OLD_MANIFEST = 'd96f1a8e309820cc04040bc6c324f0988d01812cae216d57aeb9aa1d178d8308'
OLD_PUBLISHER = '21413bb7e3c1ab7ff03378412003e427191d3ca3fc1f13e509949ed6267b8869'
HELPER_SHA = '652b47eb11873eecab7bd10cb8578b6f7682b79045e3346ca79be6a0f7e85951'
PRIVATE161 = 'ad4bc7d845ed06d65d5b7824c901c0e917fa386b985a3b5e9891ac24a846f094'
PRIVATE_CLOUD = '5ce13cccc5a98d88f3cd4f8ee753894d0d44bfc3d8699649957b442f957083b8'
CAPTURE008 = 'a8662da9f563ad08092a78da7f6d6e263c6d619cf942599e5b1f587fd9670ce2'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
def enc(value): return (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode()
def save(name, raw):
    p = OUT/name
    p.parent.mkdir(parents=True, exist_ok=True)
    assert p.parent.resolve() == p.parent
    if p.exists():
        s=p.lstat(); assert stat.S_ISREG(s.st_mode) and s.st_nlink==1
        assert p.read_bytes()==raw, ('partial_identity_mismatch',name)
    else:
        with p.open('xb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
def once(raw, old, new):
    assert raw.count(old)==1, ('literal_count_mismatch',old)
    return raw.replace(old,new)
def delta(old,new):
    nodes=lambda raw:{n.name:n for n in ast.parse(raw).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
    an,bn=nodes(old),nodes(new)
    assert set(bn)-set(an)=={'_catalog_root_scope'} and not set(an)-set(bn)
    changed=[n for n in an if ast.dump(an[n])!=ast.dump(bn[n])]
    assert set(changed)=={'validate_acl','Native','PowerShellCustody'}
    def constants(raw):
        return {n.targets[0].id:ast.dump(n.value) for n in ast.parse(raw).body
                if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)}
    ac,bc=constants(old),constants(new)
    assert set(bc)-set(ac)=={'CRYPTSVC_SID'}
    assert all(bc[n]==v for n,v in ac.items())
    method_delta={}
    for cls in ('Native','PowerShellCustody'):
        a={n.name:ast.dump(n) for n in an[cls].body if isinstance(n,ast.FunctionDef)}
        b={n.name:ast.dump(n) for n in bn[cls].body if isinstance(n,ast.FunctionDef)}
        method_delta[cls]={'added':sorted(set(b)-set(a)), 'changed':sorted(n for n in a if a[n]!=b[n])}
    assert method_delta=={'Native':{'added':['_cryptsvc_account'],'changed':['acl']},
                          'PowerShellCustody':{'added':[],'changed':['_read_acl']}}
    return {'added_functions':['_catalog_root_scope'],'changed':changed,'methods':method_delta,
            'global_trusted_and_write_mask_unchanged':True,
            'policy_delta':'Fixed CatRoot held directory CryptSvc effective writer only, bounded native account mapping required; no owner/file/general writer exception'}

def main():
    assert not (OUT/'build.json').exists(), 'fixed_build_already_exists'
    def blob(name):return subprocess.check_output(['git','-C',str(REPO),'show',REF+':'+NS+'/'+name])
    definition=blob('delivery-definition.json'); assert sha(definition)==DEFINITION_SHA
    cm=json.loads(definition)
    assert cm['commit']==PAYLOAD and cm['namespace']==NS and cm['repository_id']==1400728485
    cloud={}
    for e in cm['files']:
        assert e['path'].startswith(NS+'/'); n=e['path'][len(NS)+1:]
        p=PurePosixPath(n); assert not p.is_absolute() and '..' not in p.parts
        raw=blob(n); assert len(raw)==e['size_bytes'] and sha(raw)==e['sha256']
        cloud[n]=raw
    assert len(cloud)==cm['total_files']==16 and sum(map(len,cloud.values()))==cm['total_bytes']==185837
    oz=(BASE/'local-worker-client_windows_v1.1.23.161.zip').read_bytes()
    om=(BASE/'local-worker-client_windows_v1.1.23.161_manifest.json').read_bytes()
    op=(BASE/'publish_worker161.py').read_bytes()
    assert (sha(oz),sha(om),sha(op))==(OLD_ZIP,OLD_MANIFEST,OLD_PUBLISHER)
    prior=(OUT.parent/'worker161-repo-delivery/dryrun008-recovery-r2/NATIVE008-R2-6681-6685.json').read_bytes(); assert sha(prior)==CAPTURE008
    original=json.loads(om)
    with zipfile.ZipFile(io.BytesIO(oz)) as z:
        infos=z.infolist(); old={i.filename:z.read(i.filename) for i in infos}
    assert len(old)==len(infos)==len(original['files'])==72
    for i in infos:
        p=PurePosixPath(i.filename)
        assert not p.is_absolute() and '..' not in p.parts and '\\' not in i.filename and not stat.S_ISLNK(i.external_attr>>16)
    for e in original['files']:
        assert len(old[e['path']])==e['size_bytes'] and sha(old[e['path']])==e['sha256']
    assert len({n.casefold() for n in old})==72
    for n in ['qf_harness_maintenance.py','qf_process_scope.py','qf_worker_lifecycle.py']:
        assert old[n]==cloud['runtime/worker/'+n], ('dependency_mismatch_stop_for_main',n)
    assert sha(old['qf_windows_private_maintenance.py'])==PRIVATE161
    assert sha(cloud['runtime/worker/qf_windows_private_maintenance.py'])==PRIVATE_CLOUD
    projected=once(once(old['qf_windows_private_maintenance.py'],b'preflight-20261009-v8',b'preflight-20261009-v3'),b'private-preflight-008',b'private-preflight-003')
    assert projected==cloud['runtime/worker/qf_windows_private_maintenance.py'], 'cloud_historical_helper_unexpected_delta'
    helper=cloud['runtime/worker/qf_system_executable_custody.py']; assert sha(helper)==HELPER_SHA
    helper_delta=delta(old['qf_system_executable_custody.py'],helper)
    files=dict(old)
    files['local_worker_client.py']=once(once(old['local_worker_client.py'],b'VERSION = "1.1.23.161"',b'VERSION = "1.1.23.162"'),b'preflight-20261009-v8',b'preflight-20261009-v9')
    files['qf_windows_private_maintenance.py']=once(once(old['qf_windows_private_maintenance.py'],b'preflight-20261009-v8',b'preflight-20261009-v9'),b'private-preflight-008',b'private-preflight-009')
    files['qf_system_executable_custody.py']=helper
    changed=sorted(n for n in files if files[n]!=old[n])
    assert changed==['local_worker_client.py','qf_system_executable_custody.py','qf_windows_private_maintenance.py']
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for i in infos:z.writestr(copy.copy(i),files[i.filename])
    package=buf.getvalue(); m=copy.deepcopy(original)
    m.update(worker_version='V1.1.23.162',current_worker_version='V1.1.23.162',generated_at=datetime.now(timezone.utc).isoformat(),
             package_hash=sha(package),zip_sha256=sha(package),package_size_bytes=len(package),source_hash=sha(files['local_worker_client.py']),
             download_url=original['download_url'].replace('1.1.23.161.zip','1.1.23.162.zip'),
             files=[{'path':n,'sha256':sha(raw),'size_bytes':len(raw)} for n,raw in sorted(files.items())])
    assert m['windows_private_maintenance']['task_id'].endswith('-008') and m['windows_private_maintenance']['contract'].endswith('-v8')
    m['windows_private_maintenance']['task_id']=m['windows_private_maintenance']['task_id'][:-3]+'009'
    m['windows_private_maintenance']['contract']=m['windows_private_maintenance']['contract'][:-1]+'9'
    assert m['factory_maintenance_snapshot']==original['factory_maintenance_snapshot']
    mr=enc(m)
    assignments={n.targets[0].id:n.value.value for n in ast.parse(op).body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and isinstance(n.value,ast.Constant)}
    values={'NEW_ZIP':sha(package),'NEW_MANIFEST':sha(mr),'NEW_SOURCE':sha(files['local_worker_client.py']),
            'OLD_ZIP':OLD_ZIP,'OLD_MANIFEST':OLD_MANIFEST,'OLD_SOURCE':original['source_hash']}
    replacements={(k+' = "'+assignments[k]+'"').encode():(k+' = "'+v+'"').encode() for k,v in values.items()}
    replacements.update({b'read-only161':b'read-only162',b'1.1.23.161.zip':b'1.1.23.162.zip',b'1.1.23.161_manifest':b'1.1.23.162_manifest',
      b'1.1.23.160"':b'1.1.23.161"',b'idle160':b'idle161',b'worker160-preimage':b'worker161-preimage',b'qf161-r1-next':b'qf162-r1-next',
      b'fixed_zero_model_readonly_private008_held_acl_diagnostic_only_snapshot003_and003_to007_preserved_no_redispatch':b'fixed_zero_model_readonly_private009_exact_catroot_cryptsvc_writer_only_snapshot003_and003_to008_preserved_no_redispatch'})
    counts={k.decode():op.count(k) for k in replacements}; assert all(counts.values()), 'publisher_literal_mismatch_stop_for_main'
    pattern=re.compile(b'|'.join(re.escape(k) for k in sorted(replacements,key=len,reverse=True)))
    pub=pattern.sub(lambda match:replacements[match[0]],op)
    assert not any(s in pub for s in (b'1.1.23.160',b'worker160',b'idle160',b'qf161-r1-next',b'private008'))
    task=m['windows_private_maintenance']['task_id']; contract=m['windows_private_maintenance']['contract']
    pr=enc({'task_id':task,'task_type':'worker_system_observability','target_node':'local-01','priority':30,'require_worker_version':'1.1.23.162',
            'params':{'maintenance_contract':contract,'read_only':True,'no_model_call':True,'research_only':True,'trading_forbidden':True,'live_forbidden':True,'deploy_forbidden':True}})
    save('cloud/delivery-definition.json',definition)
    for n,raw in cloud.items():save('cloud/'+n,raw)
    for n in ['local_worker_client.py','qf_system_executable_custody.py','qf_windows_private_maintenance.py','qf_factory_maintenance_snapshot.py',
              'qf_worker_lifecycle.py','qf_harness_maintenance.py','qf_process_scope.py','deepseek_harness_canary.py']:
        save('runtime/worker/'+n,files[n])
    record={'schema':'qf_worker162_candidate_v1','phase':'BUILT_NOT_REVIEWED_NOT_PUBLISHED','builder_thread_id':os.environ.get('CODEX_THREAD_ID'),
      'package_sha256':sha(package),'manifest_sha256':sha(mr),'publisher_sha256':sha(pub),'source_hash':sha(files['local_worker_client.py']),
      'baseline_package_sha256':OLD_ZIP,'baseline_manifest_sha256':OLD_MANIFEST,'baseline_publisher_sha256':OLD_PUBLISHER,
      'cloud_metadata_commit':REF,'cloud_payload_commit':PAYLOAD,'cloud_definition_sha256':DEFINITION_SHA,
      'source_pins':{n:sha(files[n]) for n in changed+['qf_factory_maintenance_snapshot.py']},'files':72,'changed':changed,'preserved_files':69,
      'payload':{'filename':task+'.json','sha256':sha(pr)},'helper_delta':helper_delta,
      'cloud_private_helper_not_deployed':True,'actual_private161_sha256':PRIVATE161,'cloud_historical_private_sha256':PRIVATE_CLOUD,
      'predecessor_capture_sha256':CAPTURE008,'source_independent_review':'Ampere in progress per Main; no signed outcome asserted',
      'publisher_owner':'Main','native_qualification':False,'publication_executed':False,'task_dispatches':0,'model_calls':0,'new_fees':0,'research_grant':False}
    for n,raw in [('local-worker-client_windows_v1.1.23.162.zip',package),('local-worker-client_windows_v1.1.23.162_manifest.json',mr),
                  ('publish_worker162.py',pub),(task+'.json',pr),('build.json',enc(record))]:save(n,raw)
    predecessor={'new_task_id':task,'new_contract':contract,'new_input_sha256':sha(pr),'reason':'Validate narrowly scoped CryptSvc writer binding on exact held CatRoot; all other custody gates remain',
      'predecessor_task_id':task[:-3]+'008','predecessor_capture':'../worker161-repo-delivery/dryrun008-recovery-r2/NATIVE008-R2-6681-6685.json','predecessor_capture_sha256':CAPTURE008,
      'predecessor_ingest_commit':6681,'predecessor_capture_max_commit':6685,'predecessor_terminal':'failed',
      'predecessor_first_cause':'system_executable_untrusted_write_acl','tilde_gate_passed':True,'reuse_claim':False,'replay_predecessor':False,
      'research_grant':False,'new_fees':0,'qualification_gate':'Main must obtain exact independent package and009 technical qualification before publication/ingestion; original native custody gates precede all queries'}
    save('PREDECESSOR008_TO009.json',enc(predecessor))
    save('PUBLISHER_ADAPTATION.json',enc({'source_sha256':OLD_PUBLISHER,'target_sha256':sha(pub),'matched_literal_counts':counts}))
    for n in changed:save('diff/'+n+'.diff',''.join(difflib.unified_diff(old[n].decode().splitlines(True),files[n].decode().splitlines(True),fromfile='161/'+n,tofile='162/'+n)).encode())
    save('diff/publisher.diff',''.join(difflib.unified_diff(op.decode().splitlines(True),pub.decode().splitlines(True),fromfile='161/publisher',tofile='162/publisher')).encode())
    print(json.dumps(record))

if __name__=='__main__':main()
