"""Bounded, read-only source-reference proof for main's two-file reconciliation."""
import importlib.util
import json
from pathlib import Path
import prepare_publication as prep

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('continuation_readonly_context',HERE.parent/'context.py')
context=importlib.util.module_from_spec(spec);spec.loader.exec_module(context)
CODE=r'''
import ast,datetime,hashlib,json,os,re
from pathlib import Path
R=Path('/opt/quant-fabric');markers=('deepseek_harness_canary','local_worker_client','local-worker-client_windows_v1')
paths=sorted((R/'10_scripts').glob('*.py'))+[R/'06_services/cloud-hub-api/main.py']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True,
 'scope':['10_scripts/*.py','06_services/cloud-hub-api/main.py','proc command/cwd references only'],
 'scanned_files':0,'references':[],'direct_launch_references':[],'parse_errors':[]}
for p in paths:
 if p.is_symlink() or not p.is_file():continue
 raw=p.read_bytes();out['scanned_files']+=1
 text=raw.decode(errors='replace')
 if not any(x in text for x in markers):continue
 try:tree=ast.parse(text)
 except SyntaxError:
  out['parse_errors'].append(str(p));continue
 funcs=[n for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]
 matches=[]
 for line_no,line in enumerate(text.splitlines(),1):
  found=[x for x in markers if x in line]
  if not found:continue
  enclosing=[n for n in funcs if n.lineno<=line_no<=n.end_lineno]
  owner=min(enclosing,key=lambda n:n.end_lineno-n.lineno).name if enclosing else 'module'
  # Public project code only; bounded exact reference line, never config/env values.
  matches.append({'line':line_no,'function':owner,'markers':found,'code':line.strip()[:260]})
 out['references'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'matches':matches})
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  cmd=(p/'cmdline').read_bytes();cwd=os.readlink(p/'cwd')
 except (OSError,PermissionError):continue
 found=[x for x in markers if x.encode() in cmd]
 if found or '/11_packages/' in cwd:
  out['direct_launch_references'].append({'pid':int(p.name),'command_markers':found,
    'cwd_is_package_tree':'/11_packages/' in cwd,'executable':cmd.split(b'\0')[0].decode(errors='replace')})
out['limitations']=['Static bounded references are not proof against arbitrary dynamic imports. No task/package consumer was executed.']
print(json.dumps(out))
'''
if __name__=='__main__':
    result=context.run(CODE,90)
    out=HERE/'base-divergence/20260919T204305.968877Z'
    raw=prep.enc(result)+b'\n';prep.freeze(out/'consumer-proof-read-only.json',raw)
    print(json.dumps({'path':str(out/'consumer-proof-read-only.json'),'sha256':prep.sha(raw),
        'scanned_files':result['scanned_files'],'references':result['references'],
        'direct_launch_references':result['direct_launch_references'],'parse_errors':result['parse_errors']},indent=2))
