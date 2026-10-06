"""Materialize EXACT four reader roles to a NEW isolated directory only.

No DB/service/Root/config/control modification. Assembly is not adoption or an
OS qualification. Supply the already-custodied r2 projector, never Git code exec.
"""
import argparse
import hashlib
import json
from pathlib import Path
import os

PROJECTOR_SHA='11d9cabc392909213571e64093936c7b1c9d1060fb364a02960577678d2be99a'

def assemble(projector,out,*,project_root,python):
    base=Path(__file__).parent/'candidate';projector,out,root,python=map(Path,(projector,out,project_root,python))
    if out.exists() or out.is_symlink():raise ValueError('NEW_READER_DIRECTORY_REQUIRED')
    if not all(p.is_absolute() and str(p)==os.path.normpath(str(p)) for p in (out,root,python)) or not out.is_relative_to(root):
        raise ValueError('EXPLICIT_READER_MAPPING_REQUIRED')
    raw=projector.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=PROJECTOR_SHA:raise ValueError('FIXED_R2_PROJECTOR_PIN')
    inputs={'runtime_visibility.py':raw}
    for name in ['canonical_headers.py','readonly_sources.py','state_consumer.py']:inputs[name]=(base/name).read_bytes()
    out.mkdir(parents=False,mode=0o700)
    for name,b in inputs.items():
        p=out/name;p.write_bytes(b);p.chmod(0o444)
    out.chmod(0o555)
    return {'schema':'quant-fabric/runtime-state-reader-binding/1','root':str(root),'source_dir':str(out),
        'python':str(python),'python_sha256':hashlib.sha256(python.resolve(strict=True).read_bytes()).hexdigest(),
        'modules':{name:hashlib.sha256(b).hexdigest() for name,b in inputs.items()}}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--projector',required=True);parser.add_argument('--out',required=True)
    parser.add_argument('--project-root',required=True);parser.add_argument('--python',required=True);args=parser.parse_args()
    print(json.dumps(assemble(args.projector,args.out,project_root=args.project_root,python=args.python),sort_keys=True))

if __name__=='__main__':main()
