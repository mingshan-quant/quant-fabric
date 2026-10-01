"""Identity-gated read-only Hub capture, local append-only custody only."""
import importlib.util
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent
C = B.parent
spec = importlib.util.spec_from_file_location('guarded_continuation', C/'context.py')
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)

CODE = r'''
import datetime, hashlib, json, sqlite3, subprocess
from pathlib import Path
R = Path('/opt/quant-fabric')
name = '2026-09-19T21-30-21_local-01_current_task_terminal_release_economic-loop-supply-c01-diagnostic-v123-001.json'
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro', uri=True, timeout=5)
c.execute('PRAGMA query_only=ON')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(), 'guard':'host,instance,region,eipv4 verified by existing context', 'commits':[], 'files':{}, 'source_hits':[]}
for seq,ordinal,path,raw in c.execute('SELECT commit_seq,ordinal,ledger_path,payload_json FROM outbox WHERE commit_seq IN (4061,4062) ORDER BY commit_seq,ordinal'):
 out['commits'].append({'commit_seq':seq,'ordinal':ordinal,'ledger_path':path,'payload':json.loads(raw),'stored_payload_sha256':hashlib.sha256(raw.encode()).hexdigest()})
c.close()
for p in (R/'03_evidence/inbox'/name, R/'00_root_seed/current_root_package.json'):
 if p.is_file():
  raw=p.read_bytes();out['files'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
p=subprocess.run(['grep','-l','current_task_terminal_release',*[str(p) for p in (R/'10_scripts').glob('*.py')]],capture_output=True,text=True,timeout=15)
out['source_hits']=p.stdout.splitlines();out['search_exit']=p.returncode
for name in out['source_hits']:
 p=Path(name)
 if p.stat().st_size<1200000:
  raw=p.read_bytes();out['files'][name]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'text':raw.decode()}
print(json.dumps(out))
'''

if __name__ == '__main__':
    result = context.run(CODE, 80)
    p = context.save('terminal-release-integrity/p0.json', result)
    print(json.dumps({'path':str(p),'at':result['at'],'commits':result['commits'],
                      'source_hits':result['source_hits'],'file_hashes':{k:v['sha256'] for k,v in result['files'].items()}},indent=2))
