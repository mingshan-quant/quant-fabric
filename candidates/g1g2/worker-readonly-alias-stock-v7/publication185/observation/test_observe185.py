"""Local synthetic cases only; no Hub files, systemctl or network are executed."""
import ast
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout, redirect_stderr

HERE = Path(__file__).resolve().parent
TRANSPORT = HERE.parent
spec = importlib.util.spec_from_file_location('observe185', HERE / 'observe185.py')
obs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(obs)
IDENTITY_RAW = (TRANSPORT / 'bound-r1/publication/RELEASE_IDENTITY.json').read_bytes()
IDENTITY = json.loads(IDENTITY_RAW)
MANIFEST_RAW = (TRANSPORT / 'bound-r1/publication/local-worker-client_windows_v1.1.23.185_manifest.json').read_bytes()
NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)
ENC = lambda v: json.dumps(v).encode()


def fixtures():
    worker = {**obs.expected_worker(IDENTITY), 'runtime_instance_id': 'f' * 32,
              'worker_generation': 'f' * 32, 'canonical_authoritative': True,
              'identity_conflict': False, 'startup_owner': obs.OWNER,
              'current_task': None, 'current_claim_id': None, 'blockers': [],
              'timestamp': (NOW - timedelta(seconds=10)).isoformat(),
              'capabilities': ['worker_system_observability_v1123_48']}
    return {'identity': IDENTITY_RAW, 'canonical_manifest': MANIFEST_RAW,
            'node': ENC({'workers': {'local-01': worker}}),
            'durable': ENC({'generated_at': (NOW - timedelta(seconds=20)).isoformat(),
                            'workers': {'local-01': copy.deepcopy(worker)}})}


def mutate(raw, source, key, value):
    data = json.loads(raw[source])
    data['workers']['local-01'][key] = value
    raw[source] = ENC(data)


class Activation(unittest.TestCase):
    def test_actual_source_pins_and_consumer_compatibility(self):
        source = TRANSPORT / 'candidate-r1/preflight185_once.py'
        raw = source.read_bytes()
        self.assertEqual(obs.sha(raw), '68be5cf84293adaaaa8b5dcdb80219d89dc814ce8b38798d9fa10ecd4730966a')
        fn = next(n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name == 'activation_generation')
        ns = {'re': re, 'need': obs.need}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(source), 'exec'), ns)
        result = obs.projection(fixtures(), NOW)
        self.assertEqual(ns['activation_generation'](result, IDENTITY), 'f' * 32)
        self.assertFalse(result['Host_qualification_proven'])
        self.assertEqual(result['capability_contract']['required_capabilities'], [])

    def test_four_pins_old_generation_and_owner_refuse(self):
        cases = [(k, 'bad') for k in obs.expected_worker(IDENTITY)]
        cases += [('runtime_instance_id', obs.OLD_GENERATIONS[-1]), ('worker_generation', '0' * 32),
                  ('startup_owner', 'other'), ('canonical_authoritative', False), ('identity_conflict', True),
                  ('current_task', 'busy'), ('current_claim_id', 'busy'), ('capabilities', [])]
        for key, value in cases:
            with self.subTest(key=key):
                raw = fixtures(); mutate(raw, 'node', key, value)
                with self.assertRaises(obs.Held): obs.projection(raw, NOW)

    def test_freshness_exact_boundaries(self):
        for seconds in (120, -1):
            raw = fixtures(); mutate(raw, 'node', 'timestamp', (NOW - timedelta(seconds=seconds)).isoformat())
            with self.assertRaisesRegex(obs.Held, 'node_not_fresh'): obs.projection(raw, NOW)
        for seconds in (300, -1):
            raw = fixtures(); d = json.loads(raw['durable'])
            d['generated_at'] = (NOW - timedelta(seconds=seconds)).isoformat(); raw['durable'] = ENC(d)
            with self.assertRaisesRegex(obs.Held, 'durable_not_fresh'): obs.projection(raw, NOW)

    def test_durable_omissions_and_conflicts(self):
        raw = fixtures(); d = json.loads(raw['durable'])
        for key in ('manifest_identity_hash', 'worker_generation', 'startup_owner'):
            del d['workers']['local-01'][key]
        raw['durable'] = ENC(d)
        obs.projection(raw, NOW)
        for key, value in [('manifest_identity_hash', 'bad'), ('runtime_source_hash', 'bad'),
                           ('runtime_instance_id', '0' * 32), ('identity_conflict', True),
                           ('current_task', 'busy'), ('blockers', ['held'])]:
            with self.subTest(key=key):
                raw = fixtures(); mutate(raw, 'durable', key, value)
                with self.assertRaises(obs.Held): obs.projection(raw, NOW)

    def test_transport_identity_and_manifest_refuse(self):
        raw = fixtures(); mutate(raw, 'node', 'latest_transport_observation', {'package_hash': 'bad'})
        with self.assertRaisesRegex(obs.Held, 'transport_conflict'): obs.projection(raw, NOW)
        for key in ('identity', 'canonical_manifest'):
            raw = fixtures(); raw[key] += b' '
            with self.assertRaises(obs.Held): obs.projection(raw, NOW)

    def test_same_bytes_different_inode_cross_sample_refuse(self):
        raw = fixtures(); counts = {}
        def sample(path, limit):
            key = next(k for k, p in obs.PATHS.items() if p == path)
            counts[key] = counts.get(key, 0) + 1
            return raw[key], counts[key] if key == 'node' else 1
        with patch.object(obs, 'sample', side_effect=sample):
            with self.assertRaisesRegex(obs.Held, 'sampling_changed:node'): obs.activation()


