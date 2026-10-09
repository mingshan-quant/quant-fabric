"""Isolated integration fixtures; no native Windows, Hub, network, SDK or paid calls."""
import argparse
import ast
import contextlib
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prepare as p
WORK = HERE/'test-work'
WORK.mkdir(exist_ok=True)


def audit(event, args):
    if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
        raise AssertionError('network_or_child_forbidden')
    paths = []
    if event == 'open' and not isinstance(args[0], int):
        mode, flags = args[1:3]
        if (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)):
            paths.append(args[0])
    if event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.chmod', 'os.utime'}:
        paths.append(args[0])
    if event in {'os.rename', 'os.link', 'os.symlink'}:
        paths.extend(args[:2])
    for value in paths:
        if isinstance(value, (str, bytes, os.PathLike)):
            path = Path(value)
            if path.is_absolute() and not path.is_relative_to(HERE):
                raise AssertionError('outside_candidate_write')


sys.addaudithook(audit)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Backend:
    def __init__(self, fail=None, clock=None):
        self.fail, self.clock = fail, clock
        self.opened, self.closed = [], []
    def open_volume(self, name):
        self.opened.append('D:\\')
        return 'D:\\'
    def open_child(self, parent, name):
        path = str(PureWindowsPath(parent)/name)
        if self.clock is not None:
            self.clock[0] += 1
        if path == self.fail:
            raise OSError('NtCreateFile:0xc0000034')
        self.opened.append(path)
        return path
    def volume(self, handle):
        return dict(volume_id='fixture-D', filesystem='NTFS', drive_type=3,
                    capacity_bytes=10000000000, free_bytes=9000000000)
    def info(self, handle):
        return dict(volume_id='fixture-D', file_id=p.sha(handle.encode()), reparse=False,
                    directory=True, links=1, allocated_bytes=4096)
    def entries(self, handle):
        return []
    def verify_unchanged(self, handle):
        pass
    def close(self, handle):
        self.closed.append(handle)


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(dir=WORK)
        cls.root = Path(cls.temp.name)
        cls.result = json.loads((HERE/'built/BUILD_RESULT.json').read_bytes())
        cls.meta = json.loads((HERE/'built/prepared'/p.PACKAGE.replace('.zip', '_manifest.json')).read_bytes())
        with zipfile.ZipFile(HERE/'built/prepared'/p.PACKAGE) as z:
            cls.members = {i.filename: z.read(i) for i in z.infolist()}
        cls.b = types.ModuleType('fixture_bootstrap168')
        cls.b.__file__ = str(cls.root/'qf_d_readonly_bootstrap.py')
        exec(compile(cls.members['qf_d_readonly_bootstrap.py'], cls.b.__file__, 'exec'), cls.b.__dict__)
        for name in (*cls.b.READ_CLOSURE, cls.b.DESCRIPTOR_MEMBER, cls.b.POLICY_MEMBER):
            target = cls.root/name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(cls.members[name])
        (cls.root/'worker_release_manifest.json').write_bytes(p.encode(cls.meta))
        sys.path.insert(0, str(cls.root))
        from qf_d_storage import consumer, sampler
        cls.consumer, cls.sampler = consumer, sampler
        cls.descriptor = json.loads(cls.members[cls.b.DESCRIPTOR_MEMBER])
        cls.policy = json.loads(cls.members[cls.b.POLICY_MEMBER])
        cls.scope = {'project_id': cls.descriptor['project_id'],
            'persistent_roots': [cls.policy['rules']['L01_roots'][k] for k in cls.b.ROOT_KEYS],
            'source': 'original_D_policy:'+cls.descriptor['original_policy_reference']['sha256']}
        cls.d = load('d_once', HERE/'caller-unbound/d_once.py')
        sys.modules['d_once'] = cls.d
        cls.collector = load('collector168', HERE/'caller-unbound/collect.py')
        cls.bind = load('binding168', HERE/'bind_activation.py')
        tree = ast.parse(cls.members['local_worker_client.py'])
        methods = [n for c in tree.body if isinstance(c, ast.ClassDef) for n in c.body
                   if isinstance(n, ast.FunctionDef) and n.name in (
                       '_five_dimension_score', '_autonomy_fields', '_ensure_autonomy_result_fields', 'submit_result')]
        namespace = {'retry_request': lambda f, *a, **k: f()}
        exec(compile(ast.Module(body=methods, type_ignores=[]), str(cls.root/'local_worker_client.py'), 'exec'), namespace)
        cls.worker_type = type('IsolatedOriginalResultMethods', (), {n.name: namespace[n.name] for n in methods})

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(cls.root))
        cls.temp.cleanup()

    def worker(self):
        w = self.worker_type()
        w.node_id, w._runtime_instance_id = 'local-01', 'a'*32
        w._runtime_source_hash = self.result['source_hash']
        w.config, w.client = {}, object()
        w.logger = types.SimpleNamespace(info=lambda *a: None)
        w._research_note_ack = lambda *a: None
        w._record_hub_http_success = lambda *a: None
        ns = {}
        exec(compile('def execute_task(self): pass', str(self.root/'local_worker_client.py'), 'exec'), ns)
        w.execute_task = types.MethodType(ns['execute_task'], w)
        return w

    def task(self):
        task = json.loads((HERE/'caller-unbound/INPUT.json').read_bytes())
        task.update(claim_id='fixture-claim', lease_token='fixture-not-secret-token', worker_generation='a'*32)
        return task

    def sample(self, failure=None, **kwargs):
        backend = Backend(failure, kwargs.pop('backend_clock', None))
        sample = self.sampler.collect(self.scope, backend, **kwargs)
        self.assertCountEqual(backend.opened, backend.closed)
        return sample

    def bootstrap(self, sample):
        process = types.ModuleType('qf_d_process_observation')
        process.bounded_process_observation = lambda *a: {'status': 'UNKNOWN_FIXTURE', 'observed_at': datetime.now(timezone.utc).isoformat()}
        class TempPath:
            def __init__(self, *a): pass
            def is_dir(self): return True
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {'qf_d_process_observation': process}))
            stack.enter_context(patch.object(self.b, 'os', types.SimpleNamespace(name='nt', getpid=lambda: 1)))
            stack.enter_context(patch.object(self.b, 'Path', TempPath))
            stack.enter_context(patch.object(self.b, 'original_custody', return_value={'task_id': p.TASK}))
            stack.enter_context(patch.object(self.b, 'package_materials', return_value=(self.descriptor, self.policy, {'fixture': True})))
            stack.enter_context(patch('qf_d_storage.checkpoint.plain', return_value=None))
            bounded = stack.enter_context(patch.object(self.sampler, 'bounded_native_sample', return_value=sample))
            stack.enter_context(patch.object(self.b, 'bounded_runtime_observation', return_value={'status': 'NOT_TESTED_FIXTURE'}))
            value = self.b.run(self.worker(), self.task())
            self.assertEqual(bounded.call_args.kwargs['seconds'], 8)
            return value

    def test_01_reproducible_exact_two_member_delta(self):
        _, infos, comment, before, after, _ = p.source_inputs()
        self.assertEqual(p.sha(p.pack(infos, comment, after)), self.result['package_sha256'])
        self.assertEqual({n for n in after if before[n] != after[n]}, {'local_worker_client.py', 'qf_d_storage/sampler.py'})
        self.assertEqual(before['local_worker_client.py'].replace(b'VERSION = "1.1.23.167"', b'VERSION = "1.1.23.168"'), after['local_worker_client.py'])
        self.assertEqual(len(after), 90)
        self.assertNotIn('d_temp_initialization', self.meta)
        for row in self.meta['files']:
            self.assertEqual(row['sha256'], p.sha(after[row['path']]))

    def test_02_real_package_material_consumer_accepts_new_hash_closure(self):
        descriptor, policy, proof = self.b.package_materials(self.worker(), self.task())
        self.assertEqual(descriptor, self.descriptor)
        self.assertEqual(policy, self.policy)
        self.assertIn('qf_d_storage/sampler.py', proof['verified_read_closure'])
        self.assertEqual(len(self.scope['persistent_roots']), 8)
        self.assertEqual(self.consumer.scope_identity(self.scope), self.descriptor['scope_sha256'])

    def test_03_package_pin_drift_is_rejected(self):
        task = self.task()
        task['params']['D_readonly_bundle_ref']['manifest_identity_hash'] = '0'*64
        with self.assertRaisesRegex(ValueError, 'installed_manifest_identity_mismatch'):
            self.b.package_materials(self.worker(), task)

    def test_04_missing_root_location_passes_bootstrap_not_admission(self):
        sample = self.sample(self.scope['persistent_roots'][0])
        value = self.bootstrap(sample)
        actual = value['details']['D_allocated_observation']
        self.assertEqual(len(actual['root_observations']), 8)
        self.assertEqual(actual['root_observations'][0]['status'], 'OPEN_FAILED_MISSING_STATUS')
        self.assertEqual(actual['status'], 'PARTIAL')
        self.assertIsNone(actual['allocated_bytes'])
        self.assertFalse(value['details']['admission_issued'])
        self.assertFalse(value['details']['coherence_granted'])
        self.assertEqual(value['details']['first_window_status'], 'FIRST_WINDOW_UNPROVEN')

    def test_05_deadline_preserves_unprobed_root_locations(self):
        clock = [0]
        sample = self.sample(clock=lambda: clock[0], seconds=1, backend_clock=clock)
        self.assertEqual(len(sample['root_observations']), 8)
        self.assertEqual([r['status'] for r in sample['root_observations'][1:]], ['NOT_PROBED_DEADLINE']*7)
        self.assertIsNone(sample['allocated_bytes'])

    def test_06_real_submit_payload_retains_roots_and_complete_512KiB_bound(self):
        sample = self.sample(self.scope['persistent_roots'][0])
        sample['records'] = [{'fixture_padding': 'x'*(512*1024)}]
        value = self.bootstrap(sample)
        self.assertEqual(value['status'], 'success')
        observed = value['details']['D_allocated_observation']
        self.assertEqual(len(observed['root_observations']), 8)
        self.assertFalse(observed['full_metadata_records_returned'])
        posted = []
        lifecycle = types.ModuleType('qf_worker_lifecycle')
        lifecycle.post_result = lambda client, payload: posted.append(payload) or {'status': 'fixture_ack'}
        with patch.dict(sys.modules, {'qf_worker_lifecycle': lifecycle}):
            self.worker().submit_result(p.TASK, value['status'], value['summary'], value['details'], self.task())
        raw = json.dumps(posted[0], ensure_ascii=True).encode('ascii')
        self.assertLessEqual(len(raw), 512*1024)
        self.assertEqual(posted[0]['details']['D_allocated_observation']['root_observations'], sample['root_observations'])

    def test_07_root_observations_cannot_be_silently_dropped_to_fit(self):
        sample = self.sample()
        sample['root_observations'][0]['fixture_padding'] = 'x'*(512*1024)
        value = self.bootstrap(sample)
        self.assertEqual(value['status'], 'failed')
        self.assertEqual(value['details']['failure_reason'], 'diagnostic_complete_submission_bound')
        self.assertEqual(value['details']['failure_stage'], 'RESULT_BOUND')

    def test_08_collector_complete_encoding_preserves_roots_and_fails_over_bound(self):
        roots = self.sample()['root_observations']
        value = {'rows': [{'payload': {'details': {'D_allocated_observation': {'root_observations': roots}}}}],
                 'reports': [{'payload': {'root_observations': roots}, 'raw_utf8': json.dumps(roots)}]}
        actual = json.loads(self.collector.encode_complete(value))
        self.assertEqual(actual, value)
        with patch.object(self.collector, 'MAX_COMPLETE_CAPTURE_BYTES', 100):
            with self.assertRaisesRegex(ValueError, 'complete_capture_bound_no_field_truncation'):
                self.collector.encode_complete(value)

    def test_09_unknown_generation_and_existing_intent_never_relaunch(self):
        with self.assertRaisesRegex(ValueError, 'NOT_READY_GENERATION'):
            self.d.require_generation()
        with tempfile.TemporaryDirectory(dir=WORK) as name:
            root = Path(name)
            (root/'ingest.intent.json').write_text('{"state":"UNKNOWN"}')
            for mode in ('dryrun', 'ingest'):
                with self.assertRaises(ValueError):
                    self.d.no_prior(root, mode)

    def test_10_exact_SQL_pending_task_not_prefix_or_result_authority(self):
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE outbox(ledger_path TEXT, payload_json TEXT)')
        for ledger, tid in [('results', p.TASK), ('tasks', p.TASK+'-suffix')]:
            db.execute('INSERT INTO outbox VALUES (?,?)', (str(self.d.ROOT/'14_ledgers'/f'{ledger}.jsonl'), json.dumps({'task_id': tid})))
        self.assertFalse(self.d.existing_task(db))
        db.execute('INSERT INTO outbox VALUES (?,?)', (str(self.d.ROOT/'14_ledgers/tasks.jsonl'), json.dumps({'task_id': p.TASK, 'status': 'pending'})))
        self.assertTrue(self.d.existing_task(db))
        db.close()

    def test_11_exact_params_no_arbitrary_path_and_original_entry_pins(self):
        raw = (HERE/'caller-unbound/INPUT.json').read_bytes()
        seed = (HERE/'caller-unbound/DIAGNOSTIC_TASK.NOT_ISSUED.json').read_bytes()
        value = self.d.exact_payload(raw, seed)
        value['params']['arbitrary_path'] = 'C:\\secret'
        with self.assertRaisesRegex(ValueError, 'exact_frozen_params_required'):
            self.d.exact_payload(p.encode(value), seed)
        old = json.loads((p.CALLER/'DEPENDENCIES.json').read_bytes())
        new = json.loads((HERE/'caller-unbound/DEPENDENCIES.json').read_bytes())
        self.assertEqual(new['original_entry_pins'], old['original_entry_pins'])

    def test_12_prior_generation_and_unactivated_receipt_rejected(self):
        self.bind.verify_preimage()
        for generation in (None, p.OLD_GENERATION):
            node = dict(self.bind.PINS, runtime_instance_id=generation, worker_generation=generation)
            with self.assertRaisesRegex(ValueError, 'actual_new_generation'):
                self.bind.verify_activation({'readonly': True, 'new_tasks': 0, 'worker': node})
        with self.assertRaisesRegex(ValueError, 'readonly_receipt'):
            self.bind.verify_activation({'readonly': False})
        self.assertFalse((HERE/'caller-bound').exists())

    def test_13_no_maintenance_intent_returns_before_any_initialization(self):
        source = ast.parse(self.members['qf_d_temp_init.py'])
        nodes = [n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == '_run']
        ns = {'CONTRACT': 'fixture', 'TARGET': 'fixture', 'Held': type('Held', (Exception,), {}), 'CODES': frozenset()}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'original167_lifecycle', 'exec'), ns)
        value = ns['_run'](object(), lambda worker: None, lambda: self.fail('no initialization'))
        self.assertEqual(value['status'], 'DISABLED')
        self.assertEqual(value['code'], 'NO_EXPLICIT_MANIFEST_INTENT')
        release = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == 'release')
        self.assertIn('"d_temp_initialization" not in manifest', ast.get_source_segment(self.members['qf_d_temp_init.py'].decode(), release))

    def test_18_original_canonical_and_evidence_readers_preserve_root_fields(self):
        with tempfile.TemporaryDirectory(dir=WORK) as name:
            root = Path(name)
            inbox = root/'03_evidence/inbox'
            inbox.mkdir(parents=True)
            detail = {'D_allocated_observation': self.sample(self.scope['persistent_roots'][0])}
            report = {'task_id': p.TASK, 'details': detail}
            raw = p.encode(report)
            (inbox/'fixture.json').write_bytes(raw)
            common = types.SimpleNamespace(ROOT=root, TASK=p.TASK, need=p.need, sha=p.sha, digest=lambda x: x)
            source = p.read(p.CONT.parent/'worker163-candidate/collect_maintenance010_r2.py', self.d.COLLECTOR_SHA)
            readers = self.d.functions(source, ('selected_rows', 'read_small_report', 'evidence'),
                {'c': common, 'Path': Path, 'json': json, 'os': os, 'stat': __import__('stat')}, 'pinned_original_reader')
            db = sqlite3.connect(':memory:')
            db.row_factory = sqlite3.Row
            db.execute('CREATE TABLE outbox(outbox_id INTEGER,commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_sha256 TEXT,payload_json TEXT,projected_at TEXT)')
            payloads = [('results', {'task_id': p.TASK, 'status': 'success', 'details': detail}),
                ('evidence_index', {'task_id': p.TASK, 'stored_as': 'fixture.json', 'content_sha256': p.sha(raw), 'size_bytes': len(raw)})]
            for seq, (ledger, value) in enumerate(payloads, 1):
                body = p.encode(value).decode()
                db.execute('INSERT INTO outbox VALUES (?,?,?,?,?,?,?)',
                    (seq, seq, 0, str(root/'14_ledgers'/f'{ledger}.jsonl'), p.sha(body.encode()), body, None))
            selected = readers['selected_rows'](db, 1, 2)
            reports = readers['evidence'](selected)
            actual = json.loads(self.collector.encode_complete({'rows': selected, 'reports': reports}))
            self.assertEqual(actual['rows'][0]['payload']['details'], detail)
            self.assertEqual(actual['reports'][0]['payload']['details'], detail)
            self.assertEqual(actual['reports'][0]['raw_utf8'].encode(), raw)
            self.assertEqual(actual['reports'][0]['readback'], 'MATCHED')
            db.close()


