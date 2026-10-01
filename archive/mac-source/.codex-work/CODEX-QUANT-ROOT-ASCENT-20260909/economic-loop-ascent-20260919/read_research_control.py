"""Read existing development control and delegation only; no protected outcomes."""
import hashlib,json
from pathlib import Path
from context import B,run,save

paths=[
 '04_reports/codex_batch_merge_register_20260914_R1.json',
 '04_reports/codex_pending_LIVE_20260915.json',
 '04_reports/codex_pending_snapshot_20260916.json',
 '04_reports/delegation_continuity_state.json',
 '04_reports/sep_branch_fix_and_daily_correction_20260918_R45.json',
 '04_reports/review_sep_branch_fix_20260918.json',
 '14_ledgers/research_program_state.json',
 '11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w118/program.json',
 '10_scripts/research_program_controller.py',
 '10_scripts/research_program_governance.py',
 '10_scripts/observer_candidate_bridge.py',
 '10_scripts/delegation_continuity_guardian.py',
]
code="""
import json,hashlib,datetime
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for rel in PATHS:
 p=R/rel
 if not p.is_file():out['files'][rel]={'missing':True};continue
 b=p.read_bytes();out['files'][rel]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'text':b.decode()}
out['related_scripts']=[p.name for p in (R/'10_scripts').glob('*.py') if any(s in p.name for s in ('research_program','delegation','grant','allocation','budget','delivery_registry','review','evaluation','blueprint'))]
out['related_configs']=[p.name for p in (R/'09_configs').iterdir() if any(s in p.name for s in ('delegation','grant','budget','research_program','sop','acceptance'))]
print(json.dumps(out))
""".replace('PATHS',repr(paths))
v=run(code,120);save('research-control-p0.json',v)
dest=B/'source-snapshot'
for rel,entry in v['files'].items():
 if 'text' not in entry:continue
 p=dest/rel;p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():assert hashlib.sha256(p.read_bytes()).hexdigest()==entry['sha256']
 else:p.write_text(entry['text'])
print(json.dumps({'at':v['at'],'files':{k:{z:e[z] for z in e if z!='text'} for k,e in v['files'].items()},'related_scripts':v['related_scripts'],'related_configs':v['related_configs']},ensure_ascii=False))
