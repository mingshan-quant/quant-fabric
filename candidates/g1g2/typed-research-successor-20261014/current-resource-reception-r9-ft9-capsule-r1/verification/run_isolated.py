"""Materialize unchanged fixture dependencies and run in a fresh temp workspace.

Source-owned synthetic fixtures only. No SDK/app/Windows/DB/network imports.
"""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='ft9-received-source-') as scratch:
    workspace=Path(scratch);candidate=workspace/HERE.name
    shutil.copytree(HERE,candidate,ignore=shutil.ignore_patterns('__pycache__','dependencies'))
    deps=json.loads((HERE/'verification/DEPENDENCIES.json').read_bytes())
    for row in deps['members']:
        raw=(HERE/row['delivery_path']).read_bytes()
        assert len(raw)==row['bytes'] and hashlib.sha256(raw).hexdigest()==row['sha256']
        relative=Path(row['original_workspace_relative_path'])
        assert not relative.is_absolute() and '..' not in relative.parts
        path=workspace/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
    runs=[]
    for name in ('received','transport_protocol','controller','assembly','capacity','cost_edges'):
        result=subprocess.run([sys.executable,'-B',str(candidate/'verification'/('test_'+name+'.py'))],
                              cwd=candidate,capture_output=True,timeout=60,check=False)
        if result.returncode:
            sys.stdout.buffer.write(result.stdout);sys.stderr.buffer.write(result.stderr)
            raise SystemExit(result.returncode)
        runs.append({'test':name,'exit_code':0,'stdout_sha256':hashlib.sha256(result.stdout).hexdigest(),
                     'result':json.loads(result.stdout)})
    print(json.dumps({'schema':'FT9_self_contained_source_fixture_run_r1','runs':runs,
                      'production_calls':0,'actual_native_qualification':False},sort_keys=True))
