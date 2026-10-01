"""Bounded operating entry inspection; omit credential-bearing configuration."""
import json
from context import run,save
code=r'''
import datetime,json,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');H=R/'06_services/hermes/hermes-agent'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
out['acceptance_entry_files']=[str(p.relative_to(R)) for base in (R/'10_scripts',R/'09_configs/hermes/scripts',R/'06_services') for p in base.iterdir() if any(x in p.name.lower() for x in ('accept','deleg','native','handoff','review','knowledge'))]
out['native_dispatch_sources']=[str(p.relative_to(H)) for base in (H/'tools',H/'hermes_cli',H/'agent') if base.is_dir() for p in base.glob('*.py') if any(x in p.name.lower() for x in ('deleg','cron','background','resume','profile'))]
out['current_program_status']=[{k:v for k,v in p.items() if k!='evidence'} for p in json.loads((R/'14_ledgers/research_program_state.json').read_bytes())['programs']]
out['service_owner_units']=subprocess.check_output(['systemctl','list-units','--type=service','--state=running','--no-pager','--no-legend'],text=True)
out['capacity_consumers']=[str(p.relative_to(R)) for p in (R/'10_scripts').iterdir() if any(t in p.name.lower() for t in ('capacity','retention','slim','cleanup'))]
print(json.dumps(out))
'''
v=run(code,60);save('authoritative-consumer-entries.json',v);print(json.dumps(v,ensure_ascii=False))
