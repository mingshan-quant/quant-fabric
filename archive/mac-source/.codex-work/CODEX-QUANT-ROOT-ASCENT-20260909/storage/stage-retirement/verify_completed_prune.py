"""Read-only reverse scan and exact retained evidence-footprint measurement."""
import gzip
import hashlib
import json
from pathlib import Path
import subprocess

here=Path(__file__).resolve().parent
env=json.loads((here/'completion-20260909T094945Z-durable.json').read_bytes());r=env['result']
capsule=json.loads(gzip.decompress((here/'completion-20260909T094945Z-predelete-inventory.json.gz').read_bytes()))
kept={row['relative']:row for row in capsule['audit']['rows'] if row['relative'] in r['keep_files']}
source=r'''
import hashlib,json,os,socket,urllib.request
from pathlib import Path
ident={'host':socket.gethostname()}
for key in ('region-id','instance-id','eipv4'):
    with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+key,timeout=3) as f:ident[key]=f.read(256).decode().strip()
assert ident==RESULT['identity']
stage=Path(RESULT['stage']);expected=set(RESULT['retained_closure'])
paths=[stage]+list(stage.rglob('*'))
assert {str(p.relative_to(stage)) for p in paths}==expected
for relative,row in KEPT.items():
    p=stage/relative;s=p.lstat()
    assert not p.is_symlink() and hashlib.sha256(p.read_bytes()).hexdigest()==row['stage_sha256']
    assert s.st_ino==row['stage']['ino'] and s.st_mtime_ns==row['stage']['mtime_ns']
assert not (stage/'venv').exists()
assert Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()==Path(RESULT['retained_final'])
assert Path(RESULT['retained_old']).is_dir()
hits=[];unknowns=[];processes=0
for proc in Path('/proc').glob('[0-9]*'):
    processes+=1
    try:
        for field in ('cmdline','environ','maps'):
            if str(stage).encode() in (proc/field).read_bytes():hits.append({'pid':proc.name,'surface':field})
        for p in [proc/'cwd',proc/'exe']+list((proc/'fd').iterdir()):
            try:
                link=os.readlink(p)
                if link==str(stage) or link.startswith(str(stage)+'/'):hits.append({'pid':proc.name,'surface':'path_or_fd'})
            except FileNotFoundError:pass
    except FileNotFoundError:pass
    except OSError as exc:unknowns.append({'pid':proc.name,'error_type':type(exc).__name__})
assert not hits and not unknowns
run=Path(RESULT['run']);footprint=sum(p.lstat().st_blocks*512 for p in [run]+list(run.iterdir()))
s=os.statvfs(stage);used=(s.f_blocks-s.f_bfree)*s.f_frsize;available=s.f_bavail*s.f_frsize
print(json.dumps({'status':'POST_COMPLETION_READONLY_REVERSE_PASS','identity':ident,'retained_file_hashes_pass':len(KEPT),
    'candidate_venv_absent':True,'old_runtime_present':True,'active_alias_unchanged':True,
    'processes_checked':processes,'process_or_deleted_open_hits':hits,'unknowns':unknowns,
    'owned_completion_allocated_bytes':footprint,'net_target_reclaimed_minus_new_owned_receipts':RESULT['target_allocated_bytes_reclaimed']-footprint,
    'stage_allocated_bytes':sum(p.lstat().st_blocks*512 for p in paths),
    'current_statvfs':{'available_bytes':available,'free_inodes':s.f_favail,'effective_used_percent':100*used/(used+available)},
    'remote_writes':False},indent=2))
'''
payload='RESULT='+repr(r)+'\nKEPT='+repr(kept)+'\n'+source
done=subprocess.run(['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=15',
    'root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'],
    input=payload,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=40)
data=json.loads(done.stdout);(here/'post-completion-verification.json').write_text(json.dumps(data,indent=2)+'\n')
print(done.stdout)
