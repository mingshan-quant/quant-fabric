"""Fixed public pre-API target check; no file/service/ledger/credential writes."""
from pathlib import Path
import datetime,hashlib,json,os,shlex,stat,subprocess,sys,urllib.request
ROOT=Path('/opt/quant-fabric')
def need(v,k):
 if not v:raise ValueError('fixed_TLS_pre_API:'+k)
def sha(b):return hashlib.sha256(b).hexdigest()
def fixed(rel,cap):
 p=ROOT/rel;need(p.resolve(strict=True)==p,'NO_ALIAS')
 for q in (p,*p.parents):
  s=q.lstat();need(not stat.S_ISLNK(s.st_mode)and s.st_uid==0 and not s.st_mode&0o022,'ROOT_PROTECTED')
 a=p.lstat();need(stat.S_ISREG(a.st_mode)and a.st_nlink==1 and 0<a.st_size<=cap,'FIXED_FILE_BOUND')
 key=lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 with os.fdopen(fd,'rb')as f:
  need(key(os.fstat(f.fileno()))==key(a),'OPEN_CHANGED');raw=f.read(cap+1)
  need(key(os.fstat(f.fileno()))==key(a)==key(p.lstat())and len(raw)==a.st_size,'READ_CHANGED')
 return raw,dict(path=rel,bytes=len(raw),sha256=sha(raw))
def system_unit(name,pid):
 r=subprocess.run(['/usr/bin/systemctl','show',name,'--property=ActiveState,SubState,MainPID,ExecStart','--no-pager'],
  capture_output=True,text=True,timeout=8,check=True)
 d=dict(v.split('=',1)for v in r.stdout.splitlines()if'='in v)
 need(d.get('ActiveState')=='active'and d.get('SubState')=='running'and int(d.get('MainPID')or 0)==pid,'FIXED_SERVICE_CHANGED:'+name)
 return dict(unit=name,pid=pid,active=True,ExecStart_sha256=sha(d.get('ExecStart','').encode()))
def main():
 need(os.geteuid()==0 and sys.flags.isolated and sys.flags.no_site and sys.flags.ignore_environment and sys.dont_write_bytecode,'ROOT_ISOLATED')
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}));base='http://100.100.100.200/latest/meta-data/'
 host={k:op.open(base+k,timeout=3).read(256).decode().strip()for k in ('instance-id','region-id','eipv4')}
 need(host=={'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'},'WRONG_ECS')
 api,apiref=fixed('06_services/cloud-hub-api/main.py',524288)
 apistate={
  '57e4be7f844a98661708aa3bd7411c5ec3e07670adbe376e05c963656275b413':'OLD_PHYSICAL_API_NOT_ADOPTED',
  'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456':'NEW_PHYSICAL_API_LOADED_PROCESS_UNPROVEN'}.get(apiref['sha256'])
 need(apistate is not None,'UNKNOWN_PHYSICAL_API')
 tls,tr=fixed('06_services/cloud-hub-api/run-tls.sh',65536)
 need(tr['bytes']==1552 and tr['sha256']=='80e1d95377915805db67f162f1e2de7e5b9420569952a6c6b74a149ed384c781','OLD_TLS_SCRIPT_CHANGED')
 plain,pr=fixed('06_services/cloud-hub-api/run.sh',65536)
 need(pr['bytes']==1446 and pr['sha256']=='1688592657f20879814753168c7234ba48e9f04588a40e1d073aa88998723dc5','PLAIN_SCRIPT_CHANGED')
 services=[system_unit('cloud-hub-api-tls.service',1893227),system_unit('cloud-hub-api.service',1794531),system_unit('cloud-hub-worker-transport-mux.service',982)]
 for pid,raw in ((1893227,tls),(1794531,plain)):
  actual=Path('/proc')/str(pid)/'cmdline';b=actual.read_bytes();need(0<len(b)<=16384,'FIXED_ARGV_BOUND')
  expected=shlex.split(raw.decode().split('\nexec ',1)[1].replace('\\\n',' '))
  need([v.decode()for v in b.rstrip(b'\0').split(b'\0')]==expected,'OLD_PROCESS_SCRIPT_MISMATCH')
 daemon=Path('/proc/6959/stat').read_bytes();need(0<len(daemon)<=4096 and daemon.startswith(b'6959 ('),'FIXED_DAEMON_PID')
 fields=daemon.rsplit(b')',1)[1].split();need(len(fields)>=20 and fields[0]not in (b'Z',b'X'),'FIXED_DAEMON_STATE')
 ticks=int(fields[19]);need(ticks>0,'FIXED_DAEMON_BIRTH')
 print(json.dumps(dict(schema='fixed_TLS_pre_API_public_RO_v1',at=datetime.datetime.now(datetime.timezone.utc).isoformat(),host=host,
  status='READ_ONLY_FIXED_TARGETS_CHECKED_NOT_APPLIED',physical_API_state=apistate,API=apiref,TLS_script=tr,plain_script=pr,
  original_services=services,daemon_PID_birth_cut=dict(pid=6959,start_ticks=ticks),writes=False,restart=False,
  credential_or_environment_read=False,positive_node_authentication=False,source_or_grant_loaded=False),sort_keys=True))
if __name__=='__main__':main()
