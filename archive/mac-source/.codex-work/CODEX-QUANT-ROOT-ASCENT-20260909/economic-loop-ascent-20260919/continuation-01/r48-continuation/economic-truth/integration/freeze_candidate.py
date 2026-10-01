"""Local deterministic candidate freeze; stage report copies only when requested."""
import ast
import datetime
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

H=Path(__file__).resolve().parent;C=H.parents[2]
sys.path[:0]=[str(H),str(C)]
from context import save,stage_files
import test_integration as test

if __name__=='__main__':
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(test))
    if not result.wasSuccessful():raise SystemExit(stream.getvalue())
    for name in ('research_development_supply.py','governance_feedback_v2_candidate.py'):
        compile((H/name).read_text(),str(H/name),'exec')
    report={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
      'tests_run':result.testsRun,'success':result.wasSuccessful(),'output':stream.getvalue(),
      'transport_cases':test.PROOFS,'authority_acceptance':False,'production_writes':False,
      'model_calls':0,'new_economic_executions':0}
    save(str(H.relative_to(C))+'/regression-results.json',report)
    files=sorted(p for p in H.iterdir() if p.is_file() and p.suffix!='.pyc' and p.name not in ('integration-manifest.json','integration-stage-receipt.json'))
    manifest={'at':report['at'],'scope':'C01/R48 sidecar candidates only',
      'base_supply_sha256':hashlib.sha256((H.parents[1]/'preimage/research_development_supply.py').read_bytes()).hexdigest(),
      'files':[{'name':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}for p in files]}
    m=save(str(H.relative_to(C))+'/integration-manifest.json',manifest)
    print(json.dumps({'tests':result.testsRun,'max_argv':max(x['conservative_argv_utf16_units']for x in test.PROOFS),
      'manifest_sha256':hashlib.sha256(m.read_bytes()).hexdigest(),
      'candidate_hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in files if p.name in ('research_development_supply.py','governance_feedback_v2_candidate.py')}},indent=2),flush=True)
    if '--stage' in sys.argv:
        receipt=stage_files(files+[m])
        r=save(str(H.relative_to(C))+'/integration-stage-receipt.json',receipt)
        print(json.dumps(stage_files([r])))
