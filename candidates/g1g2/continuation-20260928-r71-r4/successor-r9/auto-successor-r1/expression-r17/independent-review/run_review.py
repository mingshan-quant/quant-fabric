"""Run original and independent suites concurrently; write only review evidence."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RUN_DIR = HERE/'runs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
RUN_DIR.mkdir(parents=True, exist_ok=False)
PYTHON = '/Users/dengmingshan/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3'
NUMERICAL_ONLY = '--numerical-only' in sys.argv
FILES = [ROOT/'test_expression_v3.py'] + [ROOT/lane/'10_scripts'/name
    for lane in ('source', 'candidate') for name in ('deterministic_hypothesis_dsl.py',
        'research_development_materializer.py', 'research_proposal_interface.py')]


def hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in FILES}


def run(name, script):
    start = datetime.now(timezone.utc).isoformat()
    result = subprocess.run([PYTHON, '-B', str(script)], cwd=ROOT,
        env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1',
            'INDEPENDENT_NUMERICAL_ONLY': '1' if NUMERICAL_ONLY else '0'}, text=True, capture_output=True)
    (HERE/(name+'.stdout.txt')).write_text(result.stdout)
    (HERE/(name+'.stderr.txt')).write_text(result.stderr)
    (RUN_DIR/(name+'.stdout.txt')).write_text(result.stdout)
    (RUN_DIR/(name+'.stderr.txt')).write_text(result.stderr)
    return {'suite': name, 'script': str(script), 'started_at': start,
        'ended_at': datetime.now(timezone.utc).isoformat(), 'returncode': result.returncode,
        'summary': result.stderr.strip().splitlines()[-3:]}


before = hashes()
with ThreadPoolExecutor(max_workers=2) as pool:
    jobs = [pool.submit(run, 'original', ROOT/'test_expression_v3.py'),
        pool.submit(run, 'independent', HERE/'test_independent_v3.py')]
    results = [job.result() for job in jobs]
after = hashes()
sys.path[:0] = [str(ROOT/'candidate/10_scripts'), str(ROOT/'source/10_scripts'), str(HERE)]
import test_independent_v3 as probes
def error(call):
    try:
        call()
    except Exception as exc:
        return {'type': type(exc).__name__, 'message': str(exc), 'traceback': traceback.format_exc()}
    return {'type': None, 'message': 'ACCEPTED'}
findings = []
resolved = []
for version in (probes.dsl.SCHEMA_VERSION, probes.dsl.SCHEMA_VERSION_V2):
    value = probes.contract('multiply', {'feature': 'rhs', 'value': 2})
    value['schema_version'] = version
    baseline_error = error(lambda: probes.OLD_MAT._validate_dsl(value, probes.OLD, probes.PARAMS, probes.MANIFEST, probes.LIMITS))
    candidate_error = error(lambda: probes.validate(value))
    record = {'id': 'F1', 'schema': version, 'baseline': baseline_error, 'candidate': candidate_error}
    (resolved if baseline_error['message'] == candidate_error['message'] else findings).append(record)
for op in ('add', 'subtract', 'divide'):
    candidate_error = error(lambda: probes.interface.strict_validate(probes.contract(op, {'value': 10**400}),
        probes.dsl, probes.PARAMS, probes.MANIFEST, probes.LIMITS))
    record = {'id': 'F2', 'op': op, 'input_constant': '10**400 (401-digit legal JSON integer)',
        'candidate': candidate_error}
    fixed = (candidate_error['type'] == 'ContractError' and candidate_error['message'] ==
        'feature_answer.transform_0.arithmetic_constant_out_of_range')
    (resolved if fixed else findings).append(record)
after = hashes()
passed = before == after and all(x['returncode'] == 0 for x in results) and not findings
evidence = {'review_role': 'INDEPENDENT_TECHNICAL_REVIEW_NOT_HERMES_ACCEPTANCE',
    'python': PYTHON, 'python_version': sys.version, 'parallel_workers': 2,
    'suites': results, 'hashes_before': before, 'hashes_after': after,
    'reviewed_inputs_unchanged': before == after, 'synthetic_data_only': True,
    'protected_oos_read': False, 'network_or_paid_api_or_qq': False,
    'production_changed': False, 'candidate_deployed': False,
    'expected_failures_are_findings_not_acceptance': True,
    'review_verdict': 'NUMERICAL_SCOPE_PASS_NOT_FORMAL_ACCEPTANCE' if passed else 'CHANGES_REQUIRED_NOT_TECHNICALLY_ACCEPTED',
    'review_revision': 'numerical-r2-f2-reverification',
    'unresolved_numerical_findings': len(findings),
    'confirmed_findings': findings, 'resolved_during_review': resolved,
    'scope': 'original_three_numerical_changes' if NUMERICAL_ONLY else 'numerical_plus_copied_integration_guards',
    'run_archive': str(RUN_DIR),
    'evidence_limit': 'Local copied code and synthetic pin guard probes; no live registry or remote deployment inspection'}
(HERE/'run_evidence.json').write_text(json.dumps(evidence, indent=2)+'\n')
(RUN_DIR/'run_evidence.json').write_text(json.dumps(evidence, indent=2)+'\n')
print(json.dumps({k:v for k,v in evidence.items() if k not in ('confirmed_findings','resolved_during_review')}, indent=2))
sys.exit(0 if passed else 1)
