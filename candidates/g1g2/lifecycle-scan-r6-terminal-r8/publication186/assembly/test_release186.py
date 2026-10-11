"""Bounded actual185-to186 assembly checks; old source reviews are not rerun."""
import ast
import copy
from datetime import datetime, timezone
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).absolute().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


b = load('builder186_tests', HERE / 'build_release186.py')
old = load('original185_test_helpers', b.BASE / 'test_release185.py')
pub = load('publisher186_tests', HERE / 'publish_worker186.py')
fixture = load('original_R8_bottom_fixtures', b.SOURCE / 'review/terminal-r8/fixture.py')
denials = []


def audit(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system',
        'os.exec', 'os.posix_spawn', 'os.fork', 'sqlite3.connect', 'ctypes.dlopen'):
        denials.append(event)
        raise RuntimeError('offline_effect_denied:' + event)
    if event == 'open':
        name, mode, flags = args
        writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if writing and not isinstance(name, int):
            if not Path(name).absolute().is_relative_to(HERE):
                raise RuntimeError('write_outside_release186')


class Composition(unittest.TestCase):
    fixture = old.Composition.fixture
    run_actual = old.Composition.run_actual
    check_failure = old.Composition.check_failure

    @classmethod
    def setUpClass(cls):
        cls.outputs, cls.files = b.compose(json.loads(b.read(HERE / 'BUILD_STAMP.json'))['generated_at'])
        cls.meta = json.loads(cls.outputs[b.MANIFEST])
        with zipfile.ZipFile(b.BASE / 'local-worker-client_windows_v1.1.23.185.zip') as z:
            cls.before = {n: z.read(n) for n in z.namelist()}
        cls.directory = tempfile.TemporaryDirectory(prefix='offline186-', dir=HERE)
        cls.scratch = Path(cls.directory.name)
        old.scratch = cls.scratch
        cls.package = cls.scratch / 'package'
        cls.package.mkdir()
        for name, raw in cls.files.items():
            target = cls.package / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        (cls.package / 'worker_release_manifest.json').write_bytes(cls.outputs[b.MANIFEST])
        sys.path.insert(0, str(cls.package))
        cls.pre = importlib.import_module('qf_d_ft2026_8_unadopted_preflight_v7')
        cls.actual = old.worker_class(cls.files['local_worker_client.py'], cls.package / 'local_worker_client.py')
        cls.temp = json.loads(cls.files[cls.pre.boot.POLICY_MEMBER])['rules']['L01_roots']['temp']
        cls.params = json.loads(cls.outputs['FIXED_CONFIG_RELEASE_BOUND.json'])['params_template']
        cls.oldfile = cls.scratch / 'old-v7.py'
        cls.oldfile.write_bytes(cls.before[b.MEMBER])
        fixture.OLD, fixture.NEW = cls.oldfile, cls.package / b.MEMBER

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(cls.package))
        cls.directory.cleanup()

    def test_01_exact_rebuild_members_metadata_and_all_method_preservation(self):
        for name, raw in self.outputs.items():
            self.assertEqual(b.read(HERE / name), raw, name)
        self.assertEqual(set(self.before), set(self.files))
        self.assertEqual(len(self.files), 136)
        self.assertEqual({n for n in self.files if self.files[n] != self.before[n]}, b.CHANGED)
        old_methods, new_methods = b.methods(self.before['local_worker_client.py']), b.methods(self.files['local_worker_client.py'])
        self.assertEqual(old_methods.keys(), new_methods.keys())
        for name in old_methods:
            self.assertEqual(ast.dump(old_methods[name]), ast.dump(new_methods[name]), name)
        source = self.files['local_worker_client.py']
        self.assertEqual(source.replace(b'VERSION = "1.1.23.186"', b'VERSION = "1.1.23.185"', 1),
                         self.before['local_worker_client.py'])
        with self.assertRaisesRegex(ValueError, 'exact185_worker_preimage'):
            b.version_only(self.before['local_worker_client.py'] + b'\n')
        with zipfile.ZipFile(io.BytesIO(self.outputs[b.PACKAGE])) as z, \
             zipfile.ZipFile(b.BASE / 'local-worker-client_windows_v1.1.23.185.zip') as pre:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.namelist(), pre.namelist())
            self.assertEqual(z.comment, pre.comment)
            for a, c in zip(pre.infolist(), z.infolist()):
                for field in ('filename', 'date_time', 'compress_type', 'create_system', 'external_attr', 'extra', 'comment'):
                    self.assertEqual(getattr(a, field), getattr(c, field), (a.filename, field))
            self.assertEqual({r['path']: r['sha256'] for r in self.meta['files']},
                             {n: b.sha(z.read(n)) for n in z.namelist()})
        self.assertEqual(b.sha(b.semantic(self.meta)), json.loads(self.outputs['BUILD_IDENTITY.json'])['manifest_identity_hash'])

    def test_02_actual_method_new_bundle_cold_absent_reaches_native_boundary(self):
        for kind in ('system_observability', 'worker_system_observability', 'WORKER-SYSTEM-OBSERVABILITY'):
            worker, task = self.fixture()
            del worker._research_d_io
            task['task_type'] = kind
            with self.assertRaises(old.BeforeNative):
                self.run_actual(worker, task)
            self.assertFalse(hasattr(worker, '_research_d_io'))
            active = json.loads(worker._active_task_state_path.read_bytes())
            self.assertEqual(active['task'], task)
            self.assertEqual(active['phase'], 'RUNNING')
            self.assertEqual(getattr(worker, self.pre.DIAGNOSTIC_FIELD).stage, 'NATIVE_PAGES')

    def test_03_actual_method_existing_contract_and_lease_guards(self):
        old.Composition.test_04_contract_negatives_do_not_gain_admission(self)
        old.Composition.test_05_custody_and_expiry_specific_failures(self)
        old.Composition.test_06_package_pin_failure_and_actual_autonomy_projection(self)
        old.Composition.test_07_loaded_shared_method_tamper_still_held(self)

    def test_04_actual_cost_core_guards_with_same_185_and186_providers(self):
        tree = ast.parse(b.read(b.BASE / 'test_release185.py'))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Composition')
        fn = copy.deepcopy(next(n for n in cls.body if isinstance(n, ast.FunctionDef) and
                                n.name == 'test_11_actual_cost_core_guards_pass185_reject_shared_replacement'))
        changes = 0
        for n in ast.walk(fn):
            if isinstance(n, ast.Constant) and n.value == 'local-worker-client_windows_v1.1.23.184_manifest.json':
                n.value = 'local-worker-client_windows_v1.1.23.185_manifest.json'
                changes += 1
        self.assertEqual(changes, 1)
        env = dict(old.__dict__, b=b)
        exec(compile(ast.Module(body=[fn], type_ignores=[]), 'exact_old_guard_test_one_preimage_literal', 'exec'), env)
        env[fn.name](self)

    def test_05_final_package_terminal_absence_counterexample_and_exact_nonNone_denial(self):
        env, worker, task, calls = fixture.setup(old=True)
        with self.assertRaises(AttributeError) as exc:
            env['run'](worker, task)
        self.assertEqual(env['failure_projection'](worker, task, exc.exception)['stage'], 'TERMINAL')
        self.assertEqual(calls['native'], 1)
        env, worker, task, calls = fixture.setup()
        result = env['run'](worker, task)
        self.assertEqual(result['status'], 'success')
        self.assertFalse(hasattr(worker, '_research_d_io'))
        self.assertEqual(calls['native'], 1)
        for key in ('first_adoption_performed', 'admission_issued', 'execution_eligible'):
            self.assertIs(result['details'][key], False)
        for value in (False, 0, object()):
            env, worker, task, calls = fixture.setup()
            def change(*args):
                worker._research_d_io = value
                return True
            env['boot'].result_fits_submission = change
            with self.assertRaises(ValueError) as exc:
                env['run'](worker, task)
            self.assertEqual(env['failure_projection'](worker, task, exc.exception)['stage'], 'TERMINAL')
            self.assertEqual(calls['native'], 1)

    def test_06_caller_four_producers_and_no_new_identity_or_authority(self):
        cfg = json.loads(self.outputs['FIXED_CONFIG_RELEASE_BOUND.json'])
        contract = json.loads(b.read(b.SOURCE / b.CONTRACT_PATH, b.CONTRACT_SHA))
        ref = cfg['params_template']['D_readonly_bundle_ref']
        ident = json.loads(self.outputs['BUILD_IDENTITY.json'])
        for a, z in (('worker_version', 'worker_version'), ('source_hash', 'source_hash'),
                     ('manifest_identity_hash', 'manifest_identity_hash'), ('package_hash', 'package_sha256')):
            self.assertEqual(ref[a], ident[z])
        for row in contract['producer_source_pins']:
            self.assertEqual(b.sha(self.files[row['install_path']]), row['sha256'])
        self.assertEqual(cfg['D_project_observer_mode_source_sha256'], b.MEMBER_NEW)
        self.assertFalse(set(self.params) & {'task_id', 'claim_id', 'worker_generation', 'lease_token', 'grant'})
        self.assertFalse(cfg['caller_authorized'])
        self.assertIsNone(ident['actual_generation'])
        self.assertFalse(ident['publication'])

    def test_07_original_transaction_opcodes_locks_and_missing_real_review_hold(self):
        engine = pub.load_engine(HERE)
        original = types.ModuleType('original169_test_only')
        original.__file__ = str(HERE / 'reuse/publish_worker169.py')
        exec(compile(b.read(Path(original.__file__), pub.ENGINE_SHA), original.__file__, 'exec'), original.__dict__)
        self.assertEqual(engine.main.__code__.co_code, original.main.__code__.co_code)
        self.assertEqual(engine.main.__code__.co_names, original.main.__code__.co_names)
        self.assertEqual(engine.main.__code__.co_varnames, original.main.__code__.co_varnames)
        for name in ('PUBLICATION_LOCK', 'CONTROL_LOCK', 'PHASES', 'FINAL'):
            self.assertEqual(getattr(engine, name), getattr(original, name))
        self.assertEqual(engine.NEW_ZIP, b.sha(self.outputs[b.PACKAGE]))
        self.assertEqual(engine.OLD_ZIP, b.OLD['package_sha256'])
        with self.assertRaisesRegex(ValueError, '^plain_single_link_required:results.json$'):
            engine.review_binding('0' * 64)
        with self.assertRaisesRegex(ValueError, 'Main_fixed_Hub_staging_only'):
            pub.main(['--review-sha256', '0' * 64])

    def test_08_synthetic_publication_review_and_fresh185_negatives_no_publish(self):
        stage = self.scratch / 'publication'
        stage.mkdir()
        names = [r['path'] for r in json.loads(b.read(HERE / 'binding-delta-MANIFEST.json'))['files']]
        names += ['binding-delta-MANIFEST.json', 'RELEASE_IDENTITY.json']
        for name in names:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b.read(HERE / name))
        ticket = json.loads(b.read(HERE / 'PUBLICATION_REVIEW_REQUIREMENTS.json'))['exact_fields']
        ticket['TEST_ONLY_NEVER_ISSUED'] = True
        path = stage / 'review/results.json'
        engine = pub.load_engine(stage)
        path.write_bytes(b.encode(ticket))
        self.assertEqual(engine.review_binding(b.sha(path.read_bytes()))['source_review_sha256'], b.SOURCE_REVIEW)
        for key, value in (('reviewer_thread_id', b.AUTHOR), ('research_grant', True),
                           ('diagnostic_contract_sha256', '0' * 64)):
            wrong = dict(ticket, **{key: value})
            path.write_bytes(b.encode(wrong))
            with self.assertRaises(ValueError):
                engine.review_binding(b.sha(path.read_bytes()))
        state = self.scratch / 'state.json'
        packages = self.scratch / 'packages'
        packages.mkdir()
        engine.STATE, engine.PACKAGES = state, packages
        row = dict(timestamp=datetime.now(timezone.utc).isoformat(), worker_version='1.1.23.185',
            current_task=None, current_claim_id=None, runtime_source_hash=b.OLD['source_hash'],
            package_hash=b.OLD['package_sha256'], manifest_identity_hash=b.OLD['manifest_identity_hash'],
            startup_owner='task_scheduler_worker_host', runtime_instance_id='SYNTHETIC185',
            worker_generation='SYNTHETIC185', canonical_authoritative=True, identity_conflict=False)
        state.write_bytes(b.encode({'workers': {'local-01': row}}))
        self.assertEqual(engine.fresh()['runtime_instance_id'], 'SYNTHETIC185')
        for key, value in (('runtime_source_hash', '0' * 64), ('current_claim_id', 'BUSY'),
                           ('manifest_identity_hash', '0' * 64), ('canonical_authoritative', False)):
            state.write_bytes(b.encode({'workers': {'local-01': dict(row, **{key: value})}}))
            with self.assertRaises(ValueError):
                engine.fresh()
        state.write_bytes(b.encode({'workers': {'local-01': row}}))
        (packages / 'qf186-foreign').write_bytes(b'occupied')
        with self.assertRaisesRegex(ValueError, 'version186_occupied_no_takeover'):
            engine.fresh()
        self.assertFalse((stage / 'publication.json').exists())


