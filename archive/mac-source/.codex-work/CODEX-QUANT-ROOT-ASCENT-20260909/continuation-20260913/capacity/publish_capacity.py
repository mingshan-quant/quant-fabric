"""Publish capacity artifacts only; close allocated accounting after all uploads."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

B=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(B.parent.parent/'integrated-20260912'))
from context import SSH,PY
manifest=json.loads((B/'capacity-manifest.json').read_text())
files={Path(x['path']).name:(B/Path(x['path']).name).read_text() for x in manifest['files']}
files['capacity-manifest.json']=(B/'capacity-manifest.json').read_text()
baseline=json.loads((B/'initial-capacity.json').read_text())
detail=json.loads((B/'detail-capacity.json').read_text())
before={'logs_allocated':sum(x['allocated'] for x in detail['logs']),'fixture_allocated':100773888,'branch_allocated':0,'config_allocated':0,'fs_available':baseline['fs_before']['available'],'fs_sample_at':baseline['started_at'],'logs_sample_at':detail['at']}
remote=r'''
import datetime,hashlib,json,os,socket,subprocess,urllib.request
from pathlib import Path
identity={'hostname':socket.gethostname()}
for k in ('instance-id','region-id','eipv4'):
    identity[k]=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read(256).decode().strip()
assert identity=={'hostname':'cloud-hub-01','instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
R=Path('/opt/quant-fabric');B=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/continuation-20260913/capacity'
assert B.resolve()==B and B.is_dir()
files=PAYLOAD
before=BASELINE
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for name,text in files.items():
    assert Path(name).name==name
    p=B/name
    if p.exists():assert p.read_bytes()==text.encode(),'EXISTING_ARTIFACT_MISMATCH '+name
    else:
        with p.open('x') as f:f.write(text);f.flush();os.fsync(f.fileno())
        os.chmod(p,0o600)
manifest=json.loads((B/'capacity-manifest.json').read_text())
for item in manifest['files']:
    assert sha(Path(item['path']))==item['sha256']
config=Path(manifest['external_active_config']['path'])
assert sha(config)==manifest['external_active_config']['sha256']
active=[x for x in manifest['files'] if x['role']=='ACTIVE_RUNTIME_SUPPORT']
assert len(active)==1 and active[0]['path']==str(B/'rotation_guard.py') and active[0]['consumer']==str(config)
assert subprocess.run(['/usr/bin/python3','-B',str(B/'rotation_guard.py')],capture_output=True,timeout=20).returncode==0
receipt=B/'accounting-receipt.json'
with receipt.open('x') as f:f.write('{}\n');f.flush();os.fsync(f.fileno())
os.chmod(receipt,0o600)
assert receipt.stat().st_blocks*512==4096
seen=set();branch=0;entry_count=0
for parent,dirs,names in os.walk(B,followlinks=False):
    for p in [Path(parent)]+[Path(parent)/n for n in names]:
        s=p.lstat();key=(s.st_dev,s.st_ino);entry_count+=1
        if key not in seen:branch+=s.st_blocks*512;seen.add(key)
logs=[]
for name in ('canonical_delivery_registry.log','research_observer.log','fast_fail_precheck.log'):
    for suffix in ('','.1'):
        p=R/'05_logs/cron'/(name+suffix);s=p.stat()
        logs.append({'path':str(p),'allocated':s.st_blocks*512,'apparent':s.st_size,'inode':s.st_ino})
after_logs=sum(x['allocated'] for x in logs)
config_bytes=config.stat().st_blocks*512
state_bytes=Path('/var/lib/logrotate/logrotate.status').stat().st_blocks*512
scope_before=before['fixture_allocated']+before['logs_allocated']
scope_after=branch+config_bytes+after_logs
s=os.statvfs(R)
value={'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','branch':'capacity','at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'manifest_sha256':sha(B/'capacity-manifest.json'),'before':before,'after':{'branch_unique_allocated_including_this_receipt':branch,'branch_entry_count':entry_count,'active_include_allocated':config_bytes,'current_and_first_segments_allocated':after_logs,'deleted_fixture_allocated':0,'fs_available':s.f_bavail*s.f_frsize,'fs_free':s.f_bfree*s.f_frsize},'tracked_scope_before_allocated':scope_before,'tracked_scope_after_allocated':scope_after,'tracked_scope_net_reclaimed_allocated':scope_before-scope_after,'new_branch_and_config_overhead_allocated':branch+config_bytes,'observed_log_allocated_growth_since_baseline':after_logs-before['logs_allocated'],'payload_allocated_reclaimed':100773888,'isolated_action_df_available_delta':100769792,'whole_mount_available_delta_not_exclusive_attribution':s.f_bavail*s.f_frsize-before['fs_available'],'shared_logrotate_state_before_allocated':'UNKNOWN','shared_logrotate_state_current_allocated':state_bytes,'conservative_net_lower_bound_after_deducting_entire_shared_state':scope_before-scope_after-state_bytes,'logs':logs,'accounting_file_allocated_bytes':4096,'not_counted_as_new_reclaim':'Hermes historical 647670755 apparent-byte difference; previous DNF cleanup; same-mount rename','qualifications':'Tracked path baseline spans initial scan and pre-write log sample, not an atomic snapshot. Log growth is fully deducted. Whole-mount delta includes concurrent other-branch/system writes. Parent directory size accounting is verified after receipt serialization. No formal acceptance.'}
raw=(json.dumps(value,indent=2)+'\n').encode();assert len(raw)<4096
with receipt.open('wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
assert receipt.stat().st_blocks*512==4096
seen=set();verify=0
for parent,dirs,names in os.walk(B,followlinks=False):
    for p in [Path(parent)]+[Path(parent)/n for n in names]:
        t=p.lstat();key=(t.st_dev,t.st_ino)
        if key not in seen:verify+=t.st_blocks*512;seen.add(key)
assert verify==branch,'BRANCH_ALLOCATION_DRIFT'
out={'identity':identity,'manifest_sha256':sha(B/'capacity-manifest.json'),'outcome_sha256':sha(B/'capacity-outcome.json'),'delivery_sha256':sha(B/'CAPACITY_DELIVERY.md'),'accounting_sha256':sha(receipt),'accounting':value,'uploaded_manifest_file_count':len(manifest['files']),'hub_readback_all_manifest_hashes_match':True,'shared_index_writes':False,'drive_writes':False,'formal_acceptance':False}
print(json.dumps(out))
'''.replace('BASELINE',repr(before)).replace('PAYLOAD',repr(files))
r=subprocess.run(SSH+[PY+' -B -'],input=remote,text=True,capture_output=True,timeout=60)
assert r.returncode==0,r.stderr
data=json.loads(r.stdout)
with (B/'upload-receipt.json').open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n')
with (B/'accounting-receipt.json').open('x') as f:json.dump(data['accounting'],f,ensure_ascii=False,indent=2);f.write('\n')
print(json.dumps(data,ensure_ascii=False))
