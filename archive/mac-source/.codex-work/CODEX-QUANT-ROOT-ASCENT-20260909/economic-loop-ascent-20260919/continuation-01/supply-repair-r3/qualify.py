"""Self-contained model-free/native offline qualification; no deployment."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent
VARIANT = os.environ.get('QF_SUPPLY_TEST_VARIANT', 'candidate')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def bootstrap(variant=None):
    global VARIANT
    VARIANT = variant or os.environ.get('QF_SUPPLY_TEST_VARIANT', 'candidate')
    if VARIANT not in ('candidate', 'preimage'):
        raise ValueError('qualification_variant')
    os.environ['QF_SUPPLY_TEST_VARIANT'] = VARIANT
    sys.path.insert(0, str(B / 'dependencies'))
    load('research_development_supply_contract', B / VARIANT / 'research_development_supply_contract.py')
    load('research_development_supply', B / VARIANT / 'research_development_supply.py')
    for name in ('artifact_rebind_template', 'research_development_materializer'):
        load(name, B / 'dependencies' / (name + '.py'))
    load('research_development_publication', B / VARIANT / 'research_development_publication.py')
    load('fixture_inputs', B / 'fixture_inputs.py')


def load_existing():
    suite = unittest.TestSuite()
    for name in ('test_contract', 'test_request_binding', 'test_profile_proof',
                 'test_materializer_settlement', 'test_publication'):
        module = load(name, B / 'existing-tests' / (name + '.py'))
        module.HERE = B / 'tests'
        if hasattr(module, 'CANDIDATE'):
            module.CANDIDATE = B / VARIANT
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(module))
    return suite


def identities():
    return {str(p.relative_to(B)): hashlib.sha256(p.read_bytes()).hexdigest()
            for folder in ('candidate', 'preimage', 'dependencies', 'existing-tests')
            for p in sorted((B / folder).glob('*.py'))}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--variant', choices=('candidate', 'preimage'), default='candidate')
    parser.add_argument('--output', type=Path, default=B / 'qualification-runs')
    args = parser.parse_args()
    bootstrap(args.variant)
    before = identities()
    suite = load_existing()
    new = load('test_r3', B / 'tests/test_r3.py')
    suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(new))
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    after = identities()
    out = args.output / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ') + '-' + VARIANT)
    out.mkdir(parents=True, exist_ok=False)
    raw = stream.getvalue()
    (out / 'unittest.txt').write_text(raw)
    data = {'variant': VARIANT, 'tests': result.testsRun, 'failures': len(result.failures),
            'errors': len(result.errors), 'skips': len(result.skipped),
            'identities_before': before, 'identities_after': after,
            'source_unchanged': before == after, 'observations': new.OBSERVATIONS,
            'raw_log_sha256': hashlib.sha256(raw.encode()).hexdigest(),
            'formal_acceptance': False, 'paid_calls': 0, 'economic_dispatches': 0,
            'production_writes': 0, 'python': sys.version, 'platform': sys.platform}
    (out / 'result.json').write_text(json.dumps(data, sort_keys=True, indent=2) + '\n')
    print(raw)
    print('RESULT=' + str(out / 'result.json'))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