if __name__ == '__main__':
    sys.addaudithook(audit)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Composition))
    print(stream.getvalue())
    report = dict(qualification='AUTHOR_OFFLINE_PACKAGE_BINDING_NOT_WINDOWS_OR_INDEPENDENT_GO',
        tests_run=result.testsRun, success=result.wasSuccessful(), failures=len(result.failures),
        errors=len(result.errors), audit_denials=denials,
        source_review_reused_not_full_suite_rerun=b.SOURCE_REVIEW,
        package_identity=json.loads(b.read(HERE / 'BUILD_IDENTITY.json')),
        test_source_sha256=b.sha(b.read(Path(__file__).absolute())),
        builder_sha256=b.sha(b.read(HERE / 'build_release186.py')),
        boundaries=['actual extracted Worker methods; no real constructor',
            'synthetic claim/generation/lease; not issued', 'D temp is_dir fixture; not native D',
            'stop before actual native constructor in assembled-method checks',
            'actual full _run/run/FailureReceipt AST with explicitly reused native/source/custody bottom fixtures',
            'synthetic reviewer tickets only in deleted test scratch; none in release/review/results.json',
            'publisher definitions/review/fresh only; engine.main never called'],
        network=False, Provider=False, Hub=False, Windows=False, production_write=False)
    b.create(HERE / 'SELFTEST_R2.log', stream.getvalue().encode())
    b.create(HERE / 'SELFTEST_R2.json', b.encode(report))
    raise SystemExit(0 if result.wasSuccessful() and not denials else 1)

