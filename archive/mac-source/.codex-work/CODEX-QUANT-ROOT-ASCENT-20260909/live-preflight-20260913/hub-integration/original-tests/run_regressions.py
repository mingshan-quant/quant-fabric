"""Run retained Hub behavior suites against the actual successor modules."""
import importlib.util,io,json,os,sys,unittest,hashlib,ast
from pathlib import Path

B=Path(__file__).resolve().parents[1];P=B.parent/'paired-readiness-20260913'
sys.path[:0]=[str(B/'hub/candidate/10_scripts'),str(B/'preimage/10_scripts'),str(P/'hub/live/10_scripts')]
os.environ['QF_ROOT']=str(P/'hub/synthetic-roots/unbound-forbidden')
os.environ['QF_TEST_VARIANT']='candidate'
import paired_research_contract,research_program_controller,paired_program_runtime,safe_task_ingestion,worker_dispatch_gate
spec=importlib.util.spec_from_file_location('retained_hub_behavior',P/'hub/test_closure.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
fixtures=B/'hub/retained-fixtures';fixtures.mkdir(exist_ok=True)
api=B/'hub/candidate/06_services/cloud-hub-api/main.py';raw=api.read_text();lines=raw.splitlines(keepends=True)
functions={n.name:''.join(lines[n.lineno-1:n.end_lineno]) for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)}
edges=json.loads((P/'hub/api-edges.json').read_bytes())
for item in edges['functions']:
    if item['name'] in functions:item['source']=functions[item['name']]
edges.update(path=str(api),sha256=hashlib.sha256(api.read_bytes()).hexdigest())
(fixtures/'api-edges.json').write_text(json.dumps(edges))
candidate=fixtures/'candidate/api/claim_task_atomically.py';candidate.parent.mkdir(parents=True,exist_ok=True)
candidate.write_text(functions['claim_task_atomically'])
m.HUB=fixtures
assert Path(m.gate.__file__).resolve()==B/'hub/candidate/10_scripts/paired_research_contract.py'
assert Path(m.controller.__file__).resolve()==B/'hub/candidate/10_scripts/research_program_controller.py'
stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(m))
out={'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),
     'pass':result.wasSuccessful(),'output':stream.getvalue(),'production_effects':False,
     'modules':[{ 'path':v.__file__,'sha256':hashlib.sha256(Path(v.__file__).read_bytes()).hexdigest()} for v in [m.gate,m.controller,m.recovery,m.intake,m.core]]}
p=B/'hub/retained-regression.json'
if p.exists():p=B/'hub'/('retained-regression-'+hashlib.sha256(json.dumps(out,sort_keys=True).encode()).hexdigest()[:12]+'.json')
p.write_text(json.dumps(out,indent=2))
print(stream.getvalue());sys.exit(0 if result.wasSuccessful() else 1)