class Publisher(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=WORK)
        self.root = Path(self.temp.name)
        self.pub = load('publisher168_fixture', HERE/'publisher/publish_worker168.py')
        self.pub.BASE = self.root/'candidate'
        self.pub.PACKAGES = self.root/'packages'
        self.pub.STATE = self.root/'state.json'
        self.pub.PUBLICATION_LOCK, self.pub.CONTROL_LOCK = self.root/'publication.lock', self.root/'control.lock'
        self.pub.BASE.mkdir()
        self.pub.PACKAGES.mkdir()
        self.pub.BASE.joinpath('review').mkdir()
        self.current_zip = self.pub.PACKAGES/'local-worker-client_windows_v1.zip'
        self.current_meta = self.pub.PACKAGES/'local-worker-client_windows_v1_manifest.json'
        shutil.copyfile(p.OLD/'prepared/local-worker-client_windows_v1.1.23.167.zip', self.current_zip)
        shutil.copyfile(p.OLD/'prepared/local-worker-client_windows_v1.1.23.167_manifest.json', self.current_meta)
        for name in (p.PACKAGE, p.PACKAGE.replace('.zip', '_manifest.json')):
            shutil.copyfile(HERE/'built/prepared'/name, self.pub.BASE/name)
        shutil.copyfile(HERE/'publisher/binding-delta-MANIFEST.json', self.pub.BASE/'binding-delta-MANIFEST.json')
        shutil.copyfile(HERE/'publisher/review/source-results.json', self.pub.BASE/'review/source-results.json')
        self.state = {'timestamp': datetime.now(timezone.utc).isoformat(), 'worker_version': '1.1.23.167',
            'runtime_source_hash': p.OLD_SOURCE, 'package_hash': p.OLD_ZIP, 'current_task': '', 'current_claim_id': '',
            'runtime_instance_id': p.OLD_GENERATION, 'worker_generation': p.OLD_GENERATION,
            'startup_owner': 'task_scheduler_worker_host'}
        self.pub.STATE.write_bytes(p.encode({'workers': {'local-01': self.state}}))
        source = ast.parse((HERE/'publisher/publish_worker168.py').read_bytes())
        fn = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == 'review_binding')
        assignment = next(n for n in fn.body if isinstance(n, ast.Assign) and n.targets[0].id == 'expected')
        rv = eval(compile(ast.Expression(assignment.value), 'fixture_review', 'eval'), self.pub.__dict__)
        rv.update(source_review_sha256=p.REVIEW, fixture_only=True, not_actual_independent_review=True)
        self.review_raw = p.encode(rv)
        (self.pub.BASE/'review/results.json').write_bytes(self.review_raw)
    def tearDown(self):
        self.temp.cleanup()
    def run_pub(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.pub.main(['--review-sha256', p.sha(self.review_raw)])
        return json.loads(out.getvalue())
    def test_14_normal_fixture_CAS_and_idempotent_readback(self):
        value = self.run_pub()
        self.assertEqual(value['phase'], self.pub.FINAL)
        self.assertEqual(p.sha(self.current_zip.read_bytes()), self.pub.NEW_ZIP)
        self.assertEqual(p.sha((self.pub.BASE/'worker167-preimage.zip').read_bytes()), p.OLD_ZIP)
        with patch.object(self.pub.os, 'replace', side_effect=AssertionError('no replay write')):
            self.assertEqual(self.run_pub(), value)
    def test_15_interrupted_manifest_swap_recovers_same_transaction(self):
        original = os.replace
        def crash(src, dst):
            if Path(dst) == self.current_meta:
                raise OSError('fixture crash')
            return original(src, dst)
        with patch.object(self.pub.os, 'replace', side_effect=crash):
            with self.assertRaises(OSError):
                self.run_pub()
        self.assertEqual(p.sha(self.current_zip.read_bytes()), self.pub.NEW_ZIP)
        self.assertEqual(p.sha(self.current_meta.read_bytes()), p.OLD_META)
        self.assertEqual(self.run_pub()['phase'], self.pub.FINAL)
    def test_16_named_occupied_or_foreign_preimage_stops_before_intent(self):
        named = self.pub.PACKAGES/p.PACKAGE
        named.write_bytes(b'foreign')
        with self.assertRaisesRegex(ValueError, 'named_package_exists_before_transaction'):
            self.run_pub()
        self.assertFalse((self.pub.BASE/'publication.json').exists())
        named.unlink()
        self.current_meta.write_bytes(b'foreign')
        with self.assertRaisesRegex(ValueError, 'canonical_preimage_drift'):
            self.run_pub()
        self.assertFalse((self.pub.BASE/'publication.json').exists())
    def test_17_actual_review_missing_or_wrong_scope_refuses(self):
        (self.pub.BASE/'review/results.json').unlink()
        with self.assertRaisesRegex(ValueError, 'plain_single_link_required'):
            self.run_pub()
        self.assertFalse((HERE/'publisher/review/results.json').exists())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt-prefix', help='Optional create-only local test receipts; omitted on independent rerun.')
    args = parser.parse_args()
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]))
    raw = stream.getvalue()
    print(raw, end='')
    receipts = {'OUTPUT.txt': raw.encode(), 'RESULTS.json': p.encode({
        'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'passed': result.wasSuccessful(), 'native_Windows': 'NOT_RUN', 'production_writes': 0,
        'Provider_calls': 0, 'fixture_only_no_independent_acceptance': True})}
    if args.receipt_prefix:
        p.need(args.receipt_prefix.isidentifier(), 'simple_receipt_prefix')
        for name, data in receipts.items():
            with (HERE/(args.receipt_prefix+'_'+name)).open('xb') as f:
                f.write(data)
    raise SystemExit(not result.wasSuccessful())
