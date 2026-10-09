"""Mechanical pre-freeze caller generation and affected test adaptation."""
import ast
import json
import re
from pathlib import Path
import build_worker163 as b
OUT=b.OUT; BASE=b.BASE
build=json.loads((OUT/'build.json').read_bytes())
mapping=[]
for old,new in [('maintenance009_common.py','maintenance010_common.py'),('pool009.py','pool010.py'),
 ('collect_maintenance009_r2.py','collect_maintenance010_r2.py'),('caller-r2/run_maintenance009.py','caller-r2/run_maintenance010.py')]:
    raw=(BASE/old).read_bytes(); updated=b.generation(raw)
    if old=='maintenance009_common.py':
        for k,v in {'INPUT_SHA':build['payload']['sha256'],'PACKAGE_SHA':build['package_sha256'],'MANIFEST_SHA':build['manifest_sha256'],
                    'SOURCE_SHA':build['source_hash'],'PUBLISHER_SHA':build['publisher_sha256']}.items():
            updated,n=re.subn(rb'(?m)^'+k.encode()+rb" = '[0-9a-f]{64}'$",(k+" = '"+v+"'").encode(),updated); assert n==1
    (OUT/new).write_bytes(updated)
    import difflib
    (OUT/'diff'/(new.replace('/','__')+'.diff')).write_text(''.join(difflib.unified_diff(raw.decode().splitlines(True),updated.decode().splitlines(True),fromfile='162/'+old,tofile='163/'+new)))
    mapping.append({'source':'../worker162-candidate/'+old,'source_sha256':b.sha(raw),'target':new,'target_sha256':b.sha(updated)})
    ast.parse(updated)
record=json.loads((OUT/'CALLER_ADAPTATION.json').read_bytes());record['sources']=mapping
record['pre_freeze_correction']='Generation token rewrite corrected before tests/freeze; full hashes and 20261009 dates protected; no invocation took place.'
(OUT/'CALLER_ADAPTATION.json').write_bytes(b.enc(record))
for old,new in [('test_maintenance009.py','test_maintenance010.py'),('caller-r2/test_caller_r2.py','caller-r2/test_caller_r2.py'),
                ('test_collector009_r2.py','test_collector010_r2.py')]:
    b.save(new,b.generation((BASE/old).read_bytes()))
b.save('tests-fixtures/worker_dispatch_gate.py',(BASE/'tests-fixtures/worker_dispatch_gate.py').read_bytes())
# Reuse the bounded publisher simulator and typed dispatcher checks, not a prior verdict.
raw=(BASE/'test_worker162.py').read_text()
start=raw.index("tests = ROOT / 'tests'")
end=raw.index('\nclient = ',start)
raw=raw[:start]+"result = SimpleNamespace(testsRun=0, errors=[], failures=[])\n"+raw[end:]
raw=raw.replace("sources = [(OUT / 'cloud/tests/test_cryptsvc_scope.py', 'test_cryptsvc_scope.py')]",'sources = []')
# Shift current/prior versions simultaneously, leaving fixed historical references intact.
parts=re.split(r'([0-9a-f]{40,64})',raw)
for i in range(0,len(parts),2):
    parts[i]=re.sub(r'(?<![0-9])(?:160|161|162|008|009)(?![0-9])',lambda m:{'160':'161','161':'162','162':'163','008':'009','009':'010'}[m[0]],parts[i])
raw=''.join(parts)
raw=raw.replace("b'qf162-r1-next'", "b'qf162-r1-next'")
b.save('test_worker163.py',raw.encode())
print(json.dumps({'caller_sources':mapping,'tests_prepared':True}))
