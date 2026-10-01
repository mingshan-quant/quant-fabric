import json,sys
from pathlib import Path
C=Path(__file__).resolve().parents[2];sys.path.insert(0,str(C))
from context import run,save,stage_files
CODE=r'''
import datetime,hashlib,json,os,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
out['du']={}
for p in [R/'07_installers',R/'13_cold_archives',R/'09_configs',R/'03_evidence',R/'15_strategy_lab',R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/hermes-upgrade/cache']:
 try:
  v=subprocess.run(['nice','-n','15','du','-x','--max-depth=1','-B1',str(p)],capture_output=True,text=True,timeout=20)
  out['du'][str(p)]={'exit':v.returncode,'out':v.stdout}
 except subprocess.TimeoutExpired as e:out['du'][str(p)]={'timeout':20,'partial':(e.stdout or b'').decode()}
out['journal']=[{'path':str(p),'bytes':p.stat().st_size,'allocated':p.stat().st_blocks*512,'mtime':p.stat().st_mtime} for p in Path('/var/log/journal').glob('*/*') if p.is_file()]
out['sensitive_fixture_paths']=[]
for p in Path('/tmp').glob('qf-r9-*'):
 for b,ds,fs in os.walk(p,followlinks=False):
  for n in fs:
   f=Path(b)/n
   if n in ('.env','auth.json','credentials.json') or n.endswith(('.key','.pem')) or any(v in f.parts for v in ('secrets','credentials','tls')):out['sensitive_fixture_paths'].append(str(f))
old=R/'08_backups/CODEX-HERMES-UPGRADE-AND-QUANT-FABRIC-DEEP-CLEAN-20260828/rollback/hermes-agent-v0.20.5-20260822T045623Z'
out['cold_old_hermes_venv']={'python':str((old/'venv/bin/python').resolve()),'git':subprocess.run(['git','-C',str(old),'rev-parse','HEAD'],text=True,capture_output=True).stdout.strip()}
out['import_path_refs']=[]
for root in (R/'06_services',Path('/root/.local/share')):
 for b,ds,fs in os.walk(root,followlinks=False):
  ds[:]=[d for d in ds if d not in ('.git','node_modules')]
  for n in fs:
   if n.endswith(('.pth','.egg-link')):
    p=Path(b)/n
    try:
     if p.stat().st_size>20000:continue
     s=p.read_text()
    except (OSError,UnicodeError):continue
    if str(old) in s or '/tmp/qf-r9-' in s or '/root/.cache/uv/' in s:out['import_path_refs'].append({'path':str(p),'content':s[:1000]})
out['symlinks']=[{'path':str(p),'target':str(p.resolve())} for p in (R/'06_services/freqtrade').iterdir() if p.is_symlink()]
print(json.dumps(out))
'''
if __name__=='__main__':
 x=run(CODE,limit=160);p=save('r48-continuation/capacity/selection-probe.json',x);stage_files([Path(__file__).resolve(),p]);print(json.dumps(x,indent=2))
