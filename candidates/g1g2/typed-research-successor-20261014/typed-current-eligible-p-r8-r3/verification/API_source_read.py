"""Exact API source-reader CodeType over a scratch-file identity seam."""
import hashlib,json,os,stat,sys,tempfile,types
from pathlib import Path
HERE=Path(__file__).absolute().parent;sys.path.insert(0,str(HERE.parent/'runtime'))
sys.dont_write_bytecode=True
import qf_current_eligible_p_r8 as dispatch
from qf_typed_engine_r1.source import need
cases=[]
def passed(name):cases.append(dict(name=name,status='PASS'))
def refuse(name,call):
    try:call()
    except (ValueError,OSError):passed(name)
    else:raise AssertionError(name+'_accepted')
with tempfile.TemporaryDirectory(prefix='typed-API-source-reader-') as d:
    root=Path(d).absolute();path=root/'main.py';raw=b'# synthetic non-API source\n'+b'x'*200000
    path.write_bytes(raw)
    namespace=dict(Path=Path,need=need,stat=stat,os=os,hashlib=hashlib,API_SHA=hashlib.sha256(raw).hexdigest())
    fn=types.FunctionType(dispatch.read_API_source.__code__,namespace)
    assert fn(path)==raw
    passed('same_source_CodeType_accepts_200KB_API_text_with_fixed_hash_and_same_object_checks')
    alias=root/'alias.py';alias.symlink_to(path)
    refuse('symlink_not_a_source_file_alias',lambda:fn(alias))
    hard=root/'hard.py';os.link(path,hard)
    refuse('multi_link_source_not_a_private_API_identity',lambda:fn(path))
    hard.unlink();path.write_bytes(raw+b'changed')
    refuse('different_source_bytes_not_the_fixed_original',lambda:fn(path))
    path.write_bytes(b'x'*1048577)
    refuse('one_MiB_API_source_limit_retained',lambda:fn(path))
print(json.dumps(dict(schema='bounded_API_source_file_reader_author_r8',tests=len(cases),cases=cases,
    synthetic_hash_namespace_seam=True,actual_API=False,app_imported=False,production=False,Provider=False),indent=2))
