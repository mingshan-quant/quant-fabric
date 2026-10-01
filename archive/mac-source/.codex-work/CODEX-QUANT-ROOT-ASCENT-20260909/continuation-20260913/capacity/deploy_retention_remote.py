"""CAS install one include, restore its absent preimage, then preserve-byte rotation."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import stat
import subprocess
import urllib.request

signal.alarm(50)
R=Path('/opt/quant-fabric')
B=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/continuation-20260913/capacity'
CONFIG=Path('/etc/logrotate.d/quant-fabric-integrated-diagnostics')
LOGS=R/'05_logs/cron'
NAMES=('canonical_delivery_registry.log','research_observer.log','fast_fail_precheck.log')
EXPECTED_CONFIG='b68c2a032809180bf8054d740dc594f47c176849777e34b645632eed21f4aa0e'
EXPECTED_GUARD='a19cb95f47de862ef0a53634d2e0491f96eb94402d79bcc6e8cd08e57d13f8ea'
identity={'hostname':socket.gethostname()}
for k in ('instance-id','region-id','eipv4'):
    identity[k]=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read(256).decode().strip()
assert identity=={'hostname':'cloud-hub-01','instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
assert B.resolve()==B and not (B/'retention-deployment.json').exists()
tests=json.loads((B/'retention-tests.json').read_text())
assert tests['check_count']==11 and tests['production_mutations']==0
content=(B/CONFIG.name).read_bytes()
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert hashlib.sha256(content).hexdigest()==EXPECTED_CONFIG
assert sha(B/'rotation_guard.py')==EXPECTED_GUARD
assert not CONFIG.exists() and not CONFIG.is_symlink()
assert sha(Path('/etc/logrotate.conf'))=='e4d30dfabb2eaaea38d11fedf83e7994982d781cc7f59382e7b485b83bb352d8'
assert sha(Path('/etc/cron.daily/logrotate'))=='a2b9806ef76e901d9d19173acc13cbead3ce816d726f2736b34f4381f4d28106'

def save(name,value):
    with (B/name).open('x') as f:json.dump(value,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())

def prefix_sha(p,size):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while size:
            b=f.read(min(size,1024**2));assert b
            h.update(b);size-=len(b)
    return h.hexdigest()

def metadata(p):
    s=p.lstat()
    assert stat.S_ISREG(s.st_mode) and s.st_nlink==1
    return {'path':str(p),'inode':s.st_ino,'dev':s.st_dev,'size':s.st_size,'allocated':s.st_blocks*512,'mode':stat.S_IMODE(s.st_mode),'prefix_sha256':prefix_sha(p,s.st_size)}

before=[]
for name in NAMES:
    assert not list(LOGS.glob(name+'.[0-9]*')),'EXISTING_ROTATION_REVIEW_REQUIRED'
    before.append(metadata(LOGS/name))
assert not [p for p in Path('/proc').glob('[0-9]*/comm') if p.read_text().strip()=='logrotate']
pre={'identity':identity,'config_preimage':'ABSENT','new_config_sha256':EXPECTED_CONFIG,'guard_sha256':EXPECTED_GUARD,'logs':before,'tests_sha256':sha(B/'retention-tests.json'),'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'state_rollback':'Do not restore global logrotate status; preserve unrelated later rotations'}
save('retention-preimage.json',pre)

def install():
    with CONFIG.open('xb') as f:f.write(content);f.flush();os.fsync(f.fileno())
    os.chmod(CONFIG,0o644)

install()
assert sha(CONFIG)==EXPECTED_CONFIG
CONFIG.unlink()
assert not CONFIG.exists()
save('retention-config-restore.json',{'actual_new_include_removed_after_CAS':True,'absent_preimage_restored':True,'no_log_or_service_changes':True,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()})
install()
dry=subprocess.run(['/usr/sbin/logrotate','-d','/etc/logrotate.conf'],capture_output=True,text=True,timeout=20)
save('retention-production-dryrun.json',{'rc':dry.returncode,'stdout':dry.stdout,'stderr':dry.stderr})
if dry.returncode or not all(str(LOGS/name) in dry.stderr for name in NAMES):
    assert sha(CONFIG)==EXPECTED_CONFIG
    CONFIG.unlink()
    raise RuntimeError('FULL_INCLUDE_DRYRUN_FAILED_CONFIG_REMOVED')
save('retention-initialize-intent.json',{'mode':'ONE_INITIAL_RENAME_ONLY_NO_COPYTRUNCATE_NO_OLD_SEGMENTS_EXIST','config_sha256':EXPECTED_CONFIG,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()})
rotation=subprocess.run(['/usr/sbin/logrotate','-v','-f',str(CONFIG)],capture_output=True,text=True,timeout=20)
save('retention-initialize-command.json',{'rc':rotation.returncode,'stdout':rotation.stdout,'stderr':rotation.stderr})
assert rotation.returncode==0,rotation.stderr
after=[]
for old in before:
    p=Path(old['path']);segment=p.with_name(p.name+'.1')
    s=metadata(segment);live=metadata(p)
    assert s['inode']==old['inode'] and s['dev']==old['dev'] and s['size']>=old['size']
    assert prefix_sha(segment,old['size'])==old['prefix_sha256']
    assert live['inode']!=old['inode']
    after.append({'segment':s,'live':live,'before_prefix_equal':True,'preserved_old_inode':True})
status=Path('/var/lib/logrotate/logrotate.status')
result={'status':'SCOPED_RENAME_RETENTION_INSTALLED_AND_INITIALIZED','identity':identity,'config':str(CONFIG),'config_sha256':sha(CONFIG),'guard_sha256':sha(B/'rotation_guard.py'),'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'logs':after,'test_count':11,'production_config_restore_exercised':True,'state_entries':[l for l in status.read_text().splitlines() if any(str(LOGS/name) in l for name in NAMES)],'existing_scheduler':'crond -> anacron cron.daily -> /etc/cron.daily/logrotate -> /etc/logrotate.conf include','canonical_jsonl_selected':False,'no_truncation':True,'no_service_restart':True,'historical_archives_selected':False,'formal_acceptance':False,'next_natural_write_readback':'PENDING'}
save('retention-deployment.json',result)
print(json.dumps(result))
