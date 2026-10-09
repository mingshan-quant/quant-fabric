"""Offline exact163 builder. No SSH, publication, ingestion or review signing."""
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
BASE = OUT.parent / 'worker162-candidate'
REPO = OUT.parent.parent / 'r72-research-continuation-20261002/main-docs'
META = '686b1d2ca390468c8def696d9d54223b873f24de'
PAYLOAD = 'deddd3ee2ad741523b83f7d01754f191c19ee4a2'
NS = 'evidence/windows-catalog-chain-r8-20261009'
DEFINITION = '210d3d2bfddc06fe1ecefb541cd20dae066edefdbc3bdadd70020d2ad4b5718a'
CUSTODY = '9118bdb7a24e7554455433cf16d506bd4dab4dc76fe00787bc9596c2f07f5d01'
SOURCE_REVIEW = 'df1fa3adec45759e6655326363f7b8c354d590771b243a6823289422d221be48'
OLD_PINS = {
 'zip':'4b7cafa2ce88d8400d9470461e3efc79ab94b60109414e4d4e6f5cfb2927c421',
 'manifest':'d0e90e2ee690dd259f1c34484f010af90dacbb7bd6610be58dd67e85af2a9f6c',
 'publisher':'679a772e2a5375fc3fd1e23d2cd33ad385578e56029313e822ae59697e3a0010',
 'private':'93363c3fd4ecc03695938a71a709698d5010640a9bf32efcefe67377a35fe8ca',
 'runner':'22aff8441fb64afb145a9d5cb9118e9119d5c73c47eecbbc7d6e53e0e253b447'}
