"""After exec: pin helper + four roles, load fixed bytes, install OS guard,
then and only then consume the supplied typed query. No DB/header read before guard.
Bootstrap must byte-pin this source before exec. stdin binding is original parent,
never selected from a control request. Native parent retains legitimate Git writes.
"""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import types

ROLES=('runtime_visibility.py','canonical_headers.py','readonly_sources.py','state_consumer.py')
PREFIX='10_scripts/github_delivery_state_r5'

def require(ok,why):
    if not ok:raise ValueError('readonly_child:'+why)

def digest(raw):return hashlib.sha256(raw).hexdigest()
def read(path):
    p=Path(path);require(p.is_absolute() and p.resolve(strict=True)==p,'PATH_ALIAS')
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        a=os.fstat(f.fileno());require(stat.S_ISREG(a.st_mode) and a.st_size<=65536,'SOURCE_BOUND')
        raw=f.read(65537);b=os.fstat(f.fileno())
        require(len(raw)<=65536 and (a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns,a.st_ctime_ns)==
            (b.st_dev,b.st_ino,b.st_size,b.st_mtime_ns,b.st_ctime_ns),'SOURCE_DRIFT')
        return raw

def unique(pairs):
    result={}
    for k,v in pairs:require(k not in result,'DUPLICATE_KEY');result[k]=v
    return result

def run(incoming):
    require(type(incoming) is dict and set(incoming)=={'binding','query','preobservations','os_guard_sha256'},'INPUT_SHAPE')
    cfg=incoming['binding'];require(type(cfg) is dict and set(cfg)=={'schema','root','source_dir','python','python_sha256','modules'},'BINDING_SHAPE')
    root,folder,python=map(Path,(cfg['root'],cfg['source_dir'],cfg['python']))
    require(cfg['schema']=='quant-fabric/runtime-state-reader-binding/1' and root.is_absolute() and root.resolve(strict=True)==root,'ROOT_BINDING')
    require(folder==root/PREFIX/'reader' and folder.resolve(strict=True)==folder and
            {p.name for p in folder.iterdir()}==set(ROLES),'FIXED_CLOSED_READER_DIRECTORY')
    require(type(cfg['modules']) is dict and set(cfg['modules'])==set(ROLES),'FIXED_ROLE_CLOSURE')
    # Python sys.executable keeps actual venv entry; resolved binary is separate proof.
    require(str(python)==sys.executable and python.is_absolute() and os.path.normpath(str(python))==str(python) and
            digest(python.resolve(strict=True).read_bytes())==cfg['python_sha256'],'ACTUAL_PYTHON_ENTRY_OR_PIN')
    bodies={n:read(folder/n) for n in ROLES}
    require(all(digest(bodies[n])==cfg['modules'][n] for n in ROLES),'ROLE_SOURCE_PIN')
    guard_path=root/PREFIX/'os_guard.py';guard_raw=read(guard_path)
    require(digest(guard_raw)==incoming['os_guard_sha256'],'OS_GUARD_SOURCE_PIN')
    require(not any(n[:-3] in sys.modules for n in ROLES),'FOREIGN_CACHED_ROLE')
    modules={}
    for n in ROLES:
        m=types.ModuleType(n[:-3]);m.__file__=str(folder/n);sys.modules[n[:-3]]=m;modules[n]=m
        exec(compile(bodies[n],m.__file__,'exec'),m.__dict__)
    guard=types.ModuleType('_fixed_readonly_os_guard');guard.__file__=str(guard_path)
    exec(compile(guard_raw,str(guard_path),'exec'),guard.__dict__)
    consumer=modules['state_consumer.py'];v=modules['runtime_visibility.py'];readers=modules['readonly_sources.py']
    consumer.validate_query(incoming['query'],readers.utc_now())
    pre=incoming['preobservations'];require(type(pre) is dict and set(pre)<={'services','report_summary'},'PREOBSERVATION_ROLES')
    protection=guard.install()  # Irreversible CHILD ONLY; exec already finished.
    response=consumer.consume(incoming['query'],root=str(root),service_observation=pre.get('services'),report_observation=pre.get('report_summary'))
    consumer.validate_response(incoming['query'],response,readers.utc_now())
    require(all(read(folder/n)==bodies[n] and sys.modules.get(n[:-3]) is modules[n] and modules[n].__file__==str(folder/n) for n in ROLES),'ACTUAL_ROLE_DRIFT')
    require(read(guard_path)==guard_raw,'OS_GUARD_SOURCE_CHANGED')
    return {'schema':'quant-fabric/protected-state-reader-result/1','response':response,'protection':protection,
            'source_binding_after':True,'production_source_writes':0}

def main():
    try:
        raw=sys.stdin.buffer.read(32769);require(len(raw)<=32768,'INPUT_BOUND')
        result=run(json.loads(raw,object_pairs_hook=unique))
        output=(json.dumps(result,sort_keys=True)+'\n').encode();require(len(output)<=65536,'OUTPUT_BOUND')
        sys.stdout.buffer.write(output);return 0
    except Exception as exc:
        # Preserve class and bounded known reason, never raw payload/credential.
        why=str(exc) if isinstance(exc,ValueError) and str(exc).startswith(('readonly_child:','readonly_filter:')) else 'CHILD_IO_OR_VALIDATION_FAILED'
        print(json.dumps({'schema':'quant-fabric/protected-state-reader-failure/1','status':'FAILED_CLOSED','error_class':type(exc).__name__,'reason':why}));return 2

if __name__=='__main__':raise SystemExit(main())
