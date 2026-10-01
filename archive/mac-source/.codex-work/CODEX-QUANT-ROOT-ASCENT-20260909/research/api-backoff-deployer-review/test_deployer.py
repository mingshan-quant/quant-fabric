"""Isolated deployer review. No real processes, HTTP requests or Hub writes."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import signal
import ssl
import subprocess
import sys
import tempfile
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
SUBJECT = ROOT.parent / 'deploy_api_backoff.py'
SUBJECT_SHA = '4aeefd2f1c80ed41a5a5a0c3ac4d1c430261af4f4b38724cb5b910807264149d'
OLD = b'def health_view():\n    return {"status": "ok", "implementation": "old"}\n'
NEW = b'def health_view():\n    return {"status": "ok", "implementation": "new"}\n'
FOREIGN = b'def health_view():\n    return {"status": "ok", "implementation": "foreign"}\n'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class OSWithFixtureXattrs:
    """This Mac Python lacks os.*xattr; emulate only xattrs by real inode."""
    def __init__(self):
        self.attrs = {}

    def __getattr__(self, name):
        return getattr(os, name)

    def values(self, path):
        st = os.stat(path)
        return self.attrs.setdefault((st.st_dev, st.st_ino), {})

    def listxattr(self, path):
        return list(self.values(path))

    def getxattr(self, path, key):
        return self.values(path)[key]

    def setxattr(self, path, key, value):
        self.values(path)[key] = value


class Response:
    status = 200

    def __init__(self, raw):
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, count):
        return self.raw[:count]


class Runtime:
    """Load actual fixture source for both fake API services on every restart."""
    def __init__(self, module):
        self.m = module
        self.units = {unit: {'MainPID': str(100 + i), 'ActiveState': 'active',
                            'ExecMainStartTimestamp': 'before', 'NRestarts': '0'}
                      for i, unit in enumerate(module.UNITS)}
        self.loaded = {unit: self.load(OLD) for unit in module.UNITS}
        self.calls = []
        self.health_implementations = []
        self.restarts = 0
        self.fail_restart = False
        self.fail_health = False
        self.fail_restored_health = False
        self.noop_restore = False
        self.foreign_on_restart = False
        self.metadata_overrides = {}

    def load(self, raw):
        namespace = {}
        exec(compile(raw, 'isolated_service.py', 'exec'), namespace)
        return namespace['health_view']

    def run(self, args, **kwargs):
        self.calls.append(args)
        assert args[0] == 'systemctl'
        if args[1] == 'show':
            assert args[2] in self.units
            return SimpleNamespace(stdout='\n'.join(k + '=' + v for k, v in self.units[args[2]].items()))
        assert args == ['systemctl', 'restart', *self.m.UNITS]
        self.restarts += 1
        if self.foreign_on_restart and self.restarts == 1:
            self.m.LIVE.write_bytes(FOREIGN)
            raise subprocess.CalledProcessError(1, args)
        if self.noop_restore and self.restarts == 2:
            return SimpleNamespace(returncode=0)
        for i, unit in enumerate(self.m.UNITS):
            self.loaded[unit] = self.load(self.m.LIVE.read_bytes())
            self.units[unit]['MainPID'] = str(100 + 10 * self.restarts + i)
            self.units[unit]['ExecMainStartTimestamp'] = str(self.restarts)
            if self.fail_restart and self.restarts == 1:
                raise subprocess.CalledProcessError(1, args)
        return SimpleNamespace(returncode=0)

    def urlopen(self, url, **kwargs):
        if url.startswith('http://100.100.100.200/latest/meta-data/'):
            key = url.rsplit('/', 1)[-1]
            values = {'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'region-id': 'cn-hongkong',
                      'eipv4': '47.239.19.85'}
            values.update(self.metadata_overrides)
            return Response(values[key].encode())
        assert url in ('http://127.0.0.1:18081/health', 'https://47.239.19.85:18080/health')
        unit = self.m.UNITS[int(url.startswith('https:'))]
        body = self.loaded[unit]()
        self.health_implementations.append(body['implementation'])
        if (self.fail_health and self.restarts == 1) or (self.fail_restored_health and self.restarts >= 2):
            body['status'] = 'unhealthy'
        return Response(json.dumps(body).encode())


class DeployerTests(unittest.TestCase):
    def setUp(self):
        raw = SUBJECT.read_bytes()
        self.assertEqual(sha(raw), SUBJECT_SHA, 'subject_changed_requires_new_review')
        self.temp = tempfile.TemporaryDirectory(prefix='fixture-', dir=ROOT)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.m = ModuleType('reviewed_api_backoff_deployer')
        exec(compile(raw, str(SUBJECT), 'exec'), self.m.__dict__)
        self.m.ROOT = self.root
        self.m.D = self.root / 'research'
        self.m.D.mkdir()
        self.m.LIVE = self.root / 'api/main.py'
        self.m.LIVE.parent.mkdir()
        self.m.LIVE.write_bytes(OLD)
        self.m.LIVE.chmod(0o640)
        self.m.os = OSWithFixtureXattrs()
        self.m.os.setxattr(self.m.LIVE, 'user.codex.review', b'preserved')
        self.info = self.m.metadata(self.m.LIVE)
        self.m.BASE = sha(OLD)
        pointer = self.root / '00_root_seed/current_root_package.json'
        pointer.parent.mkdir()
        pointer.write_bytes(b'{"root":"fixture"}')
        self.m.POINTER = sha(pointer.read_bytes())
        self.immutable = {pointer: pointer.read_bytes()}
        for name in ('11_packages/worker.zip', '11_packages/manifest.json', '14_ledgers/tasks.jsonl',
                     '09_configs/worker.json'):
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b'SENTINEL_NO_PUBLISH_NO_TASK')
            self.immutable[path] = path.read_bytes()
        self.candidate = self.m.D / 'candidate.py'
        self.candidate.write_bytes(NEW)
        self.proof = self.m.D / 'proof.json'
        self.proof.write_bytes(b'{"behavior":"separately-reviewed-fixture"}')
        self.runtime = Runtime(self.m)
        self.m.subprocess = SimpleNamespace(run=self.runtime.run)
        self.m.urllib = SimpleNamespace(request=SimpleNamespace(urlopen=self.runtime.urlopen))
        self.m.socket = SimpleNamespace(gethostname=lambda: 'cloud-hub-01')
        self.m.signal = SimpleNamespace(SIGTERM=signal.SIGTERM, SIGINT=signal.SIGINT,
                                        SIG_IGN=signal.SIG_IGN, signal=lambda *args: None)
        self.m.time = SimpleNamespace(monotonic=time.monotonic, sleep=lambda seconds: None)
        self.output = io.StringIO()

    def invoke(self, apply=True, overrides=None):
        args = ['review', '--candidate', str(self.candidate), '--candidate-sha256', sha(NEW),
                '--proof', str(self.proof), '--proof-sha256', sha(self.proof.read_bytes())]
        if apply:
            args.append('--apply')
        for key, value in (overrides or {}).items():
            args[args.index(key) + 1] = value
        with patch.object(sys, 'argv', args), patch.object(ssl, 'create_default_context', return_value=object()), \
                contextlib.redirect_stdout(self.output):
            self.m.main()

    def receipt(self, name='FAILURE.json'):
        paths = list(self.m.D.glob('api-backoff-transition-*/' + name))
        self.assertEqual(len(paths), 1)
        return json.loads(paths[0].read_bytes())

    def assert_unchanged_authorities(self):
        for path, raw in self.immutable.items():
            self.assertEqual(path.read_bytes(), raw, str(path))
        self.assertTrue(all(set(call[2:]) <= set(self.m.UNITS) for call in self.runtime.calls if call[1] == 'restart'))

    def assert_functional_restore(self):
        self.assertEqual(self.m.LIVE.read_bytes(), OLD)
        self.assertEqual(self.m.metadata(self.m.LIVE), self.info)
        self.assertEqual([fn()['implementation'] for fn in self.runtime.loaded.values()], ['old', 'old'])
        self.assertEqual(self.receipt()['status'], 'ROLLED_BACK')
        self.assertEqual(self.runtime.health_implementations[-2:], ['old', 'old'])
        self.assert_unchanged_authorities()

    def test_preview_no_switch_or_restart(self):
        self.invoke(False)
        self.assertEqual(self.m.LIVE.read_bytes(), OLD)
        self.assertEqual(self.runtime.restarts, 0)
        self.assertFalse(list(self.m.D.glob('api-backoff-transition-*')))
        self.assert_unchanged_authorities()

    def test_success_switch_loaded_behavior_mode_owner_xattrs_and_no_worker_changes(self):
        self.invoke()
        self.assertEqual(self.m.LIVE.read_bytes(), NEW)
        self.assertEqual(self.m.metadata(self.m.LIVE), self.info)
        self.assertEqual(self.runtime.health_implementations[-2:], ['new', 'new'])
        self.assertEqual(self.receipt('RECEIPT.json')['status'], 'DEPLOYED_BUILDER_SMOKE_ONLY')
        self.assert_unchanged_authorities()

    def test_failed_switch_health_functionally_restores_original(self):
        self.runtime.fail_health = True
        with self.assertRaises(ValueError):
            self.invoke()
        self.assert_functional_restore()

    def test_partial_restart_failure_functionally_restores_both_units(self):
        self.runtime.fail_restart = True
        with self.assertRaises(subprocess.CalledProcessError):
            self.invoke()
        self.assert_functional_restore()

    def test_failed_restore_health_is_not_claimed_success(self):
        self.runtime.fail_health = self.runtime.fail_restored_health = True
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertEqual(self.receipt()['status'], 'ROLLBACK_INCOMPLETE')
        self.assertEqual(self.m.LIVE.read_bytes(), OLD)
        self.assert_unchanged_authorities()

    def test_foreign_initial_source_is_rejected_before_switch(self):
        self.m.LIVE.write_bytes(FOREIGN)
        with self.assertRaisesRegex(ValueError, 'source_CAS'):
            self.invoke()
        self.assertEqual(self.m.LIVE.read_bytes(), FOREIGN)
        self.assertEqual(self.runtime.restarts, 0)

    def test_candidate_and_proof_hash_mismatch_are_rejected(self):
        for key in ('--candidate-sha256', '--proof-sha256'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.invoke(overrides={key: '0' * 64})
        self.assertEqual(self.m.LIVE.read_bytes(), OLD)
        self.assertEqual(self.runtime.restarts, 0)

    def test_hostname_instance_region_ip_and_root_proof_are_required(self):
        self.m.socket.gethostname = lambda: 'wrong-host'
        with self.assertRaisesRegex(ValueError, 'wrong_hostname'):
            self.invoke()
        self.m.socket.gethostname = lambda: 'cloud-hub-01'
        for field in ('instance-id', 'region-id', 'eipv4'):
            self.runtime.metadata_overrides = {field: 'wrong'}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'wrong_host:'):
                self.invoke()
        self.runtime.metadata_overrides = {}
        self.m.POINTER = '0' * 64
        with self.assertRaisesRegex(ValueError, 'root_pointer_changed'):
            self.invoke()
        self.assertEqual(self.runtime.restarts, 0)
        self.assert_unchanged_authorities()

    def test_preswitch_foreign_CAS_preserves_foreign_bytes(self):
        original = self.m.host_identity
        count = 0
        def inject():
            nonlocal count
            result = original()
            count += 1
            if count == 2:
                self.m.LIVE.write_bytes(FOREIGN)
            return result
        self.m.host_identity = inject
        with self.assertRaisesRegex(ValueError, 'pre_switch_CAS'):
            self.invoke()
        self.assertEqual(self.m.LIVE.read_bytes(), FOREIGN)
        self.assertEqual(self.receipt()['status'], 'ABORTED_BEFORE_SWITCH')
        self.assertEqual(self.runtime.restarts, 0)

    def test_foreign_source_before_restore_CAS_is_not_overwritten(self):
        self.runtime.foreign_on_restart = True
        with self.assertRaises(subprocess.CalledProcessError):
            self.invoke()
        self.assertEqual(self.m.LIVE.read_bytes(), FOREIGN)
        self.assertEqual(self.receipt()['status'], 'ROLLBACK_INCOMPLETE')
        self.assertEqual(self.runtime.restarts, 1)

    def test_foreign_change_after_preswitch_CAS_must_not_be_overwritten(self):
        original = self.m.record
        def inject(path, value):
            result = original(path, value)
            if path.name == 'SWITCH_INTENT.json':
                self.m.LIVE.write_bytes(FOREIGN)
            return result
        self.m.record = inject
        try:
            self.invoke()
        except BaseException:
            pass
        self.assertEqual(self.m.LIVE.read_bytes(), FOREIGN, 'foreign source overwritten after read-only CAS')

    def test_foreign_change_after_restore_CAS_must_not_be_overwritten(self):
        self.runtime.fail_health = True
        original = self.m.install
        def inject(path, raw, info):
            if path == self.m.LIVE and raw == OLD:
                self.m.LIVE.write_bytes(FOREIGN)
            return original(path, raw, info)
        self.m.install = inject
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertEqual(self.m.LIVE.read_bytes(), FOREIGN, 'rollback source overwritten after read-only CAS')

    def test_rollback_noop_restart_must_not_claim_functional_restore(self):
        self.runtime.fail_health = self.runtime.noop_restore = True
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertNotEqual(self.receipt()['status'], 'ROLLED_BACK',
                            'generic health succeeded but both services still execute candidate')


if __name__ == '__main__':
    unittest.main(verbosity=2)
