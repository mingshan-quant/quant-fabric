"""Offline fixtures only; original updater body, transport/supervisor stubs."""
import ast
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zipfile
import publish_worker_v122 as pub
HERE = Path(__file__).resolve().parent
D = HERE.parents[1]
STAGE = HERE / 'stage-v122'
BASE = HERE / 'base-v120'

def read_base():
    return pub.decode_release((BASE / (pub.NAME + '_v120.zip')).read_bytes(), (BASE / (pub.NAME + '_v120_manifest.json')).read_bytes(), 120, pub.PINS[120])

def json_write(path, value):
    Path(path).write_bytes(pub.encoded(value))

def updater_class():
    source = (BASE / pub.CLIENT).read_bytes()
    assert pub.digest(source) == pub.PINS[120]['source']
    tree = ast.parse(source)
    names = {'_execute_worker_self_update', '_manifest_identity_hash'}
    methods = [node for cls in tree.body if isinstance(cls, ast.ClassDef) for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {m.name for m in methods} == names
    namespace = {'datetime': datetime, 'timezone': timezone, 'Path': Path, 'os': os, 'uuid': uuid, 'json': json, 'hashlib': hashlib, 'zipfile': zipfile, 'VERSION': '1.1.23.120', 'now_iso': lambda: datetime.now(timezone.utc).isoformat(), 'normalize_worker_version': lambda v: str(v).lstrip('Vv'), 'file_hash': lambda p: pub.digest(Path(p).read_bytes()), 'atomic_write_json': json_write}
    exec(compile(ast.Module(body=methods, type_ignores=[]), str(BASE / pub.CLIENT), 'exec'), namespace)
    return type('IsolatedOriginal120Updater', (), {name: namespace[name] for name in names})

class PublicationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.old = read_base()
        cls.new = pub.staged_release(STAGE)
        cls.updater = updater_class()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='.offline-', dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.root = self.home / 'root'
        self.packages = self.root / '11_packages'
        self.source = self.packages / pub.NAME
        self.source.mkdir(parents=True)
        (self.packages / pub.LOCK).touch()
        (self.root / '00_root_seed').mkdir()
        (self.root / pub.ROOT_POINTER).write_bytes(b'{"fixture":"opaque-unchanged-root"}\n')
        (self.root / '14_ledgers').mkdir()
        (self.root / '14_ledgers/tasks.jsonl').write_bytes(b'{"fixture":"existing-only"}\n')
        for relative, raw in self.old.files().items():
            path = self.packages / relative
            path.write_bytes(raw)
            path.chmod(416)
        self.root_raw = (self.root / pub.ROOT_POINTER).read_bytes()
        self.root_sha = pub.digest(self.root_raw)
        self.state = self.home / 'transaction'
        self.before = self.snapshot(self.root)
        self.gate_calls = 0

    def snapshot(self, directory):
        return {str(p.relative_to(directory)): (p.read_bytes(), stat.S_IMODE(p.stat().st_mode)) for p in directory.rglob('*') if p.is_file()}

    def gate(self):
        self.gate_calls += 1
        with (self.packages / pub.LOCK).open('rb') as contender:
            with self.assertRaises(BlockingIOError):
                fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return {'dispatch_eligible': True}

    def run_action(self, action='publish', **kwargs):
        return pub.operate(self.root, STAGE, self.state, self.root_sha, action, gate=kwargs.pop('gate', self.gate), **kwargs)

    def unchanged_root_and_tasks(self):
        self.assertEqual((self.root / pub.ROOT_POINTER).read_bytes(), self.root_raw)
        self.assertEqual((self.root / '14_ledgers/tasks.jsonl').read_bytes(), self.before['14_ledgers/tasks.jsonl'][0])

    def consume(self, target, manifest=None, archive=None):
        worker = self.updater()
        worker.work_dir = self.home / ('updater-' + uuid.uuid4().hex)
        worker.evidence_dir = worker.work_dir / 'evidence'
        worker.evidence_dir.mkdir(parents=True)
        worker.node_id = 'local-01'
        worker._runtime_source_hash = pub.PINS[120]['source']
        worker._runtime_instance_id = 'isolated-runtime-no-network'
        worker._manifest_url = lambda: 'fixture://current-manifest'
        worker._fetch_worker_manifest = lambda *a, **k: json.loads(manifest if manifest is not None else (self.packages / pub.MANIFEST).read_bytes())
        worker._local_package_identity = lambda **k: {}
        worker._download_url_to_file = lambda url, dest, **k: dest.write_bytes(archive if archive is not None else (self.packages / pub.ARCHIVE).read_bytes())
        worker._safe_write_json = json_write
        worker.upload_evidence = lambda *a: {'status': 'stored', 'file_id': 'OFFLINE_STUB_ONLY'}
        worker._ensure_persistent_supervisor_contract = lambda **k: {'status': 'installed'}
        expected = json.loads(target.manifest)
        params = {'package_hash': expected['package_hash'], 'source_hash': expected['source_hash'], 'manifest_identity_hash': pub.digest(pub.encoded(expected))}
        result = worker._execute_worker_self_update('offline-existing-update-fixture', params)
        if result['status'] == 'success':
            release = Path(result['details']['release_dir'])
            for name, raw in target.members.items():
                self.assertEqual((release / name).read_bytes(), raw)
        return (result, worker.work_dir)

    def test_01_frozen_candidate_all_22_sources_zip_manifest(self):
        result = self.run_action('validate-stage')
        self.assertEqual(result['members'], 28)
        self.assertEqual(self.snapshot(self.root), self.before)

    def test_02_dry_run_is_readonly_and_gate_is_inside_lock(self):
        result = self.run_action('dry-run')
        self.assertEqual(result['status'], 'DRY_RUN_CAS120_TO122_VALID')
        self.assertEqual(self.snapshot(self.root), self.before)
        self.assertFalse(self.state.exists())
        self.assertEqual(self.gate_calls, 1)

    def test_03_busy_gate_no_preimage_no_publication(self):
        with self.assertRaisesRegex(pub.Refused, 'worker_not_idle'):
            self.run_action(gate=lambda: {'dispatch_eligible': False})
        self.assertEqual(self.snapshot(self.root), self.before)
        self.assertFalse(self.state.exists())

    def test_04_lock_contention_prevents_gate_and_writes(self):
        with (self.packages / pub.LOCK).open('rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                self.run_action()
        self.assertEqual(self.gate_calls, 0)
        self.assertEqual(self.snapshot(self.root), self.before)

    def test_05_publish_complete_preimage_and_idempotent(self):
        result = self.run_action()
        self.assertEqual(result['status'], 'PUBLISHED_122_ACTIVATION_PENDING')
        pub.current_release(self.packages, 122)
        claim, old = pub.load_preimage(self.state, self.root, self.root_sha)
        self.assertEqual(len(claim['preimage']), len(self.old.members) + 2)
        self.assertEqual(pub.inventory(self.state / 'preimage120', old), claim['preimage'])
        before = self.snapshot(self.home)
        self.assertEqual(self.run_action(), result)
        self.assertEqual(self.snapshot(self.home), before)
        self.unchanged_root_and_tasks()

    def test_06_real_updater_consumes_120_then_rollback_115(self):
        self.run_action()
        result, _ = self.consume(self.new)
        self.assertEqual(result['details']['update_state'], 'STAGED_WAITING_RESULT_ACK')
        self.run_action('rollback')
        self.assertEqual(self.snapshot(self.root), self.before)
        for name in set(self.new.members) - set(self.old.members):
            self.assertFalse((self.source / name).exists())
        result, work = self.consume(self.old)
        self.assertEqual(result['details']['update_state'], 'STAGED_WAITING_RESULT_ACK')
        release = Path(result['details']['release_dir'])
        for name, raw in self.old.members.items():
            self.assertEqual((release / name).read_bytes(), raw)
        self.assertTrue((work / 'pending_worker_release.json').exists())
        rejected, work = self.consume(self.new)
        self.assertEqual(rejected['details']['update_state'], 'STAGE_FAILED')
        self.assertFalse((work / 'pending_worker_release.json').exists())
        self.unchanged_root_and_tasks()

    def test_07_rollback_is_idempotent_and_can_republish(self):
        self.run_action()
        first = self.run_action('rollback')
        before = self.snapshot(self.home)
        self.assertEqual(self.run_action('rollback'), first)
        self.assertEqual(self.snapshot(self.home), before)
        self.run_action()
        pub.current_release(self.packages, 122)

    def test_08_exception_after_zip_restores_bytes_modes_and_new_members(self):

        def fail(relative):
            if relative == pub.ARCHIVE:
                raise RuntimeError('injected_disk_failure')
        with self.assertRaisesRegex(RuntimeError, 'injected_disk_failure'):
            self.run_action(event=fail)
        self.assertEqual(self.snapshot(self.root), self.before)
        self.assertIn('ROLL', json.loads((self.state / 'result.json').read_bytes())['status'])
        self.assertEqual(self.consume(self.old)[0]['status'], 'success')

    def test_09_real_process_death_releases_lock_and_explicit_rollback_recovers(self):
        code = "import os,sys; from pathlib import Path; import publish_worker_v122 as p; p.operate(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4],'publish',gate=lambda:{'dispatch_eligible':True},event=lambda r:os._exit(23) if r==p.ARCHIVE else None)"
        result = subprocess.run([sys.executable, '-B', '-c', code, str(self.root), str(STAGE), str(self.state), self.root_sha], cwd=HERE, timeout=30, capture_output=True)
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertTrue((self.source / 'qf_native_execution_contract.py').exists())
        with self.assertRaises(pub.Refused):
            self.run_action()
        self.assertEqual(self.consume(self.old)[0]['details']['update_state'], 'STAGE_FAILED')
        self.run_action('rollback')
        self.assertEqual(self.snapshot(self.root), self.before)
        self.assertEqual(self.consume(self.old)[0]['status'], 'success')

    def test_10_manifest_last_mixed_downloads_fail_closed(self):
        for target, manifest, archive in ((self.old, self.old.manifest, self.new.archive), (self.new, self.new.manifest, self.old.archive)):
            with self.subTest(version=target.version):
                result, work = self.consume(target, manifest, archive)
                self.assertEqual(result['details']['update_state'], 'STAGE_FAILED')
                self.assertFalse((work / 'pending_worker_release.json').exists())

    def test_11_active_source_tamper_refuses_before_preimage(self):
        (self.source / 'qf_original_export_audit.py').write_bytes(b'foreign')
        before = self.snapshot(self.root)
        with self.assertRaisesRegex(pub.Refused, 'source_zip_manifest_mismatch'):
            self.run_action()
        self.assertFalse(self.state.exists())
        self.assertEqual(self.snapshot(self.root), before)

    def test_12_extra_source_or_symlink_refuses_without_reading_extra(self):
        extra = self.source / 'unmanaged.json'
        extra.symlink_to('/nonexistent/do-not-read')
        with self.assertRaisesRegex(pub.Refused, 'source_inventory_mismatch'):
            self.run_action()
        self.assertFalse(self.state.exists())

    def test_13_candidate_source_tamper_refuses(self):
        copy = self.home / 'candidate'
        shutil.copytree(STAGE, copy)
        (copy / 'qf_native_execution_contract.py').write_bytes(b'foreign')
        with self.assertRaisesRegex(pub.Refused, 'staged_source_zip_mismatch'):
            pub.operate(self.root, copy, self.state, self.root_sha, gate=self.gate)
        self.assertEqual(self.snapshot(self.root), self.before)

    def test_14_candidate_receipt_drift_refuses(self):
        copy = self.home / 'candidate'
        shutil.copytree(STAGE, copy)
        (copy / 'CAS_RECEIPT.json').write_bytes(b'{}')
        with self.assertRaisesRegex(pub.Refused, 'frozen_receipt_CAS'):
            pub.staged_release(copy)

    def test_15_rollback_foreign_write_is_not_overwritten(self):
        self.run_action()
        (self.source / 'qf_native_execution_contract.py').write_bytes(b'foreign')
        before = self.snapshot(self.root)
        with self.assertRaisesRegex(pub.Refused, 'foreign_bytes'):
            self.run_action('rollback')
        self.assertEqual(self.snapshot(self.root), before)

    def test_16_corrupt_preimage_refuses_rollback(self):
        self.run_action()
        (self.state / 'preimage120' / pub.NAME / pub.CLIENT).write_bytes(b'foreign')
        before = self.snapshot(self.root)
        with self.assertRaises(pub.Refused):
            self.run_action('rollback')
        self.assertEqual(self.snapshot(self.root), before)

    def test_17_changed_root_is_never_overwritten(self):
        self.run_action()
        (self.root / pub.ROOT_POINTER).write_bytes(b'external-root-change')
        before = self.snapshot(self.root)
        with self.assertRaisesRegex(pub.Refused, 'current_root_changed'):
            self.run_action('rollback')
        self.assertEqual(self.snapshot(self.root), before)

    def test_18_gate_becomes_busy_after_preimage_no_package_write(self):

        def gate():
            result = self.gate()
            result['dispatch_eligible'] = self.gate_calls == 1
            return result
        with self.assertRaisesRegex(pub.Refused, 'worker_not_idle'):
            self.run_action(gate=gate)
        self.assertTrue((self.state / 'transaction.json').exists())
        self.assertEqual(self.snapshot(self.root), self.before)

    def test_19_manifest_replaced_last_on_both_directions(self):
        events = []
        self.run_action(event=events.append)
        self.assertEqual(events[-2:], [pub.ARCHIVE, pub.MANIFEST])
        events.clear()
        self.run_action('rollback', event=events.append)
        self.assertEqual(events[-2:], [pub.ARCHIVE, pub.MANIFEST])

    def test_20_rollback_without_preimage_refused(self):
        with self.assertRaisesRegex(pub.Refused, 'rollback_requires_preimage'):
            self.run_action('rollback')
        self.assertEqual(self.snapshot(self.root), self.before)

    def test_21_fault_after_manifest_also_rolls_back(self):

        def fail(relative):
            if relative == pub.MANIFEST:
                raise RuntimeError('post_commit_verification_fault')
        with self.assertRaisesRegex(RuntimeError, 'post_commit'):
            self.run_action(event=fail)
        self.assertEqual(self.snapshot(self.root), self.before)

    def test_22_atomic_temp_outside_source_inventory(self):
        original = os.replace

        def fail(temp, target):
            if Path(target) == self.source / pub.CLIENT:
                self.assertEqual(Path(temp).parent, self.state)
                raise OSError('replace_failure')
            return original(temp, target)
        with patch.object(pub.os, 'replace', side_effect=fail):
            with self.assertRaisesRegex(OSError, 'replace_failure'):
                self.run_action()
        self.assertEqual(self.snapshot(self.root), self.before)

    def test_23_rollback_does_not_depend_on_shared_candidate(self):
        self.run_action()
        result = pub.operate(self.root, self.home / 'candidate-removed', self.state, self.root_sha, 'rollback', gate=self.gate)
        self.assertEqual(result['status'], 'ROLLED_BACK_120_VERIFIED')
        self.assertEqual(self.snapshot(self.root), self.before)

    def test_24_zip_duplicate_name_rejected_even_with_rehashed_archive(self):
        data = json.loads(self.new.manifest)
        names = list(self.new.members)
        output = io.BytesIO()
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(output, 'w') as archive:
                for index, name in enumerate(names):
                    archive.writestr(names[0] if index == 1 else name, self.new.members[name])
        raw = output.getvalue()
        data['package_hash'] = data['zip_sha256'] = pub.digest(raw)
        manifest = pub.encoded(data)
        pins = {**pub.PINS[122], 'archive': pub.digest(raw), 'manifest': pub.digest(manifest)}
        with self.assertRaisesRegex(pub.Refused, 'duplicate_zip_member'):
            pub.decode_release(raw, manifest, 122, pins)

    def test_25_manifest_unsafe_path_and_duplicate_rejected(self):
        for bad in ('../outside.py', 'QF_NATIVE_EXECUTION_CONTRACT.PY'):
            data = json.loads(self.new.manifest)
            data['files'][0]['path'] = bad
            raw = pub.encoded(data)
            with self.subTest(path=bad), self.assertRaisesRegex(pub.Refused, 'unsafe_member|duplicate_manifest'):
                pub.decode_release(self.new.archive, raw, 122, {**pub.PINS[122], 'manifest': pub.digest(raw)})

    def test_26_root_change_mid_publication_detected_not_rewritten(self):

        def change(relative):
            if relative == pub.ARCHIVE:
                (self.root / pub.ROOT_POINTER).write_bytes(b'external-current-root')
        with self.assertRaisesRegex(pub.Refused, 'current_root_changed'):
            self.run_action(event=change)
        self.assertEqual((self.root / pub.ROOT_POINTER).read_bytes(), b'external-current-root')
        self.assertFalse((self.state / 'result.json').exists())

    def test_27_death_before_replace_keeps_current_source_clean(self):
        code = "import os, sys\nfrom pathlib import Path\nimport publish_worker_v122 as p\nroot, stage, state = map(Path, sys.argv[1:4])\nreplace = os.replace\ndef crash(temp, target):\n    if Path(target) == root/'11_packages'/p.NAME/p.CLIENT:\n        os._exit(24)\n    return replace(temp, target)\np.os.replace = crash\np.operate(root, stage, state, sys.argv[4], 'publish', gate=lambda:{'dispatch_eligible':True})\n"
        result = subprocess.run([sys.executable, '-B', '-c', code, str(self.root), str(STAGE), str(self.state), self.root_sha], cwd=HERE, timeout=30, capture_output=True)
        self.assertEqual(result.returncode, 24, result.stderr)
        self.assertTrue(list(self.state.glob('.v122-*')))
        self.run_action('rollback')
        self.assertEqual(self.snapshot(self.root), self.before)

    def test_28_mode_tampering_prevents_rollback_overwrite(self):
        self.run_action()
        (self.source / pub.CLIENT).chmod(384)
        before = self.snapshot(self.root)
        with self.assertRaisesRegex(pub.Refused, 'foreign_mode'):
            self.run_action('rollback')
        self.assertEqual(self.snapshot(self.root), before)

    def test_29_dry_run_of_published_state_has_no_receipt_writes(self):
        self.run_action()
        before = self.snapshot(self.home)
        self.assertEqual(self.run_action('dry-run')['status'], 'DRY_RUN_ALREADY_122')
        self.assertEqual(self.snapshot(self.home), before)

    def native_fixture(self, version=120):
        spec = importlib.util.spec_from_file_location('worker_dispatch_gate', HERE / 'test-fixture/worker_dispatch_gate.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        pins = pub.PINS[version]
        worker = {'canonical_authoritative': True, 'worker_version': f'1.1.23.{version}', 'package_hash': pins['archive'], 'runtime_source_hash': pins['source'], 'capabilities': ['worker_self_update'], 'startup_owner': 'task_scheduler_worker_host', 'canonical_runtime_observed_at': datetime.now(timezone.utc).isoformat()}
        json_write(self.root / '14_ledgers/latest_node_state.json', {'workers': {'local-01': worker}})
        json_write(self.root / '14_ledgers/worker_upgrade_intervention_state.json', {})
        json_write(self.root / '14_ledgers/durable_worker_autonomy_state.json', {'status': 'DURABLE_AUTONOMY_PROVEN'})
        (self.root / '09_configs').mkdir()
        json_write(self.root / '09_configs/quant_fabric_topology_v1.json', {})
        return (module, worker)

    def test_30_actual_native_gate_pre_activation_rollback_not_desired_deadlock(self):
        self.run_action()
        module, _ = self.native_fixture()
        with patch.dict(sys.modules, {'worker_dispatch_gate': module}):
            default = pub.native_gate(self.root)
            self.assertFalse(default['dispatch_eligible'])
            self.assertIn('desired_worker_version_mismatch', default['blockers'])
            self.assertTrue(pub.native_gate(self.root, self.old.manifest)['dispatch_eligible'])
            self.run_action('rollback', gate=None)
        pub.current_release(self.packages, 120)
        self.unchanged_root_and_tasks()

    def test_31_actual_native_gate_rejects_activated120_rollback(self):
        self.run_action()
        module, _ = self.native_fixture(122)
        before = self.snapshot(self.root)
        with patch.dict(sys.modules, {'worker_dispatch_gate': module}):
            with self.assertRaisesRegex(pub.Refused, 'worker_not_idle'):
                self.run_action('rollback', gate=None)
        self.assertEqual(self.snapshot(self.root), before)

    def test_32_actual_native_gate_preserves_busy_and_unreadable_blocks(self):
        self.run_action()
        module, worker = self.native_fixture()
        worker['current_claim_id'] = 'existing-claim-no-second-task'
        json_write(self.root / '14_ledgers/latest_node_state.json', {'workers': {'local-01': worker}})
        before = self.snapshot(self.root)
        with patch.dict(sys.modules, {'worker_dispatch_gate': module}):
            with self.assertRaisesRegex(pub.Refused, 'worker_not_idle'):
                self.run_action('rollback', gate=None)
            self.assertEqual(self.snapshot(self.root), before)
            (self.root / '14_ledgers/worker_upgrade_intervention_state.json').unlink()
            with self.assertRaisesRegex(pub.Refused, 'rollback_gate_unreadable_sources'):
                self.run_action('rollback', gate=None)

    def test_33_actual_native_gate_publish_then_repeat_noop_while_upgrade_pending(self):
        module, _ = self.native_fixture()
        with patch.dict(sys.modules, {'worker_dispatch_gate': module}):
            self.assertEqual(self.run_action('dry-run', gate=None)['status'], 'DRY_RUN_CAS120_TO122_VALID')
            result = self.run_action(gate=None)
            before = self.snapshot(self.home)
            self.assertEqual(self.run_action(gate=None), result)
            self.assertEqual(self.snapshot(self.home), before)

    def test_34_failure_after_first_added_member_restores_exact_base(self):
        added = sorted(set(self.new.members) - set(self.old.members))
        self.assertEqual(added, ['qf_research_profile_guard.mjs', 'qf_research_profile_pins.json'])
        def fail(relative):
            if relative == pub.NAME + '/' + added[0]:
                raise OSError('failure_after_first_addition')
        with self.assertRaisesRegex(OSError, 'failure_after_first_addition'):
            self.run_action(event=fail)
        self.assertEqual(self.snapshot(self.root), self.before)
        self.assertEqual(self.consume(self.old)[0]['status'], 'success')

    def test_35_process_death_mid_additions_explicit_rollback(self):
        code = "import os,sys; from pathlib import Path; import importlib; p=importlib.import_module(sys.argv[5]); p.operate(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4],'publish',gate=lambda:{'dispatch_eligible':True},event=lambda r:os._exit(35) if r==p.NAME+'/qf_research_profile_guard.mjs' else None)"
        result = subprocess.run([sys.executable, '-B', '-c', code, str(self.root), str(STAGE), str(self.state), self.root_sha, pub.__name__], cwd=HERE, timeout=30, capture_output=True)
        self.assertEqual(result.returncode, 35, result.stderr)
        self.assertTrue((self.source / 'qf_research_profile_guard.mjs').exists())
        self.assertFalse((self.source / 'qf_research_profile_pins.json').exists())
        self.run_action('rollback')
        self.assertEqual(self.snapshot(self.root), self.before)
        self.assertEqual(self.consume(self.old)[0]['status'], 'success')

    def test_36_foreign_mutation_of_added_file_not_deleted_by_rollback(self):
        self.run_action()
        added = self.source / 'qf_research_profile_guard.mjs'
        added.write_bytes(b'foreign-change')
        before = self.snapshot(self.root)
        with self.assertRaisesRegex(pub.Refused, 'foreign_bytes'):
            self.run_action('rollback')
        self.assertEqual(self.snapshot(self.root), before)
