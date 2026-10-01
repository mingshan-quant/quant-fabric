from collect import context
import json

CODE = r'''
import datetime,hashlib,json,os,sqlite3,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');name='2026-09-19T21-30-21_local-01_current_task_terminal_release_economic-loop-supply-c01-diagnostic-v123-001.json'
target='5ee8d1d71ab7ff61daed0811391e298899cd758c8f8f6d1761583cba7c27f373'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'consumer_hits':{},'recovery_candidates':[], 'exact_raw_copies':[], 'search_scope':[]}
paths=list((R/'10_scripts').glob('*.py'))+[R/'06_services/cloud-hub-api/main.py']
for p in paths:
 text=p.read_text(errors='replace')
 lines=[{'line':i,'text':line} for i,line in enumerate(text.splitlines(),1) if any(x in line for x in ('recovery_evidence','current_task_terminal_release','evidence_custody','custody_map','stored_as'))]
 if lines:out['consumer_hits'][str(p)]={'sha256':hashlib.sha256(text.encode()).hexdigest(),'lines':lines[:70]}
roots=[R/'03_evidence',R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909',R/'08_backups']
seen=0; scanned_bytes=0
for root in roots:
 out['search_scope'].append(str(root))
 for parent,dirs,files in os.walk(root,followlinks=False):
  dirs[:]=[d for d in dirs if d not in ('venv','.venv','node_modules','.git','__pycache__')]
  for filename in files:
   p=Path(parent)/filename
   if p.is_symlink():continue
   size=p.stat().st_size
   # Only exact incident filename/hash identities or same-size terminal-release raws.
   if name not in filename and target not in filename and not ('current_task_terminal_release' in filename and size==1494):continue
   seen+=1
   if size>1048576:continue
   raw=p.read_bytes();scanned_bytes+=len(raw);sha=hashlib.sha256(raw).hexdigest()
   out['recovery_candidates'].append({'path':str(p),'sha256':sha,'bytes':len(raw)})
   if sha==target:out['exact_raw_copies'].append({'path':str(p),'sha256':sha,'text':raw.decode()})
out['candidate_files_read']=seen;out['candidate_bytes_read']=scanned_bytes
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON')
out['custody_ledger_rows']=[{'commit_seq':s,'ledger_path':l,'payload':json.loads(p)} for s,l,p in c.execute('SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE payload_json LIKE ? OR payload_json LIKE ?',( '%'+name+'%', '%'+target+'%'))]
c.close()
out['archive_gap']='Compressed archives are inventoried by existing custody references, not exhaustively unpacked; absence here does not prove total loss.'
print(json.dumps(out))
'''
result=context.run(CODE,100)
p=context.save('terminal-release-integrity/custody-p0.json',result)
print(json.dumps({'path':str(p),'consumer_files':list(result['consumer_hits']),'candidate_files_read':result['candidate_files_read'],
                  'exact_raw_copies':result['exact_raw_copies'],'custody_rows':result['custody_ledger_rows']},indent=2))
