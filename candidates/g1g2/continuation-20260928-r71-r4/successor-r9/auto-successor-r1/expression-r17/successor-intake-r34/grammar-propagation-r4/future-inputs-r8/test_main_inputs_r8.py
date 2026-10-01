"""Offline tests; external Root/acceptance/service boundaries are explicit stubs."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
R7 = HERE.parent / 'future-receiver-r7'


def load(path, name):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


OLD_TEST = load(R7 / 'test_epoch_r7.py', 'retained_r7_fixture')


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='offline-', dir=HERE)
        self.root = Path(self.temp.name).resolve()
        self.f = OLD_TEST.Fixture(self.root)
        self.G, self.R = self.f.G, self.f.R
        self.helper_path = self.root / self.G.R34 / 'grammar-propagation-r4/future-inputs-r8/assemble_main_inputs_r8.py'
        self.helper_path.parent.mkdir(parents=True)
        self.helper_path.write_bytes((HERE / 'assemble_main_inputs_r8.py').read_bytes())
        self.H = load(self.helper_path, 'fixture_main_inputs')
        self.H.ROOT = self.H.EXPECTED_ROOT = self.root
        self.H.HERE = self.helper_path.parent
        self.H.POLICY_ID = 'synthetic11'
        self.H.guard_module = lambda: self.G
        self.H.OBSERVER_LOCK = self.root / '04_reports/fixture-existing-observer.lock'
        for path in (self.H.OBSERVER_LOCK, self.root / '14_ledgers/.research_development_supply.lock',
                     self.root / '14_ledgers/.research_program_admission.lock',
                     self.root / self.G.STATE / '.lock', self.root / self.G.STATE / '.native-call-reservations.lock'):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'')
        self.f.write(str(self.R.CONFIG), self.f.actual)
        self.relay_live = self.root / '10_scripts/research_settlement_relay.py'
        self.relay_live.parent.mkdir(parents=True, exist_ok=True)
        self.relay_live.write_bytes(b'# SYNTHETIC OLD RELAY BYTES')
        self.f.write(str(self.f.dirs[1].relative_to(self.root) / 'decision.json'),
                     dict(status='PROPOSAL_REJECTED', reason='SYNTHETIC ORIGINAL CONSUMER DECISION'))
        self.request = self.f.write('04_reports/Main-explicit-request.txt', b'SYNTHETIC ENGINEERING REQUEST ONLY')
        self.owner_entry = self.f.write('10_scripts/synthetic-owned-bridge.py', b'# SYNTHETIC QUALIFIED OWNER')
        source = self.G.decode(self.G.checked(self.root, self.f.source))
        source['consumer_owner_scope'] = dict(schema_version='research_consumer_owner_scope_v1',
            entrypoints={str(self.root / self.owner_entry['path']): self.owner_entry['sha256']},
            import_modules={})
        self.f.source = self.f.write('04_reports/synthetic-current-owner-source.json', source)
        self.f.proof_source['source_manifest'] = self.f.source
        registry_path = self.root / '09_configs/research_programs_v1.json'
        registry = self.G.decode(registry_path.read_bytes())
        registry['development_supply']['initial_material'] = dict(
            schema_version=3, original_source57=self.f.actual['release'],
            frozen_context='SYNTHETIC ARCHIVED CONTEXT NEVER UPGRADED')
        self.f.write(str(registry_path.relative_to(self.root)), registry)
        self.kw = dict(source_ref=self.f.source, policy_ref=self.f.policy, upper_ref=self.f.upper,
            active_config_sha=self.f.ref(self.root / self.R.CONFIG)['sha256'],
            active_relay_sha=self.f.ref(self.relay_live)['sha256'], request_ref=self.request,
            epoch_id='inputs-r8-fixture', historical_debits=2, global_total=5, selected_max_events=4)
        self.out = self.root / self.H.R7 / 'freeze/inputs-r8-fixture'
        self.patches = [
            patch.dict(sys.modules, {'research_development_supply': types.SimpleNamespace(rounds_at=self.f.rounds)}),
            patch.object(subprocess, 'run', side_effect=AssertionError('NO_NATIVE_OR_SYSTEMD')),
            patch.object(self.H.os, 'geteuid', return_value=0)]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def run_assembly(self, **kwargs):
        return self.H.assemble(**dict(self.kw, **kwargs))

    def original_files(self):
        return {str(path.relative_to(self.root)): path.read_bytes()
                for path in self.root.rglob('*') if path.is_file() and not path.is_relative_to(self.out)}

    def test_real_r7_interface_assembly_then_actual_freeze_separate(self):
        before = self.original_files()
        result = self.run_assembly()
        self.assertEqual(result['status'], 'REPORT_INPUTS_ONLY_NOT_RESOURCE_NOT_ACCEPTANCE')
        self.assertEqual(self.original_files(), before)
        self.assertFalse((self.root / self.G.STATE / 'resource-revisions/inputs-r8-fixture').exists())
        data = self.G.decode(self.G.checked(self.root, result['main_input']))
        self.assertEqual(data['source_manifest'], self.f.source)
        self.assertEqual(data['limits'], dict(historical_debits=2, additional_calls=3,
                                            global_total=5, parallel=1, paid_retries=0))
        self.assertEqual(len(self.G.decode(self.G.checked(self.root, data['historical_receipts']))), 3)
        self.assertEqual(data['selected_max_events'], 4)
        self.assertEqual(data['expires_at'], self.f.expires)
        self.assertIn(self.owner_entry, data['additional_files'])
        request = self.G.checked(self.root, data['qualification_request'])
        self.assertIn(json.dumps(str(self.out / 'manifest.json')).encode(), request)
        self.assertIn(self.f.source['sha256'].encode(), request)
        old_template = self.G.decode(self.G.checked(self.root, self.f.old_template))
        new_template = self.G.decode(self.G.checked(self.root, data['template_update']['new_template']))
        self.assertEqual(new_template['model_observations'][:-1], old_template['model_observations'])
        self.assertFalse(result['resource_created'])
        # Explicit second step on disposable fixture only: actual frozen R7 consumes
        # these inputs without any candidate source/guard edits.
        prepare = OLD_TEST.load(self.root / self.f.prefix / 'freeze_receiver34_r2.py', 'actual_r7_separate_freeze')
        prepare.ROOT, prepare.HERE, prepare.STATE = self.root, self.root / self.f.prefix, self.root / self.G.STATE
        original_load = prepare.module
        prepare.module = lambda path, pin=None: self.G if path == prepare.HERE / 'bounded_receiver_resource34_r2.py' else original_load(path, pin)
        frozen = prepare.prepare_epoch(result['main_input'])
        self.assertEqual(frozen['status'], 'FROZEN_NOT_QUALIFIED_NOT_DEPLOYED')
        self.G.validate(self.root, frozen['resource'])
        self.assertEqual((self.root / self.R.CONFIG).read_bytes(),
                         before[str(self.R.CONFIG)])

    def test_pending_or_no_formal_rejection_cannot_be_assembled(self):
        original = self.f.dirs[1] / 'decision.json'
        original.unlink()
        with self.assertRaisesRegex(ValueError, 'original_consumer_not_settled'):
            self.run_assembly()
        self.assertFalse(self.out.exists())
        for status in ('HONEST_ABSTAIN', 'EXECUTION_FAILURE'):
            self.f.write(str(original.relative_to(self.root)), dict(status=status))
            with self.assertRaisesRegex(ValueError, 'original_002_literal_rejection_required'):
                self.run_assembly()
            self.assertFalse(self.out.exists())

    def test_explicit_n_cap_and_wrong_receipt_fail_closed(self):
        for update in ({'historical_debits': 3, 'global_total': 6}, {'global_total': 6},
                       {'selected_max_events': True}, {'selected_max_events': 5}):
            with self.assertRaises(ValueError):
                self.run_assembly(**update)
            self.assertFalse(self.out.exists())
        path = self.root / self.f.receipts[0]['path']
        path.write_bytes(self.G.encoded(dict(event_id='f' * 64, economic_allocation=False)))
        with self.assertRaisesRegex(ValueError, 'original_receipt_identity'):
            self.run_assembly()
        self.assertFalse(self.out.exists())

    def test_source_auth_expiry_preimage_and_symlink_negative(self):
        with patch.object(self.G, 'epoch_source', side_effect=ValueError('ROOT_OR_REGISTRY_REJECT')):
            with self.assertRaisesRegex(ValueError, 'ROOT_OR_REGISTRY_REJECT'):
                self.run_assembly()
        with self.assertRaises(ValueError):
            self.run_assembly(source_ref=dict(self.f.source, sha256='0' * 64))
        with self.assertRaisesRegex(ValueError, 'main_exact_live_preimages'):
            self.run_assembly(active_relay_sha='0' * 64)
        upper = self.G.decode(self.G.checked(self.root, self.f.upper))
        upper['expires_at'] = '2020-01-01T00:00:00+00:00'
        old = self.f.upper
        self.f.upper = self.f.write('04_reports/expired-upper.json', upper)
        with patch.object(self.G, 'UPPER_SHA', self.f.upper['sha256']):
            with self.assertRaisesRegex(ValueError, 'original_absolute_expiry'):
                self.run_assembly(upper_ref=self.f.upper)
        self.f.upper = old
        alias = self.root / '04_reports/source-alias.json'
        alias.symlink_to(self.root / self.f.source['path'])
        with self.assertRaises(ValueError):
            self.run_assembly(source_ref=dict(path=str(alias.relative_to(self.root)), sha256=self.f.source['sha256']))
        self.assertFalse(self.out.exists())

    def test_drift_leaves_only_inert_reports_no_main_input_or_resource(self):
        original_recheck = self.f.factory.recheck
        def changed(root, proof):
            # After real initial settlement readback, drift at final recheck.
            self.recheck_count += 1
            if self.recheck_count >= 2:
                (root / self.f.receipts[0]['path']).write_bytes(b'changed-original')
            return original_recheck(root, proof)
        self.recheck_count = 0
        with patch.object(self.f.factory, 'recheck', side_effect=changed):
            with self.assertRaises(ValueError):
                self.run_assembly()
        self.assertTrue((self.out / 'assembly-failure.json').exists())
        self.assertFalse((self.out / 'main-input.json').exists())
        self.assertFalse((self.root / self.G.STATE / 'resource-revisions/inputs-r8-fixture').exists())
        with self.assertRaisesRegex(ValueError, 'fresh_report_namespace'):
            self.run_assembly()

    def test_readonly_structure_no_dispatch_resource_or_original_write(self):
        tree = ast.parse((HERE / 'assemble_main_inputs_r8.py').read_bytes())
        imports = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))]
        text = ast.unparse(ast.Module(body=imports, type_ignores=[]))
        self.assertNotIn('subprocess', text)
        self.assertNotIn('socket', text)
        self.assertNotIn('requests', text)
        functions = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.assertNotIn('native', functions)
        calls = [ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)]
        for forbidden in ('prepare_epoch', 'observer_candidate', 'register', 'consume', 'sign', 'native'):
            self.assertFalse(any(c.endswith('.' + forbidden) or c == forbidden for c in calls), forbidden)
        self.assertNotIn('guard.validate', calls)
        before = self.original_files()
        self.run_assembly()
        self.assertEqual(self.original_files(), before)
        with self.assertRaisesRegex(ValueError, 'fresh_report_namespace'):
            self.run_assembly()

    def test_missing_existing_lock_and_non_main_root_are_inert(self):
        self.H.OBSERVER_LOCK.unlink()
        with self.assertRaisesRegex(ValueError, 'existing_fence_required'):
            self.run_assembly()
        self.assertFalse(self.out.exists())
        with patch.object(self.H.os, 'geteuid', return_value=501):
            with self.assertRaisesRegex(ValueError, 'actual_main_root_only'):
                self.run_assembly()
        self.assertFalse(self.out.exists())

    def test_authenticated_new_owner_scope_drift_not_historical_source_fallback(self):
        (self.root / self.owner_entry['path']).write_bytes(b'FOREIGN BRIDGE')
        with self.assertRaises(ValueError):
            self.run_assembly()
        self.assertFalse(self.out.exists())

    def test_frozen_r7_literal_pins_and_default_are_inert(self):
        for name, pin in self.H.PINS.items():
            self.assertEqual(hashlib.sha256((R7 / 'candidate' / name).read_bytes()).hexdigest(), pin)
        real = load(HERE / 'assemble_main_inputs_r8.py', 'inert_main')
        with patch.object(sys, 'argv', ['assemble_main_inputs_r8.py']):
            real.main()


if __name__ == '__main__':
    unittest.main()
