"""Model-free R5 delta plus unchanged R4/R3 regression and preimage replay."""
import argparse
import datetime
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

B=Path(__file__).resolve().parent
R4=B.parent/'supply-completion-r4'
sys.dont_write_bytecode=True

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m)
    return m

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--variant',choices=('candidate','preimage'),default='candidate')
    args=parser.parse_args()
    out=B/'qualification'/(datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+args.variant)
    out.mkdir(parents=True);(out/'isolated-state').mkdir();tempfile.tempdir=str(out/'isolated-state')
    r3=load('qualify',R4/'baseline/r3/qualify.py');r3.bootstrap('candidate')
    load('research_development_supply',B/args.variant/'research_development_supply.py')
    suite=r3.load_existing()
    old=load('test_r3',R4/'baseline/r3/tests/test_r3.py')
    for name in ('FeedbackTests','FailureSettlementTests','RecoveryTests'):
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(getattr(old,name)))
    r4=load('test_completion_r4',R4/'tests/test_completion_r4.py')
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(r4.CompletionTests))
    new=load('test_r5',B/'test_r5.py')
    if args.variant=='candidate':suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(new.R5Tests))
    else:suite.addTest(new.PreimageTest('test_preimage_missing130_support_reproduced'))
    before=hashlib.sha256((B/args.variant/'research_development_supply.py').read_bytes()).hexdigest()
    stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    raw=stream.getvalue();(out/'unittest.txt').write_text(raw)
    after=hashlib.sha256((B/args.variant/'research_development_supply.py').read_bytes()).hexdigest()
    report={'variant':args.variant,'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
        'source_unchanged':before==after,'source_sha256':after,'raw_log_sha256':hashlib.sha256(raw.encode()).hexdigest(),
        'model_calls':0,'production_writes':0,'independent_acceptance':False,'python':sys.version}
    (out/'result.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    print(raw);print(json.dumps({'path':str(out/'result.json'),**report}))
    raise SystemExit(0 if result.wasSuccessful() and before==after else 1)
