#!/usr/bin/env python3
"""Verify the import and run only audited, offline tests in a new workspace."""
import argparse
import ast
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

def module(path):
 spec=importlib.util.spec_from_file_location(path.stem,path)
 value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value

def run(root):
 root=Path(root).resolve(); guard=module(root/'tools/baseline_guard.py')
 integrity=guard.verify_manifest(root)
 if not integrity['ok']: raise ValueError('import integrity failure')
 # Syntax only: do not import the service, Worker, or any model/trading entry.
 count=0
 for f in (root/'runtime').rglob('*.py'):
  ast.parse(f.read_bytes(),filename=str(f));count+=1
 manifest=json.loads((root/'evidence/source-manifest.json').read_text())
 suffix='/grammar-propagation-r4/closure-r13/test_consumer_record.py'
 original=next(e['source'] for e in manifest['entries'] if e['source'].endswith(suffix))
 prefix=original.rsplit('/closure-r13/',1)[0]
 material=module(root/'tools/materialize_sources.py')
 results=[]
 workspace=root.parent/'.work'
 if workspace.is_symlink():raise ValueError('workspace symlink not allowed')
 workspace.mkdir(exist_ok=True)
 with tempfile.TemporaryDirectory(prefix='qf-offline-rebuild-',dir=workspace) as temp:
  staged=Path(temp)/'candidate'
  restored=material.materialize(root,prefix,staged)
  commands=[([sys.executable,'-B','-m','unittest','discover','-s',str(root/'tests'),'-p','test_baseline_guard.py','-q'],root),
            ([sys.executable,'-B','-m','unittest','discover','-s',str(root/'tests'),'-p','test_import_mappings.py','-q'],root),
            ([sys.executable,'-B','-m','unittest','test_consumer_record','-q'],staged/'closure-r13'),
            ([sys.executable,'-B','-m','unittest','test_retire_epoch_r13','-q'],staged/'receiver-terminal-r13')]
  for args,cwd in commands:
   result=subprocess.run(args,cwd=cwd,capture_output=True,text=True,timeout=60)
   results.append({'command':args,'exit_code':result.returncode,'stdout':result.stdout,'stderr':result.stderr})
   if result.returncode:raise RuntimeError(json.dumps(results))
 return {'schema_version':'source_offline_rebuild/1','fact_cutoff_utc':datetime.now(timezone.utc).isoformat(),
         'integrity':integrity,'runtime_python_parsed':count,'restored_sources':restored['files'],
         'tests':results,'python':sys.version,
         'network_scope':'no network/model commands invoked by harness; packet traffic not instrumented',
         'production_or_economic_execution':False}

if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('--root',default='.');ap.add_argument('--output')
 a=ap.parse_args(); result=run(a.root); encoded=json.dumps(result,ensure_ascii=False,indent=2)+'\n'
 if a.output:Path(a.output).write_text(encoded)
 print(encoded)
