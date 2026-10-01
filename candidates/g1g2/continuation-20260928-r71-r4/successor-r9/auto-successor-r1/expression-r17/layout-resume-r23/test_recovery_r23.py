"""Actual guarded restore closure under absent/owned/foreign partial writes."""
import ast
import json
from pathlib import Path
import tempfile
import types
import hashlib
from unittest.mock import Mock

HERE=Path(__file__).resolve().parent
def require(ok,why):
    if not ok:raise ValueError(why)

def main():
    require((HERE/'deploy_accepted.py').read_bytes()==(HERE/'deploy_accepted_r23.py').read_bytes(),
        'tested_restore_is_actual_deployment_helper')
    tree=ast.parse((HERE/'deploy_accepted_r23.py').read_bytes())
    functions=[n for n in ast.walk(tree)if isinstance(n,ast.FunctionDef)and n.name=='restore']
    require(len(functions)==1,'unique_exact_closure')
    results={}
    with tempfile.TemporaryDirectory()as folder:
        root=Path(folder).resolve();registry=root/'registry';registry.write_bytes(b'before')
        target=root/'candidate';callback=Mock()
        namespace={'U':types.SimpleNamespace(require=require,raw=lambda p:p.read_bytes()),
            'changed':{target:b'candidate'},'original_restore':callback}
        exec(compile(ast.Module(body=functions,type_ignores=[]),'actual_restore','exec'),namespace)
        restore=namespace['restore']
        restore({target:None},registry,b'before',b'after');results['absent_new_file']=callback.call_count==1
        target.write_bytes(b'candidate');restore({target:None},registry,b'before',b'after')
        results['owned_new_file']=callback.call_count==2
        target.write_bytes(b'foreign')
        try:restore({target:None},registry,b'before',b'after')
        except ValueError:results['foreign_bytes_rejected']=callback.call_count==2
        target.write_bytes(b'old');restore({target:(b'old',0o644)},registry,b'before',b'after')
        results['unchanged_old_file']=callback.call_count==3
        registry.write_bytes(b'foreign')
        try:restore({target:(b'old',0o644)},registry,b'before',b'after')
        except ValueError:results['foreign_registry_rejected']=callback.call_count==3
    require(len(results)==5 and all(results.values()),'recovery_families')
    value={'tests':results,'passed':5,'source_sha256':hashlib.sha256((HERE/'deploy_accepted.py').read_bytes()).hexdigest(),
        'actual_process_restart':False,
        'production_failure_injection':False,'database_restored':False}
    path=HERE/'recovery-r23-test.json'
    with path.open('x')as stream:json.dump(value,stream,sort_keys=True,indent=2)
    print(json.dumps(value))

if __name__=='__main__':main()
