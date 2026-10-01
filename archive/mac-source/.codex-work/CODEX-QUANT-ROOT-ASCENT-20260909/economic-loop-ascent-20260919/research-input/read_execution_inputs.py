"""Read pinned contracts and archive metadata, not protected market data."""
import json
from read_current import HERE, context

CODE=r'''
import datetime,hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');o={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
paths=[
 '11_packages/research_programs/carry-cashflow-development-20260909-v10/calendar_control.task.json',
 '11_packages/research_programs/carry-cashflow-development-20260909-v10/carry-cashflow-development-20260909-v10-calendar_control.contract.json',
 '11_packages/research_artifacts/qf_research_artifact_backtest-data-btc-basis-20260915_v1.json',
 '10_scripts/deterministic_validator_contract.py',
 '10_scripts/deterministic_validator_metadata_artifact_producer.py',
 '10_scripts/private_paired_artifact.py',
 '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/r2-received/R2.txt',
]
for name in paths:
 p=R/name
 if not p.is_file():o['files'][name]={'missing':True};continue
 raw=p.read_bytes();assert len(raw)<250000
 o['files'][name]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
s=json.loads((R/'14_ledgers/research_identity_v7_state.json').read_text())
o['identity_summary']={k:v for k,v in s.items() if not isinstance(v,(dict,list))}
o['identity_shapes']={k:len(v) for k,v in s.items() if isinstance(v,(dict,list))}
s=json.loads((R/'14_ledgers/baseline_lineage_registry.json').read_text())
o['baseline_registry_summary']={k:v for k,v in s.items() if not isinstance(v,(dict,list))}
o['baseline_registry_shapes']={k:len(v) for k,v in s.items() if isinstance(v,(dict,list))}
print(json.dumps(o))
'''

if __name__=='__main__':
    r=context.run(CODE);(HERE/'execution-input-read.json').write_text(json.dumps(r,indent=2)+'\n')
    for name,item in r['files'].items():
        if 'text' not in item:continue
        p=HERE/'snapshot'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(item['text'])
    print(json.dumps({k:v for k,v in r.items() if k!='files'},indent=2))
    print({k:v.get('missing',False) for k,v in r['files'].items()})