sha = lambda raw: hashlib.sha256(raw).hexdigest()
def enc(value): return (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode()
def save(name, raw):
    p=OUT/name
    p.parent.mkdir(parents=True,exist_ok=True)
    assert p.parent.resolve()==p.parent
    if p.exists():
        assert stat.S_ISREG(p.lstat().st_mode) and p.stat().st_nlink==1
        assert p.read_bytes()==raw, ('existing_different_bytes',name)
    else:
        with p.open('xb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
def once(raw, old, new):
    assert raw.count(old)==1, ('literal_count',old,raw.count(old))
    return raw.replace(old,new)
def rewrite(raw, mapping):
    pat=re.compile(b'|'.join(re.escape(k) for k in sorted(mapping,key=len,reverse=True)))
    return pat.sub(lambda m:mapping[m[0]],raw)
def generation(raw):
    parts=re.split(rb'([0-9a-f]{40,64})',raw)
    for i in range(0,len(parts),2):
        parts[i]=re.sub(rb'(?<![0-9])(?:009|162)(?![0-9])',lambda m:{b'009':b'010',b'162':b'163'}[m[0]],parts[i])
        parts[i]=parts[i].replace(b'preflight-20261009-v9',b'preflight-20261009-v10')
    return b''.join(parts)
def diff(name, before, after):
    save('diff/'+name+'.diff',''.join(difflib.unified_diff(before.decode().splitlines(True),after.decode().splitlines(True),fromfile='162/'+name,tofile='163/'+name)).encode())
def git(ref, name): return subprocess.check_output(['git','-C',str(REPO),'show',ref+':'+NS+'/'+name])
def main():
    assert not (OUT/'build.json').exists(), 'build_already_exists'
    definition=git(META,'delivery-definition.json'); assert sha(definition)==DEFINITION
    d=json.loads(definition)
    assert d['commit']==PAYLOAD and d['namespace']==NS and d['repository_id']==1400728485
    assert subprocess.check_output(['git','-C',str(REPO),'rev-parse',PAYLOAD+'^{tree}']).decode().strip()==d['tree']
    cloud={}; entries=[]
    for e in d['files']:
        assert e['path'].startswith(NS+'/')
        name=e['path'][len(NS)+1:]; path=PurePosixPath(name)
        assert name not in cloud and not path.is_absolute() and '..' not in path.parts and '\\' not in name
        raw=git(PAYLOAD,name)
        assert raw==git(META,name) and len(raw)==e['size_bytes'] and sha(raw)==e['sha256']
        blob=subprocess.check_output(['git','-C',str(REPO),'rev-parse',PAYLOAD+':'+e['path']]).decode().strip()
        assert blob==e['git_blob']
        cloud[name]=raw; entries.append(dict(e))
        save('payload/'+name,raw)
    assert len(cloud)==d['total_files']==25 and sum(map(len,cloud.values()))==d['total_bytes']==213507
    save('metadata/delivery-definition.json',definition)
    save('metadata/REMOTE_READBACK.json',git(META,'REMOTE_READBACK.json'))
    sr_path=OUT.parent/'worker163-independent-review/source/RESULTS.json'
    sr_raw=sr_path.read_bytes(); assert sha(sr_raw)==SOURCE_REVIEW
    sr=json.loads(sr_raw)
    assert sr['source_scope_qualified'] is True and sr['blocking_findings']==[]
    assert sr['manifest_sha256']==DEFINITION and sr['source_sha256']==CUSTODY and sr['payload_commit']==PAYLOAD
    assert sr['reviewer_thread_id']!='01a11dea-f0ee-7b30-b370-23d916676a2e'
    save('SOURCE_REVIEW_REFERENCE.json',enc({'path_relative_to_run':str(sr_path.relative_to(OUT.parent)), 'sha256':SOURCE_REVIEW,
         'review_sha256':sr['review_sha256'],'verdict':sr['verdict'],'package_qualification':False,'invocation_qualification':False}))
    oz=(BASE/'local-worker-client_windows_v1.1.23.162.zip').read_bytes()
    om=(BASE/'local-worker-client_windows_v1.1.23.162_manifest.json').read_bytes()
    op=(BASE/'publish_worker162.py').read_bytes()
    assert (sha(oz),sha(om),sha(op))==(OLD_PINS['zip'],OLD_PINS['manifest'],OLD_PINS['publisher'])
    original=json.loads(om)
    with zipfile.ZipFile(io.BytesIO(oz)) as z:
        infos=z.infolist(); old={i.filename:z.read(i.filename) for i in infos}
    assert len(infos)==len(old)==len(original['files'])==72
    assert len({n.casefold() for n in old})==72
    for i in infos:
        p=PurePosixPath(i.filename)
        assert not p.is_absolute() and '..' not in p.parts and '\\' not in i.filename and not stat.S_ISLNK(i.external_attr>>16)
    for e in original['files']: assert len(old[e['path']])==e['size_bytes'] and sha(old[e['path']])==e['sha256']
    for name in ('qf_harness_maintenance.py','qf_process_scope.py','qf_worker_lifecycle.py'):
        assert old[name]==cloud['runtime/worker/'+name]
    assert sha(old['qf_windows_private_maintenance.py'])==OLD_PINS['private']
    historical=cloud['runtime/worker/qf_windows_private_maintenance.py']
    assert sha(historical)=='5ce13cccc5a98d88f3cd4f8ee753894d0d44bfc3d8699649957b442f957083b8'
    assert once(once(old['qf_windows_private_maintenance.py'],b'preflight-20261009-v9',b'preflight-20261009-v3'),b'private-preflight-009',b'private-preflight-003')==historical
    files=dict(old)
    files['qf_system_executable_custody.py']=cloud['runtime/worker/qf_system_executable_custody.py']
    assert sha(files['qf_system_executable_custody.py'])==CUSTODY
    files['local_worker_client.py']=once(once(old['local_worker_client.py'],b'VERSION = "1.1.23.162"',b'VERSION = "1.1.23.163"'),b'preflight-20261009-v9',b'preflight-20261009-v10')
    files['qf_windows_private_maintenance.py']=once(once(old['qf_windows_private_maintenance.py'],b'preflight-20261009-v9',b'preflight-20261009-v10'),b'private-preflight-009',b'private-preflight-010')
    changed=sorted(n for n in files if old[n]!=files[n])
    assert changed==['local_worker_client.py','qf_system_executable_custody.py','qf_windows_private_maintenance.py']
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for i in infos: z.writestr(copy.copy(i),files[i.filename])
    package=buf.getvalue(); m=copy.deepcopy(original)
    m.update(worker_version='V1.1.23.163',current_worker_version='V1.1.23.163',generated_at=datetime.now(timezone.utc).isoformat(),
      package_hash=sha(package),zip_sha256=sha(package),package_size_bytes=len(package),source_hash=sha(files['local_worker_client.py']),
      download_url=original['download_url'].replace('1.1.23.162.zip','1.1.23.163.zip'),
      files=[{'path':n,'sha256':sha(raw),'size_bytes':len(raw)} for n,raw in sorted(files.items())])
    assert m['windows_private_maintenance']['task_id'].endswith('-009') and m['windows_private_maintenance']['contract'].endswith('-v9')
    m['windows_private_maintenance']['task_id']=m['windows_private_maintenance']['task_id'][:-3]+'010'
    m['windows_private_maintenance']['contract']=m['windows_private_maintenance']['contract'][:-1]+'10'
    assert m['factory_maintenance_snapshot']==original['factory_maintenance_snapshot']
    mr=enc(m)
    constants={n.targets[0].id:n.value.value for n in ast.parse(op).body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and isinstance(n.value,ast.Constant)}
    values={'NEW_ZIP':sha(package),'NEW_MANIFEST':sha(mr),'NEW_SOURCE':m['source_hash'],
            'OLD_ZIP':OLD_PINS['zip'],'OLD_MANIFEST':OLD_PINS['manifest'],'OLD_SOURCE':original['source_hash']}
    mapping={(k+' = "'+constants[k]+'"').encode():(k+' = "'+v+'"').encode() for k,v in values.items()}
    mapping.update({b'read-only162':b'read-only163',b'1.1.23.162.zip':b'1.1.23.163.zip',b'1.1.23.162_manifest':b'1.1.23.163_manifest',
      b'1.1.23.161"':b'1.1.23.162"',b'idle161':b'idle162',b'worker161-preimage':b'worker162-preimage',b'qf162-r1-next':b'qf163-r1-next',
      b'fixed_zero_model_readonly_private009_exact_catroot_cryptsvc_writer_only_snapshot003_and003_to008_preserved_no_redispatch':b'fixed_zero_model_readonly_private010_native_selected_three_object_catalog_chain_snapshot003_and003_to009_preserved_no_redispatch'})
    counts={k.decode():op.count(k) for k in mapping}; assert all(counts.values())
    pub=rewrite(op,mapping)
    assert not any(x in pub for x in (b'1.1.23.161',b'idle161',b'worker161',b'qf162-r1-next',b'private009'))
    task=m['windows_private_maintenance']['task_id']; contract=m['windows_private_maintenance']['contract']
    pr=enc({'task_id':task,'task_type':'worker_system_observability','target_node':'local-01','priority':30,'require_worker_version':'1.1.23.163',
      'params':{'maintenance_contract':contract,'read_only':True,'no_model_call':True,'research_only':True,'trading_forbidden':True,'live_forbidden':True,'deploy_forbidden':True}})
    build={'schema':'qf_worker163_candidate_v1','phase':'BUILT_NOT_PACKAGE_REVIEWED_NOT_PUBLISHED',
      'builder_thread_id':'01a11dea-f0ee-7b30-b370-23d916676a2e',
      'package_sha256':sha(package),'manifest_sha256':sha(mr),'publisher_sha256':sha(pub),'source_hash':m['source_hash'],
      'baseline_package_sha256':OLD_PINS['zip'],'baseline_manifest_sha256':OLD_PINS['manifest'],'baseline_publisher_sha256':OLD_PINS['publisher'],
      'cloud_metadata_commit':META,'cloud_payload_commit':PAYLOAD,'cloud_definition_sha256':DEFINITION,
      'source_review_sha256':SOURCE_REVIEW,'source_pins':{n:sha(files[n]) for n in changed+['qf_factory_maintenance_snapshot.py']},
      'files':72,'changed':changed,'preserved_files':69,'payload':{'filename':task+'.json','sha256':sha(pr)},
      'cloud_private_helper_not_deployed':True,'actual_private162_sha256':OLD_PINS['private'],
      'cloud_historical_private_sha256':sha(historical),'publisher_owner':'Main','native_qualification':False,
      'publication_executed':False,'task_dispatches':0,'model_calls':0,'new_fees':0,'research_grant':False}
    for name,raw in [('local-worker-client_windows_v1.1.23.163.zip',package),('local-worker-client_windows_v1.1.23.163_manifest.json',mr),
                     ('publish_worker163.py',pub),(task+'.json',pr),('build.json',enc(build))]: save(name,raw)
    for n in changed+['qf_factory_maintenance_snapshot.py','qf_worker_lifecycle.py','qf_harness_maintenance.py','qf_process_scope.py','deepseek_harness_canary.py']:
        save('runtime/worker/'+n,files[n])
    os.chmod(OUT/'runtime/worker/local_worker_client.py',0o755)
    for n in changed: diff(n,old[n],files[n])
    diff('publisher',op,pub)
    save('PUBLISHER_ADAPTATION.json',enc({'source_sha256':sha(op),'target_sha256':sha(pub),'matched_literal_counts':counts}))
    save('MEMBER_DELTA.json',enc({'unchanged':[e for e in original['files'] if e['path'] not in changed],
      'changed':[{'path':n,'before_sha256':sha(old[n]),'after_sha256':sha(files[n]),'before_bytes':len(old[n]),'after_bytes':len(files[n])} for n in changed],
      'zip_attributes_preserved':True,'client_mode_octal':oct(next(i.external_attr>>16 for i in infos if i.filename=='local_worker_client.py'))}))
    # Protect full digests and dates; explicit generation identifiers alone advance.
    source_map=[]
    for oldname,newname in [('maintenance009_common.py','maintenance010_common.py'),('pool009.py','pool010.py'),
      ('collect_maintenance009_r2.py','collect_maintenance010_r2.py'),('caller-r2/run_maintenance009.py','caller-r2/run_maintenance010.py')]:
        raw=(BASE/oldname).read_bytes()
        if oldname.startswith('caller-r2/'): assert sha(raw)==OLD_PINS['runner']
        updated=generation(raw)
        if oldname=='maintenance009_common.py':
            vals={'INPUT_SHA':sha(pr),'PACKAGE_SHA':sha(package),'MANIFEST_SHA':sha(mr),'SOURCE_SHA':m['source_hash'],'PUBLISHER_SHA':sha(pub)}
            for key,value in vals.items():
                pattern=rb"(?m)^"+key.encode()+rb" = '[0-9a-f]{64}'$"
                updated,count=re.subn(pattern,(key+" = '"+value+"'").encode(),updated); assert count==1
        save(newname,updated); diff(newname.replace('/','__'),raw,updated)
        source_map.append({'source':'../worker162-candidate/'+oldname,'source_sha256':sha(raw),'target':newname,'target_sha256':sha(updated)})
    save('CALLER_ADAPTATION.json',enc({'sources':source_map,'delta':'generation/task/contract and exact pins only; 009 caller-r2 control flow preserved',
      'guard_scope':'Main sole issuer/shared invocation lock; not global atomic dedup; UNKNOWN no redispatch; purepool before intent; raw dryrun stdout/stderr revalidation',
      'old_failures_preserved':True,'collector_raw_budget':'16 reports / 4MiB reserved before read; read(size), no limit+1 probe'}))
    capture=BASE/'NATIVE009-6696-6703.json'; assert sha(capture.read_bytes())=='79b9a0a7051912f2a0d1f35654022c66cbc8aaacb7afa7658c4624561d85e370'
    save('PREDECESSOR009_TO010.json',enc({'task_id':task,'contract':contract,'input_sha256':sha(pr),
      'predecessor_task':task[:-3]+'009','capture':'../worker162-candidate/'+capture.name,'capture_sha256':sha(capture.read_bytes()),
      'claim_commit':6699,'terminal_commit':6701,'terminal':'failed','first_cause':'system_executable_untrusted_write_acl',
      'failed_scope':'CatRoot fixed GUID subsystem directory','hypothesis':'Native selected three-object catalog chain with exact account/identity binding',
      'replay_008_or_009':False,'reuse_claim':False,'new_fees':0,'research_grant':False,'Main_only_issuer':True}))
    save('FINAL_SOURCE_BINDING.json',enc({'metadata_commit':META,'payload_commit':PAYLOAD,'definition_sha256':DEFINITION,
      'files':entries,'total_files':25,'total_bytes':213507,'metadata_files':2,'source_review_sha256':SOURCE_REVIEW,
      'earlier_observation_retained':'PAYLOAD_OBSERVATION.json recorded state before final metadata receipt',
      'first_two_fixture_failures_retained':True,'payload_and_metadata_content_equal':True}))
    save('RECOVERY_INDEX.json',enc({'baseline':'../worker162-candidate','version':'1.1.23.162','pins':OLD_PINS,
      'restore_policy':'Main only; preserve active/new data. Use original publication journal and exact preimage CAS; no automatic rollback or replay.',
      'production_not_touched':True,'old_native009_terminal_preserved':True}))
    print(json.dumps(build))

if __name__=='__main__':main()
