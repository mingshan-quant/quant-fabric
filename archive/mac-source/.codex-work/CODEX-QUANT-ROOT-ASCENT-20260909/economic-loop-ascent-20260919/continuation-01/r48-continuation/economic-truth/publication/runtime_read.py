"""Collect publication inputs, not a new control or verification process."""
import json
import sys
from pathlib import Path
C=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(C))
import context
context.SSH.insert(1,'-C')
code=r'''
import datetime, hashlib, json, sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';W=D/'economic-loop-ascent-20260919/continuation-01/r48-continuation'
o={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{},'canonical':[]}
paths=[W/'capacity/delivery.json',W/'capacity/delivery-manifest.json',W/'json-roundtrip-correction.json',R/'14_ledgers/research_development_supply_state.json',D/'knowledge/publication.json',R/'10_scripts/qf_knowledge_publication/native_backend.py']
paths += list((W/'independent-review').glob('*.json'))
paths += list((D/'knowledge/native-publication').glob('*.json'))
for p in paths:
 if not p.is_file():continue
 raw=p.read_bytes();o['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode() if len(raw)<160000 else None}
o['review_directories']=[str(p.relative_to(W)) for p in W.iterdir() if any(x in p.name for x in ('accept','review','natural','runtime'))]
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('pragma query_only=on')
for seq,ledger,raw in c.execute('select commit_seq,ledger_path,payload_json from outbox where commit_seq between 4494 and 4510'):
 if 'economic-loop-c01-governed-r10-child-01' not in raw:continue
 row=json.loads(raw)
 o['canonical'].append({'commit':seq,'ledger':ledger,'payload_sha256':hashlib.sha256(raw.encode()).hexdigest(),'record':row})
c.close()
print(json.dumps(o))
'''
o=context.run(code,60)
context.save('r48-continuation/economic-truth/publication/runtime-read.json',o)
print(json.dumps({'at':o['at'],'files':{k:{z:v[z] for z in ('sha256','bytes')} for k,v in o['files'].items()},'review_dirs':o['review_directories'],'events':[{'commit':e['commit'],'ledger':e['ledger'],'keys':list(e['record'])} for e in o['canonical']]},indent=2))
