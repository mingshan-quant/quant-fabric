"""Bounded R8 delta probes: local filesystem only; never calls window.main."""
import ast
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_interface_adversarial as interface_fixture

D74 = HERE.parents[1]
WINDOW = HERE.parent / 'window.py'
PROBE = HERE.parent / 'probe_r8.py'
PRIMITIVES = D74 / 'material-deployment/deploy_material.py'
WINDOW_RAW = WINDOW.read_bytes()
tree = ast.parse(WINDOW_RAW)
loop = next(n for n in ast.walk(tree) if isinstance(n, ast.For)
            and ast.unparse(n.target) == '(name, raw)' and ast.unparse(n.iter) == 'source.items()')
spec = importlib.util.spec_from_file_location('independent_window_primitives', PRIMITIVES)
D = importlib.util.module_from_spec(spec); spec.loader.exec_module(D)
OBSERVATIONS = {}


class WindowDeltaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE, prefix='.window-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / '10_scripts').mkdir()
        self.out = self.root / 'receipt'; self.out.mkdir()
        supply = self.root / '10_scripts/research_development_supply.py'
        supply.write_bytes(b'# inert baseline\n')
        self.meta = D.read(supply)[1]
        self.name = 'research_proposal_interface.py'
        self.target = self.root / '10_scripts' / self.name
        self.old = {'research_development_supply.py': (supply.read_bytes(), self.meta), self.name: (None, None)}
        self.current = {self.name: None}

    def transition(self, label, raw):
        def save(path, value):
            D.write_new(path, (json.dumps(value, sort_keys=True) + '\n').encode())
        env = {'ROOT': self.root, 'out': self.out, 'old': self.old, 'current': self.current,
               'source': {self.name: raw}, 'pins': {self.name: D.sha(raw) if raw is not None else None},
               'label': label, 'transitions': {}, 'D': D, 'H': types.SimpleNamespace(save=save),
               'os': os, 'time': time, 'require': D.require}
        exec(compile(ast.Module(body=[loop], type_ignores=[]), str(WINDOW), 'exec'), env)
        return env['transitions']

    def install(self):
        result = self.transition('candidate', b'# inert candidate\n')
        D.write_new(self.out / 'candidate-switch.json', json.dumps(result).encode())
        return self.current[self.name]

    def test_01_new_file_restore_final_roundtrip(self):
        self.install()
        self.transition('restored', None)
        self.assertFalse(os.path.lexists(self.target))
        self.assertIsNone(self.current[self.name])
        self.transition('final', b'# inert candidate\n')
        self.assertEqual(self.target.read_bytes(), b'# inert candidate\n')
        self.assertEqual((self.out / ('restored-removed-' + self.name)).read_bytes(), b'# inert candidate\n')

    def test_02_appeared_target_preserved(self):
        self.target.write_bytes(b'foreign target\n')
        with self.assertRaisesRegex(ValueError, 'absent_path_appeared'):
            self.transition('candidate', b'# inert candidate\n')
        self.assertEqual(self.target.read_bytes(), b'foreign target\n')

    def test_03_changed_removal_target_preserved(self):
        self.install(); self.target.write_bytes(b'foreign mutation\n')
        with self.assertRaisesRegex(ValueError, 'foreign_or_changed_state'):
            self.transition('restored', None)
        self.assertEqual(self.target.read_bytes(), b'foreign mutation\n')

    def test_04_dangling_retirement_destination_must_be_preserved(self):
        self.install()
        retired = self.out / ('restored-removed-' + self.name)
        retired.symlink_to(self.out / 'missing-foreign-custody')
        try:
            with self.assertRaisesRegex(ValueError, 'restore_custody_conflict'):
                self.transition('restored', None)
        finally:
            OBSERVATIONS['foreign_retirement_destination'] = {'still_symlink': retired.is_symlink(),
                'source_still_present': os.path.lexists(self.target)}

    def test_05_retirement_fsync_failure_has_prior_durable_intent(self):
        before = self.install()
        original_sync = D.fsync_dir
        def failure(path):
            if Path(path) == self.target.parent:
                raise OSError('injected post-retirement rename directory fsync failure')
            return original_sync(path)
        with patch.object(D, 'fsync_dir', side_effect=failure):
            with self.assertRaisesRegex(OSError, 'injected post-retirement'):
                self.transition('restored', None)
        retired = self.out / ('restored-removed-' + self.name)
        retained_identity = D.read(retired)[1]
        intent = self.out / ('restored-' + self.name + '.switch-intent.json')
        OBSERVATIONS['retirement_fsync'] = {'target_absent': not os.path.lexists(self.target),
            'retained_inode_identity_matches': retained_identity == before,
            'in_memory_state_still_before': self.current[self.name] == before,
            'prior_candidate_switch_exists': (self.out / 'candidate-switch.json').exists(),
            'retirement_intent_exists': intent.exists()}
        self.assertTrue(intent.exists(), 'retirement rename lacks prior durable per-file intent')

    def test_06_settled_request_is_rejected_by_legacy_validation(self):
        # Isolate the real final guard, not a mocked validate_request result.
        base = interface_fixture.R7 / 'source/11_packages/research_supply/economic-loop-c01-governed-successor-06'
        policy = json.loads((base / 'policy.json').read_bytes())
        request = json.loads((base / 'requests/002/request.json').read_bytes())
        template = json.loads((interface_fixture.R7 / 'source' / policy['template']['path']).read_bytes())
        rounds = self.root / 'requests'; directory = rounds / '002'; directory.mkdir(parents=True)
        (directory / 'decision.json').write_text('{}\n')
        gov = types.ModuleType('research_development_governance')
        gov.verify_operational_policy = lambda *args, **kwargs: None
        gov.validate_context = lambda *args, **kwargs: None
        def load(path):
            return {'policy.json': policy, 'request.json': request, 'template.json': template,
                    'research_programs_v1.json': {}}[Path(path).name]
        supply = interface_fixture.supply
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {'research_development_governance': gov}))
            stack.enter_context(patch.object(interface_fixture.reopen, 'verify_initial_context', return_value={}))
            stack.enter_context(patch.object(supply, 'load', side_effect=load))
            stack.enter_context(patch.object(supply, 'checked', return_value=self.root / 'template.json'))
            stack.enter_context(patch.object(supply, 'round_root', return_value=rounds))
            with self.assertRaisesRegex(ValueError, '^supply_request_already_resolved$'):
                supply.validate_request(request['task'], self.root, for_admission=False)
        OBSERVATIONS['legacy_probe'] = {'settled002_rejection': 'supply_request_already_resolved',
            'limits': 'upstream governance/custody stubbed; actual request reconstruction and final resolved guard executed'}


if __name__ == '__main__':
    receipt = HERE / 'window-delta-tests-r1.json'
    if receipt.exists(): raise SystemExit('preserve original receipt')
    paths = (WINDOW, PROBE, PRIMITIVES, Path(interface_fixture.supply.__file__))
    def pins(): return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    before = pins(); output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(WindowDeltaTests))
    after = pins()
    body = {'scope': 'exact window per-file loop AST plus archived request guard; no main/services/production',
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'sources_before': before, 'sources_after': after, 'sources_unchanged': before == after,
        'compiled_window_sha256': hashlib.sha256(WINDOW_RAW).hexdigest(),
        'test_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'observations': OBSERVATIONS, 'raw_output': output.getvalue()}
    with receipt.open('x') as stream: json.dump(body, stream, indent=2); stream.write('\n')
    print(output.getvalue(), end=''); print(json.dumps(OBSERVATIONS, sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() and before == after else 1)
