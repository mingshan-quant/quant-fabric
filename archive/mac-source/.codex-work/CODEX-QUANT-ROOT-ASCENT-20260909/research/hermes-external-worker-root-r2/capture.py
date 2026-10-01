#!/usr/bin/env python3
"""Exact-host read-only source, process whitelist and bounded journal evidence."""
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
SSH = ['/usr/bin/ssh', '-F', '/dev/null', '-i', str(Path.home()/'.ssh/aliyun_cloud_hub_01'),
       '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=8', '-o', 'LogLevel=ERROR',
       'root@47.239.19.85', '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']

PREFIX = r'''
import ast,datetime,hashlib,json,os,re,signal,shutil,socket,stat,subprocess,sys,urllib.request
from pathlib import Path
signal.alarm(45)
stage='identity'
def safe_error(kind,value,tb):print(json.dumps({'error_type':kind.__name__,'stage':stage}))
sys.excepthook=safe_error
op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
identity={'hostname':socket.gethostname(),'uid':os.getuid()}
for key in ('instance-id','region-id','eipv4'):
 with op.open('http://100.100.100.200/latest/meta-data/'+key,timeout=2) as r:
  identity[key]=r.read(256).decode().strip()
assert identity=={'hostname':'cloud-hub-01','uid':0,'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
ROOT=Path('/opt/quant-fabric')
INSTALL=(ROOT/'06_services/hermes/hermes-agent').resolve()
assert INSTALL.parent==ROOT/'06_services/hermes'
HOME=ROOT/'09_configs/hermes'
JOB='d786d873fc34'
ALLOW=('PATH','HOME','HERMES_HOME','PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','XDG_RUNTIME_DIR',
       'DBUS_SESSION_BUS_ADDRESS','USER','LOGNAME','SHELL','LANG','LC_ALL','PYTHONUNBUFFERED',
       'PYTHONDONTWRITEBYTECODE','TERMINAL_LOCAL_MEMORY_MAX_MB')
def sha(b):return hashlib.sha256(b).hexdigest()
def raw(path,limit=1048576):
 fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 with os.fdopen(fd,'rb') as f:
  s=os.fstat(f.fileno());assert stat.S_ISREG(s.st_mode) and s.st_size<=limit
  b=f.read(limit+1);assert len(b)<=limit
 return b
def doc(path,limit=1048576):return json.loads(raw(path,limit))
def sanitize(s):
 s=re.sub(r'(?i)(authorization|api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password)([\s\"\x27:=]+)[^\s,;]+',r'\1=[REDACTED]',s)
 s=re.sub(r'(?i)\b(?:Bearer\s+\S+|sk-[\w-]+|ya29\.[\w.-]+)','[REDACTED_CREDENTIAL]',s)
 s=re.sub(r'https?://[^\s\"\x27]+','[REDACTED_URL]',s)
 return re.sub(r'\b[A-Za-z0-9+/=_-]{48,}\b','[REDACTED_OPAQUE]',s)
def run(argv,timeout=8,env=None,cwd=None):
 r=subprocess.run(argv,capture_output=True,text=True,timeout=timeout,env=env,cwd=cwd)
 assert len(r.stdout)+len(r.stderr)<2097152
 return r
def gateway():
 r=run(['/usr/bin/systemctl','show','hermes-gateway-cloud-hub.service','-p','MainPID',
   '-p','ActiveState','-p','SubState','-p','User','-p','WorkingDirectory','-p','ControlGroup',
   '-p','PrivateTmp','-p','ProtectHome','-p','NoNewPrivileges','-p','KillMode'])
 assert r.returncode==0
 info=dict(line.split('=',1) for line in r.stdout.splitlines() if '=' in line)
 pid=int(info['MainPID']);assert pid>1
 # Export only explicitly approved non-secret keys, never the raw environment.
 env={}
 for item in raw(Path('/proc')/str(pid)/'environ',262144).split(b'\0'):
  key,sep,value=item.partition(b'=')
  if sep and key.decode(errors='replace') in ALLOW:
   env[key.decode()]=value.decode();assert len(value)<8192
 proc=Path('/proc')/str(pid)
 info.update(pid=pid,cwd=os.readlink(proc/'cwd'),exe=os.readlink(proc/'exe'),
             process_start_ticks=raw(proc/'stat',8192).decode().rsplit(') ',1)[1].split()[19],
             env_whitelist=env,cgroup=raw(proc/'cgroup',16384).decode().splitlines())
 return info
'''

