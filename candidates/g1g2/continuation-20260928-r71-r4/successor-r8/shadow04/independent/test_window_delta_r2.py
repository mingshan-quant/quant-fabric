"""Recheck repaired window plus two control restore ownership boundaries."""
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_window_delta as prior

CONTROL = HERE.parent / 'control_r8.py'
CONTROL_RAW = CONTROL.read_bytes()
ctree = ast.parse(CONTROL_RAW)
restore = next(n for n in ctree.body if isinstance(n, ast.FunctionDef) and n.name == 'restore')
restore_loop = next(n for n in ast.walk(restore) if isinstance(n, ast.For)
                    and ast.unparse(n.iter) == "before['pins'].items()")


class AdditionalChecks(prior.WindowDeltaTests):
    def run_restore_loop(self):
        out = self.root / 'emergency'; out.mkdir()
        env = {'ROOT': self.root, 'TARGET': self.root, 'out': out, 'D': prior.D, 'os': os,
               'before': {'pins': {self.name: None},
                          'candidate_pins': {self.name: prior.D.sha(b'# inert candidate\n')}}}
        exec(compile(ast.Module(body=[restore_loop], type_ignores=[]), str(CONTROL), 'exec'), env)

    def test_07_control_preserves_same_bytes_foreign_inode(self):
        owned = self.install()
        foreign = self.root / 'foreign'; foreign.write_bytes(self.target.read_bytes())
        foreign_identity = prior.D.read(foreign)[1]
        self.assertNotEqual(owned['ino'], foreign_identity['ino'])
        os.replace(foreign, self.target)
        try:
            with self.assertRaises((ValueError, AssertionError)):
                self.run_restore_loop()
        finally:
            prior.OBSERVATIONS['control_same_bytes_foreign_inode'] = {
                'foreign_target_preserved': os.path.lexists(self.target),
                'moved_to_emergency': (self.root / 'emergency' / self.name).is_file()}

    def test_08_control_refuses_dangling_new_target(self):
        self.target.symlink_to(self.root / 'absent-foreign')
        try:
            with self.assertRaises((ValueError, AssertionError)):
                self.run_restore_loop()
        finally:
            prior.OBSERVATIONS['control_dangling_new_target'] = {'still_symlink': self.target.is_symlink()}

    def test_09_legacy_guard_accepts_only_exact_resolved_disposition(self):
        tree = ast.parse(prior.PROBE.read_text())
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        branch = next(n for n in ast.walk(main) if isinstance(n, ast.If) and ast.unparse(n.test) == 'args.legacy')
        call = next(n for n in ast.walk(branch) if isinstance(n, ast.Try))
        for outcome, allowed in [('supply_request_already_resolved', True), ('supply_request_reconstruction', False), (None, False)]:
            def validate(*args, **kwargs):
                if outcome is not None: raise ValueError(outcome)
            env = {'supply': types.SimpleNamespace(validate_request=validate), 'request': {'task': {}}, 'ROOT': self.root}
            code = compile(ast.Module(body=[call], type_ignores=[]), str(prior.PROBE), 'exec')
            if allowed:
                exec(code, env)
            else:
                with self.assertRaises(AssertionError): exec(code, env)


if __name__ == '__main__':
    receipt = HERE / 'window-delta-tests-r2.json'
    if receipt.exists(): raise SystemExit('preserve original receipt')
    paths = (prior.WINDOW, prior.PROBE, CONTROL, prior.PRIMITIVES, Path(prior.interface_fixture.supply.__file__))
    def pins(): return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    before = pins(); output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AdditionalChecks))
    after = pins()
    body = {'scope': 'six original window tests, legacy exception guard, two emergency control ownership cases; no services/production',
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'source_pins_before': before, 'source_pins_after': after, 'sources_unchanged': before == after,
        'compiled_source_pins': {'window': hashlib.sha256(prior.WINDOW_RAW).hexdigest(), 'control': hashlib.sha256(CONTROL_RAW).hexdigest()},
        'test_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'observations': prior.OBSERVATIONS, 'raw_output': output.getvalue()}
    with receipt.open('x') as stream: json.dump(body, stream, indent=2); stream.write('\n')
    print(output.getvalue(), end=''); print(json.dumps(prior.OBSERVATIONS, sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
