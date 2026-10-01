"""Capture current supply contracts and code; never run their main entrypoints."""
import hashlib
import json
from context import B, run, save

paths=[
 '04_reports/economic_loop_consumption_and_next_input_gap_20260920_R46.json',
 '04_reports/strategy_research_frontend_latest.json',
 '04_reports/research_supply_starvation_latest.json',
 '14_ledgers/research_program_state.json',
 '09_configs/research_programs_v1.json',
 '10_scripts/research_program_controller.py',
 '10_scripts/research_program_governance.py',
 '10_scripts/observer_candidate_bridge.py',
 '10_scripts/strategy_research_frontend.py',
 '10_scripts/research_opportunity_compiler.py',
 '10_scripts/research_identity_v7.py',
 '10_scripts/hypothesis_execution_gate.py',
 '10_scripts/deterministic_validator_metadata_artifact_producer.py',
 '10_scripts/strategy_family_candidate_engine.py',
 '09_configs/hermes/scripts/wheelb_propose_20260903.sh',
]
code="PATHS="+repr(paths)+r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for rel in PATHS:
 p=R/rel
 if not p.is_file():out['files'][rel]={'missing':True};continue
 b=p.read_bytes();out['files'][rel]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'text':b.decode()}
out['scripts']=[p.name for p in (R/'10_scripts').glob('*.py') if any(s in p.name for s in ('research','hypothesis','blueprint','discovery','harness','budget','governance'))]
out['configs']=[p.name for p in (R/'09_configs').iterdir() if any(s in p.name for s in ('research','hypothesis','discovery','harness','budget','governance'))]
print(json.dumps(out))
'''
v=run(code,90);save('supply-p0.json',v)
for rel,entry in v['files'].items():
 if 'text' not in entry:continue
 p=B/'source'/rel;p.parent.mkdir(parents=True,exist_ok=True)
 raw=entry['text'].encode();assert hashlib.sha256(raw).hexdigest()==entry['sha256']
 if p.exists():assert p.read_bytes()==raw
 else:p.write_bytes(raw)
print(json.dumps({k:v[k] for k in ('at','scripts','configs')}))
