"""Portable model-free R4 receiver qualification; never invokes a live observer."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def identities():
    return {str(p.relative_to(B)): hashlib.sha256(p.read_bytes()).hexdigest()
            for folder in ('candidate', 'preimage', 'baseline', 'tests', 'evidence')
            for p in sorted((B / folder).rglob('*')) if p.is_file()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--variant', choices=('candidate', 'preimage'), default='candidate')
    parser.add_argument('--output', type=Path, default=B / 'qualification')
    args = parser.parse_args()
    os.environ['QF_R4_VARIANT'] = args.variant
    out = args.output.resolve() / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ') + '-' + args.variant)
    out.mkdir(parents=True, exist_ok=False)
    temp = out / 'isolated-state'; temp.mkdir(); tempfile.tempdir = str(temp)
    r3 = load('qualify', B / 'baseline/r3/qualify.py')
    r3.bootstrap('candidate')
    load('research_development_supply', B / args.variant / 'research_development_supply.py')
    before = identities()
    suite = r3.load_existing()
    old = load('test_r3', B / 'baseline/r3/tests/test_r3.py')
    # R3 cold deployment script checks R3 manifests, not this R4 candidate.
    for name in ('FeedbackTests', 'FailureSettlementTests', 'RecoveryTests'):
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(getattr(old, name)))
    new = load('test_completion_r4', B / 'tests/test_completion_r4.py')
    case = new.CompletionTests if args.variant == 'candidate' else new.PreimageGapTests
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(case))
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    after = identities()
    raw = stream.getvalue()
    (out / 'unittest.txt').write_text(raw)
    data = {'variant': args.variant, 'tests': result.testsRun, 'failures': len(result.failures),
            'errors': len(result.errors), 'skips': len(result.skipped), 'source_unchanged': before == after,
            'identities': before, 'raw_log_sha256': hashlib.sha256(raw.encode()).hexdigest(),
            'observations': new.OBSERVATIONS, 'python': sys.version, 'platform': sys.platform,
            'production_writes': 0, 'paid_calls': 0, 'economic_dispatches': 0,
            'independent_acceptance': False,
            'scope': 'Local isolated behavior; this runner is portable to Hub native Python, not a deployment'}
    (out / 'result.json').write_text(json.dumps(data, sort_keys=True, indent=2) + '\n')
    print(raw)
    print('RESULT=' + str(out / 'result.json'))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