class IOAndReceipts(unittest.TestCase):
    def test_plain_symlink_hardlink_and_size(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root).resolve(); p = root / 'a'; p.write_bytes(b'123')
            self.assertEqual(obs.read(p, 3), b'123')
            with self.assertRaises(obs.Held): obs.read(p, 2)
            link = root / 'link'; link.symlink_to(p)
            with self.assertRaises(obs.Held): obs.read(link, 3)
            directory_link = root / 'alias'; directory_link.symlink_to(root, target_is_directory=True)
            with self.assertRaises(obs.Held): obs.read(directory_link / 'a', 3)
            os.link(p, root / 'hard')
            with self.assertRaises(obs.Held): obs.read(p, 3)

    def test_missing_and_permission_are_distinct(self):
        with patch.object(Path, 'lstat', side_effect=FileNotFoundError):
            self.assertEqual(obs.sample(Path('/a'), 1, optional=True), (None, None))
        with patch.object(Path, 'lstat', side_effect=PermissionError):
            with self.assertRaises(PermissionError): obs.sample(Path('/a'), 1, optional=True)

    def test_fixed_paths_and_attempts(self):
        self.assertIn('orchestration/runlogs/publication-1/RETURN.json', obs.receipt_paths('publication', 1))
        self.assertEqual(len(obs.receipt_paths('capture', 20)), 3)
        for phase, attempt in [('capture', 21), ('dryrun', 2), ('../x', 1), ('capture', 0)]:
            with self.assertRaises(obs.Held): obs.receipt_paths(phase, attempt)

    def test_no_argv_error_or_raw_result_exports(self):
        secret = 'SYNTHETIC_SECRET_NEVER_EXPORT'
        raw = ENC({'argv': [secret], 'error': secret, 'details': {'rawresult': secret},
                   'returncode': 0, 'state': 'CHILD_RETURNED_NOT_BUSINESS_QUALIFICATION'})
        for name in ('runlogs/capture-1/stdout', 'runlogs/capture-1/LAUNCH_INTENT.json',
                     'runlogs/capture-1/RETURN.json', 'preflight/ingest.intent.json'):
            out = obs.safe_record(name, raw, IDENTITY)
            self.assertNotIn(secret, json.dumps(out))
            self.assertEqual(out['sha256'], obs.sha(raw))
        self.assertFalse(obs.safe_record('publication.json', raw, IDENTITY)['release_pins_match'])

    def test_unit_command_only_show_and_properties(self):
        argv = obs.unit_command('qf185-publication-r1')
        self.assertEqual(argv[:4], ['/usr/bin/systemctl', '--no-pager', 'show', 'qf185-publication-r1'])
        for unit in ('qf184-x1', '--all', 'qf185-x;reboot', 'qf185-a/../b'):
            with self.assertRaises(obs.Held): obs.unit_command(unit)
        d = dict(zip(obs.PROPERTIES, ['qf185-test.service', 'loaded', 'active', 'exited', 'success', 'no', '0', '', '']))
        raw = '\n'.join(k + '=' + v for k, v in d.items()).encode()
        self.assertEqual(obs.parse_unit(raw, 'qf185-test')['ExecMainStatus'], 0)
        for broken in (raw + b'\nEnvironment=SECRET', raw + b'\nId=x', b'x' * 8193):
            with self.assertRaises(obs.Held): obs.parse_unit(broken, 'qf185-test')

    def test_receipt_mutation_and_unit_change_hold(self):
        counts = {}
        def sample(path, limit, optional=False):
            if path == obs.PATHS['identity']: return IDENTITY_RAW, 1
            counts[path] = counts.get(path, 0) + 1
            return None, counts[path]
        with patch.object(obs, 'sample', side_effect=sample), patch.object(obs, 'unit_read', return_value={}):
            with self.assertRaisesRegex(obs.Held, 'receipt_sampling_changed'): obs.receipts('capture', 1, 'qf185-test')
        def stable(path, limit, optional=False):
            return (IDENTITY_RAW, 1) if path == obs.PATHS['identity'] else (None, None)
        with patch.object(obs, 'sample', side_effect=stable), patch.object(obs, 'unit_read', side_effect=[{}, {'changed': True}]):
            with self.assertRaisesRegex(obs.Held, 'unit_sampling_changed'): obs.receipts('capture', 1, 'qf185-test')
        with patch.object(obs, 'sample', side_effect=stable), patch.object(obs, 'unit_read', return_value={}):
            out = obs.receipts('publication', 1, 'qf185-test')
            self.assertFalse(out['unit_to_receipt_binding_proven'])
            self.assertTrue(out['absence_is_not_no_effect'])

    def test_stdout_bound_and_safe_error(self):
        with self.assertRaisesRegex(obs.Held, 'output_bound'): obs.emit({'x': 'a' * 16384})
        out = io.StringIO()
        with patch.object(obs.sys, 'platform', 'linux'), patch.object(obs, 'activation', side_effect=PermissionError('secret')), redirect_stdout(out):
            self.assertEqual(obs.main(['activation']), 2)
        self.assertEqual(json.loads(out.getvalue())['code'], 'PermissionError')
        self.assertNotIn('secret', out.getvalue())

    def test_invalid_cli_stdout_only(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(obs.main(['--unexpected-secret']), 2)
        self.assertEqual(json.loads(out.getvalue())['code'], 'invalid_arguments')
        self.assertEqual(err.getvalue(), '')
        self.assertNotIn('unexpected-secret', out.getvalue())

    def test_unit_pipe_bound_cleans_only_owned_reader(self):
        class Child:
            def __init__(self, raw):
                self.returncode = None; self.killed = False
                rd, wr = os.pipe(); os.write(wr, raw); os.close(wr)
                self.stdout = os.fdopen(rd, 'rb')
                rd, wr = os.pipe(); os.close(wr)
                self.stderr = os.fdopen(rd, 'rb')
            def poll(self): return self.returncode
            def wait(self, timeout): self.returncode = 0; return 0
            def kill(self): self.killed = True
        child = Child(b'x' * 8193)
        with patch.object(obs.subprocess, 'Popen', return_value=child) as proc:
            with self.assertRaisesRegex(obs.Held, 'unit_output_bound'): obs.unit_read('qf185-test')
        self.assertTrue(child.killed)
        self.assertEqual(proc.call_args.args[0][2], 'show')
        self.assertEqual(proc.call_args.kwargs['env']['LC_ALL'], 'C')


if __name__ == '__main__':
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(__import__(__name__)))
    record = {'schema': 'observe185_local_synthetic_tests_v1', 'tests_run': result.testsRun,
              'successful': result.wasSuccessful(), 'failures': len(result.failures), 'errors': len(result.errors),
              'native_Hub_tested': False, 'systemctl_executed': False,
              'source_sha256': obs.sha((HERE / 'observe185.py').read_bytes()),
              'test_sha256': obs.sha(Path(__file__).read_bytes())}
    target = HERE / ('TEST_RESULT_FINAL.json' if (HERE / 'TEST_RESULT.json').exists() else 'TEST_RESULT.json')
    with target.open('x') as stream:
        json.dump(record, stream, sort_keys=True, indent=2); stream.write('\n')
    print(json.dumps(record, sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() else 1)
