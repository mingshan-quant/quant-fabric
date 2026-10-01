"""Correct only R1's non-initial template fixture; keep R1 source/receipt intact."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_interface_adversarial as original


class CorrectedFixtureTests(original.AdversarialTests):
    def setUp(self):
        super().setUp()
        self.params = dict(self.params, strategy_file_content=(
            'class SyntaxFixture:\n'
            '    @informative("1h", candle_type="mark", fmt="mark_{column}")\n'
            '    def populate_informative_0(self, dataframe, metadata):\n'
            '        return dataframe\n'))
        self.inputs = (original.dsl, self.params, self.manifest, self.policy['risk_limits'])

    def test_13_loaded_interface_mismatch_must_be_rejected(self):
        policy = self.pinned()
        path = self.root / 'other_interface.py'
        path.write_bytes(Path(original.api.__file__).read_bytes() + b'\n# distinct loaded implementation fixture\n')
        spec = importlib.util.spec_from_file_location('independent_other_interface', path)
        other = importlib.util.module_from_spec(spec); spec.loader.exec_module(other)
        with self.assertRaises(other.InterfaceDrift):
            other.verify_interface(self.root, policy)

    def test_14_loaded_supply_mismatch_must_be_rejected(self):
        policy = self.pinned()
        path = original.R7 / 'source/10_scripts/research_development_supply.py'
        spec = importlib.util.spec_from_file_location('independent_old_supply', path)
        other = importlib.util.module_from_spec(spec); spec.loader.exec_module(other)
        self.assertNotEqual(original.contract.sha(path.read_bytes()), original.contract.sha(Path(original.supply.__file__).read_bytes()))
        with patch.dict(sys.modules, {'research_development_supply': other}):
            with self.assertRaises(original.api.InterfaceDrift):
                original.api.verify_interface(self.root, policy)


if __name__ == '__main__':
    receipt = HERE / 'interface-adversarial-r2.json'
    if receipt.exists(): raise SystemExit('preserve original receipt')
    modules = (original.api, original.supply, original.contract, original.materializer, original.projection, original.dsl, original.reopen)
    def pins():
        return {m.__name__: {'path': str(Path(m.__file__).resolve()), 'sha256': hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()} for m in modules}
    before = pins(); output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(CorrectedFixtureTests))
    after = pins()
    body = {'scope': 'offline A1 boundary probes; no native/full-binding or economic qualification',
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'source_pins_before': before, 'source_pins_after': after, 'sources_unchanged': before == after,
        'test_sources': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (Path(original.__file__), Path(__file__))},
        'r1_preserved': True, 'fixture_correction': 'R1 used predecessor trial without informative decorator, not descriptor source_inputs.task. R2 uses explicit synthetic AST-only mark decorator; original params and market data are not executed.',
        'proof_limits': 'new bound build mocks validator_inputs; retained request002 context is old-policy context; observer upstream custody/control mocked; no successor07 full-binding/adapter qualification',
        'metrics': original.METRICS, 'raw_unittest_output': output.getvalue()}
    with receipt.open('x') as stream: json.dump(body, stream, indent=2); stream.write('\n')
    print(output.getvalue(), end='')
    print(json.dumps({'receipt': str(receipt), 'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors), 'sources_unchanged': before == after}))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
