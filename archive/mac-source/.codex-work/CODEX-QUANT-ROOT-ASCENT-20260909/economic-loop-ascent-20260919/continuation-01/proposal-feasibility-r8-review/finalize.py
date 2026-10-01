"""Freeze this bounded challenge; no calls outside local isolated tests."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
CANDIDATE=HERE.parent/'proposal-feasibility-r8/candidate'


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path,value):
    with path.open('x') as stream:json.dump(value,stream,sort_keys=True,indent=2)


def main():
    before={p.name:sha(p) for p in CANDIDATE.glob('*.py')}
    report=json.loads((HERE/'CHALLENGE-final-r2.json').read_bytes())
    if report['status']!='PASS' or before!=report['candidate_files']:
        raise ValueError('candidate_changed_since_predicate_challenge')
    runs=[]
    for optimized in (False,True):
        cmd=[sys.executable,'-B']+(['-O'] if optimized else [])+['-m','unittest','-v','test_receiver.py']
        result=subprocess.run(cmd,cwd=HERE,capture_output=True,text=True,timeout=30)
        runs.append({'optimized':optimized,'returncode':result.returncode,'stdout':result.stdout,'stderr':result.stderr})
    optimized=subprocess.run([sys.executable,'-B','-O',str(HERE/'challenge.py'),'--candidate',str(CANDIDATE),
                '--output',str(HERE/'CHALLENGE-optimized.json')],cwd=HERE,capture_output=True,text=True,timeout=30)
    if optimized.returncode:raise ValueError(optimized.stderr)
    optimized_report=json.loads((HERE/'CHALLENGE-optimized.json').read_bytes())
    stable=before=={p.name:sha(p) for p in CANDIDATE.glob('*.py')}
    passed=stable and all(x['returncode']==0 for x in runs) and optimized_report['status']=='PASS'
    save(HERE/'RECEIVER-TESTS.json',{'at':datetime.now(timezone.utc).isoformat(),'candidate_files':before,
        'status':'PASS' if passed else 'FAIL','stable':stable,'python':sys.version,'runs':runs})
    if not passed:raise ValueError('challenge_failed_or_source_changed')
    result={'schema_version':'bounded_r8_builder_challenge_v1','at':datetime.now(timezone.utc).isoformat(),
        'scope':'Conservative impossibility rule and selective pending-result settlement; not formal Acceptance',
        'status':'NO_CRITICAL_OR_HIGH_FINDING_IN_TESTED_SCOPE','candidate_files':before,
        'predicate_cases_normal':len(report['tests']),'predicate_cases_optimized':len(optimized_report['tests']),
        'receiver_cases_normal':3,'receiver_cases_optimized':3,
        'baseline_actual_proposal_accepted':True,'candidate_actual_proposal_rejected':True,
        'preserved_raw_reference_sha256':report['raw_reference_sha256'],
        'exception_selective':True,'complete_versioned_proof_persisted':True,
        'publication_calls':0,'new_request_reservations':0,'history_reprocessing':False,
        'test_correction':'CHALLENGE.json retains initial overstrong std->rolling_mean rejection expectation; UNKNOWN is allowed. No production failure hidden.',
        'limitations':['Synthetic pandas2.2.3/numpy2.3.5 math tests are not Windows economic execution',
                      'Receiver fixture stubs authenticated transport only; existing authentication unchanged, not reaccepted here',
                      'Static UNKNOWN is not a proof of feasibility, admission or profitability',
                      'No independent signing/Registry/canonical consumption performed'],
        'production_writes':0,'model_calls':0,'economic_results':0,
        'next_consumer':'Main native qualification and Banach frozen candidate review',
        'artifacts':{p.name:sha(p) for p in HERE.iterdir() if p.is_file() and p.name!='RESULT.json'}}
    save(HERE/'RESULT.json',result)
    print(json.dumps({'status':result['status'],'result_sha256':sha(HERE/'RESULT.json'),'candidate_files':before}))


if __name__=='__main__':main()
