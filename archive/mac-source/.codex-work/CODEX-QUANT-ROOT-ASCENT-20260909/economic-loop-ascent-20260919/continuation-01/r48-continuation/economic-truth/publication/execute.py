"""Publish the delegated source with the installed, single-owner consumers."""
import base64
import gzip
import json
import subprocess
import sys
from pathlib import Path
from prepare import HERE,C,io,REMOTE_H
sys.path.insert(0,str(C))
import context
context.SSH.insert(1,'-C')

def main():
    test=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s',str(HERE),'-p','test_commit.py','-v'],capture_output=True,text=True)
    io.frozen(HERE/'test-results.json',io.encoded({'returncode':test.returncode,'stdout':test.stdout,'stderr':test.stderr,'scope':'SOURCE_CHECKPOINT_OFFLINE_NOT_INDEPENDENT_ACCEPTANCE'}))
    if test.returncode:raise RuntimeError('local_tests_failed')
    paths=list((HERE/'prepared').iterdir())+[HERE/n for n in ['commit_knowledge.py','test-results.json','test_commit.py','fresh-read.json','runtime-read.json']]
    paths += [HERE.parent/n for n in ['append-only-correction.json','independent-arithmetic.json','raw-recomputation.json']]
    records={str(p.relative_to(HERE.parent)):{'sha256':io.sha(p.read_bytes()),'body':base64.b64encode(p.read_bytes()).decode()} for p in paths}
    packed=base64.b64encode(gzip.compress(io.encoded(records))).decode()
    code='BASE='+repr(str(REMOTE_H))+'\nPACKED='+repr(packed)+'\n'+r'''
import base64,gzip,hashlib,importlib.util,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);W=B.parent;C=W.parent
sys.dont_write_bytecode=True
s=importlib.util.spec_from_file_location('io',C.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
files=json.loads(gzip.decompress(base64.b64decode(PACKED)))
staged=[]
for name,row in files.items():
 p=B/name
 assert p.resolve().is_relative_to(B.resolve()) and not p.is_symlink()
 raw=base64.b64decode(row['body']);assert io.sha(raw)==row['sha256']
 io.frozen(p,raw);staged.append({'path':str(p),'sha256':io.sha(p.read_bytes()),'bytes':len(raw)})
sys.path.insert(0,str(R/'10_scripts'))
from qf_knowledge_publication import contract,publisher
import mission_live_facts as facts
s=importlib.util.spec_from_file_location('knowledge_commit',B/'publication/commit_knowledge.py');h=importlib.util.module_from_spec(s);s.loader.exec_module(h)
result=h.apply(R,B/'publication/prepared',io,facts,contract,publisher)
print(json.dumps({'staged':staged,'commit':result}))
'''
    receipt=context.run(code,150)
    io.frozen(HERE/'source-commit-readback.json',io.encoded(receipt))
    print(json.dumps({'packed_bytes':len(packed),'files':len(paths),'result':receipt['commit']},indent=2))

if __name__=='__main__':main()
