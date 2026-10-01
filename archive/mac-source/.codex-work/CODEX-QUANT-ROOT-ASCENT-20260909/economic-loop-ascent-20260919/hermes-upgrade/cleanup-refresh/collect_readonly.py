"""Exact two-release read-only refresh; no staging or production writes."""
import datetime
import importlib.util
import json
from pathlib import Path

B = Path(__file__).resolve().parent
P = B.parent
spec = importlib.util.spec_from_file_location('batch_context', P.parent / 'context.py')
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)
old = json.loads((P / 'hub-dependencies.json').read_text())
paths = [p for p in old['static_scan']['paths']
         if 'hermes-agent-v0.21.2-' not in p and 'hermes-agent-v0.20.6-' not in p]

CODE = 'STATIC_PATHS=' + repr(paths) + r'''
import datetime,hashlib,json,os,subprocess,time
from pathlib import Path
os.nice(19)
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
ROOT=R/'06_services/hermes'
names=['hermes-agent-v0.21.0-20260902T003000+0800','hermes-agent-v0.21.1-2237be355906-20260909']
targets=[ROOT/n for n in names]
env=dict(os.environ,GIT_OPTIONAL_LOCKS='0',GIT_PAGER='cat')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'host_guard_passed':True,
     'scope':[str(p) for p in targets],'production_writes':False,'process_matches':[],
     'scan_errors':[],'live_reference_hits':[],'history_references':[],'symlink_matches':[],
     'history_files':{},'live_files':{},'release_identity':{},'bytes_read':0}

def hits(raw):return [n for n in names if n.encode() in raw]
def digest(raw):return hashlib.sha256(raw).hexdigest()
def read_scoped(p,kind):
 if not p.is_file():return
 size=p.stat().st_size
 if size>600000:
  out['scan_errors'].append({'path':str(p),'reason':'per-file size cap','bytes':size});return
 if out['bytes_read']+size>16000000:
  out['scan_errors'].append({'path':str(p),'reason':'aggregate cap'});return
 raw=p.read_bytes();out['bytes_read']+=len(raw)
 out[kind+'_files'][str(p)]={'sha256':digest(raw),'bytes':len(raw)}
 for i,line in enumerate(raw.splitlines(),1):
  matched=hits(line)
  if not matched:continue
  row={'path':str(p),'line':i,'line_sha256':digest(line),'targets':matched}
  # Only source lines are returned; JSON may contain unrelated sensitive fields.
  if p.suffix in ('.py','.sh','.md') and len(line)<400 and not any(x in line.lower() for x in (b'secret',b'token',b'password',b'api_key')):
   row['source_line']=line.decode(errors='replace')
  out['history_references' if kind=='history' else 'live_reference_hits'].append(row)

for raw in STATIC_PATHS:
 read_scoped(Path(raw),'live')
for p in (R/'10_scripts/hermes_gateway_cloud_hub_run.sh',R/'09_configs/hermes/cron/jobs.json',
          Path('/root/.config/systemd/user')):
 if p.is_dir():
  for f in p.iterdir():
   if f.suffix in ('.service','.timer','.conf'):read_scoped(f,'live')
 else:read_scoped(p,'live')
for base in (Path('/usr/local/bin'),Path('/root/.local/bin'),ROOT,Path('/etc/systemd/system')):
 if not base.is_dir():continue
 for p in base.iterdir():
  if p.is_symlink():
   link=os.readlink(p)
   if hits(link.encode()) or any(p.resolve().is_relative_to(t) for t in targets):
    out['symlink_matches'].append({'path':str(p),'link':link,'resolved':str(p.resolve())})

processes=0;map_bytes=0
for proc in Path('/proc').iterdir():
 if not proc.name.isdigit():continue
 processes+=1
 if processes>800:out['scan_errors'].append({'reason':'process count cap'});break
 try:
  comm=(proc/'comm').read_text().strip()
  for field in ('cwd','exe','root'):
   try:
    value=os.readlink(proc/field)
    if hits(value.encode()):out['process_matches'].append({'pid':int(proc.name),'comm':comm,'kind':field,'path':value})
   except FileNotFoundError:pass
  raw=(proc/'cmdline').read_bytes()
  if hits(raw):out['process_matches'].append({'pid':int(proc.name),'comm':comm,'kind':'cmdline','targets':hits(raw)})
  for fd in (proc/'fd').iterdir():
   try:
    value=os.readlink(fd)
    if hits(value.encode()):out['process_matches'].append({'pid':int(proc.name),'comm':comm,'kind':'fd','path':value})
   except FileNotFoundError:pass
  with (proc/'maps').open('rb') as stream:raw=stream.read(1000001)
  map_bytes+=len(raw)
  if len(raw)>1000000 or map_bytes>24000000:
   out['scan_errors'].append({'pid':int(proc.name),'reason':'maps cap'});break
  for line in raw.splitlines():
   if hits(line):out['process_matches'].append({'pid':int(proc.name),'comm':comm,'kind':'mapped-file','path':line.split(None,5)[-1].decode(errors='replace')})
 except (FileNotFoundError,ProcessLookupError):pass
 except PermissionError:out['scan_errors'].append({'pid':int(proc.name),'reason':'permission denied'})
out['process_coverage']={'pids':processes,'maps_bytes':map_bytes}

for base in (D/'hermes-upgrade',D/'integrated-20260912/hermes-upgrade'):
 if not base.is_dir():continue
 out.setdefault('history_top_level_names',{})[str(base)]=sorted(p.name for p in base.iterdir())[:180]
 for p in base.iterdir():
  if p.is_file() and p.suffix in ('.py','.sh','.md') and not p.name.startswith('candidate-'):
   read_scoped(p,'history')
 for name in ('live-attempt4-receipt.json','live-cutover-verification.json','real-native-old-open.json',
              'real-state-rehearsal.json','live-duplicate-archive-reference.json','candidate-receipt.json',
              'main-upgrade-attempt1/state.json'):
  read_scoped(base/name,'history')
  if name=='live-duplicate-archive-reference.json' and (base/name).is_file():
   data=json.loads((base/name).read_text())
   keep={k:data.get(k) for k in ('event','former_path','retained_exact_archive','sha256','bytes','not_a_complete_cutover_preimage')}
   archive=Path(data['retained_exact_archive']);keep['archive_exists']=archive.is_file()
   keep['actual_archive_bytes']=archive.stat().st_size if archive.is_file() else None
   keep['content_rehashed_now']=False
   out['unique_historical_preimage']=keep
for p in targets:
 row={'exists':p.is_dir(),'is_symlink':p.is_symlink()}
 if p.is_dir():
  def git(*args):return subprocess.check_output(['git','-C',str(p),*args],env=env,text=True,stderr=subprocess.DEVNULL,timeout=25).strip()
  row['head']=git('rev-parse','HEAD');row['tree']=git('rev-parse','HEAD^{tree}')
  row['tracked_status']=git('status','--porcelain=v1','--untracked-files=no')
  row['untracked_names']=git('ls-files','--others','--exclude-standard').splitlines()[:120]
  row['git_common_dir']=git('rev-parse','--git-common-dir')
  row['git_alternates_exists']=(p/'.git/objects/info/alternates').exists()
  if row['git_alternates_exists']:
   row['git_alternates']=(p/'.git/objects/info/alternates').read_text().splitlines()
  row['pyvenv_cfg']=(p/'venv/pyvenv.cfg').read_text()
  row['entry_shebang']=(p/'venv/bin/hermes').read_text().splitlines()[0]
  row['python_realpath']=str((p/'venv/bin/python').resolve())
  row['allocated_bytes']=int(subprocess.check_output(['du','-sxB1',str(p)],text=True,timeout=25).split()[0])
 out['release_identity'][str(p)]=row
out['completed_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
print(json.dumps(out))
'''

if __name__ == '__main__':
    data = context.run(CODE, 120)
    dest = B / 'readonly-refresh.json'
    assert not dest.exists()
    dest.write_text(json.dumps(data, indent=2) + '\n')
    print(json.dumps({k: v for k, v in data.items() if k not in ('live_files','history_files','history_references','history_top_level_names')}, indent=2))
