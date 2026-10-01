"""Recheck F1 only, preserving R1/R2 originals; statically isolate probe copying."""
import ast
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
import test_interface_adversarial_r2 as previous

original = previous.original


class FixedIdentityTests(previous.CorrectedFixtureTests):
    def test_13_loaded_interface_mismatch_must_be_rejected(self):
        policy = self.pinned()
        path = self.root / 'other_interface.py'
        path.write_bytes(Path(original.api.__file__).read_bytes() + b'\n# distinct loaded implementation fixture\n')
        name = 'independent_other_interface'
        spec = importlib.util.spec_from_file_location(name, path)
        other = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {name: other}):
            spec.loader.exec_module(other)
            with self.assertRaisesRegex(other.InterfaceDrift, 'loaded_source_drift:research_proposal_interface.py'):
                other.verify_interface(self.root, policy)


def inspect_copy_helper(probe):
    tree = ast.parse(probe.read_text())
    obtain = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'obtain')
    cases = {}
    fixtures = {'owner_text': b'Owner authority text, not JSON.\n',
                'dsl_source': Path(original.dsl.__file__).read_bytes()}
    for name, raw in fixtures.items():
        copied_bytes = {}
        env = {'ROOT': Path('/unused'), 'json': json, 'copied': {},
               'read_reference': lambda *args: raw,
               'put': lambda path, data: copied_bytes.update({path: data})}
        exec(compile(ast.Module(body=[obtain], type_ignores=[]), str(probe), 'exec'), env)
        ref = {'path': name, 'sha256': hashlib.sha256(raw).hexdigest()}
        try:
            env['obtain'](ref)
            cases[name] = {'status': 'PASS', 'bytes_preserved': copied_bytes.get(name) == raw}
        except Exception as exc:
            cases[name] = {'status': 'FAIL', 'exception': type(exc).__name__, 'reason': str(exc),
                           'bytes_preserved_before_exception': copied_bytes.get(name) == raw}
    return cases


if __name__ == '__main__':
    receipt = HERE / 'interface-adversarial-r3.json'
    if receipt.exists(): raise SystemExit('preserve original receipt')
    probe = HERE.parent / 'probe_r8.py'
    modules = (original.api, original.supply, original.contract, original.materializer, original.projection, original.dsl, original.reopen)
    def pins():
        return {m.__name__: {'path': str(Path(m.__file__).resolve()), 'sha256': hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()} for m in modules}
    before = pins(); probe_before = hashlib.sha256(probe.read_bytes()).hexdigest()
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FixedIdentityTests))
    probe_cases = inspect_copy_helper(probe)
    after = pins(); probe_after = hashlib.sha256(probe.read_bytes()).hexdigest()
    body = {'scope': 'F1 fixed source recheck; read-only probe helper inspection; no remote/model/economics',
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'source_pins_before': before, 'source_pins_after': after, 'sources_unchanged': before == after,
        'test_sources': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (Path(original.__file__), Path(previous.__file__), Path(__file__))},
        'probe_sha256_before': probe_before, 'probe_sha256_after': probe_after, 'probe_helper_cases': probe_cases,
        'probe_limits': 'AST-extracted obtain only; no full probe or native shadow executed',
        'proof_limits': 'same R2 synthetic validator_inputs and mocked observer upstream; no full successor07 binding/adapter acceptance; test13 registers actual alias and requires loaded_source_drift',
        'metrics': original.METRICS, 'raw_unittest_output': output.getvalue()}
    with receipt.open('x') as stream: json.dump(body, stream, indent=2); stream.write('\n')
    print(output.getvalue(), end='')
    print(json.dumps({'receipt': str(receipt), 'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors), 'source_pins': {k:v['sha256'] for k,v in before.items()}, 'probe_sha256': probe_before, 'probe_cases': probe_cases}))
    raise SystemExit(0 if result.wasSuccessful() and before == after and probe_before == probe_after else 1)
