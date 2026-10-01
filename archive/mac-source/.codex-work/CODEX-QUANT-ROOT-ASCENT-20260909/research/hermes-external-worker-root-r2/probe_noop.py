#!/usr/bin/env python3
"""Allowlisted no-op scope comparisons; never imports/runs the cron module."""
import json
import subprocess
from capture import HERE, PREFIX, SSH

REMOTE = PREFIX + r'''
stage='gateway_snapshot';g=gateway()
argv0=raw(Path('/proc')/str(g['pid'])/'cmdline',16384).split(b'\0')[0].decode()
assert argv0.startswith('/opt/quant-fabric/06_services/') and Path(argv0).resolve()==Path(g['exe'])
stage='native_argv_ast'
source=raw(INSTALL/'tools/process_registry.py',524288).decode()
assert sha(source.encode())=='ba97a9d2834c20142a9d7ea800defe9a383df09ac70e7c93f3ee6b83f9e0dba3'
names={'_worker_memory_max_bytes','_systemd_scope_argv'}
nodes=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name in names]
from types import SimpleNamespace
from contextlib import suppress
from typing import List,Optional
ns={'List':List,'Optional':Optional,'Path':Path,'suppress':suppress,
    'os':SimpleNamespace(getenv=lambda k,d='':g['env_whitelist'].get(k,d),sysconf=os.sysconf),
    '_MIN_WORKER_MEMORY_MAX_BYTES':64*1024*1024,'_DEFAULT_WORKER_MEMORY_MAX_BYTES':1024**3,
    '_WORKER_MEMORY_MAX_CAP_BYTES':4*1024**3}
assert not any(line.startswith('0::') for line in g['cgroup'])
exec(compile(ast.Module(body=nodes,type_ignores=[]),'<pinned-native-argv>','exec'),ns)
base=g['env_whitelist'].copy();base['PYTHONDONTWRITEBYTECODE']='1'
variants=[('gateway_startup_whitelist_only',base),
          ('gateway_startup_plus_runtime_dir',{**base,'XDG_RUNTIME_DIR':'/run/user/0'}),
          ('gateway_startup_plus_explicit_bus',{**base,'DBUS_SESSION_BUS_ADDRESS':'unix:path=/run/user/0/bus'})]
results=[]
for label,env in variants:
 stage='noop_'+label
 unit='qra-worker-noop-'+label.replace('_','-')+'-'+str(os.getpid())
 command=ns['_systemd_scope_argv']('/usr/bin/systemd-run',unit,'/bin/true')
 r=run(command,timeout=6,env=env,cwd=g['cwd'])
 results.append({'label':label,'argv':command,'env_whitelist':env,'cwd':g['cwd'],
                 'returncode':r.returncode,'stdout':sanitize(r.stdout),'stderr':sanitize(r.stderr)})
stage='isolated_python_noop'
command=[argv0,'-I','-B','-S','-c','import sys,json; print(json.dumps({"executable":sys.executable,"version":sys.version.split()[0]}))']
r=run(command,timeout=6,env=base,cwd=g['cwd'])
python={'argv':command,'returncode':r.returncode,'stdout':sanitize(r.stdout),'stderr':sanitize(r.stderr)}
assert gateway()['process_start_ticks']==g['process_start_ticks']
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'identity':identity,'gateway':g,'gateway_argv0':argv0,'scope_noops':results,'python_noop':python,
 'production_file_writes':0,'transient_noop_scopes_attempted':len(results),
 'scheduler_module_executed':False,'job_executed':False,
 'limitation':'startup /proc environ is not claimed to equal post-initialization gateway os.environ'}))
'''

if __name__ == '__main__':
    compile(REMOTE,'<allowlisted-noop>','exec')
    run=subprocess.run(SSH,input=REMOTE,capture_output=True,text=True,timeout=55)
    if run.returncode or len(run.stdout)>65536:
        raise RuntimeError('NOOP_PROBE_FAILED; raw stderr withheld')
    data=json.loads(run.stdout)
    if 'error_type' in data:raise RuntimeError(str(data))
    (HERE/'noop_probe.json').write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps(data,indent=2))
