"""Only the null/blank identity finding is retested here."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
PARENT=HERE.parent
BASE=PARENT.parent.parent
expected='cee5af0d2d8dff55696148a4af318535c23a36f93e64a270f38dbf8be4653800'
raw=(BASE/'candidate/original_export_custody.py').read_bytes()
assert hashlib.sha256(raw).hexdigest()==expected
snapshot=HERE/'original_export_custody.py'
assert not snapshot.exists()
snapshot.write_bytes(raw)
spec=importlib.util.spec_from_file_location('original_export_custody',snapshot)
g=importlib.util.module_from_spec(spec)
sys.modules['original_export_custody']=g
spec.loader.exec_module(g)

# Reuse our exact independent received-input construction and mutations, not
# builder tests. Extract only selected AST nodes; no prior top-level pin/write.
tree=ast.parse((PARENT/'challenge.py').read_text())
names={'sha','write','load','probe','received','missing','paired'}
nodes=[]
for node in tree.body:
    if isinstance(node,(ast.Import,ast.ImportFrom)):
        if isinstance(node,ast.ImportFrom) and node.module=='unittest.mock': continue
        if isinstance(node,ast.Import) and any(a.name=='qf_original_export_recovery' for a in node.names): continue
        nodes.append(node)
    elif isinstance(node,ast.FunctionDef) and node.name in names: nodes.append(node)
    elif isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id in {'tid','ident','claim','runtime','body','index'} for t in node.targets):nodes.append(node)
    elif isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='raw' for t in node.targets) and getattr(node,'lineno',999)<80:nodes.append(node)
import types
ns=dict(HERE=HERE,OUT=HERE/'sandbox',root=HERE/'sandbox/hub',g=g,RESULTS=[],recovery=types.SimpleNamespace(RecoveryError=ValueError))
exec(compile(ast.Module(body=nodes,type_ignores=[]),'exact-independent-fixture-extraction','exec'),ns)
ns['write'](ns['root']/'03_evidence/inbox/synthetic.json',ns['raw'])
probe=ns['probe'];received=ns['received'];paired=ns['paired']
probe('valid_new_claim',received)
probe('missing_claim_and_generation',lambda:received(ns['missing']),'rejected')
for key in ('claim_id','worker_generation'):
    for label,value in [('null',None),('blank',''),('whitespace',' ')]:
        probe(key+'_'+label,lambda key=key,value=value:received(lambda c,i:paired(c,i,key,value)),'rejected')
probe('old_claim',lambda:received(lambda c,i:paired(c,i,'claim_id',g.OLD_CLAIM)),'rejected')
probe('generation_mismatch',lambda:received(lambda c,i:i['producer_attestation']['runtime_identity'].update(runtime_instance_id='different')),'rejected')

# Execute only the previously independent full canonical fixture probe block
# against this successor. Its setup remains the frozen synthetic builder input.
import tempfile
tempfile.tempdir=str(HERE/'sandbox')
fixtures=ns['load']('frozen_builder_fixture',PARENT/'snapshot/main-final/tests/test_original_custody.py')
f=fixtures.Custody();f.setUp()
ns.update(f=f,index=ns['index'],tid=ns['tid'])
try:
    block=next(n for n in tree.body if isinstance(n,ast.Try) and any(isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='before' for t in x.targets) for x in n.body))
    start=next(i for i,n in enumerate(block.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='inventory_claim' for t in n.targets))
    exec(compile(ast.Module(body=block.body[start:],type_ignores=[]),'exact-full-recover-negative-replay','exec'),ns)
finally:f.doCleanups()
results=ns['RESULTS']
assert len(results)==11 and all(r['met_expectation'] for r in results),results
seal=dict(source_sha256=expected,current_source_sha256=hashlib.sha256((BASE/'candidate/original_export_custody.py').read_bytes()).hexdigest(),named_probes=len(results),all_expectations_met=True,prior_report_sha256=hashlib.sha256((PARENT/'REPORT.md').read_bytes()).hexdigest(),prior_seal_sha256=hashlib.sha256((PARENT/'FINAL_SEAL.json').read_bytes()).hexdigest(),formal_acceptance=False)
seal['artifacts']=[dict(path=str(p.relative_to(HERE)),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(HERE.rglob('*')) if p.is_file()]
(HERE/'SEAL.json').write_text(json.dumps(seal,indent=2)+'\n')
print(json.dumps(seal))
