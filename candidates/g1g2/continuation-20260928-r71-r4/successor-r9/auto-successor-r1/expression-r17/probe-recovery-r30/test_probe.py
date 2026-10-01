"""Carver's isolated R30 probe regression checks; no Hub or real full probe calls."""
import ast
import builtins
import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'parent-origin-r29-v2'
DEPLOY_PIN = '9066b0c63c5c616951a0ea8635ed1c26a7a479e1875c21b7fef7524eed9535f4'
OLD_PROBE_PIN = 'd22721d533868722d9300519a76ec0b00f2ba4bf4073875b93466663c6660155'
NAMES = (
    'active_root_contract', 'canonical_delivery_registry', 'deterministic_hypothesis_dsl',
    'fresh_behavior_identity', 'research_consumer_bootstrap',
    'research_development_finite_allocation', 'research_development_governance',
    'research_development_material_reopen', 'research_development_materializer',
    'research_development_operational_allocation', 'research_development_publication',
    'research_development_successor07', 'research_development_supply',
    'research_development_supply_contract', 'research_material_contract',
    'research_material_projection', 'research_program_controller',
    'research_proposal_abstention', 'research_proposal_interface',
    'research_proposal_layout_derivation', 'research_proposal_layout_resume',
    'research_proposal_rejection', 'research_supply_migration', 'research_supply_versions',
)


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='carver-r30-probe-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        scripts = self.root / '10_scripts'
        scripts.mkdir()
        self.modules, pins = {}, {}
        for name in NAMES:
            raw = ('isolated fixture bytes for ' + name).encode()
            (scripts / (name + '.py')).write_bytes(raw)
            pin = hashlib.sha256(raw).hexdigest()
            pins[name + '.py'] = pin
            self.modules[name] = SimpleNamespace(_QF_VERIFIED_SOURCE_SHA=pin)
        self.scope = {'policy': {'path': 'fixture-policy.json', 'sha256': 'fixture-only'},
                      'replacement_source_pins': pins}
        self.policy = {'fixture': True}
        self.scope_path = HERE / 'review/consumer_migration_scope.json'
        self.policy_path = self.root / 'fixture-policy.json'

        def load(path):
            if path == self.scope_path:
                return self.scope
            if path == self.policy_path:
                return self.policy
            raise AssertionError('unexpected input read: ' + str(path))

        def checked(root, ref):
            self.assertEqual(root, self.root)
            self.assertEqual(ref, self.scope['policy'])
            return self.policy_path

        denied = lambda name: Mock(side_effect=AssertionError('forbidden call: ' + name))
        self.S = SimpleNamespace(load=Mock(side_effect=load), checked=Mock(side_effect=checked),
                                 _proposal_interface=Mock(), publish=denied('publish'),
                                 dispatch=denied('dispatch'), model_call=denied('model_call'))
        self.M = SimpleNamespace(resolve=Mock(return_value=self.scope))
        self.V = SimpleNamespace(verify_current=Mock())
        self.loader = SimpleNamespace(exec_module=Mock())
        self.spec = SimpleNamespace(loader=self.loader)

        def inert_full_probe():
            print(json.dumps({'status': 'R29_ORIGINAL_PROPOSAL_FULL_OFFLINE_MATERIALIZATION_PASS',
                              'dispatch': False, 'model_calls': 0, 'fixture_only': True}))

        self.full = SimpleNamespace(main=Mock(side_effect=inert_full_probe))
        self.util = SimpleNamespace(spec_from_file_location=Mock(return_value=self.spec),
                                    module_from_spec=Mock(return_value=self.full))
        self.imports = SimpleNamespace(import_module=Mock(side_effect=lambda name: self.modules[name]),
                                       util=self.util)
        self.allowed = {'importlib': self.imports, 'importlib.util': self.imports,
                        'research_development_supply': self.S, 'research_supply_migration': self.M,
                        'research_supply_versions': self.V, 'hashlib': hashlib,
                        'json': json, 'pathlib': __import__('pathlib')}
        self.import_log = []

    def load_probe(self, path):
        def isolated_import(name, globals=None, locals=None, fromlist=(), level=0):
            self.import_log.append(name)
            if level != 0 or name not in self.allowed:
                raise AssertionError('unmocked import denied: ' + name)
            return self.allowed[name]

        namespace = {'__name__': '_carver_inert_probe', '__file__': str(path),
                     '__builtins__': dict(vars(builtins), __import__=isolated_import)}
        exec(compile(path.read_bytes(), str(path), 'exec'), namespace)
        namespace['ROOT'] = self.root
        namespace['HERE'] = HERE
        return namespace['main']

    def assert_no_external_effect(self):
        for call in (self.S.publish, self.S.dispatch, self.S.model_call):
            call.assert_not_called()

    def assert_stopped_before_full_probe(self):
        self.full.main.assert_not_called()
        self.util.spec_from_file_location.assert_not_called()
        self.loader.exec_module.assert_not_called()
        self.assert_no_external_effect()

    def test_old_exact_probe_reproduces_importlib_unboundlocal(self):
        source = OLD / 'live_probe.py'
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), OLD_PROBE_PIN)
        with self.assertRaisesRegex(UnboundLocalError, 'importlib'):
            self.load_probe(source)()
        self.imports.import_module.assert_not_called()
        self.assert_stopped_before_full_probe()

    def test_corrected_probe_checks_24_mock_bindings_then_original_full_probe(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.load_probe(HERE / 'live_probe.py')()
        self.assertEqual([call.args[0] for call in self.imports.import_module.call_args_list], list(NAMES))
        self.V.verify_current.assert_called_once_with(self.root, self.policy)
        self.S._proposal_interface.assert_called_once_with(self.policy, self.root)
        self.util.spec_from_file_location.assert_called_once_with(
            '_full_offline_r29', OLD / 'full_probe.py')
        self.loader.exec_module.assert_called_once_with(self.full)
        self.full.main.assert_called_once_with()
        proof = json.loads(output.getvalue())
        self.assertIs(proof['dispatch'], False)
        self.assertEqual(proof['model_calls'], 0)
        self.assert_no_external_effect()

    def test_loaded_pin_mismatch_stops_before_full_probe(self):
        name = NAMES[-1]
        self.modules[name]._QF_VERIFIED_SOURCE_SHA = 'mismatched-fixture'
        with self.assertRaisesRegex(ValueError, 'loaded_identity:' + name + r'\.py'):
            self.load_probe(HERE / 'live_probe.py')()
        self.assert_stopped_before_full_probe()

    def test_missing_loaded_pin_stops_before_full_probe(self):
        name = NAMES[0]
        del self.modules[name]._QF_VERIFIED_SOURCE_SHA
        with self.assertRaisesRegex(ValueError, 'loaded_identity:' + name + r'\.py'):
            self.load_probe(HERE / 'live_probe.py')()
        self.assert_stopped_before_full_probe()

    def test_disk_hash_mismatch_stops_before_full_probe(self):
        name = NAMES[-1]
        (self.root / '10_scripts' / (name + '.py')).write_bytes(b'changed fixture bytes')
        with self.assertRaisesRegex(ValueError, 'loaded_identity:' + name + r'\.py'):
            self.load_probe(HERE / 'live_probe.py')()
        self.assert_stopped_before_full_probe()

    def test_wrong_current_scope_stops_before_loading(self):
        self.M.resolve.return_value = {'wrong_scope': True}
        with self.assertRaisesRegex(ValueError, 'current_scope'):
            self.load_probe(HERE / 'live_probe.py')()
        self.V.verify_current.assert_not_called()
        self.imports.import_module.assert_not_called()
        self.assert_stopped_before_full_probe()

    def test_version_verification_failure_stops_before_loading(self):
        self.V.verify_current.side_effect = ValueError('fixture_version_failure')
        with self.assertRaisesRegex(ValueError, 'fixture_version_failure'):
            self.load_probe(HERE / 'live_probe.py')()
        self.imports.import_module.assert_not_called()
        self.assert_stopped_before_full_probe()

    def test_interface_failure_stops_before_loading(self):
        self.S._proposal_interface.side_effect = ValueError('fixture_interface_failure')
        with self.assertRaisesRegex(ValueError, 'fixture_interface_failure'):
            self.load_probe(HERE / 'live_probe.py')()
        self.imports.import_module.assert_not_called()
        self.assert_stopped_before_full_probe()

    def test_deploy_is_exact_reviewed_helper(self):
        current = (HERE / 'deploy.py').read_bytes()
        self.assertEqual(hashlib.sha256(current).hexdigest(), DEPLOY_PIN)
        self.assertEqual(current, (OLD / 'deploy_receipt_v2.py').read_bytes())

    def test_prepare_owner_and_launcher_delta_structure(self):
        tree = ast.parse((HERE / 'prepare.py').read_bytes())
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        deleted = [n for n in ast.walk(main) if isinstance(n, ast.Delete)]
        self.assertEqual(len(deleted), 1)
        self.assertEqual(ast.unparse(deleted[0]), "del owners['entrypoints'][str(OLD / 'live_probe.py')]")
        additions = [n for n in ast.walk(main) if isinstance(n, ast.Assign)
                     and "owners['entrypoints'][str(HERE / 'live_probe.py')]" in ast.unparse(n)]
        self.assertEqual(len(additions), 1)
        self.assertIn("F.sha(F.raw(HERE / 'live_probe.py'))", ast.unparse(additions[0]))
        self.assertIn("data.replace(plan['old_prefix'].encode(), prefix.encode(), 1)", ast.unparse(main))
        self.assertIn("F.sha(data) != row['before_sha256']", ast.unparse(main))
        self.assertIn("data.count(plan['old_prefix'].encode()) != 1", ast.unparse(main))


if __name__ == '__main__':
    unittest.main(verbosity=2)
