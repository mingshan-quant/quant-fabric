"""Fixed fresh -I/-S parent entry. No new controller; original receiver.run,
locks, queue, Git backend and status return remain authoritative for custody.
Never installs the child OS filter here. Observer byte-pins this source first.
"""
import hashlib
import json
import math
import time
import os
from pathlib import Path
import sys
import types

PREFIX='10_scripts/github_delivery_state_r5'
LOADER_SHA='baeb9c95bae7ddc615d115bbc26e87dd2db0ed6075a540731b29680c866e4744'
PARENT_ENTRY='/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11'
PARENT_SHA='6759dcc6aa5a3fe3377349092f92f6700f1f79017294c1d0085009eb8802cb1e'
PARENT_SIZE=21609352
PARENT_BINDING={'schema':'quant-fabric/state-parent-interpreter/1','entry':PARENT_ENTRY,'sha256':PARENT_SHA,'size_bytes':PARENT_SIZE}

def require(ok,why):
    if not ok:raise ValueError('state_parent_start:'+why)

def prepare(root,release_sha,outer_deadline):
    require(type(outer_deadline) is float and math.isfinite(outer_deadline) and outer_deadline>time.monotonic(),'ORIGINAL_OUTER_DEADLINE_REQUIRED')
    root=Path(root);require(root.is_absolute() and root.resolve(strict=True)==root,'ROOT_PATH')
    require(sys.executable==PARENT_ENTRY,'ACTUAL_PARENT_ENTRY')
    python=Path(PARENT_ENTRY);require(python.resolve(strict=True)==python and python.stat().st_size==PARENT_SIZE and
        hashlib.sha256(python.read_bytes()).hexdigest()==PARENT_SHA,'ACTUAL_PARENT_BINARY_PIN')
    loader=root/PREFIX/'trusted_parent.py';require(loader.resolve(strict=True)==loader,'FIXED_LOADER_PATH')
    raw=loader.read_bytes();require(len(raw)<=65536 and hashlib.sha256(raw).hexdigest()==LOADER_SHA,'FIXED_LOADER_SOURCE_PIN')
    m=types.ModuleType('_trusted_state_parent');m.__file__=str(loader);exec(compile(raw,str(loader),'exec'),m.__dict__)
    bound=m.BoundParent(root,root/PREFIX/'release.json',release_sha)
    cfgpath=root/'09_configs/github-delivery/receiver.json'
    cfgraw=m.read(cfgpath);config=json.loads(cfgraw)
    receipt=json.loads(m.read(root/'04_reports/github_delivery_receiver_install/receipt.json'))
    require(hashlib.sha256(cfgraw).hexdigest()==receipt['config_sha256'],'CONFIG_INSTALLED_PIN')
    require(config.get('readonly_parent')==PARENT_BINDING and config.get('readonly_launch')==bound.document['launch_contract'],'CONFIG_PARENT_OR_LAUNCH_CONFLICT')
    child=config.get('readonly_state');require(type(child) is dict and child.get('root')==str(root) and
        child.get('source_dir')==str(root/PREFIX/'reader') and child.get('modules')==bound.document['child_modules'],'SHARED_CHILD_MAPPING_CONFLICT')
    receiver=bound.load()
    try:
        # Actual source_binding pins the distinct reader venv ENTRY and binary.
        bound.modules['reader_process.py'].launch_binding(child,config['readonly_launch'])
        bound.assert_intact();receiver._bound_parent_guard=bound;receiver._state_release=bound.document
        receiver._state_outer_deadline=outer_deadline
        return bound,receiver,config
    except BaseException:bound.close();raise

def main():
    bound=None
    try:
        require(len(sys.argv)==4,'FIXED_START_ARGUMENTS')
        bound,receiver,config=prepare(sys.argv[1],sys.argv[2],float(sys.argv[3]))
        # Original receiver takes this same verified in-memory config; no second
        # unobserved config read or script namespace identity.
        bound.assert_intact();result=receiver.run(config);bound.assert_intact()
        print(json.dumps(result,sort_keys=True));return 1 if result['status']=='FAILED_CLOSED' else 0
    except Exception as exc:
        print(json.dumps({'status':'FAILED_CLOSED','reason':'BOUND_PARENT_START_OR_IO_FAILED','error_class':type(exc).__name__,
            'production_execution':False,'economic_evidence_created':False,'independent_acceptance':False}));return 2
    finally:
        if bound is not None:bound.close()

if __name__=='__main__':raise SystemExit(main())
