"""Read current action deltas/consumers; do not rotate or sample-write again."""
import datetime,hashlib,json,os,re,socket,subprocess,sys,urllib.request
from pathlib import Path
R=Path('/opt/quant-fabric');B=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/continuation-20260913/capacity'
identity={'hostname':socket.gethostname()}
for k in ('instance-id','region-id','eipv4'):
    identity[k]=urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read(256).decode().strip()
assert identity=={'hostname':'cloud-hub-01','instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024**2),b''):h.update(b)
    return h.hexdigest()
def row(p):
    s=p.lstat()
    return {'path':str(p),'allocated':s.st_blocks*512,'size':s.st_size,'inode':s.st_ino,'device':s.st_dev,'nlink':s.st_nlink,'mtime_ns':s.st_mtime_ns}
def tree():
    items=[];seen=set();allocated=0
    for parent,dirs,files in os.walk(B,followlinks=False):
        for p in [Path(parent)]+[Path(parent)/n for n in files]:
            x=row(p);key=(x['device'],x['inode'])
            if key not in seen:allocated+=x['allocated'];seen.add(key)
            if p.is_file():x['sha256']=sha(p)
            items.append(x)
    return {'allocated_unique_bytes':allocated,'entries':items,'birthtime':subprocess.run(['stat','-c','%w',str(B)],capture_output=True,text=True,timeout=3).stdout.strip()}
out={'identity':identity,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope_tree':tree()}
deploy=json.loads((B/'retention-deployment.json').read_text())
out['logs']=[]
for prior in deploy['logs']:
    live=Path(prior['live']['path']);arch=Path(prior['segment']['path']);s=row(live);a=row(arch)
    s['sha256']=sha(live);a['sha256']=sha(arch)
    with live.open('rb') as f:
        head=f.read(8192);f.seek(max(0,s['size']-8192));tail=f.read(8192)
    s['sample_timestamps']=[x.decode() for x in re.findall(rb'20\d{2}-\d{2}-\d{2}[T ][0-9:.+Z-]+',head+tail)][-12:]
    with arch.open('rb') as f:initial_prefix=hashlib.sha256(f.read(prior['segment']['size'])).hexdigest()
    out['logs'].append({'current':s,'retained_first_segment':a,'first_segment_hash_still_equal':a['sha256']==prior['segment']['prefix_sha256'],'initial_segment_prefix_still_equal':initial_prefix==prior['segment']['prefix_sha256'],'natural_append_after_rotation':s['size']>prior['live']['size'] and s['mtime_ns']>int(datetime.datetime.fromisoformat(deploy['at']).timestamp()*10**9) and s['inode']==prior['live']['inode']})
out['archives']=[]
for p in sorted((R/'13_cold_archives/log_archive_20260912').glob('*.gz')):out['archives'].append(dict(row(p),sha256=sha(p)))
for name in ('reclaim-preimage.json','reclaim-result.json','retention-preimage.json','retention-config-restore.json','retention-production-dryrun.json','retention-initialize-command.json'):
    out[name]=json.loads((B/name).read_text())
config=Path('/etc/logrotate.d/quant-fabric-integrated-diagnostics')
out['config']=dict(row(config),sha256=sha(config))
out['guard']=dict(row(B/'rotation_guard.py'),sha256=sha(B/'rotation_guard.py'),role='ACTIVE_RUNTIME_SUPPORT',consumer=str(config))
out['global_logrotate_state']=row(Path('/var/lib/logrotate/logrotate.status'))
out['runtime_guard_check']=subprocess.run(['/usr/bin/python3','-B',str(B/'rotation_guard.py')],capture_output=True,text=True,timeout=20).returncode
sys.path.insert(0,str(R/'10_scripts'))
import capacity_guard
out['existing_capacity_policy']=capacity_guard.current_policy()
out['history']={'sha256':sha(R/'14_ledgers/capacity_history_v1.json'),'content':json.loads((R/'14_ledgers/capacity_history_v1.json').read_text())}
s=os.statvfs(R)
out['fs']={'total':s.f_blocks*s.f_frsize,'free':s.f_bfree*s.f_frsize,'available':s.f_bavail*s.f_frsize,'inodes_available':s.f_favail}
out['loadavg']=os.getloadavg();out['meminfo']=Path('/proc/meminfo').read_text()
out['live_processes']=subprocess.run(['ps','-p','372144,538657,538658,716796','-o','pid=,comm=,rss=,time=,etimes='],capture_output=True,text=True,timeout=3).stdout
out['source_fixture_absent']=not Path(out['reclaim-result.json']['source']).exists()
print(json.dumps(out,ensure_ascii=False))
