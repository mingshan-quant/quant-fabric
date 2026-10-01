from probe import capture

CODE = r'''
from pathlib import Path
import datetime,hashlib,json
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'state_shapes':{}}
names=['research_program_controller.py','research_program_recovery.py','paired_program_runtime.py','paired_research_contract.py','development_economic_interpretation.py','qf_paired_calibration.py','qf_research_cashflow.py','build_research_supply.py','research_supply_starvation_detector.py','research_lifecycle_truth.py']
paths=[R/'10_scripts'/n for n in names]+[R/'04_reports'/n for n in ['economic_bottleneck_and_ticket_mechanism_20260914_R1.json','paired_w118_real_economic_result_20260914_R1.json','successor_research_proposal_20260914_R1.json']]
for p in paths:
 raw=p.read_bytes();assert len(raw)<800000
 out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
for name in ['research_program_state.json','research_lifecycle_truth_state.json','research_trial_ledger_state.json','strategy_hypothesis_supply_state.json','strategy_research_frontend_state.json','research_opportunity_compiler_state.json','canonical_research_evidence_state.json']:
 p=R/'14_ledgers'/name;raw=p.read_bytes();obj=json.loads(raw)
 shape={k:({'type':'dict','keys':list(v)[:30],'length':len(v)} if isinstance(v,dict) else {'type':'list','length':len(v),'first_keys':list(v[0]) if v and isinstance(v[0],dict) else None} if isinstance(v,list) else {'type':type(v).__name__,'value':v}) for k,v in obj.items()}
 out['state_shapes'][name]={'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'shape':shape}
jobs=json.loads((R/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
out['jobs']=[{k:j.get(k) for k in ('id','name','enabled','state','schedule','last_run_at','last_status','next_run_at','no_agent','script','command','paused','paused_at','paused_reason')} for j in jobs if any(t in str(j.get('name','')).lower() for t in ('research','discovery','hypothesis','economic','opportunity'))]
out['mission_research_files']=[{'path':str(p),'bytes':p.stat().st_size} for parent in [D/'research',D/'economic-audit',D/'research-operating-20260913'] if parent.exists() for p in parent.iterdir() if p.is_file() and any(t in p.name.lower() for t in ('plan','budget','program','economic','authority','grant','proposal','result','funnel'))]
print(json.dumps(out,ensure_ascii=False))
'''
if __name__=='__main__':
    capture('sources', CODE)
