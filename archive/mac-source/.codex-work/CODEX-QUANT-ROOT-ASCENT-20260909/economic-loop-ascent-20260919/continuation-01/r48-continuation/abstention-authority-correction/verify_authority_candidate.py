"""Portable, bounded local authority regression; never executes SSH or research."""
import argparse
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
C=HERE.parent.parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE))
import test_authority_reopen as T

NAMES=('research_development_supply.py','research_development_governance.py')
PATHS=[HERE/n for n in (*NAMES,'test_authority_reopen.py','verify_authority_candidate.py',
    'actual-authority-fixture.json','actual-authority-supplement.json','README.md')]
PATHS += [T.A/'actual-fixture.json']


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def inventory():
    return [{'relative_to_C':os.path.relpath(p,C),'bytes':p.stat().st_size,'sha256':sha(p)} for p in PATHS]


def write_new(p,value):
    with p.open('x') as stream:
        json.dump(value,stream,indent=2,sort_keys=True);stream.write('\n')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',default='test-results.json')
    args=parser.parse_args()
    if Path(args.output).name!=args.output or (HERE/args.output).exists():
        raise ValueError('new_local_receipt_filename_required')
    before=inventory()
    log=io.StringIO()
    result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(T))
    manifest={'schema_version':'authority_domain_regression_dependencies_v1',
        'anchor':'C = continuation-01','files':before,'file_count':len(before),
        'total_bytes':sum(x['bytes']for x in before),
        'command':'$PY -I -B r48-continuation/abstention-authority-correction/verify_authority_candidate.py --output hub-test-results.json',
        'runtime':'Python standard library + POSIX fcntl; no pip, network, live database or model',
        'test_source':'r48-continuation/abstention-authority-correction/test_authority_reopen.py',
        'immutable_source_dependencies':{k:{'sha256':v['sha256'],'bytes':v['bytes']}for k,v in T.FIXTURE['sources'].items()},
        'source_dependency_container':'r48-continuation/abstention-authority-correction/actual-authority-fixture.json'}
    mp=HERE/'hub-test-dependencies.json'
    if mp.exists():
        if json.loads(mp.read_bytes())!=manifest:raise ValueError('existing_manifest_changed')
    else:write_new(mp,manifest)
    receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'python':sys.version,
        'scope':'LOCAL_BUILDER_REGRESSION_NOT_INDEPENDENT_ACCEPTANCE',
        'tests_run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
        'skipped':len(result.skipped),'successful':result.wasSuccessful()and before==inventory(),
        'files_unchanged_during_test':before==inventory(),'output':log.getvalue(),
        'candidate_pins':{n:sha(HERE/n)for n in NAMES},
        'retained_material_sha256':T.FIXTURE['sources']['research_development_material_reopen.py']['sha256'],
        'retained_abstention_sha256':T.FIXTURE['sources']['research_proposal_abstention.py']['sha256'],
        'dependencies_sha256':sha(mp),
        'actual_policy_authority':T.FIXTURE['policy']['mission_source'],
        'actual_retained_material_authority':T.FIXTURE['material_binding']['authority_reference'],
        'real_unmocked':['material_context','verify_child','envelope','inherited_feedback','rounds_at',
            'resolve','eligible','reconstruct','renderer','governed validate_context','request validation','canonical receiver'],
        'fixture_adapters':['program_runtime terminal status','consumed compact research summary',
                            'out-of-scope child publication receipt recovery'],
        'replay':'real persisted 002, second observation seven minutes later, no new reservation',
        'production_writes':False,'new_research':False,'acceptor_tools_modified':False}
    rp=HERE/args.output;write_new(rp,receipt)
    print(log.getvalue(),end='')
    print(json.dumps({'receipt':str(rp),'sha256':sha(rp),'manifest_sha256':sha(mp),
        'files':manifest['file_count'],'bytes':manifest['total_bytes'],'candidate_pins':receipt['candidate_pins']}))
    return 0 if receipt['successful']else 1


if __name__=='__main__':raise SystemExit(main())
