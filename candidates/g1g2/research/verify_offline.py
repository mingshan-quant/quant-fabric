"""Persist bounded offline test evidence and exact candidate/source identities."""
import difflib
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
import time
import unittest

sys.dont_write_bytecode = True
import test_feature_scope as test

ROOT = Path(__file__).resolve().parent


def identity(path):
    raw = path.read_bytes()
    return {'path': str(path.resolve()), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def main():
    began = datetime.now(timezone.utc).isoformat()
    run = ROOT/'test-runs'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    run.mkdir(parents=True)
    clock = time.monotonic()
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromModule(test))
    sources = [test.PRIOR/'material-source.json', test.PRIOR/'successor-initial.json',
               test.FRESH/'research_material_projection.py',
               test.FRESH/'research_development_supply_contract.py',
               test.FRESH/'research_development_supply.py', test.POLICY_PATH,
               test.FRESH_DEPS/'research_development_materializer.py',
               test.FRESH_DEPS/'deterministic_hypothesis_dsl.py',
               test.FRESH_REPORT/'artifact_rebind_template.py']
    changes = []
    for current in sorted((ROOT/'candidate').glob('*.py')):
        prior = test.FRESH/current.name
        changes.extend(difflib.unified_diff(prior.read_text().splitlines(True), current.read_text().splitlines(True),
                                           fromfile='fresh-hub-20260926/'+current.name, tofile='candidate/'+current.name))
    (run/'candidate.patch').write_text(''.join(changes))
    value = {'started_at_utc': began, 'seconds': time.monotonic()-clock, 'tests': result.testsRun,
        'successful': result.wasSuccessful(), 'failures': len(result.failures), 'errors': len(result.errors),
        'output': stream.getvalue(), 'source_identities': [identity(p) for p in sources],
        'candidate_identities': [identity(p) for p in sorted((ROOT/'candidate').glob('*.py'))],
        'proof_scope': 'offline retained exposed-material replay with fresh Hub projection/contract/materializer/DSL; not production Worker or economic execution',
        'state': 'CANDIDATE_NOT_DEPLOYED', 'production_mutation': False,
        'new_economic_results': 0, 'formal_independent_acceptance': 'NOT_PERFORMED',
        'remaining': ['current in-flight dedup and complete live consumer identity',
                      'current formal allocation and material/consumer binding',
                      'production Worker transport/execution/result/consumption',
                      'qualified independent acceptance'],
    }
    (run/'offline-test-evidence.json').write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')
    print('Evidence: ' + str(run))
    print(json.dumps({k:v for k,v in value.items() if k not in ('output','source_identities','candidate_identities')},indent=2))
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