REMOTE = PREFIX + r'''
stage='gateway_metadata';g=gateway()
stage='source_capture';sources=[]
for relative in ('cron/scheduler.py','tools/process_registry.py','tools/environments/local.py',
                 'cron/executions.py','hermes_logging.py','hermes_cli/env_loader.py',
                 'agent/secret_scope.py','hermes_constants.py'):
 p=INSTALL/relative;assert p.resolve()==p
 b=raw(p,524288);text=b.decode()
 assert not re.search(r'-----BEGIN [^-]*PRIVATE KEY-----|\bsk-[A-Za-z0-9_-]{20,}|\bya29\.[A-Za-z0-9_-]+',text)
 sources.append({'relative':relative,'path':str(p),'sha256':sha(b),'size':len(b),'content':text})
stage='path_and_runtime_metadata'
resolved={}
for name in ('systemd-run','python','python3','hermes'):
 p=shutil.which(name,path=g['env_whitelist'].get('PATH',''))
 resolved[name]={'path':p,'resolved':str(Path(p).resolve()) if p else None}
metadata=[]
for p in (Path('/run/user/0'),Path('/run/user/0/bus'),HOME/'cron/external-workers',INSTALL/'venv/bin/python'):
 try:
  s=p.stat();metadata.append({'path':str(p),'mode':oct(stat.S_IMODE(s.st_mode)),
      'uid':s.st_uid,'gid':s.st_gid,'exists':True,'is_socket':stat.S_ISSOCK(s.st_mode)})
 except FileNotFoundError:metadata.append({'path':str(p),'exists':False})
stage='job_metadata'
jobs=doc(HOME/'cron/jobs.json');jobs=jobs if isinstance(jobs,list) else jobs['jobs']
j=next(j for j in jobs if j.get('id')==JOB);assert j['name']=='codex-window-and-delivery-observer'
job={k:j.get(k) for k in ('id','name','enabled','no_agent','last_run_at','next_run_at','last_status','failure_streak')}
job['last_error']=sanitize(str(j.get('last_error') or ''))
stage='execution_metadata'
import sqlite3
p=HOME/'cron/executions.db';assert not Path(str(p)+'-wal').exists()
db=sqlite3.connect('file:'+str(p)+'?mode=ro&immutable=1',uri=True);db.row_factory=sqlite3.Row
columns=[r['name'] for r in db.execute('PRAGMA table_info(executions)')]
allowed=[x for x in ('id','job_id','status','claimed_at','started_at','finished_at','owner_pid',
                     'owner_host','owner_start_time','heartbeat_at','error') if x in columns]
history=[]
for r in db.execute('SELECT '+','.join(allowed)+' FROM executions WHERE job_id=? ORDER BY claimed_at DESC LIMIT 10',(JOB,)):
 r=dict(r)
 if 'error' in r:r['error']=sanitize(str(r['error'] or ''))
 history.append(r)
db.close()
stage='bounded_journal';journals=[]
queries=[['-u','hermes-gateway-cloud-hub.service','--grep',JOB+'|external worker|restart-safe'],
         ['--grep','hermes-worker-cron-'+JOB+'|hermes-probe-scope-'+str(g['pid'])+'|Failed to connect to bus|Failed to connect to user bus']]
for query in queries:
 r=run(['/usr/bin/journalctl','--since','2026-09-09 15:15:00 UTC','--no-pager','-o','json','-n','100']+query)
 messages=[]
 for line in r.stdout.splitlines():
  row=json.loads(line);m=str(row.get('MESSAGE',''))
  messages.append({k:row.get(k) for k in ('__REALTIME_TIMESTAMP','_PID','_COMM','_SYSTEMD_UNIT','_SYSTEMD_USER_UNIT')}
                  | {'message':sanitize(m),'message_sha256':sha(m.encode())})
 journals.append({'query':query,'returncode':r.returncode,'messages':messages})
stage='native_version_and_user_manager'
r=run(['/usr/bin/systemd-run','--version'])
systemd_version=r.stdout.splitlines()[0] if r.stdout else None
r=run(['/usr/bin/loginctl','show-user','root','-p','Linger','-p','State','-p','RuntimePath'])
user_info=dict(line.split('=',1) for line in r.stdout.splitlines() if '=' in line)
assert gateway()['process_start_ticks']==g['process_start_ticks']
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'identity':identity,'hub_writes':0,'gateway':g,'resolved_path':resolved,'runtime_metadata':metadata,
 'job':job,'executions':history,'systemd_version':systemd_version,'user_manager':user_info,
 'journal':journals,'sources':sources}))
'''


def main():
    compile(REMOTE, '<read-only-worker-capture>', 'exec')
    run = subprocess.run(SSH, input=REMOTE, capture_output=True, text=True, timeout=55)
    if run.returncode or len(run.stdout) > 2097152:
        raise RuntimeError('CAPTURE_FAILED; raw stderr withheld')
    data = json.loads(run.stdout)
    if 'error_type' in data:
        raise RuntimeError(str(data))
    for row in data['sources']:
        content = row.pop('content').encode()
        path = HERE / 'source' / row['relative']
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        assert hashlib.sha256(content).hexdigest() == row['sha256']
    stamp=data['checked_at'].split('.')[0].replace(':','').replace('-','')
    path=HERE/('capture_'+stamp+'.json')
    path.write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps({'evidence':str(path),'checked_at':data['checked_at'],
                      'gateway':data['gateway'],'job':data['job'],
                      'resolved_path':data['resolved_path'],'source_pins':data['sources']},indent=2))


if __name__ == '__main__':
    main()
