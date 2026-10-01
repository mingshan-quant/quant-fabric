import json,sys
from pathlib import Path
C=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(C))
from context import run,save,stage_files
CODE=r'''
import datetime,json,os,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'actions':'READ_ONLY'}
def cmd(args,timeout=20):
 try:
  p=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
  return {'exit':p.returncode,'out':p.stdout[:60000],'err':p.stderr[:1000]}
 except subprocess.TimeoutExpired as e:return {'timeout':timeout,'partial':(e.stdout or b'').decode(errors='replace')[:60000]}
out['du']={}
for p in [R/'06_services/freqtrade',R/'06_services/hermes',R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909',R/'08_backups/CODEX-V9-VALUE-GATE-20260824T144719Z',R/'08_backups/CODEX-HERMES-UPGRADE-AND-QUANT-FABRIC-DEEP-CLEAN-20260828',R/'08_backups/CODEX-CONSOLIDATED-MAINTENANCE-CLEANUP-AND-RUNTIME-PROMPT-V2-20260827',Path('/root/.cache/uv'),R/'05_logs',R/'02_data',R/'14_ledgers']:
 if p.exists():out['du'][str(p)]=cmd(['nice','-n','15','du','-x','--max-depth=2','-B1',str(p)])
out['root_dirs']=[{'path':str(p),'symlink':os.readlink(p) if p.is_symlink() else None} for p in R.iterdir() if p.is_dir()]
out['large_files']={}
for root in [Path('/tmp'),Path('/var/tmp'),R/'08_backups',R/'06_services/freqtrade']:
 files=[]
 for base,dirs,names in os.walk(root,followlinks=False):
  for name in names:
   p=Path(base)/name;s=p.lstat()
   if s.st_size>=40000000:files.append({'path':str(p),'bytes':s.st_size,'allocated':s.st_blocks*512,'links':s.st_nlink})
 out['large_files'][str(root)]=sorted(files,key=lambda v:v['allocated'],reverse=True)[:60]
out['tmp_roles']={}
for p in Path('/tmp').glob('qf-r9-*'):
 if p.is_dir():out['tmp_roles'][str(p)]=[x.name for x in p.iterdir()][:35]
print(json.dumps(out))
'''
if __name__=='__main__':
 x=run(CODE,limit=260)
 p=save('r48-continuation/capacity/detail.json',x)
 stage_files([Path(__file__).resolve(),p])
 print(json.dumps(x,indent=2))
