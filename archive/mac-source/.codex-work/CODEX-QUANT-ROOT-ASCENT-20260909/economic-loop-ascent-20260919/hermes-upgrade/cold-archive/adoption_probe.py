"""Read exact historical entrypoints and their scoped live callers; no replay."""
import json
from pathlib import Path

import control

B = Path(__file__).resolve().parent
SCOPE = json.loads((B / 'scope.json').read_text())
CODE = r'''
import ast,datetime,hashlib,json,os,re
from pathlib import Path
os.nice(19);os.sched_setaffinity(0,{max(os.sched_getaffinity(0))})
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
docs=[D/'hermes-upgrade/LIVE_CUTOVER_REPORT.md',D/'hermes-upgrade/FINAL_REPORT.md',
 D/'hermes-upgrade/INTEGRATION.md',D/'integrated-20260912/hermes-upgrade/INTEGRATION.md']
scripts=[D/'hermes-upgrade/live_cutover.py',D/'hermes-upgrade/real_state_rehearsal.py',
 D/'hermes-upgrade/cli_contract_probe.py',D/'integrated-20260912/hermes-upgrade/transaction.py',
 D/'integrated-20260912/hermes-upgrade/functional.py']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'reports':{},'scripts':{},
 'live_caller_hits':[],'ambiguous_basename_hits':[],'live_files_scanned':0,'bytes_read':0,'errors':[]}
for p in docs:
 raw=p.read_bytes();assert len(raw)<80000
 relevant=[]
 for i,line in enumerate(raw.decode().splitlines(),1):
  if re.search(r'(?i)secret|token|password|api.?key|credential|authorization|sk-',line):continue
  if re.search(r'(?i)rollback|restore|preimage|archive|retention|custody|回滚|恢复|归档|索引',line):
   relevant.append({'line':i,'text':line[:500]})
 out['reports'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'recovery_lines':relevant}
for p in scripts:
 raw=p.read_bytes();assert len(raw)<100000
 tree=ast.parse(raw);functions=[n.name for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]
 main_guards=[n.lineno for n in tree.body if isinstance(n,ast.If) and '__name__' in ast.unparse(n.test)]
 out['scripts'][str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'top_level_functions':functions,'main_guard_lines':main_guards}
patterns={str(p):[str(p).encode(),str(p.relative_to(D)).encode()] for p in scripts}
for text in SCOPE['static_paths']:
 p=Path(text)
 if not p.is_file():continue
 size=p.stat().st_size
 if size>600000 or out['bytes_read']+size>16000000:out['errors'].append('CAP');continue
 raw=p.read_bytes();out['bytes_read']+=len(raw);out['live_files_scanned']+=1
 for script,values in patterns.items():
  lines=[i for i,line in enumerate(raw.splitlines(),1) if any(v in line for v in values)]
  if lines:out['live_caller_hits'].append({'path':text,'script':script,'lines':lines,'sha256':hashlib.sha256(raw).hexdigest()})
  elif Path(script).name.encode() in raw:
   out['ambiguous_basename_hits'].append({'path':text,'script_basename':Path(script).name,'sha256':hashlib.sha256(raw).hexdigest()})
print(json.dumps(out))
'''
result = control.context.run('SCOPE=' + repr(SCOPE) + '\n' + CODE, 75)
(B / 'adoption-probe.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
