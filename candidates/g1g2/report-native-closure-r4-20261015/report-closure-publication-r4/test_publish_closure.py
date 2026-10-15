"""Only temporary local fixture trees; no report/SDK imports or Hub access."""
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = Path(__file__).absolute().parent
spec = importlib.util.spec_from_file_location('publisher', HERE / 'publish_closure.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)
SOURCE = HERE.parent / 'report-native-binding-home-noop-r4'


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.live, self.records, self.release = (self.root / n for n in ('live', 'records', 'release'))
        for path in (self.live, self.records, self.release):
            path.mkdir(mode=0o700)
        self.io = p.IO(self.live, self.records, uid=os.getuid())
        self.io.mkdir(self.io.control)
        self.io.write(self.io.lock, b'')
        self.oldloader = (SOURCE / 'originals/operating_report_loader.py').read_bytes()
        self.newloader = (SOURCE / 'release/loader/operating_report.py').read_bytes()
        self.oldspec = p.literal(self.oldloader, '_SPEC')
        self.newspec = json.loads((SOURCE / 'release/SPEC.json').read_bytes())
        self.facts = {'schema': 'report_closure_publication_preflight_v1',
                      'release_directory': str(self.release),
                      'live_identity': p.identity(self.live.stat()),
                      'lock_identity': p.identity(self.io.lock.stat())}
        old = self.io.control / p.OLD_ID
        for path in (old, old / 'generations', old / 'generations/new'):
            self.io.mkdir(path)
        self.io.write(self.io.entry, self.oldloader, 0o744)
        # Actual a4b326 descriptor has exactly the three original ABI fields.
        desc = {'spec_id': p.OLD_ID, 'spec': self.oldspec,
                'target_lock_identity': p.target(self.facts)}
        self.io.write(old / 'descriptor.json', p.encoded(desc))
        self.io.write(old / 'active.json', p.encoded(p.pointer(p.OLD_ID)))
        for key, path in (('entry', self.io.entry), ('descriptor', old / 'descriptor.json'),
                          ('active', old / 'active.json')):
            raw, st = self.io.read(path)
            self.facts[key] = {'sha256': p.sha(raw), 'bytes_b64': base64.b64encode(raw).decode(), 'stat': st}
        self.facts['modules'] = {}
        for rel in ('loader', 'generations', 'generations/old', 'generations/new'):
            self.io.mkdir(self.release / rel)
        self.io.write(self.release / 'SPEC.json', p.encoded(self.newspec))
        self.io.write(self.release / 'loader/operating_report.py', self.newloader)
        for name in p.FILES:
            raw = (SOURCE / 'originals' / name).read_bytes()
            self.io.write(old / 'generations/new' / name, raw)
            _, st = self.io.read(old / 'generations/new' / name)
            self.facts['modules'][name] = {'sha256': p.sha(raw), 'size_bytes': len(raw), 'stat': st}
            self.io.write(self.release / 'generations/old' / name, raw)
            self.io.write(self.release / 'generations/new' / name,
                          (SOURCE / 'candidate' / name).read_bytes())
        self.b = p.bundle(self.io, self.facts, self.release, self.oldloader)
        self.input_sha = p.sha(p.encoded(self.facts))

    def tearDown(self):
        self.temp.cleanup()

    def run_action(self, action='publish', observe=False):
        return p.execute(self.io, self.facts, self.b, action, self.input_sha, observe)

    def inventory(self):
        return {str(x.relative_to(self.root)): (p.sha(x.read_bytes()), p.shape(x.stat()))
                for x in self.root.rglob('*') if x.is_file()}

    def test_observe_has_no_writes(self):
        before = self.inventory()
        self.assertEqual(self.run_action(observe=True)['status'], 'READ_ONLY_RECONCILED_NO_EXECUTION')
        self.assertEqual(before, self.inventory())

    def test_publish_restore_replay_and_preserve_actual_three_keys(self):
        old = self.io.control / p.OLD_ID
        before = {str(x): x.read_bytes() for x in old.rglob('*') if x.is_file()}
        result = self.run_action()
        self.assertEqual(result['status'], 'SOURCE_PUBLISHED_NOT_SENT', result)
        self.assertEqual(self.io.entry.read_bytes(), self.newloader)
        self.assertEqual(set(json.loads((self.io.control / p.NEW_ID / 'descriptor.json').read_bytes())),
                         {'spec_id', 'spec', 'target_lock_identity'})
        self.assertEqual(len(list((self.io.control / p.NEW_ID / 'generations').rglob('*.py'))), 10)
        inventory = self.inventory()
        self.assertEqual(self.run_action()['status'], 'READ_ONLY_RECONCILED_NO_EXECUTION')
        self.assertEqual(inventory, self.inventory())
        result = self.run_action('restore-source')
        self.assertEqual(result['status'], 'SOURCE_RESTORED_NOT_SENT', result)
        self.assertEqual(self.io.entry.read_bytes(), self.oldloader)
        self.assertEqual(self.io.entry.stat().st_mode & 0o777, 0o744)
        self.assertEqual(before, {str(x): x.read_bytes() for x in old.rglob('*') if x.is_file()})
        inventory = self.inventory()
        self.assertEqual(self.run_action()['status'], 'READ_ONLY_RECONCILED_NO_EXECUTION')
        self.assertEqual(self.run_action('restore-source')['status'], 'READ_ONLY_RECONCILED_NO_EXECUTION')
        self.assertEqual(inventory, self.inventory())

    def test_whole_actual_three_key_descriptor_drift_refused(self):
        path = self.io.control / p.OLD_ID / 'descriptor.json'
        raw = path.read_bytes().replace(b'REPORT_NATIVE_STATE_LINK_REPAIR_ONLY', b'REPORT_NATIVE_BINDING_DRIFTED_ONLY')
        path.write_bytes(raw)
        result = self.run_action()
        self.assertEqual(result['status'], 'FAILED_OR_UNKNOWN_NO_RETRY')
        self.assertEqual(self.io.entry.read_bytes(), self.oldloader)
        self.assertFalse((self.io.control / p.NEW_ID).exists())

    def test_each_current_module_drift_refused(self):
        for name in p.FILES:
            with self.subTest(name=name):
                path = self.io.control / p.OLD_ID / 'generations/new' / name
                raw = path.read_bytes()
                path.write_bytes(raw + b'\n')
                with p.locked(self.io, self.facts):
                    with self.assertRaises(p.Refusal):
                        p.exact(self.io, path, self.facts['modules'][name])
                path.write_bytes(raw)
                # New stat is not silently whitelisted into the fixed preflight.

    def test_replaced_named_lock_refused(self):
        self.io.lock.rename(self.io.control / 'original.lock')
        self.io.write(self.io.lock, b'')
        self.assertEqual(self.run_action()['status'], 'FAILED_OR_UNKNOWN_NO_RETRY')
        self.assertEqual(self.io.entry.read_bytes(), self.oldloader)

    def test_symlink_lock_refused(self):
        self.io.lock.rename(self.io.control / 'original.lock')
        self.io.lock.symlink_to(self.io.control / 'original.lock')
        self.assertEqual(self.run_action()['status'], 'FAILED_OR_UNKNOWN_NO_RETRY')

    def test_missing_ack_never_republishes_but_allows_explicit_source_restore(self):
        result = self.run_action()
        self.assertEqual(result['status'], 'SOURCE_PUBLISHED_NOT_SENT', result)
        (self.records / 'publish/result.json').unlink()
        before = self.inventory()
        self.assertEqual(self.run_action()['status'], 'READ_ONLY_RECONCILED_NO_EXECUTION')
        self.assertEqual(before, self.inventory())
        result = self.run_action('restore-source')
        self.assertEqual(result['status'], 'SOURCE_RESTORED_NOT_SENT', result)
        self.assertEqual(self.io.entry.read_bytes(), self.oldloader)
        self.assertFalse((self.records / 'publish/result.json').exists())

    def legacy_restore(self):
        source = HERE / 'baseline/R1_rebased_fixture.py'
        spec = importlib.util.spec_from_file_location('r1_publisher', source)
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        return old.execute(self.io, self.facts, self.b, 'restore-source', self.input_sha)

    def retained(self, root):
        return {str(x.relative_to(root)): (p.sha(x.read_bytes()), p.shape(x.stat()))
                for x in root.rglob('*') if x.is_file()}

    def assert_recovery_once_preserving_evidence(self, expected_ack):
        publication = self.retained(self.records / 'publish')
        legacy = self.retained(self.records / 'restore-source')
        controls = self.retained(self.io.control)
        sentinel = self.live / 'delivery-state.fixture.json'
        self.io.write(sentinel, b'{"delivery":"UNKNOWN","reservation":"held","attempts":1}\n')
        original_sentinel = self.io.read(sentinel)
        result = self.run_action('restore-source')
        self.assertEqual(result['status'], 'SOURCE_RESTORED_NOT_SENT', result)
        self.assertFalse(result['publication_confirmation_upgraded'])
        self.assertEqual(result['publication_ack_preserved']['state'], expected_ack)
        self.assertEqual(self.io.entry.read_bytes(), self.oldloader)
        self.assertEqual(publication, self.retained(self.records / 'publish'))
        now_legacy = self.retained(self.records / 'restore-source')
        self.assertEqual(legacy, {k: v for k, v in now_legacy.items() if not k.startswith('source-only-r2/')})
        self.assertEqual(controls, self.retained(self.io.control))
        self.assertEqual(original_sentinel, self.io.read(sentinel))
        before = self.inventory()
        self.assertEqual(self.run_action('restore-source')['status'], 'READ_ONLY_RECONCILED_NO_EXECUTION')
        self.assertEqual(self.run_action()['status'], 'READ_ONLY_RECONCILED_NO_EXECUTION')
        self.assertEqual(before, self.inventory())

    def test_real_missing_result_recovers_after_legacy_failed_restore_once(self):
        writer = self.io.write
        def fail_ack(path, *args, **kwargs):
            if path == self.records / 'publish/result.json':
                raise OSError('fixture acknowledgement persistence failure after actual entry CAS')
            return writer(path, *args, **kwargs)
        with mock.patch.object(self.io, 'write', side_effect=fail_ack):
            with self.assertRaises(OSError):
                self.run_action()
        self.assertEqual(self.io.entry.read_bytes(), self.newloader)
        self.assertFalse((self.records / 'publish/result.json').exists())
        self.assertEqual(self.legacy_restore()['predicate'], 'FileNotFoundError')
        self.assert_recovery_once_preserving_evidence('ABSENT')

    def test_real_post_cas_unknown_recovers_after_legacy_failed_restore_once(self):
        sync = self.io.syncdir
        def fail_sync(path):
            if path == self.live:
                raise OSError('fixture post-CAS fsync failure')
            sync(path)
        with mock.patch.object(self.io, 'syncdir', side_effect=fail_sync):
            result = self.run_action()
        self.assertEqual(result['status'], 'FAILED_OR_UNKNOWN_NO_RETRY')
        self.assertEqual(self.io.entry.read_bytes(), self.newloader)
        self.assertEqual(self.legacy_restore()['predicate'], 'CONFIRMED_PUBLICATION_REQUIRED')
        self.assert_recovery_once_preserving_evidence('PRESENT')

    def test_restore_qualification_rejects_wrong_intent_incomplete_preimage_and_drift(self):
        for kind in ('intent', 'preimage', 'old_control', 'new_object', 'new_pointer', 'entry', 'late_drift'):
            with self.subTest(kind=kind):
                case = PublicationTests('runTest')
                case.setUp()
                try:
                    self.assertEqual(case.run_action()['status'], 'SOURCE_PUBLISHED_NOT_SENT')
                    paths = {'intent': case.records / 'publish/intent.json',
                             'preimage': case.records / 'publish/original-reporting_front.py',
                             'old_control': case.io.control / p.OLD_ID / 'descriptor.json',
                             'new_object': case.io.control / p.NEW_ID / 'generations/old/reporting_front.py',
                             'new_pointer': case.io.control / p.NEW_ID / 'active.json',
                             'entry': case.io.entry}
                    if kind == 'preimage':
                        paths[kind].unlink()
                    elif kind == 'intent':
                        wrong = p.parsed(paths[kind].read_bytes())
                        wrong['input_sha256'] = '0' * 64
                        paths[kind].write_bytes(p.encoded(wrong))
                    elif kind != 'late_drift':
                        paths[kind].write_bytes(paths[kind].read_bytes() + b' ')
                    before = case.inventory()
                    before_entry = case.io.read(case.io.entry)
                    writer = case.io.write
                    def inject(path, *args, **kwargs):
                        writer(path, *args, **kwargs)
                        if path.name == 'entry.pending':
                            active = case.io.control / p.NEW_ID / 'active.json'
                            active.write_bytes(active.read_bytes() + b' ')
                    if kind == 'late_drift':
                        with mock.patch.object(case.io, 'write', side_effect=inject):
                            result = case.run_action('restore-source')
                    else:
                        result = case.run_action('restore-source')
                    self.assertEqual(result['status'], 'FAILED_OR_UNKNOWN_NO_RETRY', result)
                    self.assertEqual(case.io.read(case.io.entry), before_entry)
                    if kind != 'late_drift':
                        self.assertEqual(before, case.inventory())
                        self.assertFalse((case.records / 'restore-source').exists())
                    else:
                        self.assertEqual(case.io.entry.read_bytes(), case.newloader)
                finally:
                    case.tearDown()

    def test_restore_refuses_changed_new_pointer(self):
        self.assertEqual(self.run_action()['status'], 'SOURCE_PUBLISHED_NOT_SENT')
        path = self.io.control / p.NEW_ID / 'active.json'
        path.write_bytes(p.encoded(dict(p.pointer(p.NEW_ID), extra='not ABI')))
        result = self.run_action('restore-source')
        self.assertEqual(result['status'], 'FAILED_OR_UNKNOWN_NO_RETRY')
        self.assertEqual(self.io.entry.read_bytes(), self.newloader)

    def test_failure_between_control_install_and_entry_is_fenced(self):
        with mock.patch.object(p.os, 'replace', side_effect=OSError('fixture failure')):
            result = self.run_action()
        self.assertEqual(result['status'], 'FAILED_OR_UNKNOWN_NO_RETRY')
        self.assertTrue((self.io.control / p.NEW_ID).exists())
        self.assertEqual(self.io.entry.read_bytes(), self.oldloader)
        before = self.inventory()
        self.run_action()
        self.assertEqual(before, self.inventory())

    def test_input_and_release_object_tamper_refused(self):
        bad = dict(self.facts, surprise='not ABI')
        with self.assertRaises(p.Refusal):
            p.bundle(self.io, bad, self.release, self.oldloader)
        (self.release / 'generations/new/reporting_front.py').write_bytes(b'changed')
        with self.assertRaises(p.Refusal):
            p.bundle(self.io, self.facts, self.release, self.oldloader)

    def test_actual_main_receipt_adapter_without_production_reads(self):
        raw = (HERE.parent / p.PREFLIGHT_NAME).read_bytes()
        self.assertEqual(p.sha(raw), p.INPUT_SHA)
        source = p.parsed(p.parsed(raw)['stdout'].encode())
        fake = mock.Mock()
        fake.entry = Path('/opt/quant-fabric/10_scripts/operating_report.py')
        fake.control = fake.entry.parent / '.qf-report-closure'
        contents = {}
        for key in ('descriptor', 'active'):
            row = source[key]
            body = p.encoded(row['value'])
            # Reconstruction is accepted only after its WHOLE byte hash matches.
            self.assertEqual(p.sha(body), row['sha256'])
            keys = {'dev': 'device', 'ino': 'inode', 'size': 'bytes'}
            st = {k: row[keys.get(k, k)] for k in p.shape(os.stat(__file__))}
            contents[row['path']] = (body, st)
        for row in source['files']:
            body = (SOURCE / 'originals' / Path(row['path']).name).read_bytes()
            contents[row['path']] = (body, p.shape((SOURCE / 'originals' / Path(row['path']).name).stat()))
        fake.read.side_effect = lambda path: contents[str(path)]
        facts = p.normalize_preflight(raw, fake, self.oldloader)
        p.validate_facts(facts)
        self.assertEqual(facts['live_identity'], [64771, 654101])
        self.assertEqual(facts['lock_identity'], [64771, 834571])
        self.assertEqual(len(p.parsed(base64.b64decode(facts['descriptor']['bytes_b64']))), 3)

    def test_duplicate_json_refused(self):
        with self.assertRaises(p.Refusal):
            p.parsed(b'{"a":1,"a":2}')

    def test_lock_contention_wait_is_finite(self):
        script = ('import fcntl,sys,time; f=open(sys.argv[1],"rb"); '
                  'fcntl.flock(f,fcntl.LOCK_EX); print("locked",flush=True); time.sleep(15)')
        child = subprocess.Popen([sys.executable, '-I', '-B', '-c', script, str(self.io.lock)],
                                 stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), 'locked')
            started = time.monotonic()
            result = self.run_action()
            self.assertLess(time.monotonic() - started, 5.1)
            self.assertEqual(result['status'], 'FAILED_OR_UNKNOWN_NO_RETRY')
            self.assertEqual(self.io.entry.read_bytes(), self.oldloader)
        finally:
            child.terminate()
            child.wait()
            child.stdout.close()

    def test_hold_watchdog_and_lost_ack_are_not_retried(self):
        sync = self.io.syncdir
        def slow(path):
            if path == self.live:
                time.sleep(10)
            sync(path)
        with mock.patch.object(self.io, 'syncdir', side_effect=slow):
            started = time.monotonic()
            result = self.run_action()
        self.assertLess(time.monotonic() - started, 5.1)
        self.assertEqual(result['status'], 'FAILED_OR_UNKNOWN_NO_RETRY')
        self.assertEqual(self.io.entry.read_bytes(), self.newloader)
        before = self.inventory()
        self.assertEqual(self.run_action()['status'], 'READ_ONLY_RECONCILED_NO_EXECUTION')
        self.assertEqual(before, self.inventory())

    def test_default_cli_refuses_local_target_without_writes(self):
        before = self.inventory()
        result = subprocess.run([sys.executable, '-I', '-B', str(HERE / 'publish_closure.py')],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn('FIXED_HUB_PACKAGE_PATH', result.stdout)
        self.assertEqual(before, self.inventory())


if __name__ == '__main__':
    unittest.main(verbosity=2)
