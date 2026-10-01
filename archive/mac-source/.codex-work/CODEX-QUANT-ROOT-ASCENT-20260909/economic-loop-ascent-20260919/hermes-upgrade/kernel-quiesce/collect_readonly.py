"""Native kernel identity and wait/pipe evidence; no signals, eval or pipe I/O."""
import hashlib
import importlib.util
import json
from pathlib import Path

B = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('batch_context', B.parent.parent / 'context.py')
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)
expected_source = hashlib.sha256((B.parent / 'baseline/tools/code_kernel.py').read_bytes()).hexdigest()

CODE = 'EXPECTED_SOURCE=' + repr(expected_source) + r'''
import ast,datetime,hashlib,json,os,time
from pathlib import Path
PARENT=716796
PIDS=[1234260,1235156]
ROOT=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
src=(ROOT/'tools/code_kernel.py').read_bytes()
assert hashlib.sha256(src).hexdigest()==EXPECTED_SOURCE
tree=ast.parse(src);constants={}
for node in tree.body:
 if not isinstance(node,ast.Assign) or len(node.targets)!=1 or not isinstance(node.targets[0],ast.Name):continue
 name=node.targets[0].id
 if name in ('RUNNER_CELL_SOURCE','_RUNNER_CAPTURE_BYTES'):constants[name]=ast.literal_eval(node.value)
 if name=='KERNEL_RUNNER_SOURCE':
  value=node.value
  assert isinstance(value,ast.Call) and isinstance(value.func,ast.Attribute) and value.func.attr=='format'
  template=ast.literal_eval(value.func.value)
  kwargs={k.arg:constants[k.value.id] if isinstance(k.value,ast.Name) else ast.literal_eval(k.value) for k in value.keywords}
  runner=template.format(**kwargs).encode()
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'guard_passed':True,
 'source_path':str(ROOT/'tools/code_kernel.py'),'source_sha256':EXPECTED_SOURCE,
 'generated_runner_sha256':hashlib.sha256(runner).hexdigest(),'samples':[],
 'errors':[],'signals_sent':False,'process_injection':False,'pipe_data_read':False}
assert out['generated_runner_sha256']=='cd41f741e141edfed822ffb594300b7cb110500ee9c16f9f97646aff5375a69a'

def stat(p):
 s=(p/'stat').read_text().rsplit(')',1)[1].split()
 return {'state':s[0],'ppid':int(s[1]),'utime':int(s[11]),'stime':int(s[12]),'start_ticks':int(s[19])}
def fdinfo(p):
 result={}
 for fd in (p/'fd').iterdir():
  try:
   value=os.readlink(fd)
   flags=next(line.split(':',1)[1].strip() for line in (p/'fdinfo'/fd.name).read_text().splitlines() if line.startswith('flags:'))
   result[fd.name]={'target':value,'flags_octal':flags,'access_mode':int(flags,8)&3,'cloexec':bool(int(flags,8)&os.O_CLOEXEC)}
  except FileNotFoundError:pass
 return result
for sample in range(2):
 current={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'parent':stat(Path('/proc',str(PARENT))),
          'parent_cwd':os.readlink('/proc/'+str(PARENT)+'/cwd'),'children':{}}
 for pid in PIDS:
  proc=Path('/proc',str(pid))
  row=stat(proc);args=(proc/'cmdline').read_bytes().rstrip(b'\0').split(b'\0')
  assert len(args)==2 and args[0].decode()==str(ROOT/'venv/bin/python')
  script=Path(args[1].decode())
  assert script.parent.parent==Path('/tmp') and script.parent.name.startswith('hermes_kernel_') and script.name=='hermes_kernel_runner.py'
  row['runner_path']=str(script);row['runner_sha256']=hashlib.sha256(script.read_bytes()).hexdigest()
  assert row['runner_sha256']==out['generated_runner_sha256']
  row['fds']=fdinfo(proc);row['threads']=[]
  for t in (proc/'task').iterdir():
   th={'tid':int(t.name),**stat(t),'wchan':(t/'wchan').read_text().strip(),
       'children':(t/'children').read_text().strip()}
   try:
    values=(t/'syscall').read_text().split()
    th['syscall_number']=values[0]
    if values[0]=='0':th['read_fd']=int(values[1],0);th['read_count']=int(values[3],0)
   except (PermissionError,FileNotFoundError,ValueError) as exc:th['syscall_unavailable']=type(exc).__name__
   row['threads'].append(th)
  current['children'][str(pid)]=row
 current['parent_fds']=fdinfo(Path('/proc',str(PARENT)))
 out['samples'].append(current)
 if sample==0:time.sleep(2)

pipes={v['target'] for row in out['samples'][-1]['children'].values() for v in row['fds'].values() if v['target'].startswith('pipe:')}
out['pipe_holders']={p:[] for p in sorted(pipes)}
for proc in Path('/proc').iterdir():
 if not proc.name.isdigit():continue
 try:
  for fd in (proc/'fd').iterdir():
   try:
    value=os.readlink(fd)
    if value not in pipes:continue
    info=(proc/'fdinfo'/fd.name).read_text()
    flags=int(next(line.split(':',1)[1].strip() for line in info.splitlines() if line.startswith('flags:')),8)
    out['pipe_holders'][value].append({'pid':int(proc.name),'fd':int(fd.name),'access_mode':flags&3,'cloexec':bool(flags&os.O_CLOEXEC)})
   except FileNotFoundError:pass
 except (FileNotFoundError,ProcessLookupError):pass
 except PermissionError:out['errors'].append({'pid':int(proc.name),'reason':'pipe holder permissions'})
out['kernel_owned_locks']=[line for line in Path('/proc/locks').read_text().splitlines()
                          if any((' '+str(pid)+' ') in line for pid in PIDS)]
state=Path('/opt/quant-fabric/09_configs/hermes/gateway_state.json')
d=json.loads(state.read_text())
out['gateway_state']={k:d.get(k) for k in ('pid','code_sha','code_version','active_agents','gateway_state','updated_at','timestamp')}
out['gateway_state']['file_mtime']=state.stat().st_mtime
out['gateway_state']['file_age_seconds']=round(time.time()-state.stat().st_mtime,3)
out['completed_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
print(json.dumps(out))
'''

if __name__ == '__main__':
    result = context.run(CODE, 45)
    (B / 'readonly-proof.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k != 'samples'}, indent=2))
    for sample in result['samples']:
        print(json.dumps({k: v for k, v in sample.items() if k != 'parent_fds'}, indent=2))
