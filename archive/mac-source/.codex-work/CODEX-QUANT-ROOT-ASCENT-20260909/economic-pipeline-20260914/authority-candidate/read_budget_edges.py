"""Final bounded read-only interface inventory, public ownership metadata only."""
from read_authority import c, save
import json

CODE=r'''
import datetime,hashlib,json,re,stat
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'candidate_names':{},'source_edges':[],'ownership':[]}
for rel in ['10_scripts','09_configs','14_ledgers']:
 out['candidate_names'][rel]=[p.name for p in (R/rel).iterdir() if re.search(r'alloc|budget|govern|grant|authority|resource|admission',p.name,re.I)]
for rel in ['10_scripts/research_program_controller.py','10_scripts/safe_task_ingestion.py','10_scripts/paired_research_contract.py','10_scripts/paired_program_runtime.py']:
 p=R/rel;raw=p.read_bytes();lines=raw.decode().splitlines()
 hits=[{'line':i,'text':l[:450]} for i,l in enumerate(lines,1) if re.search(r'reserv|alloc|sign|revok|owner_contract|owner_source|admission_guard|budget|register',l,re.I)]
 out['source_edges'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'lines':hits})
for rel in ['09_configs','09_configs/research_programs_v1.json','11_packages/research_programs','10_scripts/research_program_controller.py','14_ledgers/.research_program_admission.lock']:
 p=R/rel;st=p.stat();out['ownership'].append({'path':str(p),'uid':st.st_uid,'gid':st.st_gid,'mode':stat.S_IMODE(st.st_mode),'symlink':p.is_symlink()})
out['ended_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();print(json.dumps(out))
'''
if __name__=='__main__':
    x=c.run(CODE,35);save('budget-edges.raw.json',(json.dumps(x,ensure_ascii=False,indent=2)+'\n').encode())
    print(json.dumps({'at':x['ended_at'],'candidate_names':x['candidate_names'],'ownership':x['ownership']}))
